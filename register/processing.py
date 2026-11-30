from decimal import Decimal
from hashlib import sha256
from io import BytesIO

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .calculations import batch_accounting, batch_totals
from .costing import batch_costing
from .import_formats import INPUT_TYPES, parse_invoice_file, source_type
from .invoices import (HEADER_LABELS, LINE_LABELS, MAX_FILE_BYTES, MONEY_FIELDS, InvalidInvoice,
                       UnsupportedInvoice, batch_validation, indexable_invoice, normalized_invoice)
from .models import Document, Export, UploadBatchItem

TEMPLATE_VERSION = "purchase-register-v1"
BATCH_TEMPLATE_VERSION = "invoice-batch-v3"
BATCH_RULES_VERSION = "purchase-allocation-v3"
EXPORTABLE_STATUSES = (Document.Status.READY, Document.Status.APPROVED)
REPEATED_FILE = "The same file appears earlier in this batch."


def ingest(company, user, filename, raw):
    digest = sha256(raw).hexdigest()
    existing = Document.objects.filter(company=company, digest=digest).first()
    if existing is not None:
        return existing, False

    document = Document(company=company, uploaded_by=user, filename=filename, digest=digest)
    try:
        document.schema_version, document.extracted = parse_invoice_file(filename, raw)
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
        existing = Document.objects.filter(company=company, digest=digest).first()
        if existing is not None:
            return existing, False
        raise
    except Exception:
        document.original.delete(save=False)
        raise
    return document, True


def matching_documents(document):
    if not all((document.seller_tax_code, document.invoice_symbol, document.invoice_number)):
        return Document.objects.none()
    return Document.objects.filter(company_id=document.company_id, seller_tax_code=document.seller_tax_code,
                                   invoice_symbol=document.invoice_symbol,
                                   invoice_number=document.invoice_number).exclude(pk=document.pk)


def process_batch(batch, user, files):
    seen = set()
    items = []
    for position, file in enumerate(files, start=1):
        document = None
        reason = ""
        if source_type(file.name) not in INPUT_TYPES or file.size > MAX_FILE_BYTES:
            reason = "Choose an XML, PDF, or XLSX file no larger than 2 MB."
        else:
            try:
                document, _ = ingest(batch.company, user, file.name, file.read(MAX_FILE_BYTES + 1))
            except OSError:
                reason = "The file could not be saved. Upload it again."
        if document is not None:
            if document.pk in seen:
                reason = REPEATED_FILE
            seen.add(document.pk)
        items.append(UploadBatchItem(batch=batch, position=position, filename=file.name,
                                     document=document, skipped_reason=reason))
    UploadBatchItem.objects.bulk_create(items)
    for item in items:
        document = item.document
        if (item.skipped_reason or document.status != Document.Status.REVIEW
                or batch_validation(document.current) or matching_documents(document).exists()):
            continue
        try:
            with transaction.atomic():
                Document.objects.filter(pk=document.pk, status=Document.Status.REVIEW,
                                        revision=document.revision).update(
                    status=Document.Status.READY, normalized=normalized_invoice(document.current))
        except IntegrityError:
            if not matching_documents(document).filter(status__in=EXPORTABLE_STATUSES).exists():
                raise


def batch_results(batch):
    rows, documents = [], []
    for item in batch.items.select_related("document"):
        document = item.document
        included = not item.skipped_reason and document.status in EXPORTABLE_STATUSES
        duplicate = ""
        if included:
            documents.append(document)
            status, reasons = "Ready", []
        elif item.skipped_reason:
            status, reasons = "Excluded", [item.skipped_reason]
            if item.skipped_reason == REPEATED_FILE:
                duplicate = "identical"
        elif document.status == Document.Status.REVIEW:
            status, reasons = document.get_status_display(), batch_validation(document.current)
            if matching_documents(document).exists():
                duplicate = "invoice"
                reasons.append("Another file has the same seller tax code, invoice symbol and invoice number.")
            if not reasons:
                reasons.append("Open the invoice and save it to run the checks again.")
        else:
            status, reasons = document.get_status_display(), [document.error]
        rows.append({"item": item, "included": included, "status": status, "reasons": reasons, "duplicate": duplicate})
    return rows, documents


