from collections import defaultdict
from decimal import localcontext
from io import BytesIO

from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext, gettext_noop, override
from openpyxl import Workbook

from ..documents.relationships import effective_relationships
from ..models import Document, Review
from ..search import search_contains
from .calculations import complete_sum, recorded_amount
from .exports import approved_documents
from .workbooks import append_calculation_sheet


def invoice_period_data(company, filters):
    applied, superseded = effective_relationships(company)
    documents = Document.objects.filter(company=company).exclude(pk__in=superseded).filter(
        Q(invoice_date__range=(filters["start"], filters["end"])) | Q(invoice_date__isnull=True)
    )
    if filters["supplier"]:
        documents = documents.filter(search_contains(filters["supplier"], "seller_name", "seller_tax_code"))
    if filters["direction"]:
        documents = documents.filter(direction=filters["direction"])

    decisions = Review.objects.filter(
        approved=True, pk__in=approved_documents(documents).values("export_decision_id"),
    ).values_list("document_id", "revision", "action", "pk", "snapshot")
    approved = {(document_id, revision, action): (decision_id, snapshot)
                for document_id, revision, action, decision_id, snapshot in decisions}

    included, exceptions = [], []
    groups = defaultdict(list)
    for document in documents.order_by("invoice_date", "seller_name", "invoice_number", "id").iterator():
        key = (document.pk, document.revision, document.approval_state)
        decision_id, snapshot = approved.get(key, (None, document.current))
        header = snapshot.get("header", {})
        direction = snapshot.get("direction", Document.Direction.UNKNOWN) if decision_id else document.direction
        if direction not in Document.Direction.values:
            direction = Document.Direction.UNKNOWN
        row = {
            "document": document, "header": header, "decision_id": decision_id,
            "direction_label": Document.Direction(direction).label, "direction": direction,
            "currency": header.get("currency", "").upper(), "related": bool(document.extracted.get("relationship")),
            "relationship_applied": document.pk in applied,
            **{key: recorded_amount(header.get(key)) for key in ("subtotal", "tax", "total")},
        }
        if filters["currency"] and row["currency"] != filters["currency"]:
            continue
        reason = period_exception(document, row)
        if reason:
            exceptions.append({**row, "reason": reason})
            continue
        included.append(row)
        groups[direction, row["currency"]].append(row)

    with localcontext() as context:
        context.prec = 40
        totals = [
            {"direction": direction, "direction_label": rows[0]["direction_label"], "currency": currency,
             "count": len(rows), **{key: complete_sum([row[key] for row in rows])
                                    for key in ("subtotal", "tax", "total")}}
            for (direction, currency), rows in sorted(groups.items())
        ]
    return {"included": included, "exceptions": exceptions, "totals": totals,
            "has_related_exceptions": any(row["related"] for row in exceptions),
            "undated_count": sum(row["document"].invoice_date is None for row in exceptions)}


def period_exception(document, row):
    if not document.invoice_date:
        return gettext_noop("Missing invoice date")
    if document.approval_state == Document.ApprovalState.EXCLUDED:
        return gettext_noop("Excluded from accounting")
    if not row["decision_id"] or document.status != Document.Status.APPROVED:
        if document.approval_state == Document.ApprovalState.PENDING:
            return gettext_noop("Awaiting approval")
        return gettext_noop("Needs confirmation")
    if row["related"] and not row["relationship_applied"]:
        return gettext_noop("Review the relationship to the original invoice.")
    if row["direction"] == Document.Direction.UNKNOWN:
        return gettext_noop("Set the invoice direction before summarizing.")
    if row["total"] is None or not row["currency"]:
        return gettext_noop("The approved version is missing a total or currency.")
    return None


def identifiers(row):
    document, header = row["document"], row["header"]
    return (document.pk, document.revision, document.filename, document.invoice_date,
            header.get("symbol"), header.get("number"), header.get("seller_tax_code"), header.get("seller_name"),
            header.get("buyer_tax_code"), header.get("buyer_name"), row["direction_label"], row["currency"])


def period_workbook(company, filters, report):
    workbook = Workbook()
    workbook.remove(workbook.active)
    identifiers_columns = [
        ("Mã hồ sơ nguồn", "id", 39), ("Phiên bản", "revision", 13), ("Tên tệp gốc", "filename", 38),
        ("Ngày hóa đơn", "date", 17), ("Ký hiệu", "symbol", 17), ("Số hóa đơn", "number", 17),
        ("Mã số thuế bên bán", "tax_code", 24), ("Tên bên bán", "name", 38),
        ("Mã số thuế bên mua", "tax_code", 24), ("Tên bên mua", "name", 38),
        ("Hướng hóa đơn", "direction", 20), ("Tiền tệ", "currency", 14),
    ]
    approval_columns = [("Trạng thái duyệt", "state", 24), ("Mã quyết định duyệt", "decision", 23)]
    with override("vi"):
        report_time = timezone.localtime().isoformat(timespec="seconds")
        report_note = "Tổng tạm tính. Kiểm tra hóa đơn điều chỉnh và thay thế trong mục Cần rà soát." if (
            report["has_related_exceptions"]
        ) else ""
        direction_filter = Document.Direction(filters["direction"]).label if filters["direction"] else ""
        totals = report["totals"] or [{"direction_label": "", "currency": "", "count": 0,
                                       "subtotal": None, "tax": None, "total": None}]
        append_calculation_sheet(workbook, "Tổng hợp kỳ", [
            ("Công ty", "name", 38), ("Từ ngày", "start", 16), ("Đến ngày", "end", 16),
            ("Hướng hóa đơn", "direction", 20), ("Tiền tệ", "currency", 14), ("Hóa đơn đã tính", "quantity", 19),
            ("Tổng tiền trước thuế", "subtotal", 25), ("Tiền thuế", "tax", 22), ("Tổng thanh toán", "total", 24),
            ("Ngày giờ xuất", "date", 29), ("Nhà cung cấp đã lọc", "supplier", 26),
            ("Hướng đã lọc", "direction", 20), ("Tiền tệ đã lọc", "currency", 18), ("Lưu ý", "note", 70),
        ], ((company.name, filters["start"], filters["end"], row["direction_label"], row["currency"], row["count"],
             row["subtotal"], row["tax"], row["total"], report_time, filters["supplier"], direction_filter,
             filters["currency"], report_note) for row in totals))
        append_calculation_sheet(workbook, "Danh sách hóa đơn", [*identifiers_columns, *approval_columns,
            ("Tổng tiền trước thuế", "subtotal", 25), ("Tiền thuế", "tax", 22), ("Tổng thanh toán", "total", 24),
        ], ((*identifiers(row), row["document"].get_approval_state_display(), row["decision_id"],
             row["subtotal"], row["tax"], row["total"]) for row in report["included"]))
        append_calculation_sheet(workbook, "Cần rà soát", [*identifiers_columns, *approval_columns,
            ("Số tiền trên hồ sơ (chưa cộng)", "total", 35), ("Lý do chưa cộng", "reason", 53),
            ("Chi tiết lỗi nhập tệp", "error", 60),
        ], ((*identifiers(row), row["document"].get_approval_state_display(), row["decision_id"], row["total"],
             gettext(row["reason"]), gettext(row["document"].error) if row["document"].error else "")
            for row in report["exceptions"]))
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
