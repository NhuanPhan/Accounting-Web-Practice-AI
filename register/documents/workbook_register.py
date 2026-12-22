import json
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from itertools import chain, islice

from django.utils.translation import gettext, gettext_lazy as _
from openpyxl.utils import get_column_letter, quote_sheetname

from ..excel.labels import INVOICE_COLUMNS_VI, LINE_COLUMNS_VI
from ..excel.reader import open_workbook
from ..search import folded_search_text
from .formats import IDENTIFIERS
from .invoice import HEADER_LABELS, LINE_LABELS, MAX_LINES, MONEY_FIELDS, REQUIRED_HEADER, decimal_text

MAX_COLUMNS = 40
MAX_HEADER_ROW = 20
MAX_DATA_ROWS = 500
MAX_INVOICES = 100
PREVIEW_ROWS = 8
WORKBOOK_REGISTER_VERSION = "xlsx-register-v1"
IDENTITY_FIELDS = ("seller_tax_code", "symbol", "number")
FIELDS = HEADER_LABELS | LINE_LABELS
ALIASES = {
    "number": ("Số HĐ", "Invoice No", "Invoice No.", "Invoice #"),
    "symbol": ("Ký hiệu", "Series", "Invoice series"),
    "date": ("Ngày lập", "Ngày lập hóa đơn", "Date"),
    "seller_tax_code": ("MST bên bán", "MST người bán", "MST nhà cung cấp", "Supplier tax code"),
    "seller_name": ("Tên người bán", "Tên nhà cung cấp", "Supplier name"),
    "buyer_tax_code": ("MST bên mua", "MST người mua", "MST khách hàng"),
    "buyer_name": ("Tên người mua", "Tên khách hàng", "Customer name"),
    "currency": ("Loại tiền", "Mã tiền tệ"),
    "subtotal": ("Tiền trước thuế", "Cộng tiền hàng", "Tiền hàng"),
    "tax": ("Tiền thuế GTGT", "Tiền VAT", "VAT amount"),
    "total": ("Tổng cộng thanh toán", "Tổng tiền thanh toán", "Grand total"),
    "description": ("Tên hàng", "Tên hàng hóa", "Diễn giải", "Item description"),
    "unit": ("ĐVT", "Đơn vị", "UOM"),
    "quantity": ("SL", "Qty"),
    "amount": ("Thành tiền trước thuế",),
    "tax_rate": ("Thuế suất", "% VAT", "VAT rate"),
}
NUMERIC_STYLES = (("point", _("Decimal point (1234.56)")), ("comma", _("Decimal comma (1234,56)")))


class RegisterMappingError(ValueError):
    pass


@dataclass(frozen=True)
class MappedInvoice:
    identity: tuple
    invoice: dict

    @property
    def rows(self):
        return self.invoice["source_provenance"]["rows"]


@dataclass
class WorkbookPreview:
    sheets: list
    worksheet: str
    header_row: int
    columns: list
    samples: dict
    suggested_mapping: dict
    invoices: list
    errors: list


def header_label(text):
    return " ".join(folded_search_text(text).split())


def header_signature(columns):
    layout = [(index, header_label(name)) for index, name in columns]
    return sha256(json.dumps(layout, separators=(",", ":")).encode()).hexdigest()


def column_samples(rows, columns, header_row):
    samples = {}
    for row_number, row in enumerate(rows, start=header_row + 1):
        for column, _ in columns:
            cell = row[column - 1]
            if column not in samples and cell.value is not None and cell.data_type not in {"f", "e"}:
                value = str(cell.value).strip()
                if value:
                    samples[column] = (f"{get_column_letter(column)}{row_number}", value[:100])
    return samples


def suggest_mapping(columns):
    translated = INVOICE_COLUMNS_VI | LINE_COLUMNS_VI
    values = {}
    for field, label in FIELDS.items():
        labels = {header_label(item) for item in (label, translated[field], *ALIASES.get(field, ()))}
        matches = [number for number, name in columns if header_label(name) in labels]
        if len(matches) == 1:
            values[field] = matches[0]
    return values


def workbook_mapping(raw, worksheet, header_row, mapping=None, numeric_style="point"):
    with open_workbook(raw) as workbook:
        sheets = workbook.sheetnames
        if not sheets:
            raise RegisterMappingError(gettext("Choose a workbook with at least one worksheet."))
        worksheet = worksheet or ("Invoices" if "Invoices" in sheets else sheets[0])
        if worksheet not in sheets or not 1 <= header_row <= MAX_HEADER_ROW:
            raise RegisterMappingError(gettext("Choose an existing worksheet and a header row from 1 to 20."))
        sheet = workbook[worksheet]
        sheet.reset_dimensions()
        rows = sheet.iter_rows(min_row=header_row, max_col=MAX_COLUMNS)
        headers = next(rows, ())
        columns = [(index, str(cell.value).strip()) for index, cell in enumerate(headers, start=1)
                   if cell.value is not None and str(cell.value).strip() and cell.data_type not in {"f", "e"}]
        sample_rows = list(islice(rows, 5)) if columns else []
        preview = WorkbookPreview(sheets, worksheet, header_row, columns, column_samples(sample_rows, columns, header_row),
                                  suggest_mapping(columns), [], [])
        if not columns:
            preview.errors = [gettext("No column labels were found on the selected header row.")]
        elif mapping is not None:
            preview.errors = mapping_errors(columns, mapping)
            if not preview.errors:
                preview.invoices, preview.errors = parse_rows(chain(sample_rows, rows), preview, mapping, numeric_style)
        return preview


