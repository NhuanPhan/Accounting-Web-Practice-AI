from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import PurePath

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .invoice import HEADER_LABELS, LINE_LABELS, MAX_LINES, MONEY_FIELDS, UnsupportedInvoice, parse_invoice
from ..excel.labels import INVOICE_COLUMNS_VI, LINE_COLUMNS_VI, column_keys
from ..excel.reader import InvalidWorkbook, open_workbook

INPUT_TYPES = (".xml", ".pdf", ".xlsx")
IDENTIFIERS = {"number", "symbol", "seller_tax_code", "buyer_tax_code"}
PDF_LABELS = {
    "số hóa đơn": "number", "ký hiệu": "symbol", "ngày lập": "date",
    "mã số thuế người bán": "seller_tax_code", "tên người bán": "seller_name",
    "mã số thuế người mua": "buyer_tax_code", "tên người mua": "buyer_name",
    "tiền tệ": "currency", "tiền trước thuế": "subtotal", "tiền thuế": "tax", "tổng thanh toán": "total",
}


def source_type(filename):
    return PurePath(filename).suffix.lower()


def parse_invoice_file(filename, raw):
    extension = source_type(filename)
    if extension == ".xml":
        return parse_invoice(raw)
    if extension == ".xlsx":
        return "xlsx-v1", parse_xlsx_invoice(raw)
    if extension == ".pdf":
        return "pdf-text-v1", parse_pdf_invoice(raw)
    raise UnsupportedInvoice("Choose an XML, PDF, or XLSX file.")


def parse_pdf_invoice(raw):
    try:
        reader = PdfReader(BytesIO(raw))
        if reader.is_encrypted:
            raise UnsupportedInvoice("Use an unlocked PDF.")
        if not 0 < len(reader.pages) <= 5:
            raise UnsupportedInvoice("Use a PDF with one to five pages.")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PyPdfError, OSError, AttributeError, KeyError, TypeError, ValueError) as error:
        if isinstance(error, UnsupportedInvoice):
            raise
        raise UnsupportedInvoice("This PDF could not be read.") from error
    if not text.strip():
        raise UnsupportedInvoice("This PDF has no readable text. Upload its XML or a text-based PDF.")
    if len(text) > 100_000:
        raise UnsupportedInvoice("This PDF contains too much extracted text for the pilot.")
    labels = {label.casefold(): key for key, label in HEADER_LABELS.items()} | PDF_LABELS
    header, lines = {}, []
    for row in text.splitlines():
        label, sep, value = row.partition(":")
        if not sep:
            continue
        value = value.strip()
        label = label.strip().casefold()
        if label in ("item", "dòng hàng"):
            fields = [part.strip() for part in value.split("|")]
            if len(fields) != len(LINE_LABELS):
                raise UnsupportedInvoice("Separate the six fields on each PDF item line with |.")
            if len(lines) == MAX_LINES:
                raise UnsupportedInvoice(f"Use up to {MAX_LINES} line items.")
            lines.append(dict(zip(LINE_LABELS, fields, strict=True)))
        elif label in labels:
            key = labels[label]
            if key in header and header[key] != value:
                raise UnsupportedInvoice("The PDF repeats a header field with a different value.")
            header[key] = value
    if not any(header.get(key) for key in ("number", "seller_tax_code", "total")):
        raise UnsupportedInvoice("Use a text-based invoice matching the PDF example, or upload the original invoice XML.")
    return {"header": {key: header.get(key, "") for key in HEADER_LABELS}, "lines": lines}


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
    for position, cells in enumerate(rows, start=1):
        if position > MAX_LINES + 1:
            raise UnsupportedInvoice(f"Use up to {MAX_LINES} rows per worksheet.")
        selected = {key: cells[column] for key, column in columns.items()}
        if not any(cell.value is not None for cell in selected.values()):
            continue
        if len(result) >= limit:
            raise UnsupportedInvoice("Use one invoice per workbook and place its items on the Line items sheet.")
        row = dict.fromkeys(labels, "")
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
        result.append(row)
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
            lines = (
                invoice_rows(sheets["Line items"], LINE_LABELS, LINE_COLUMNS_VI, MAX_LINES)
                if "Line items" in sheets else []
            )
            return {"header": headers[0], "lines": lines}
    except InvalidWorkbook as error:
        raise UnsupportedInvoice(str(error)) from error
