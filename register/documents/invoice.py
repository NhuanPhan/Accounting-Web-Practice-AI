import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from django.utils.translation import gettext_noop

MAX_BATCH_FILES = 20
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_LINES = 150
DECIMAL_PATTERN = re.compile(r"[+-]?\d{1,18}(?:\.\d{1,8})?")
XML_RULES_VERSION = "xml-checks-v2"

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

XML_COMMON_FIELDS = {"number": "SHDon", "symbol": "KHHDon", "date": "NLap", "currency": "DVTTe"}
XML_SELLER_FIELDS = {"seller_tax_code": "MST", "seller_name": "Ten"}
XML_BUYER_FIELDS = {"buyer_tax_code": "MST", "buyer_name": "Ten"}
XML_TOTAL_FIELDS = {"subtotal": "TgTCThue", "tax": "TgTThue", "total": "TgTTTBSo"}
XML_LINE_FIELDS = {
    "description": "THHDVu", "unit": "DVTinh", "quantity": "SLuong",
    "unit_price": "DGia", "amount": "ThTien", "tax_rate": "TSuat",
}
XML_LINE_DETAILS = {
    "nature": "TChat", "line_number": "STT", "item_code": "MHHDVu", "industry_code": "MNNNghe",
    "discount_rate": "TLCKhau", "discount_amount": "STCKhau", "tax_amount": "TThue",
}
XML_RELATION_FIELDS = {
    "nature": "TCHDon", "related_seller_tax_code": "MSTCLQuan", "related_invoice_type": "LHDCLQuan",
    "related_form_number": "KHMSHDCLQuan", "related_symbol": "KHHDCLQuan", "related_number": "SHDCLQuan",
    "related_date": "NLHDCLQuan", "reason": "LDDCTThe", "note": "GChu",
}
XML_VAT_FIELDS = {"rate": "TSuat", "subtotal": "ThTien", "tax": "TThue"}
XML_COMMON_DETAILS = {
    "schema_version": "PBan", "invoice_name": "THDon", "form_number": "KHMSHDon", "issued_at": "NLap",
    "exchange_rate": "TGia", "payment_method": "HTTToan", "multiple_exchange_rates": "HDNTGia",
    "attachment_number": "SBKe", "attachment_date": "NBKe",
}
XML_TOTAL_DETAILS = {
    "discount_total": "TTCKTMai", "total_in_words": "TgTTTBChu",
    "non_taxable_reduction": "TGTKCThue", "other_reduction": "TGTKhac",
}
SUPPORTED_TAX_RATE = re.compile(r"(?:KHAC:)?(\d{1,2}(?:\.\d{1,4})?)%", re.IGNORECASE)
XML_SPECIAL_TAX_RATES = {"KCT", "KKKNT", "KHAC", "CTTC", "KTPVDC", "KTGTT"}
XML_TOTAL_QUANTA = {"VND": Decimal(1)}


class InvalidInvoice(ValueError):
    pass


class UnsupportedInvoice(ValueError):
    pass


def local_name(node):
    return node.tag.rsplit("}", 1)[-1]


def single_child(element, name):
    nodes = [node for node in element if local_name(node) == name] if element is not None else []
    if len(nodes) > 1:
        raise UnsupportedInvoice(f"Expected one {name} element. This file contains several.")
    return nodes[0] if nodes else None


def read_xml_fields(element, parent_path, tags, source_fields):
    fields = {}
    for key, tag in tags.items():
        node = single_child(element, tag)
        if node is not None:
            text = node.text or ""
            fields[key] = text.strip()
            source_fields[key] = {"value": text, "path": f"{parent_path}/{tag}"}
    return fields


