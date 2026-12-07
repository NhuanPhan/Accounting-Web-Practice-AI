from datetime import date, datetime
from decimal import Decimal
from pathlib import PurePath

from openpyxl.utils import get_column_letter, quote_sheetname

from .invoice import HEADER_LABELS, LINE_LABELS, MAX_LINES, MONEY_FIELDS, UnsupportedInvoice, parse_invoice
from .pdf import parse_pdf_invoice
from ..excel.labels import INVOICE_COLUMNS_VI, LINE_COLUMNS_VI, column_keys
from ..excel.reader import InvalidWorkbook, open_workbook

INPUT_TYPES = (".xml", ".pdf", ".xlsx")
IDENTIFIERS = {"number", "symbol", "seller_tax_code", "buyer_tax_code"}


def source_type(filename):
    return PurePath(filename).suffix.lower()


def parse_invoice_file(filename, raw):
    extension = source_type(filename)
    if extension == ".xml":
        return parse_invoice(raw)
    if extension == ".xlsx":
        return "xlsx-v1", parse_xlsx_invoice(raw)
    if extension == ".pdf":
        return "pdf-text-v2", parse_pdf_invoice(raw)
    raise UnsupportedInvoice("Choose an XML, PDF, or XLSX file.")


def columns_for(cells, labels, translated_labels):
    expected = column_keys(labels, translated_labels)
    result = {}
    for index, cell in enumerate(cells):
        value = cell.value
        key = expected.get(value.strip().casefold()) if isinstance(value, str) else None
        if key:
            if key in result:
                raise UnsupportedInvoice(f"Excel repeats the {labels[key]} column.")
            result[key] = index
    if not result:
        raise UnsupportedInvoice("Use the column names in the invoice template.")
    return result


def invoice_rows(sheet, labels, translated_labels, limit):
    sheet.reset_dimensions()
    rows = sheet.iter_rows(max_col=30)
    columns = columns_for(next(rows, ()), labels, translated_labels)
    result = []
    for position, cells in enumerate(rows, start=2):
        if position > MAX_LINES + 2:
            raise UnsupportedInvoice(f"Use up to {MAX_LINES} rows per worksheet.")
        selected = {key: cells[column] for key, column in columns.items()}
        if not any(cell.value is not None for cell in selected.values()):
            continue
        if len(result) >= limit:
            raise UnsupportedInvoice("Use one invoice per workbook and place its items on the Line items sheet.")
        row = dict.fromkeys(labels, "")
        fields = {}
        for key, cell in selected.items():
            value = cell.value
            if value is None:
                continue
            if cell.data_type == "f":
                raise UnsupportedInvoice(f"Paste values in the {labels[key]} column before uploading.")
            if key in IDENTIFIERS and not isinstance(value, str):
                raise UnsupportedInvoice(f"Enter {labels[key]} as text to preserve leading zeros.")
            if key == "date" and isinstance(value, (datetime, date)):
                row[key] = (value.date() if isinstance(value, datetime) else value).isoformat()
            elif key in MONEY_FIELDS and isinstance(value, (int, float)) and not isinstance(value, bool):
                number = Decimal(str(value))
                if len(number.normalize().as_tuple().digits) > 15:
                    raise UnsupportedInvoice(f"Use text for values over 15 significant digits in {labels[key]}.")
                row[key] = format(number, "f")
            else:
                row[key] = str(value).strip()
            fields[key] = {"value": str(value), "path": f"{quote_sheetname(sheet.title)}!{get_column_letter(columns[key] + 1)}{position}"}
        result.append((row, fields))
    return result


def parse_xlsx_invoice(raw):
    try:
        with open_workbook(raw) as workbook:
            sheets = {sheet.title: sheet for sheet in workbook.worksheets}
            if not sheets:
                raise UnsupportedInvoice("Use a workbook with an Invoices worksheet.")
            header_sheet = sheets.get("Invoices") or next(iter(sheets.values()))
            headers = invoice_rows(header_sheet, HEADER_LABELS, INVOICE_COLUMNS_VI, 1)
            if not headers:
                raise UnsupportedInvoice("Enter one invoice below the Excel header.")
            line_rows = (
                invoice_rows(sheets["Line items"], LINE_LABELS, LINE_COLUMNS_VI, MAX_LINES)
                if "Line items" in sheets else []
            )
            header, header_source = headers[0]
            return {"header": header, "lines": [row for row, _ in line_rows],
                    "source_fields": {"header": header_source, "lines": [source for _, source in line_rows]},
                    "source_provenance": {"worksheet": header_sheet.title}}
    except InvalidWorkbook as error:
        raise UnsupportedInvoice(str(error)) from error
