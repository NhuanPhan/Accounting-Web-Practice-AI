from decimal import Decimal
from io import BytesIO

from django.utils.translation import gettext, override
from openpyxl import Workbook

from ..excel.labels import INVOICE_COLUMNS_VI, LINE_COLUMNS_VI
from ..excel.writer import append_excel_row, finish_sheet
from .calculations import batch_accounting, batch_totals
from .costing import batch_costing
from .exports import CONFIRMED_EXPORT

TEMPLATE_VERSION = "purchase-register-v3"
BATCH_TEMPLATE_VERSION = "invoice-batch-v5"
BATCH_RULES_VERSION = "purchase-allocation-v3"


def workbook_for(documents, batch_rows=None, options=None, input_template=False, export_info=None, *,
                 invoice_snapshots=None):
    workbook = Workbook()
    headers = workbook.active
    headers.title = "Invoices"
    lines = workbook.create_sheet("Line items")
    headers.append(["Mã hồ sơ nguồn", *INVOICE_COLUMNS_VI.values(), "Tên tệp gốc"])
    lines.append(["Mã hồ sơ nguồn", "Số hóa đơn", "Số dòng", *LINE_COLUMNS_VI.values()])
    for document in documents:
        invoice = invoice_snapshots[document.pk] if invoice_snapshots is not None else document.current
        source_id = str(document.id)
        header = invoice["header"]
        append_excel_row(headers, [("id", source_id), *((key, header[key]) for key in INVOICE_COLUMNS_VI),
                                   ("filename", document.filename)])
        for index, line in enumerate(invoice["lines"], start=1):
            append_excel_row(lines, [("id", source_id), ("number", header["number"]), ("quantity", str(index)),
                                     *((key, line[key]) for key in LINE_COLUMNS_VI)])
    finish_sheet(headers, [39, 18, 21, 17, 24, 35, 24, 35, 12, 25, 25, 25, 35])
    finish_sheet(lines, [39, 18, 14, 46, 15, 22, 22, 22, 24])
    if input_template:
        for column in ("B", "C", "E", "G"):
            headers.column_dimensions[column].number_format = "@"
    if batch_rows is not None:
        summary = workbook.create_sheet("Summary", index=0)
        summary_labels, widths = ["Tiền tệ"], [15]
        if options["group_by_supplier"]:
            summary_labels.append("Mã số thuế bên bán")
            widths.append(24)
        summary_labels.extend(["Số lượng hóa đơn", "Tổng thanh toán"])
        widths.extend([21, 28])
        if options["include_source_tax"]:
            summary_labels.extend(["Tổng tiền trước thuế", "Tiền thuế"])
            widths.extend([25, 25])
        summary.append(summary_labels)
        for total in batch_totals(documents, options):
            fields = [("currency", total["currency"])]
            if options["group_by_supplier"]:
                fields.append(("id", total["supplier"]))
            fields.extend([("quantity", str(total["count"])), ("total", format(total["amount"], "f"))])
            if options["include_source_tax"]:
                for key in ("subtotal", "tax"):
                    value = total[key]
                    fields.append((key, format(value, "f") if value is not None else ""))
            append_excel_row(summary, fields)
        workbook.active = 0
        finish_sheet(summary, widths)
        files = workbook.create_sheet("File results")
        files.append(["Tên tệp tải lên", "Có trong Excel", "Trạng thái", "Chi tiết", "Mã hồ sơ nguồn"])
        with override("vi"):
            for row in batch_rows:
                append_excel_row(files, [
                    ("filename", row["item"].filename), ("included", "Có" if row["included"] else "Không"),
                    ("status", gettext(str(row["status"]))),
                    ("details", " ".join(gettext(reason) for reason in row["reasons"] if reason)),
                    ("id", str(row["item"].document_id) if row["item"].document_id else ""),
                ])
            append_accounting_report(workbook, batch_accounting(documents))
            append_purchase_costs(workbook, batch_costing(documents))
        finish_sheet(files, [42, 22, 24, 100, 39])
    if export_info:
        append_export_info(workbook, *export_info)
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


def append_export_info(workbook, metadata, invoices):
    confirmed = metadata["purpose"] == CONFIRMED_EXPORT
    sheet = workbook.create_sheet("Thông tin xuất")
    sheet.append(["Loại tệp", "Excel đã xác nhận nội bộ" if confirmed else "Excel đối soát"])
    details = [
        ("Công ty", metadata["company_name"]),
        ("Người xuất", metadata["actor_name"]),
        ("Từ ngày hóa đơn", metadata["invoice_date_from"]),
        ("Đến ngày hóa đơn", metadata["invoice_date_to"]),
        ("Phạm vi sử dụng", "Kiểm tra trước khi ghi sổ, kê khai hoặc lập báo cáo tài chính." if confirmed
         else "Dùng để đối chiếu. Có thể gồm hóa đơn chưa được xác nhận nội bộ."),
    ]
    for name, value in details:
        append_excel_row(sheet, [("label", name), ("value", value)])
    sheet.append([])
    has_relationships = any("relationship" in invoice for invoice in invoices)
    columns = ["Mã hồ sơ nguồn", "Phiên bản", "Mã quyết định duyệt", "Tên tệp gốc"]
    widths = [40, 73, 24, 48]
    if has_relationships:
        columns.extend(["Mã quyết định liên kết", "Mã hóa đơn gốc", "Phiên bản hóa đơn gốc"])
        widths.extend([24, 40, 25])
    sheet.append(columns)
    for invoice in invoices:
        cells = [("id", invoice["id"]), ("revision", str(invoice["revision"])),
                 ("decision", str(invoice["decision_id"]) if invoice["decision_id"] else ""),
                 ("filename", invoice["filename"])]
        if has_relationships:
            relationship = invoice.get("relationship", {})
            cells.extend([("decision", str(relationship.get("id", ""))), ("id", relationship.get("original_id", "")),
                          ("revision", str(relationship.get("original_revision", "")))])
        append_excel_row(sheet, cells)
    finish_sheet(sheet, widths)
    sheet.auto_filter.ref = f"A8:{'G' if has_relationships else 'D'}{sheet.max_row}"
    workbook.active = sheet