def read_xml_rows(parent, path, name, tags, source_rows):
    rows = []
    for item in parent if parent is not None else ():
        if local_name(item) != name:
            continue
        if len(rows) == MAX_LINES:
            raise UnsupportedInvoice(f"This pilot supports up to {MAX_LINES} lines per invoice.")
        source_rows.append({})
        rows.append(read_xml_fields(item, f"{path}/{name}[{len(source_rows)}]", tags, source_rows[-1]))
    return rows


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

    root_name = local_name(root)
    root_path = f"/{root_name}"
    container, container_path = root, root_path
    if root_name == "DLHDon":
        invoice, invoice_path = root, root_path
    else:
        if root_name != "HDon":
            envelope = root if root_name == "DLieu" else single_child(root, "DLieu")
            envelope_path = root_path if root_name == "DLieu" else f"{root_path}/DLieu"
            container, container_path = single_child(envelope, "HDon"), f"{envelope_path}/HDon"
        invoice, invoice_path = single_child(container, "DLHDon"), f"{container_path}/DLHDon"
    common = single_child(invoice, "TTChung")
    detail = single_child(invoice, "NDHDon")
    if common is None or detail is None:
        raise UnsupportedInvoice("Expected one invoice with TTChung and NDHDon inside DLHDon.")

    common_path, detail_path = f"{invoice_path}/TTChung", f"{invoice_path}/NDHDon"
    seller, buyer, totals = (single_child(detail, name) for name in ("NBan", "NMua", "TToan"))
    seller_path, buyer_path, totals_path = (f"{detail_path}/{name}" for name in ("NBan", "NMua", "TToan"))
    source = {"header": {}, "metadata": {}, "lines": []}
    header = dict.fromkeys(HEADER_LABELS, "")
    for element, path, tags in ((common, common_path, XML_COMMON_FIELDS), (seller, seller_path, XML_SELLER_FIELDS),
                                (buyer, buyer_path, XML_BUYER_FIELDS), (totals, totals_path, XML_TOTAL_FIELDS)):
        header.update(read_xml_fields(element, path, tags, source["header"]))

    metadata = {}
    for element, path, tags in (
        (common, common_path, XML_COMMON_DETAILS),
        (seller, seller_path, {"seller_address": "DChi"}),
        (buyer, buyer_path, {"buyer_address": "DChi", "buyer_identifier": "CCCDan"}),
        (totals, totals_path, XML_TOTAL_DETAILS),
        (container, container_path, {"tax_authority_code": "MCCQT", "qr_data": "DLQRCode", "lookup_code": "MTrCuu"}),
    ):
        metadata.update(read_xml_fields(element, path, tags, source["metadata"]))
    if single_child(container, "DSCKS") is not None:
        metadata["signature_section_present"] = True
    form_number = metadata.get("form_number")
    if form_number:
        metadata["invoice_type"] = {"1": "vat", "2": "sales"}.get(form_number, "other")
    if re.fullmatch(r"[CK]\d{2}M[A-Z0-9]{2}", header["symbol"].upper()) or re.fullmatch(
        r"M[1-9]-\d{2}-[A-Z0-9]{5}-\d{11}", metadata.get("tax_authority_code", "").upper(),
    ):
        metadata["channel"] = "point_of_sale"
    issued = header["date"]
    if re.match(r"^\d{4}-\d{2}-\d{2}[T ]", issued):
        try:
            header["date"] = datetime.fromisoformat(issued).date().isoformat()
        except ValueError:
            pass

    raw_lines = read_xml_rows(single_child(detail, "DSHHDVu"), f"{detail_path}/DSHHDVu", "HHDVu",
                             XML_LINE_FIELDS | XML_LINE_DETAILS, source["lines"])
    lines = [{key: row.get(key, "") for key in LINE_LABELS} for row in raw_lines]
    line_metadata = [{key: row[key] for key in XML_LINE_DETAILS if key in row} for row in raw_lines]
    invoice_data = {"header": header, "lines": lines, "metadata": metadata, "line_metadata": line_metadata,
                    "source_fields": source, "check_version": XML_RULES_VERSION}

    relationship_node = single_child(common, "TTHDLQuan")
    if relationship_node is not None:
        source["relationship"] = {}
        relationship = read_xml_fields(relationship_node, f"{common_path}/TTHDLQuan",
                                       XML_RELATION_FIELDS, source["relationship"])
        relationship["kind"] = {"1": "replacement", "2": "adjustment"}.get(relationship.get("nature"), "unknown")
        invoice_data["relationship"] = relationship

    for group, tag, row_tag, fields in (
        ("vat_breakdown", "THTTLTSuat", "LTSuat", XML_VAT_FIELDS),
        ("fees", "DSLPhi", "LPhi", {"description": "TLPhi", "amount": "TPhi"}),
    ):
        node = single_child(totals, tag)
        if node is not None:
            source[group] = []
            rows = read_xml_rows(node, f"{totals_path}/{tag}", row_tag, fields, source[group])
            invoice_data[group] = [{key: row.get(key, "") for key in fields} for row in rows]
    return metadata.get("schema_version", "")[:50], invoice_data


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
                combined = sum(map(Decimal, amounts), Decimal(0))
                stated_amount = Decimal(stated)
                if supports_xml_financial_checks(invoice):
                    agrees = matches_money(combined, stated_amount, invoice["header"]["currency"], total=True)
                else:
                    agrees = combined == stated_amount
                if not agrees:
                    warnings.append(mismatch_warning)
    if malformed:
        warnings.append(gettext_noop("One or more XML VAT amounts use an unsupported number format."))
    return warnings