def calculation_options(company):
    return {"group_by_supplier": company.group_by_supplier, "include_source_tax": company.include_source_tax}


def archive_export(workbook, **fields):
    record = Export(**fields)
    record.file.save("result.xlsx", ContentFile(workbook.getvalue()), save=False)
    try:
        with transaction.atomic():
            record.save(force_insert=True)
    except Exception:
        record.file.delete(save=False)
        raise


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


def append_calculation_sheet(workbook, name, columns, rows):
    sheet = workbook.create_sheet(name)
    labels, kinds, widths = zip(*columns)
    sheet.append(labels)
    for row in rows:
        append_excel_row(sheet, [
            (kind, format(value, "f") if isinstance(value, Decimal) else str(value) if value is not None else "")
            for kind, value in zip(kinds, row, strict=True)
        ])
    finish_sheet(sheet, widths)


def append_accounting_report(workbook, report):
    append_calculation_sheet(workbook, "Suppliers", [
        ("Currency", "currency", 14), ("Seller tax code", "id", 23), ("Supplier", "name", 40),
        ("Invoices", "quantity", 13), ("Invoice subtotal", "subtotal", 23), ("Invoice tax", "tax", 23),
        ("Invoice total", "total", 25),
    ], (
        (row["currency"], row["supplier"], row["supplier_name"], row["count"], row["subtotal"], row["tax"], row["amount"])
        for row in report["suppliers"]
    ))
    append_calculation_sheet(workbook, "Invoice checks", [
        ("Source ID", "id", 39), ("Invoice symbol", "symbol", 18), ("Invoice number", "number", 18),
        ("Invoice date", "date", 16), ("Seller tax code", "id", 23), ("Currency", "currency", 14),
        ("Invoice subtotal", "subtotal", 23), ("Invoice tax", "tax", 23), ("Invoice total", "total", 25),
        ("Sum of line amounts", "amount", 25), ("Line sum minus subtotal", "amount", 25),
        ("Total minus subtotal and tax", "amount", 28), ("Items to check", "details", 100),
    ], (
        (row["document"].pk, row["header"]["symbol"], row["header"]["number"], row["header"]["date"],
         row["header"]["seller_tax_code"], row["header"]["currency"], row["subtotal"], row["tax"], row["total"],
         row["line_sum"], row["line_gap"], row["payment_gap"], " ".join(row["flags"]))
        for row in report["checks"]
    ))
    append_calculation_sheet(workbook, "Line tax rates", [
        ("Currency", "currency", 14), ("Tax rate (source text)", "rate", 24), ("Line items", "quantity", 14),
        ("Sum of line amounts", "amount", 24),
    ], ((row["currency"], row["rate"], row["count"], row["amount"]) for row in report["line_rates"]))
    append_calculation_sheet(workbook, "XML VAT", [
        ("Source currency", "currency", 18), ("Tax rate (source text)", "rate", 24),
        ("Subtotal recorded in XML", "subtotal", 26), ("VAT recorded in XML", "tax", 26),
    ], ((row["currency"], row["rate"], row["subtotal"], row["tax"]) for row in report["xml_rates"]))


def allocation_rows(report):
    for invoice in report["invoices"]:
        data = invoice["parameters"]
        document = invoice["document"]
        identifiers = (document.pk, document.invoice_number, data["target"], data["category"],
                       data["currency"], invoice["method"])
        for line in invoice.get("rows") or [{}]:
            yield (*identifiers, line.get("number"), line.get("description"), line.get("amount"),
                   line.get("share"), line.get("cost"), invoice.get("error"))


