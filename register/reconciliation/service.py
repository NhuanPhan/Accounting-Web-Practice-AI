from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.utils.translation import gettext
from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from ..documents.invoice import HEADER_LABELS, HEADER_LIMITS, decimal_text
from ..excel.labels import INVOICE_COLUMNS_VI, column_keys
from ..excel.writer import finish_sheet
from ..excel.reader import InvalidWorkbook, open_workbook

KEY_FIELDS = ("seller_tax_code", "symbol", "number")
FIELDS = (*KEY_FIELDS, "date", "currency", "total")
MAX_WORKBOOK_ROWS = 1_000
MAX_DATA_COLUMNS = 30
MAX_EXTRA_CELL_PREVIEW = 240
RECONCILIATION_COLUMNS = [INVOICE_COLUMNS_VI[key] for key in FIELDS]
RECONCILIATION_COLUMN_KEYS = {
    label: key for label, key in column_keys(HEADER_LABELS, INVOICE_COLUMNS_VI).items() if key in FIELDS
}


class InvalidRegister(InvalidWorkbook):
    pass


@dataclass(frozen=True)
class WorkbookRow:
    number: int
    key: tuple[str, str, str]
    issued: date
    currency: str
    total: Decimal


def header_columns(header):
    columns = {}
    for index, cell in enumerate(header):
        name = cell.value
        key = RECONCILIATION_COLUMN_KEYS.get(name.strip().casefold()) if isinstance(name, str) else None
        if key is not None:
            if key in columns:
                raise InvalidRegister(gettext("Row 1 repeats the %(column)s column. Keep one column with that header.")
                                      % {"column": INVOICE_COLUMNS_VI[key]})
            columns[key] = index
    missing = [INVOICE_COLUMNS_VI[key] for key in FIELDS if key not in columns]
    if missing:
        raise InvalidRegister(gettext("Row 1 is missing required columns %(columns)s. Use the reconciliation template or rename the matching headers.")
                              % {"columns": ", ".join(missing)})
    return columns


def row_identifier(cell, field):
    value = cell.value
    if (cell.data_type == "f" or not isinstance(value, str)
            or not 0 < len(value.strip().upper()) <= HEADER_LIMITS[field]):
        raise ValueError(f"{HEADER_LABELS[field]} must be filled in as text.")
    return value.strip().upper()


def row_currency(cell):
    code = cell.value.strip().upper() if isinstance(cell.value, str) else ""
    if cell.data_type == "f" or len(code) != 3 or not code.isascii() or not code.isalpha():
        raise ValueError("Currency must be a three-letter code such as VND.")
    return code


def row_date(cell):
    if cell.data_type != "f":
        if isinstance(cell.value, datetime):
            return cell.value.date()
        if isinstance(cell.value, date):
            return cell.value
        if isinstance(cell.value, str):
            try:
                raw = cell.value.strip()
                parsed = date.fromisoformat(raw)
            except ValueError:
                pass
            else:
                if parsed.isoformat() == raw:
                    return parsed
    raise ValueError("Invoice date must be an Excel date or use YYYY-MM-DD.")


def row_total(cell):
    value = cell.value
    if cell.data_type != "f" and isinstance(value, (str, int, float)) and not isinstance(value, bool):
        try:
            formatted = value.strip() if isinstance(value, str) else format(Decimal(str(value)), "f")
            if formatted:
                total = Decimal(decimal_text(formatted))
                if isinstance(value, str) or len(total.normalize().as_tuple().digits) <= 15:
                    return total
        except (InvalidOperation, ValueError):
            pass
    raise ValueError("Total must be a decimal value. Enter totals over 15 significant digits as text.")


def extra_cell_preview(value):
    if isinstance(value, datetime) and value.time() == time.min:
        value = value.date()
    text = str(value)
    if len(text) > MAX_EXTRA_CELL_PREVIEW:
        return text[:MAX_EXTRA_CELL_PREVIEW - 1] + "…"
    return text