def supports_xml_financial_checks(invoice):
    metadata = invoice.get("metadata", {})
    return invoice.get("check_version") == XML_RULES_VERSION and (
        metadata.get("invoice_type") in {"vat", "sales"} or metadata.get("channel") == "point_of_sale"
    )


def decimal_value(value):
    return Decimal(value) if value and DECIMAL_PATTERN.fullmatch(value) else None


def matches_money(calculated, stated, currency, *, total=False):
    # VND totals round to the đồng. Line amounts keep the precision stated by the source.
    stated_quantum = Decimal(1).scaleb(stated.as_tuple().exponent)
    quantum = XML_TOTAL_QUANTA.get(currency.upper(), stated_quantum) if total else stated_quantum
    return calculated == stated or calculated.quantize(quantum, rounding=ROUND_HALF_UP) == stated


def xml_payment_warnings(invoice, currency):
    header, metadata = invoice["header"], invoice["metadata"]
    optional = [metadata.get(name, "") for name in ("discount_total", "non_taxable_reduction", "other_reduction")]
    fee_amounts = [row["amount"] for row in invoice.get("fees", [])]
    if any(value and decimal_value(value) is None for value in optional) or any(
        decimal_value(value) is None for value in fee_amounts
    ):
        return [gettext_noop("Review the XML invoice discount, reduction or fee amounts.")]

    subtotal, tax, total = (decimal_value(header[name]) for name in ("subtotal", "tax", "total"))
    if any(amount is None for amount in (subtotal, tax, total)):
        return []

    discount, non_taxable_reduction, other_reduction = (Decimal(amount or 0) for amount in optional)
    calculated = subtotal + tax + sum(map(Decimal, fee_amounts), Decimal(0)) - non_taxable_reduction - other_reduction
    # Some suppliers report a subtotal net of discount. The stated total must fit one of the two layouts.
    if any(matches_money(candidate, total, currency, total=True) for candidate in (calculated, calculated - discount)):
        return []
    if not (discount or non_taxable_reduction or other_reduction or any(Decimal(value) for value in fee_amounts)):
        return [gettext_noop("Subtotal plus tax differs from the stated total.")]
    return [gettext_noop("The XML payment total differs from the stated subtotal, tax, fees and reductions.")]


def xml_line_warnings(invoice, currency):
    line_metadata = invoice.get("line_metadata", [])
    warnings, regular_amounts = [], []
    regular_lines = True
    for index, line in enumerate(invoice["lines"]):
        metadata = line_metadata[index] if index < len(line_metadata) else {}
        nature = metadata.get("nature")
        if nature == "4":
            continue
        if nature not in (None, "", "1"):
            regular_lines = False
            continue

        discount = decimal_value(metadata.get("discount_amount"))
        rate = decimal_value(metadata.get("discount_rate"))
        if (metadata.get("discount_amount") and discount is None) or (
            metadata.get("discount_rate") and (rate is None or not 0 <= rate <= 100)
        ):
            warnings.append(gettext_noop("An XML line discount amount or rate is invalid."))
            continue

        quantity, unit_price, amount = (decimal_value(line.get(key)) for key in ("quantity", "unit_price", "amount"))
        regular_amounts.append(amount)
        if any(value is None for value in (quantity, unit_price, amount)):
            continue
        gross = quantity * unit_price
        if discount is not None and rate is not None and not matches_money(gross * rate / 100, discount, currency):
            warnings.append(gettext_noop("An XML line discount amount differs from its discount rate."))
        if discount is None:
            discount = gross * rate / 100 if rate is not None else Decimal(0)
        if not matches_money(gross - discount, amount, currency):
            warnings.append(gettext_noop("An XML line amount differs from quantity times unit price less discount."))

    subtotal = decimal_value(invoice["header"].get("subtotal"))
    if subtotal is not None and regular_lines and regular_amounts and all(amount is not None for amount in regular_amounts):
        line_total = sum(regular_amounts, Decimal(0))
        discount_total = decimal_value(invoice["metadata"].get("discount_total")) or Decimal(0)
        if not any(matches_money(value, subtotal, currency, total=True)
                   for value in (line_total, line_total - discount_total)):
            warnings.append(gettext_noop("The XML line amounts differ from the stated subtotal."))
    return warnings


def vat_bucket_totals(rate_amount_pairs):
    totals = {}
    for rate, amount in rate_amount_pairs:
        rate = rate.upper()
        numeric_rate = SUPPORTED_TAX_RATE.fullmatch(rate)
        if numeric_rate:
            key = ("KHAC" if rate.startswith("KHAC:") else "%", Decimal(numeric_rate[1]))
        elif rate in XML_SPECIAL_TAX_RATES:
            key = (rate, None)
        else:
            return None
        amount = decimal_value(amount)
        if amount is None:
            return None
        totals[key] = totals.get(key, Decimal(0)) + amount
    return totals


