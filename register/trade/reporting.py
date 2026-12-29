from collections import defaultdict
from decimal import Decimal
from io import BytesIO

from django.db.models import Q
from openpyxl import Workbook

from ..models.trade import BusinessTransaction
from ..reporting.exports import approved_documents
from ..reporting.workbooks import append_calculation_sheet
from .services import eligible_purchase_documents


def effective_transactions(company, scope):
    current = approved_documents(eligible_purchase_documents(company))
    return scope.filter(status=BusinessTransaction.Status.APPROVED).filter(
        Q(kind=BusinessTransaction.Kind.SALE) | Q(source_review_id__in=current.values("export_decision_id")),
    )


def trade_totals(scope):
    totals = defaultdict(Decimal)
    for kind, currency, amount in scope.order_by().values_list("kind", "currency", "total").iterator():
        totals[kind, currency] += amount
    return [(BusinessTransaction.Kind(kind).label, currency, amount)
            for (kind, currency), amount in sorted(totals.items())]


def trade_workbook(scope):
    book = Workbook()
    book.remove(book.active)
    append_calculation_sheet(book, "Chứng từ nội bộ", [
        ("Loại chứng từ", "kind", 16), ("Mã nội bộ", "id", 24), ("Ngày chứng từ", "date", 18),
        ("Mã đối tác", "id", 18), ("Tên đối tác", "name", 42), ("Tiền tệ", "currency", 15),
        ("Tiền trước thuế", "subtotal", 22), ("Tiền thuế", "tax", 18), ("Tổng tiền", "total", 22),
        ("Mã hồ sơ nguồn", "id", 39), ("Phiên bản nguồn", "revision", 16), ("Mã quyết định duyệt", "decision", 20),
    ], (
        ("Mua hàng" if row.kind == BusinessTransaction.Kind.PURCHASE else "Bán hàng",
         row.reference, row.issued_on, row.catalog_snapshot["partner"]["code"], row.catalog_snapshot["partner"]["name"],
         row.currency, row.subtotal, row.tax, row.total, row.source_document_id,
         row.source_review.revision if row.source_review_id else None, row.source_review_id)
        for row in scope.select_related("source_review").iterator()
    ))
    output = BytesIO()
    book.save(output)
    output.seek(0)
    return output