def mapping_errors(columns, mapping):
    if not REQUIRED_HEADER.issubset(mapping):
        return [gettext("Map every required field before previewing.")]
    if not set(mapping.values()).issubset(dict(columns)):
        return [gettext("Choose columns from the selected worksheet header.")]
    if len(set(mapping.values())) != len(mapping):
        return [gettext("Map each source column to a single field.")]
    if any(field in mapping for field in LINE_LABELS) and "description" not in mapping:
        return [gettext("Map the item description before importing line items.")]
    return []


def value_at(cell, field, numeric_style):
    value = cell.value
    if value is None:
        return "", ""
    if cell.data_type in {"f", "e"}:
        raise RegisterMappingError(gettext("Paste a calculated value in place of the formula or Excel error."))
    source = value.isoformat() if isinstance(value, (date, datetime)) else str(value)
    stripped = source.strip()
    if not stripped:
        return "", source
    if field in IDENTIFIERS and not isinstance(value, str):
        raise RegisterMappingError(gettext("Store this identifier as text to preserve leading zeros."))
    if field == "date":
        try:
            parsed = value.date() if isinstance(value, datetime) else date.fromisoformat(stripped)
        except ValueError as error:
            raise RegisterMappingError(gettext("Use an Excel date or YYYY-MM-DD.")) from error
        return parsed.isoformat(), source
    if field in MONEY_FIELDS:
        try:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                number = Decimal(str(value))
                if len(number.normalize().as_tuple().digits) > 15:
                    raise ValueError
                stripped = format(number, "f")
            elif numeric_style == "comma" and isinstance(value, str):
                if "." in stripped:
                    raise ValueError
                stripped = stripped.replace(",", ".")
            return decimal_text(stripped), source
        except (ValueError, InvalidOperation) as error:
            raise RegisterMappingError(gettext("Use a decimal in the selected format without thousands separators.")) from error
    if field == "currency":
        return stripped.upper(), source
    return stripped, source


def value_for_key(field, value):
    if field in MONEY_FIELDS:
        return Decimal(value)
    return value.upper() if field in IDENTIFIERS else value


def source_path(worksheet, row_number, column):
    return f"{quote_sheetname(worksheet)}!{get_column_letter(column)}{row_number}"


def parse_rows(rows, preview, mapping, numeric_style):
    groups, errors = {}, []
    for row_number, cells in enumerate(rows, start=preview.header_row + 1):
        if row_number > preview.header_row + MAX_DATA_ROWS:
            errors.append(gettext("The selected worksheet exceeds 500 data rows. Split the workbook and try again."))
            break
        if not any(cell.value is not None for cell in cells):
            continue
        values, sources = {}, {}
        for field, column in mapping.items():
            path = source_path(preview.worksheet, row_number, column)
            try:
                value, raw = value_at(cells[column - 1], field, numeric_style)
            except RegisterMappingError as error:
                errors.append(f"{path}: {error}")
                continue
            if value:
                values[field] = value
                sources[field] = {"value": raw, "path": path}
        if len(errors) >= PREVIEW_ROWS:
            break
        if not values:
            continue
        missing = [field for field in IDENTITY_FIELDS if field not in values]
        if missing:
            for field in missing:
                path = source_path(preview.worksheet, row_number, mapping[field])
                errors.append(f"{path}: {gettext('Repeat the full invoice key on each item row.')}")
            continue
        identity = tuple(values[field].upper() for field in IDENTITY_FIELDS)
        invoice = groups.setdefault(identity, {
            "header": dict.fromkeys(HEADER_LABELS, ""), "lines": [],
            "source_fields": {"header": {}, "lines": []},
            "source_provenance": {"worksheet": preview.worksheet, "rows": []},
        })
        if len(groups) > MAX_INVOICES:
            errors.append(gettext("Import up to 100 invoices from one worksheet. Split the workbook and try again."))
            break
        collect_row(invoice, values, sources, row_number, errors)
        if len(errors) >= PREVIEW_ROWS:
            break
    for invoice in groups.values():
        for field in HEADER_LABELS:
            if field in REQUIRED_HEADER and not invoice["header"][field]:
                row_number = invoice["source_provenance"]["rows"][0]
                path = source_path(preview.worksheet, row_number, mapping[field])
                errors.append(f"{path}: {gettext('Enter a value for this required field.')}")
    if not groups and not errors:
        errors.append(gettext("No invoice rows were found below the selected header."))
    return [MappedInvoice(identity, invoice) for identity, invoice in groups.items()], errors[:PREVIEW_ROWS]


def collect_row(invoice, values, sources, row_number, errors):
    invoice["source_provenance"]["rows"].append(row_number)
    header = invoice["header"]
    for field, original in header.items():
        if field not in values:
            continue
        value = values[field]
        if not original:
            header[field] = value
            invoice["source_fields"]["header"][field] = sources[field]
        elif value_for_key(field, original) != value_for_key(field, value):
            errors.append(f"{sources[field]['path']}: {gettext('This invoice field differs across rows with the same invoice key.')}")
    if not any(field in values for field in LINE_LABELS):
        return
    if len(invoice["lines"]) == MAX_LINES:
        errors.append(gettext("An invoice exceeds 150 item lines. Split or correct the source before importing."))
        return
    invoice["lines"].append({field: values.get(field, "") for field in LINE_LABELS})
    invoice["source_fields"]["lines"].append({field: sources[field] for field in LINE_LABELS if field in sources})
