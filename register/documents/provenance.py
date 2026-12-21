from datetime import date
from decimal import Decimal

from django.utils.translation import gettext, gettext_noop

from ..models import Document
from .invoice import HEADER_LABELS, LINE_LABELS, decimal_text

METADATA_LABELS = {
    "schema_version": gettext_noop("Source schema version"), "invoice_name": gettext_noop("Invoice name"),
    "form_number": gettext_noop("Invoice form"), "issued_at": gettext_noop("Issued at"),
    "seller_address": gettext_noop("Seller address"), "buyer_address": gettext_noop("Buyer address"),
    "buyer_identifier": gettext_noop("Buyer identifier"), "exchange_rate": gettext_noop("Exchange rate"),
    "payment_method": gettext_noop("Payment method"), "discount_total": gettext_noop("Total discount"),
    "total_in_words": gettext_noop("Amount in words"), "tax_authority_code": gettext_noop("Tax authority code"),
    "qr_data": gettext_noop("QR data"), "lookup_code": gettext_noop("Lookup code"),
    "non_taxable_reduction": gettext_noop("Non-taxable reduction"), "other_reduction": gettext_noop("Other reduction"),
    "attachment_number": gettext_noop("Attachment number"), "attachment_date": gettext_noop("Attachment date"),
    "multiple_exchange_rates": gettext_noop("Uses multiple exchange rates"),
}
DETAIL_LABELS = {
    **LINE_LABELS, "item_code": gettext_noop("Item code"), "industry_code": gettext_noop("Industry code"),
    "nature": gettext_noop("Line type"), "line_number": gettext_noop("Line number"),
    "discount_rate": gettext_noop("Discount rate"), "discount_amount": gettext_noop("Discount amount"),
    "tax_amount": gettext_noop("Tax amount"),
}
RELATION_LABELS = {
    "nature": gettext_noop("Relationship code"), "related_seller_tax_code": gettext_noop("Related seller tax code"),
    "related_invoice_type": gettext_noop("Related invoice type"), "related_form_number": gettext_noop("Related invoice form"),
    "related_symbol": gettext_noop("Related invoice symbol"), "related_number": gettext_noop("Related invoice number"),
    "related_date": gettext_noop("Related invoice date"), "reason": gettext_noop("Reason"), "note": gettext_noop("Note"),
}
RELATION_TYPES = {
    "adjustment": gettext_noop("Adjustment invoice"), "replacement": gettext_noop("Replacement invoice"),
    "unknown": gettext_noop("Relationship needs review"),
}


def source_rows(fields, labels):
    rows = []
    for key, item in fields.items():
        location = item.get("path", "")
        if "page" in item:
            location = gettext("Page %(page)s · text line %(line)s") % item
        rows.append({"label": labels.get(key, key), "value": item.get("value", ""), "location": location})
    return rows


def document_source_fields(invoice):
    source = invoice.get("source_fields", {})
    groups = []
    for group, label, keys in (
        ("lines", gettext_noop("Line items"), DETAIL_LABELS),
        ("vat_breakdown", gettext_noop("Source VAT breakdown"),
         {"rate": gettext_noop("Tax rate"), "subtotal": gettext_noop("Subtotal"), "tax": gettext_noop("Tax amount")}),
        ("fees", gettext_noop("Source fees"), {"description": gettext_noop("Description"), "amount": gettext_noop("Fee amount")}),
    ):
        rows = [source_rows(fields, keys) for fields in source.get(group, [])]
        if any(rows):
            groups.append({"label": label, "rows": rows})
    return {"header": source_rows(source.get("header", {}), HEADER_LABELS),
            "metadata": source_rows(source.get("metadata", {}), METADATA_LABELS),
            "relationship": source_rows(source.get("relationship", {}), RELATION_LABELS), "groups": groups}


def original_invoice_candidates(document, *, lock=False):
    relation = document.extracted.get("relationship") or {}
    seller = relation.get("related_seller_tax_code") or document.extracted.get("header", {}).get("seller_tax_code", "")
    symbol, number = relation.get("related_symbol"), relation.get("related_number")
    if not (seller and symbol and number and relation.get("related_date")):
        return ()
    try:
        related_date = date.fromisoformat(relation["related_date"])
    except ValueError:
        return ()
    records = Document.objects.select_for_update() if lock else Document.objects
    return records.filter(
        company_id=document.company_id, seller_tax_code=seller.upper(), invoice_symbol=symbol.upper(),
        invoice_number=number.upper(), invoice_date=related_date,
    ).exclude(pk=document.pk)[:6]


def duplicate_sources(document, matches):
    header = document.current.get("header", {})
    fields = ("date", "currency", "subtotal", "tax", "total")
    for match in matches:
        other = match.current.get("header", {})
        differences = []
        for field in fields:
            left, right = header.get(field, ""), other.get(field, "")
            if field in ("subtotal", "tax", "total"):
                try:
                    left, right = (Decimal(decimal_text(value)) if value else "" for value in (left, right))
                except ValueError:
                    pass
            elif field == "currency":
                left, right = left.upper(), right.upper()
            if left != right:
                differences.append(HEADER_LABELS[field])
        yield {"document": match, "differences": differences}