def append_purchase_costs(workbook, report):
    append_calculation_sheet(workbook, "Purchase costs", [
        ("Project or trip code", "code", 24), ("Expense category", "category", 30), ("Currency", "currency", 14),
        ("Invoices", "quantity", 14), ("Invoice subtotal", "subtotal", 25),
        ("Additional cost before tax", "amount", 28), ("Purchase cost after allocation", "total", 32),
    ], ((row["target"], row["category"], row["currency"], row["count"], row["subtotal"], row["charge"], row["total"])
        for row in report["totals"]))
    append_calculation_sheet(workbook, "Cost allocations", [
        ("Source ID", "id", 39), ("Invoice number", "number", 18), ("Project or trip code", "code", 24),
        ("Expense category", "category", 30), ("Currency", "currency", 14), ("Allocation method", "method", 22),
        ("Line number", "quantity", 14), ("Description", "description", 42), ("Line amount", "amount", 23),
        ("Allocated cost", "amount", 23), ("Cost after allocation", "total", 24), ("Items to check", "error", 90),
    ], allocation_rows(report))


def workbook_for(documents, batch_rows=None, options=None, input_template=False):
    workbook = Workbook()
    headers = workbook.active
    headers.title = "Invoices"
    lines = workbook.create_sheet("Line items")
    headers.append(["Source ID", *HEADER_LABELS.values(), "Original filename"])
    lines.append(["Source ID", "Invoice number", "Line number", *LINE_LABELS.values()])
    for document in documents:
        invoice = document.current
        source_id = str(document.id)
        header = invoice["header"]
        append_excel_row(headers, [("id", source_id), *((key, header[key]) for key in HEADER_LABELS),
                                   ("filename", document.filename)])
        for index, line in enumerate(invoice["lines"], start=1):
            append_excel_row(lines, [("id", source_id), ("number", header["number"]), ("quantity", str(index)),
                                     *((key, line[key]) for key in LINE_LABELS)])
    finish_sheet(headers, [39, 18, 18, 16, 20, 35, 20, 35, 12, 25, 25, 25, 35])
    finish_sheet(lines, [39, 18, 14, 46, 15, 22, 22, 22, 24])
    if input_template:
        for column in ("B", "C", "E", "G"):
            headers.column_dimensions[column].number_format = "@"
    if batch_rows is not None:
        summary = workbook.create_sheet("Summary", index=0)
        summary_labels, widths = ["Currency"], [15]
        if options["group_by_supplier"]:
            summary_labels.append("Seller tax code")
            widths.append(24)
        summary_labels.extend(["Invoices included", "Total from invoices"])
        widths.extend([21, 28])
        if options["include_source_tax"]:
            summary_labels.extend(["Source subtotal", "Source tax"])
            widths.extend([25, 25])
        summary.append(summary_labels)
        for total in batch_totals(documents, options):
            fields = [("currency", total["currency"])]
            if options["group_by_supplier"]:
                fields.append(("id", total["supplier"]))
            fields.extend([("quantity", str(total["count"])), ("total", format(total["amount"], "f"))])
            if options["include_source_tax"]:
                for key in ("subtotal", "tax"):
                    value = total[key]
                    fields.append((key, format(value, "f") if value is not None else ""))
            append_excel_row(summary, fields)
        workbook.active = 0
        finish_sheet(summary, widths)
        files = workbook.create_sheet("File results")
        files.append(["Upload filename", "Included in Excel", "Status", "Details", "Source ID"])
        for row in batch_rows:
            append_excel_row(files, [("filename", row["item"].filename), ("included", "Yes" if row["included"] else "No"),
                                     ("status", row["status"]), ("details", " ".join(row["reasons"])),
                                     ("id", str(row["item"].document_id) if row["item"].document_id else "")])
        finish_sheet(files, [42, 22, 24, 100, 39])
        append_accounting_report(workbook, batch_accounting(documents))
        append_purchase_costs(workbook, batch_costing(documents))
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
