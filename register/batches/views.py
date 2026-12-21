from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ..documents.invoice import MAX_BATCH_FILES
from ..documents.workbook_register import WORKBOOK_REGISTER_VERSION
from ..models import UploadBatch
from ..reporting.calculations import batch_accounting, batch_totals, calculation_options
from ..reporting.costing import batch_costing
from ..reporting.exports import (
    RECONCILIATION_EXPORT, archive_export, excel_download, export_filename, export_options, exported_invoice,
)
from ..reporting.workbooks import BATCH_RULES_VERSION, BATCH_TEMPLATE_VERSION, workbook_for
from ..workspace.access import company_for
from .service import batch_results, process_batch


@login_required
@require_POST
def import_batch(request):
    company = company_for(request, write=True)
    files = request.FILES.getlist("files")
    if not files or len(files) > MAX_BATCH_FILES:
        messages.error(request, gettext("Select 1 to %(count)s files.") % {"count": MAX_BATCH_FILES})
        return redirect("register")
    batch = UploadBatch.objects.create(company=company, uploaded_by=request.user)
    process_batch(batch, request.user, files)
    batch.completed_at = timezone.now()
    batch.save(update_fields=["completed_at"])
    return redirect("batch", batch_id=batch.pk)


@login_required
@require_GET
@never_cache
def batch_result(request, batch_id, calculation_only=False):
    company = company_for(request)
    batch = get_object_or_404(UploadBatch, pk=batch_id, company=company)
    rows, documents = batch_results(batch) if batch.completed_at else ([], [])
    options = calculation_options(company)
    totals_options = {**options, "include_source_tax": True} if calculation_only else options
    section = request.GET.get("view")
    if section not in {"suppliers", "tax", "checks", "costs"}:
        section = "overview"
    show_totals = not calculation_only or section == "overview"
    show_costs = calculation_only and section == "costs"
    accounting = batch_accounting(documents) if calculation_only and documents and not (show_totals or show_costs) else None
    flagged_only = request.GET.get("checks") == "flagged"
    check_rows = accounting["checks"] if accounting else []
    if flagged_only:
        check_rows = [row for row in check_rows if row["flags"]]
    return render(request, "register/batches/detail.html", {
        "company": company, "batch": batch, "rows": rows, "included_count": len(documents),
        "workbook_batch": bool(rows and all(row["item"].document and
            row["item"].document.schema_version == WORKBOOK_REGISTER_VERSION for row in rows)),
        "excluded_count": len(rows) - len(documents),
        "repeated_count": sum(row["duplicate"] == "identical" for row in rows),
        "conflict_count": sum(row["duplicate"] == "invoice" for row in rows),
        "totals": batch_totals(documents, totals_options) if show_totals else [],
        "options": totals_options, "calculation_only": calculation_only, "accounting": accounting,
        "section": section, "check_rows": check_rows, "flagged_only": flagged_only,
        "cost_report": batch_costing(documents) if show_costs and documents else None,
    })


@login_required
@require_POST
def export_batch(request, batch_id):
    company = company_for(request, write=True)
    batch = get_object_or_404(UploadBatch, pk=batch_id, company=company)
    rows, documents = batch_results(batch) if batch.completed_at else ([], [])
    if not documents:
        messages.error(request, gettext("There are no exportable invoices in this batch."))
        return redirect("batch", batch_id=batch.pk)
    if len(documents) != len(rows) and request.POST.get("allow_partial") != "yes":
        messages.error(request, gettext("Review the excluded files and confirm a partial download."))
        return redirect("batch", batch_id=batch.pk)
    options = calculation_options(company)
    invoices = [exported_invoice(document) for document in documents]
    metadata = export_options(company, request.user, RECONCILIATION_EXPORT, invoices, options)
    workbook = workbook_for(documents, batch_rows=rows, options=options, export_info=(metadata, invoices))
    try:
        archive_export(workbook, company=company, batch=batch, actor=request.user,
                       template_version=BATCH_TEMPLATE_VERSION, rules_version=BATCH_RULES_VERSION,
                       calculation_options=metadata, documents=invoices)
    except OSError:
        messages.error(request, gettext("Excel could not be saved to history. Try the download again."))
        return redirect("batch", batch_id=batch.pk)
    return excel_download(workbook, export_filename(RECONCILIATION_EXPORT, batch.pk))


@login_required
@require_GET
def download_invoice_template(request):
    company_for(request)
    return excel_download(workbook_for([], input_template=True), "invoice-upload-template.xlsx")
