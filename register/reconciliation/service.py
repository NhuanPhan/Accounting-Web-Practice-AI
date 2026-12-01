from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.utils.translation import gettext
from openpyxl import Workbook

from ..documents.invoice import HEADER_LABELS, HEADER_LIMITS, decimal_text
from ..excel.writer import finish_sheet
from ..excel.reader import InvalidWorkbook, open_workbook

KEY_FIELDS = ("seller_tax_code", "symbol", "number")
FIELDS = (*KEY_FIELDS, "date", "currency", "total")
MAX_WORKBOOK_ROWS = 1_000
MAX_DATA_COLUMNS = 30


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
    labels = {label.casefold(): key for key, label in HEADER_LABELS.items() if key in FIELDS}
    columns = {}
    for index, cell in enumerate(header):
        name = cell.value
        key = labels.get(name.strip().casefold()) if isinstance(name, str) else None
        if key is not None:
            if key in columns:
                raise InvalidRegister(gettext("Row 1 repeats the %(column)s column. Keep one column with that header.")
                                      % {"column": HEADER_LABELS[key]})
            columns[key] = index
    missing = [HEADER_LABELS[key] for key in FIELDS if key not in columns]
    if missing:
        raise InvalidRegister(gettext("Row 1 is missing required columns %(columns)s. Use the reconciliation template or rename the matching headers.")
                              % {"columns": ", ".join(missing)})
    return columns


def row_key(cells):
    key = []
    for field in KEY_FIELDS:
        cell = cells[field]
        value = cell.value
        if (cell.data_type == "f" or not isinstance(value, str)
                or not 0 < len(value.strip().upper()) <= HEADER_LIMITS[field]):
            raise ValueError(f"{HEADER_LABELS[field]} must be filled in as text.")
        key.append(value.strip().upper())
    return tuple(key)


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


def read_rows(workbook, start, end):
    sheets = workbook.worksheets
    if not sheets:
        raise InvalidRegister("The workbook needs at least one worksheet.")
    sheet = next((item for item in sheets if item.title == "Invoices"), sheets[0])
    sheet.reset_dimensions()
    rows = sheet.iter_rows(max_col=MAX_DATA_COLUMNS)
    header = next(rows, ())
    columns = header_columns(header)
    result, issues, unresolved_keys = [], [], set()
    outside_period = 0
    for number, row in enumerate(rows, start=2):
        if number > MAX_WORKBOOK_ROWS + 1:
            raise InvalidRegister(f"Use a workbook with up to {MAX_WORKBOOK_ROWS:,} rows below the header.")
        cells = {key: row[index] for key, index in columns.items()}
        if all(cell.value is None for cell in cells.values()):
            continue
        key = None
        try:
            issued = row_date(cells["date"])
            if not start <= issued <= end:
                outside_period += 1
                continue
            key = row_key(cells)
            currency = cells["currency"]
            code = currency.value.strip().upper() if isinstance(currency.value, str) else ""
            if currency.data_type == "f" or len(code) != 3 or not code.isascii() or not code.isalpha():
                raise ValueError("Currency must be a three-letter code such as VND.")
            result.append(WorkbookRow(number, key, issued, code, row_total(cells["total"])))
        except ValueError as error:
            issues.append({"row": number, "message": str(error)})
            if key is None:
                try:
                    key = row_key(cells)
                except ValueError:
                    continue
            unresolved_keys.add(key)
    return result, issues, unresolved_keys, outside_period, sheet.title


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
    matched = 0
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
        if reasons:
            exceptions.append({"key": key, "invoice": invoice, "workbook": row, "reasons": reasons,
                               "row_numbers": [item.number for item in rows]})
        else:
            matched += 1
    return matched, exceptions


def template_workbook():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Invoices"
    sheet.append([HEADER_LABELS[key] for key in FIELDS])
    finish_sheet(sheet, [22, 18, 20, 18, 14, 24])
    for column in ("A", "B", "C"):
        sheet.column_dimensions[column].number_format = "@"
    file = BytesIO()
    workbook.save(file)
    file.seek(0)
    return file
