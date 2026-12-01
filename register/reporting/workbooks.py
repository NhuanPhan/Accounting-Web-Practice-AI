from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook

from ..documents.invoice import HEADER_LABELS, LINE_LABELS
from ..excel.writer import append_excel_row, finish_sheet
from .calculations import batch_accounting, batch_totals
from .costing import batch_costing

TEMPLATE_VERSION = "purchase-register-v1"
BATCH_TEMPLATE_VERSION = "invoice-batch-v3"
BATCH_RULES_VERSION = "purchase-allocation-v3"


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