def xml_vat_line_warnings(invoice, currency):
    metadata = invoice["metadata"]
    if metadata.get("invoice_type") != "vat" or metadata.get("attachment_number") or invoice.get("fees") or any(
        metadata.get(key) and decimal_value(metadata[key]) != 0
        for key in ("discount_total", "non_taxable_reduction", "other_reduction")
    ):
        return []
    lines, line_details = invoice["lines"], invoice.get("line_metadata", [])
    if len(lines) != len(line_details) or any(row.get("nature") not in {"1", "4"} for row in line_details):
        return []
    items = vat_bucket_totals((line["tax_rate"], line["amount"])
                              for line, details in zip(lines, line_details, strict=True) if details["nature"] == "1")
    buckets = vat_bucket_totals((row["rate"], row["subtotal"]) for row in invoice.get("vat_breakdown", []))
    if items and buckets and (items.keys() != buckets.keys() or any(
        not matches_money(items[key], buckets[key], currency, total=True) for key in buckets
    )):
        return [gettext_noop("XML VAT subtotals by rate differ from the corresponding invoice lines.")]
    return []


def xml_financial_warnings(invoice):
    if not supports_xml_financial_checks(invoice):
        return []

    currency = invoice["header"].get("currency", "")
    warnings = []
    with localcontext() as context:
        context.prec = 64
        warnings.extend(xml_payment_warnings(invoice, currency))
        warnings.extend(xml_line_warnings(invoice, currency))
        warnings.extend(xml_vat_warnings(invoice))
        warnings.extend(xml_vat_line_warnings(invoice, currency))
        for row in invoice.get("vat_breakdown", []):
            rate = SUPPORTED_TAX_RATE.fullmatch(row["rate"])
            subtotal, tax = decimal_value(row["subtotal"]), decimal_value(row["tax"])
            if rate and subtotal is not None and tax is not None and not matches_money(
                subtotal * Decimal(rate[1]) / 100, tax, currency,
            ):
                warnings.append(gettext_noop("An XML VAT amount differs from its taxable amount and rate."))

    exchange_rate = invoice["metadata"].get("exchange_rate")
    if exchange_rate and not (decimal_value(exchange_rate) or Decimal(0)) > 0:
        warnings.append(gettext_noop("The XML exchange rate must be a positive decimal."))
    return list(dict.fromkeys(warnings))


def xml_relationship_warnings(invoice):
    relationship = invoice.get("relationship")
    if not relationship:
        return []
    if relationship["kind"] == "unknown":
        return [gettext_noop("Review the type of invoice relationship recorded in the XML.")]
    if not all(relationship.get(field) for field in ("related_symbol", "related_number", "related_date")):
        return [gettext_noop("The XML reference is missing the related invoice symbol, number or date.")]

    header = invoice["header"]
    try:
        related_date = date.fromisoformat(relationship["related_date"])
    except ValueError:
        return [gettext_noop("The related invoice date in the XML could not be read.")]
    source_seller = relationship.get("related_seller_tax_code") or header["seller_tax_code"]
    related_key = (source_seller, relationship["related_symbol"], relationship["related_number"], related_date.isoformat())
    own_key = (header["seller_tax_code"], header["symbol"], header["number"], header["date"])
    if tuple(value.upper() for value in related_key) == tuple(value.upper() for value in own_key):
        return [gettext_noop("The XML invoice refers to itself.")]
    return [gettext_noop("Verify the related invoice before using it in accounting totals.")]


def invoice_warnings(invoice):
    header = invoice["header"]
    warnings = list(invoice.get("input_warnings", []))
    warnings.extend(f"Missing {label.lower()}." for name, label in HEADER_LABELS.items()
                    if name in REQUIRED_HEADER and not header.get(name))
    if not invoice["lines"] and invoice.get("relationship", {}).get("kind") != "adjustment":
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
        if all(normalized) and not supports_xml_financial_checks(invoice):
            subtotal, tax, total = map(Decimal, normalized)
            with localcontext() as context:
                context.prec = 40
                if subtotal + tax != total:
                    warnings.append("Subtotal plus tax differs from the stated total.")
    if supports_xml_financial_checks(invoice):
        warnings.extend(xml_financial_warnings(invoice))
    else:
        warnings.extend(xml_vat_warnings(invoice))
    warnings.extend(xml_relationship_warnings(invoice))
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
    return {**invoice, "header": header, "lines": lines}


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
