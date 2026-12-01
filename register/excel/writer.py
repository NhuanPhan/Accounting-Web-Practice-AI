from decimal import Decimal

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..documents.invoice import MONEY_FIELDS


def excel_value(cell, key, value):
    if not value:
        return
    if key in MONEY_FIELDS:
        number = Decimal(value)
        significant_digits = "".join(map(str, number.as_tuple().digits)).rstrip("0")
        if len(significant_digits) <= 15:
            cell.value = number
            return
    cell.value = ILLEGAL_CHARACTERS_RE.sub(lambda m: f"\\x{ord(m[0]):02x}", str(value))
    cell.data_type = "s"


def append_excel_row(sheet, fields):
    row = sheet.max_row + 1
    for column, (key, value) in enumerate(fields, start=1):
        excel_value(sheet.cell(row, column), key, value)


def finish_sheet(sheet, widths):
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.row_dimensions[1].height = 24
    for cell, width in zip(sheet[1], widths, strict=True):
        cell.fill = PatternFill("solid", fgColor="19382F")
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(vertical="center")
        sheet.column_dimensions[get_column_letter(cell.column)].width = width
