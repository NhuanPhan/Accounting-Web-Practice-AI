import re
from datetime import date
from decimal import Decimal, localcontext

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from django.utils.translation import gettext_noop

MAX_BATCH_FILES = 20
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_LINES = 150
DECIMAL_PATTERN = re.compile(r"[+-]?\d{1,18}(?:\.\d{1,8})?")

HEADER_LABELS = {
    "number": "Invoice number", "symbol": "Invoice symbol", "date": "Invoice date",
    "seller_tax_code": "Seller tax code", "seller_name": "Seller name",
    "buyer_tax_code": "Buyer tax code", "buyer_name": "Buyer name", "currency": "Currency",
    "subtotal": "Subtotal", "tax": "Tax amount", "total": "Total",
}
LINE_LABELS = {
    "description": "Description", "unit": "Unit", "quantity": "Quantity",
    "unit_price": "Unit price", "amount": "Line amount", "tax_rate": "Tax rate (source text)",
}
REQUIRED_HEADER = {"number", "symbol", "date", "seller_tax_code", "seller_name", "currency", "total"}
HEADER_LIMITS = {"number": 50, "symbol": 50, "seller_tax_code": 30, "buyer_tax_code": 30}
PARTY_NAME_LIMIT = 300
LINE_TEXT_LIMITS = {"description": 500, "unit": 50, "tax_rate": 50}
MONEY_FIELDS = {"subtotal", "tax", "total", "quantity", "unit_price", "amount"}


class InvalidInvoice(ValueError):
    pass


class UnsupportedInvoice(ValueError):
    pass


def child(element, name):
    if element is not None:
        return next((node for node in element if node.tag.rsplit("}", 1)[-1] == name), None)
    return None


def single_child(element, name):
    nodes = [node for node in element if node.tag.rsplit("}", 1)[-1] == name] if element is not None else []
    if len(nodes) > 1:
        raise UnsupportedInvoice(f"Expected one {name} element. This file contains several.")
    return nodes[0] if nodes else None


def value(element, name):
    node = child(element, name)
    return (node.text or "").strip() if node is not None else ""


def decimal_text(value):
    if not value:
        return ""
    if not DECIMAL_PATTERN.fullmatch(value):
        raise ValueError("Enter a decimal using a period, up to 18 whole and 8 fractional digits.")
    return format(Decimal(value), "f")


def parse_invoice(raw):
    try:
        root = ElementTree.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (ElementTree.ParseError, DefusedXmlException, LookupError, ValueError) as error:
        raise InvalidInvoice("The file could not be read as a safe XML document.") from error

    if root.tag.rsplit("}", 1)[-1] == "DLHDon":
        invoice = root
    elif root.tag.rsplit("}", 1)[-1] == "HDon":
        invoice = single_child(root, "DLHDon")
    else:
        envelope = single_child(root, "DLieu")
        invoice = single_child(single_child(envelope, "HDon"), "DLHDon")
    common = single_child(invoice, "TTChung")
    detail = single_child(invoice, "NDHDon")
    if common is None or detail is None:
        raise UnsupportedInvoice("Expected one invoice with TTChung and NDHDon inside DLHDon.")

    seller, buyer, totals = (child(detail, key) for key in ("NBan", "NMua", "TToan"))
    header = {
        "number": value(common, "SHDon"), "symbol": value(common, "KHHDon"),
        "date": value(common, "NLap"), "currency": value(common, "DVTTe"),
        "seller_tax_code": value(seller, "MST"), "seller_name": value(seller, "Ten"),
        "buyer_tax_code": value(buyer, "MST"), "buyer_name": value(buyer, "Ten"),
        "subtotal": value(totals, "TgTCThue"), "tax": value(totals, "TgTThue"),
        "total": value(totals, "TgTTTBSo"),
    }
    line_nodes = child(detail, "DSHHDVu")
    lines = []
    if line_nodes is not None:
        for item in line_nodes:
            if item.tag.rsplit("}", 1)[-1] != "HHDVu":
                continue
            if len(lines) == MAX_LINES:
                raise UnsupportedInvoice(f"This pilot supports up to {MAX_LINES} lines per invoice.")
            lines.append({
                "description": value(item, "THHDVu"), "unit": value(item, "DVTinh"),
                "quantity": value(item, "SLuong"), "unit_price": value(item, "DGia"),
                "amount": value(item, "ThTien"), "tax_rate": value(item, "TSuat"),
            })
    invoice_data = {"header": header, "lines": lines}
    rate_nodes = child(totals, "THTTLTSuat")
    if rate_nodes is not None:
        invoice_data["vat_breakdown"] = [
            {"rate": value(row, "TSuat"), "subtotal": value(row, "ThTien"), "tax": value(row, "TThue")}
            for row in rate_nodes if row.tag.rsplit("}", 1)[-1] == "LTSuat"
        ]
    return value(common, "PBan")[:50], invoice_data