def read_rows(workbook, start, end):
    sheets = workbook.worksheets
    if not sheets:
        raise InvalidRegister("The workbook needs at least one worksheet.")
    sheet = next((item for item in sheets if item.title == "Invoices"), sheets[0])
    if sheet.max_column and sheet.max_column > MAX_DATA_COLUMNS:
        raise InvalidRegister(gettext("Use a worksheet with up to 30 columns."))
    sheet.reset_dimensions()
    rows = sheet.iter_rows(max_col=MAX_DATA_COLUMNS + 1)
    header = next(rows, ())
    if any(cell.value is not None for cell in header[MAX_DATA_COLUMNS:]):
        raise InvalidRegister(gettext("Use a worksheet with up to 30 columns."))
    columns = header_columns(header)
    extra_columns = {index: {"column": get_column_letter(index + 1), "header": str(cell.value or "")[:150],
                             "rows": 0}
                     for index, cell in enumerate(header[:MAX_DATA_COLUMNS]) if index not in columns.values()}
    result, issues, unresolved_keys = [], [], set()
    outside_rows = []
    extra_cells = {}
    for number, row in enumerate(rows, start=2):
        if number > MAX_WORKBOOK_ROWS + 1:
            raise InvalidRegister(f"Use a workbook with up to {MAX_WORKBOOK_ROWS:,} rows below the header.")
        if any(cell.value is not None for cell in row[MAX_DATA_COLUMNS:]):
            raise InvalidRegister(gettext("Use a worksheet with up to 30 columns."))
        extra_values = [index for index in extra_columns if row[index].value is not None]
        for index in extra_values:
            extra_columns[index]["rows"] += 1
        cells = {key: row[index] for key, index in columns.items()}
        if all(cell.value is None for cell in cells.values()):
            if extra_values:
                issues.append({"row": number, "message": "This row has data only in columns outside the comparison."})
            continue
        values = {}
        row_issues = []
        try:
            values["date"] = row_date(cells["date"])
            if not start <= values["date"] <= end:
                outside_rows.append(number)
                continue
        except ValueError as error:
            row_issues.append(("date", str(error)))
        for field in (*KEY_FIELDS, "currency", "total"):
            try:
                if field in KEY_FIELDS:
                    values[field] = row_identifier(cells[field], field)
                else:
                    values[field] = (row_currency if field == "currency" else row_total)(cells[field])
            except ValueError as error:
                row_issues.append((field, str(error)))
        if row_issues:
            issues.extend({"row": number, "cell": f"{get_column_letter(columns[field] + 1)}{number}",
                           "field": HEADER_LABELS[field], "message": message}
                          for field, message in row_issues)
            if all(field in values for field in KEY_FIELDS):
                unresolved_keys.add(tuple(values[field] for field in KEY_FIELDS))
            continue
        key = tuple(values[field] for field in KEY_FIELDS)
        result.append(WorkbookRow(number, key, values["date"], values["currency"], values["total"]))
        if extra_values:
            extra_cells[str(number)] = {
                extra_columns[index]["column"]: extra_cell_preview(row[index].value) for index in extra_values
            }
    structure = {"columns": {key: get_column_letter(index + 1) for key, index in columns.items()},
                 "extra_columns": [item for item in extra_columns.values() if item["header"] or item["rows"]],
                 "extra_cells": extra_cells, "outside_rows": outside_rows}
    return result, issues, unresolved_keys, len(outside_rows), sheet.title, structure


def read_register(raw, start, end):
    try:
        with open_workbook(raw) as workbook:
            return read_rows(workbook, start, end)
    except InvalidWorkbook as error:
        raise InvalidRegister(str(error)) from error


def reconcile(documents, workbook_rows, unresolved_keys):
    invoices = {(doc.seller_tax_code, doc.invoice_symbol, doc.invoice_number): doc for doc in documents}
    register = defaultdict(list)
    for row in workbook_rows:
        register[row.key].append(row)
    exceptions = []
    matches = []
    for key in sorted(invoices.keys() | register.keys() | unresolved_keys):
        invoice = invoices.get(key)
        rows = register.get(key, [])
        row = rows[0] if len(rows) == 1 else None
        if len(rows) > 1:
            reasons = ["Duplicate workbook entries"]
        elif key in unresolved_keys:
            reasons = ["Workbook row needs correction"]
        elif invoice is None:
            reasons = ["Missing from workspace invoices"]
        elif row is None:
            reasons = ["Missing from workbook"]
        else:
            header = invoice.current["header"]
            reasons = []
            if invoice.invoice_date != row.issued:
                reasons.append("Invoice date differs")
            if header["currency"] != row.currency:
                reasons.append("Currency differs")
            if Decimal(header["total"]) != row.total:
                reasons.append("Total differs")
        pair = {"invoice": invoice_values(invoice) if invoice else None, "workbook": workbook_values(row) if row else None}
        if reasons:
            exceptions.append({**pair, "key": key, "reasons": reasons, "row_numbers": [item.number for item in rows]})
        else:
            matches.append(pair)
    return matches, exceptions


def invoice_values(invoice):
    header = invoice.current["header"]
    return {
        "id": str(invoice.pk), "filename": invoice.filename,
        "number": invoice.invoice_number, "symbol": invoice.invoice_symbol, "seller_tax_code": invoice.seller_tax_code,
        "issued": invoice.invoice_date.isoformat(), "currency": header["currency"], "total": header["total"],
    }


def workbook_values(row):
    return {"number": row.number, "issued": row.issued.isoformat(), "currency": row.currency,
            "total": format(row.total, "f")}


def exception_fields(item, columns):
    if not item["invoice"] or not item["workbook"]:
        return []
    invoice, workbook = item["invoice"], item["workbook"]
    fields = []
    for field, key in (("date", "issued"), ("currency", "currency"), ("total", "total")):
        left, right = invoice[key], workbook[key]
        amount = key == "total"
        differs = Decimal(left) != Decimal(right) if amount else left != right
        delta = (format(Decimal(right) - Decimal(left), "f")
                 if amount and differs and invoice["currency"] == workbook["currency"] else None)
        fields.append({"label": HEADER_LABELS[field], "workspace": left, "external": right, "differs": differs,
                       "amount": amount, "delta": delta,
                       "cell": f"{columns[field]}{workbook['number']}" if field in columns else ""})
    return fields


def template_workbook():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Invoices"
    sheet.append(RECONCILIATION_COLUMNS)
    finish_sheet(sheet, [24, 22, 20, 18, 14, 24])
    for column in ("A", "B", "C"):
        sheet.column_dimensions[column].number_format = "@"
    file = BytesIO()
    workbook.save(file)
    file.seek(0)
    return file
