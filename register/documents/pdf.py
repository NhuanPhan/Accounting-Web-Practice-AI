import re
from datetime import date
from io import BytesIO

from django.utils.translation import gettext_noop
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from ..search import folded_search_text
from .invoice import HEADER_LABELS, LINE_LABELS, MAX_LINES, MONEY_FIELDS, UnsupportedInvoice

LABELS = {folded_search_text(label): key for key, label in HEADER_LABELS.items()} | {
    "invoice no.": "number", "so hoa don": "number", "so": "number",
    "ky hieu": "symbol", "ngay lap": "date", "ngay hoa don": "date",
    "ma so thue nguoi ban": "seller_tax_code", "ten nguoi ban": "seller_name",
    "ma so thue nguoi mua": "buyer_tax_code", "ten nguoi mua": "buyer_name",
    "tien te": "currency", "don vi tien te": "currency", "tien truoc thue": "subtotal",
    "cong tien hang": "subtotal", "tong tien truoc thue": "subtotal",
    "tien thue": "tax", "tien thue gtgt": "tax", "tong tien thue gtgt": "tax",
    "tong thanh toan": "total", "tong cong tien thanh toan": "total", "tong tien thanh toan": "total",
}
PARTY_LABELS = {"ma so thue": "tax_code", "mst": "tax_code", "tax code": "tax_code", "ten": "name",
                "ten don vi": "name", "company name": "name"}
SECTION_LABELS = {"nguoi ban": "seller", "don vi ban hang": "seller", "seller": "seller",
                  "nguoi mua": "buyer", "don vi mua hang": "buyer", "buyer": "buyer"}
AMBIGUOUS_NUMBER = gettext_noop("A PDF amount has an ambiguous separator. Check the original and enter the amount in the invoice details.")
SUMMARY_ONLY = gettext_noop("The PDF header was extracted. Review the original for item details.")
VND_LABELS = ("vnd", "đ", "₫", "dong")
AMOUNT_FORMATS = (
    (re.compile(r"[+-]?\d{1,3}(?:\.\d{3})+(?:,\d+)?\Z"), ".", ","),
    (re.compile(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?\Z"), ",", "."),
    (re.compile(r"[+-]?\d{1,3}(?: \d{3})+(?:[.,]\d+)?\Z"), " ", ","),
)


def pdf_pages(raw):
    try:
        reader = PdfReader(BytesIO(raw))
        if reader.is_encrypted:
            raise UnsupportedInvoice(gettext_noop("Use an unlocked PDF."))
        if not 0 < len(reader.pages) <= 5:
            raise UnsupportedInvoice(gettext_noop("Use a PDF with one to five pages."))
        pages, character_count = [], 0
        for page in reader.pages:
            text = page.extract_text() or ""
            character_count += len(text)
            if character_count > 100_000:
                raise UnsupportedInvoice(gettext_noop("This PDF contains too much extracted text for the pilot."))
            pages.append(text)
    except UnsupportedInvoice:
        raise
    except (PyPdfError, OSError, AttributeError, KeyError, TypeError, ValueError) as error:
        raise UnsupportedInvoice(gettext_noop("This PDF could not be read.")) from error
    if not any(text.strip() for text in pages):
        raise UnsupportedInvoice(gettext_noop("This PDF has no readable text. Upload its XML or a text-based PDF."))
    return pages


def pdf_date(value):
    match = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", value)
    if not match:
        match = re.fullmatch(r"ngay\s+(\d{1,2})\s+thang\s+(\d{1,2})\s+nam\s+(\d{4})", folded_search_text(value))
    if match:
        day, month, year = map(int, match.groups())
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            pass
    return value


def currency_code(value):
    value = folded_search_text(value)
    return "VND" if value in VND_LABELS or value == "d" else value.upper()


def pdf_amount(value, currency):
    amount = " ".join(value.split())
    prefix, separator, suffix = amount.rpartition(" ")
    if separator and currency and currency_code(suffix) == currency:
        amount = prefix
    if re.fullmatch(r"[+-]?\d{1,3}[.,]\d{3}", amount):
        return "", True
    for pattern, grouping, decimal in AMOUNT_FORMATS:
        if pattern.fullmatch(amount):
            return amount.replace(grouping, "").replace(decimal, "."), False
    return amount.replace(",", ".") if re.fullmatch(r"[+-]?\d+,\d+", amount) else amount, False


def record_header(header, key, value, location):
    if key in header and header[key]["value"] != value:
        raise UnsupportedInvoice(gettext_noop("The PDF repeats a header field with a different value."))
    if value:
        header.setdefault(key, {"value": value, **location})


def parse_pdf_invoice(raw):
    source_header, source_lines = {}, []
    for page_number, page in enumerate(pdf_pages(raw), start=1):
        section = None
        for line_number, row in enumerate(page.splitlines(), start=1):
            label, separator, value = row.partition(":")
            label, value = folded_search_text(label.strip()), value.strip()
            location = {"page": page_number, "line": line_number}
            if label in SECTION_LABELS:
                section = SECTION_LABELS[label]
                if value:
                    record_header(source_header, f"{section}_name", value, location)
            elif not separator:
                continue
            elif label in ("item", "dong hang"):
                fields = [part.strip() for part in value.split("|")]
                if len(fields) != len(LINE_LABELS):
                    raise UnsupportedInvoice(gettext_noop("Separate the six fields on each PDF item line with |."))
                if len(source_lines) == MAX_LINES:
                    raise UnsupportedInvoice(gettext_noop("This PDF has too many line items."))
                source_lines.append({key: {"value": field, **location} for key, field in zip(LINE_LABELS, fields)})
            elif label in LABELS:
                record_header(source_header, LABELS[label], value, location)
            elif section and label in PARTY_LABELS:
                record_header(source_header, f"{section}_{PARTY_LABELS[label]}", value, location)
    if not any(key in source_header for key in ("number", "seller_tax_code", "total")):
        raise UnsupportedInvoice(gettext_noop("Use a text-based invoice matching the PDF example, or upload the original invoice XML."))

    header = {key: source_header.get(key, {}).get("value", "") for key in HEADER_LABELS}
    lines = [{key: item["value"] for key, item in line.items()} for line in source_lines]
    header["date"] = pdf_date(header["date"])
    header["currency"] = currency_code(header["currency"])
    warnings = []
    if not lines:
        warnings.append(SUMMARY_ONLY)
    for row in (header, *lines):
        for key in MONEY_FIELDS.intersection(row):
            row[key], ambiguous = pdf_amount(row[key], header["currency"])
            if ambiguous and AMBIGUOUS_NUMBER not in warnings:
                warnings.append(AMBIGUOUS_NUMBER)
    return {"header": header, "lines": lines, "input_warnings": warnings,
            "source_fields": {"header": source_header, "lines": source_lines}}