def xml_vat_warnings(invoice):
    rows = invoice.get("vat_breakdown", [])
    if not rows:
        return []

    warnings = []
    malformed = False
    checks = (
        ("subtotal", gettext_noop("The XML VAT breakdown subtotal differs from the stated subtotal.")),
        ("tax", gettext_noop("The XML VAT breakdown tax differs from the stated tax.")),
    )
    with localcontext() as context:
        context.prec = 40
        for field, mismatch_warning in checks:
            try:
                amounts = [decimal_text(row[field]) for row in rows]
            except ValueError:
                malformed = True
                continue
            stated = invoice["header"].get(field, "")
            # A breakdown may omit amounts, for example tax for an exempt rate.
            if stated and DECIMAL_PATTERN.fullmatch(stated) and all(amounts):
                if sum(map(Decimal, amounts), Decimal(0)) != Decimal(stated):
                    warnings.append(mismatch_warning)
    if malformed:
        warnings.append(gettext_noop("One or more XML VAT amounts use an unsupported number format."))
    return warnings


def invoice_warnings(invoice):
    header = invoice["header"]
    warnings = [f"Missing {label.lower()}." for name, label in HEADER_LABELS.items()
                if name in REQUIRED_HEADER and not header.get(name)]
    if not invoice["lines"]:
        warnings.append("No line items were extracted.")

    if header["date"]:
        try:
            date.fromisoformat(header["date"])
        except ValueError:
            warnings.append("The invoice date could not be read.")
    source_totals = [header[name] for name in ("subtotal", "tax", "total")]
    try:
        normalized = [decimal_text(amount) for amount in source_totals]
    except ValueError:
        warnings.append("One or more totals use an unsupported number format.")
    else:
        if all(normalized):
            subtotal, tax, total = map(Decimal, normalized)
            with localcontext() as context:
                context.prec = 40
                if subtotal + tax != total:
                    warnings.append("Subtotal plus tax differs from the stated total.")
    warnings.extend(xml_vat_warnings(invoice))
    return warnings


def batch_validation(invoice):
    warnings = invoice_warnings(invoice)
    header = invoice["header"]
    for key, limit in {**HEADER_LIMITS, "seller_name": PARTY_NAME_LIMIT, "buyer_name": PARTY_NAME_LIMIT}.items():
        size = len(header[key].upper()) if key in HEADER_LIMITS else len(header[key])
        if size > limit:
            warnings.append(f"{HEADER_LABELS[key]} exceeds {limit} characters.")
    currency = header["currency"]
    if currency and not re.fullmatch(r"[A-Za-z]{3}", currency):
        warnings.append("Currency must be a three-letter code.")
    for number, line in enumerate(invoice["lines"], start=1):
        invalid_numbers = [LINE_LABELS[key] for key in LINE_LABELS if key in MONEY_FIELDS
                           and line[key] and not DECIMAL_PATTERN.fullmatch(line[key])]
        if invalid_numbers:
            warnings.append(f"Line {number}: review {', '.join(invalid_numbers)}.")
        for key, limit in LINE_TEXT_LIMITS.items():
            if len(line[key]) > limit:
                warnings.append(f"Line {number}: {LINE_LABELS[key]} exceeds {limit} characters.")
    return warnings


def normalized_invoice(invoice):
    header = invoice["header"].copy()
    header["date"] = date.fromisoformat(header["date"]).isoformat()
    header["currency"] = header["currency"].upper()
    for key in ("subtotal", "tax", "total"):
        header[key] = decimal_text(header[key])
    lines = [{key: decimal_text(value) if key in MONEY_FIELDS else value for key, value in line.items()}
             for line in invoice["lines"]]
    return {"header": header, "lines": lines}


def indexable_invoice(invoice):
    header = invoice["header"].copy()
    for name, limit in HEADER_LIMITS.items():
        if len(header[name].upper()) > limit:
            header[name] = ""
    header["seller_name"] = header["seller_name"][:300]
    try:
        header["date"] = date.fromisoformat(header["date"]).isoformat()
    except ValueError:
        header["date"] = ""
    return {"header": header}