def append_calculation_sheet(workbook, name, columns, rows):
    sheet = workbook.create_sheet(name)
    labels, kinds, widths = zip(*columns)
    sheet.append(labels)
    for row in rows:
        append_excel_row(sheet, [
            (kind, format(value, "f") if isinstance(value, Decimal) else str(value) if value is not None else "")
            for kind, value in zip(kinds, row, strict=True)
        ])
    finish_sheet(sheet, widths)


def append_accounting_report(workbook, report):
    append_calculation_sheet(workbook, "Suppliers", [
        ("Tiền tệ", "currency", 14), ("Mã số thuế bên bán", "id", 24), ("Nhà cung cấp", "name", 40),
        ("Số lượng hóa đơn", "quantity", 21), ("Tổng tiền trước thuế", "subtotal", 24), ("Tiền thuế", "tax", 23),
        ("Tổng thanh toán", "total", 25),
    ], (
        (row["currency"], row["supplier"], row["supplier_name"], row["count"], row["subtotal"], row["tax"], row["amount"])
        for row in report["suppliers"]
    ))
    append_calculation_sheet(workbook, "Invoice checks", [
        ("Mã hồ sơ nguồn", "id", 39), ("Ký hiệu hóa đơn", "symbol", 21), ("Số hóa đơn", "number", 18),
        ("Ngày hóa đơn", "date", 17), ("Mã số thuế bên bán", "id", 24), ("Tiền tệ", "currency", 14),
        ("Tổng tiền trước thuế", "subtotal", 24), ("Tiền thuế", "tax", 23), ("Tổng thanh toán", "total", 25),
        ("Cộng thành tiền các dòng", "amount", 28), ("Chênh lệch trước thuế", "amount", 26),
        ("Chênh lệch tổng thanh toán", "amount", 32), ("Nội dung cần kiểm tra", "details", 100),
    ], (
        (row["document"].pk, row["header"]["symbol"], row["header"]["number"], row["header"]["date"],
         row["header"]["seller_tax_code"], row["header"]["currency"], row["subtotal"], row["tax"], row["total"],
         row["line_sum"], row["line_gap"], row["payment_gap"], " ".join(gettext(flag) for flag in row["flags"]))
        for row in report["checks"]
    ))
    append_calculation_sheet(workbook, "Line tax rates", [
        ("Tiền tệ", "currency", 14), ("Thuế suất (theo nguồn)", "rate", 26), ("Số dòng hàng", "quantity", 16),
        ("Cộng thành tiền các dòng", "amount", 28),
    ], ((row["currency"], row["rate"], row["count"], row["amount"]) for row in report["line_rates"]))
    append_calculation_sheet(workbook, "XML VAT", [
        ("Tiền tệ gốc", "currency", 18), ("Thuế suất (theo nguồn)", "rate", 26),
        ("Tiền trước thuế theo XML", "subtotal", 29), ("Thuế GTGT theo XML", "tax", 27),
    ], ((row["currency"], row["rate"], row["subtotal"], row["tax"]) for row in report["xml_rates"]))


def allocation_rows(report):
    for invoice in report["invoices"]:
        data = invoice["parameters"]
        document = invoice["document"]
        identifiers = (document.pk, document.invoice_number, data["target"], data["category"],
                       data["currency"], gettext(invoice["method"]))
        error = invoice.get("error")
        for line in invoice.get("rows") or [{}]:
            yield (*identifiers, line.get("number"), line.get("description"), line.get("amount"),
                   line.get("share"), line.get("cost"), gettext(error) if error else None)


def append_purchase_costs(workbook, report):
    append_calculation_sheet(workbook, "Purchase costs", [
        ("Mã công trình hoặc chuyến", "code", 30), ("Nhóm chi phí", "category", 30), ("Tiền tệ", "currency", 14),
        ("Số lượng hóa đơn", "quantity", 21), ("Tổng tiền trước thuế", "subtotal", 25),
        ("Chi phí bổ sung trước thuế", "amount", 32), ("Chi phí mua sau phân bổ", "total", 30),
    ], ((row["target"], row["category"], row["currency"], row["count"], row["subtotal"], row["charge"], row["total"])
        for row in report["totals"]))
    append_calculation_sheet(workbook, "Cost allocations", [
        ("Mã hồ sơ nguồn", "id", 39), ("Số hóa đơn", "number", 18), ("Mã công trình hoặc chuyến", "code", 30),
        ("Nhóm chi phí", "category", 30), ("Tiền tệ", "currency", 14), ("Phương pháp phân bổ", "method", 26),
        ("Số dòng", "quantity", 14), ("Tên hàng hóa, dịch vụ", "description", 42), ("Thành tiền", "amount", 23),
        ("Chi phí phân bổ", "amount", 23), ("Chi phí sau phân bổ", "total", 24), ("Nội dung cần kiểm tra", "error", 90),
    ], allocation_rows(report))
