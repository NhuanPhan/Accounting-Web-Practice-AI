from decimal import Decimal
from hashlib import sha256
from io import BytesIO

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .invoices import (HEADER_LABELS, LINE_LABELS, MONEY_FIELDS, InvalidInvoice, UnsupportedInvoice,
                       indexable_invoice, parse_invoice)
from .models import Document

TEMPLATE_VERSION = "purchase-register-v1"


def ingest(company, user, filename, raw):
    digest = sha256(raw).hexdigest()
    if Document.objects.filter(company=company, digest=digest).exists():
        return None

    document = Document(company=company, uploaded_by=user, filename=filename, digest=digest)
    try:
        document.schema_version, document.extracted = parse_invoice(raw)
    except InvalidInvoice as error:
        document.status, document.error = Document.Status.INVALID, str(error)
    except UnsupportedInvoice as error:
        document.status, document.error = Document.Status.UNSUPPORTED, str(error)
    else:
        document.status = Document.Status.REVIEW
        document.index_invoice(indexable_invoice(document.extracted))

    document.original.save(filename, ContentFile(raw), save=False)
    try:
        with transaction.atomic():
            document.save(force_insert=True)
    except IntegrityError:
        document.original.delete(save=False)
        if Document.objects.filter(company=company, digest=digest).exists():
            return None
        raise
    except Exception:
        document.original.delete(save=False)
        raise
    return document


def excel_value(cell, key, value):
    if not value:
        return
    if key in MONEY_FIELDS:
        number = Decimal(value)
        if len(number.normalize().as_tuple().digits) <= 15:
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


def workbook_for(documents):
    workbook = Workbook()
    headers = workbook.active
    headers.title = "Invoices"
    lines = workbook.create_sheet("Line items")
    headers.append(["Source ID", *HEADER_LABELS.values(), "Original filename"])
    lines.append(["Source ID", "Invoice number", "Line number", *LINE_LABELS.values()])
    for document in documents:
        invoice = document.reviewed
        source_id = str(document.id)
        header = invoice["header"]
        append_excel_row(headers, [("id", source_id), *((key, header[key]) for key in HEADER_LABELS),
                                   ("filename", document.filename)])
        for index, line in enumerate(invoice["lines"], start=1):
            append_excel_row(lines, [("id", source_id), ("number", header["number"]), ("quantity", str(index)),
                                     *((key, line[key]) for key in LINE_LABELS)])
    finish_sheet(headers, [39, 18, 18, 16, 20, 35, 20, 35, 12, 25, 25, 25, 35])
    finish_sheet(lines, [39, 18, 14, 46, 15, 22, 22, 22, 24])
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
