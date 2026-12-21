from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, Value, When
from django.db.models.functions import Lower
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ..batches.service import batch_file_count
from ..documents.relationships import current_relationships
from ..models import Company, Document, Export, Review, UploadBatch
from ..table_sort import JSONArrayLength, sort_table
from ..workspace.access import company_for
from .exports import (
    CONFIRMED_EXPORT, CONFIRMED_RULES_VERSION, approved_documents, archive_export, effective_purchase_documents,
    excel_download, export_filename, export_options, exported_invoice,
)
from .history_filters import HistoryFilters
from .period import invoice_period_data
from .period_views import InvoicePeriodForm
from .workbooks import TEMPLATE_VERSION, workbook_for


@login_required
@require_POST
@transaction.atomic
def export_register(request):
    company = company_for(request, write=True)
    company = Company.objects.select_for_update().get(pk=company.pk)
    scope = Document.objects.filter(company=company)
    invoice_range = None
    if "start" in request.POST or "end" in request.POST:
        form = InvoicePeriodForm({
            "start": request.POST.get("start"), "end": request.POST.get("end"), "direction": Document.Direction.PURCHASE,
        })
        if not form.is_valid():
            messages.error(request, gettext("Choose a valid invoice date range before exporting."))
            return redirect("invoice-period")
        filters = form.cleaned_data
        invoice_range = (filters["start"].isoformat(), filters["end"].isoformat())
        report = invoice_period_data(company, filters)
        scope = scope.filter(pk__in=[row["document"].pk for row in report["included"]])
    else:
        scope = effective_purchase_documents(scope, company)
    documents = list(approved_documents(scope)
                     .order_by("invoice_date", "seller_name", "invoice_number", "id"))
    if not documents:
        messages.info(request, gettext("Approve an invoice before exporting."))
        return redirect("invoice-period" if invoice_range else "register")
    snapshots = dict(Review.objects.filter(
        pk__in=[document.export_decision_id for document in documents],
    ).values_list("document_id", "snapshot"))
    invoices = [exported_invoice(document, snapshots[document.pk]) for document in documents]
    decisions = {
        related: {"id": decision, "kind": kind, "original_id": str(original), "original_revision": revision}
        for related, decision, kind, original, revision in current_relationships(company).filter(
            related_review_id__in=[document.export_decision_id for document in documents],
        ).values_list("related_review_id", "pk", "kind", "original_review__document_id", "original_review__revision")
    }
    for invoice in invoices:
        if (relationship := decisions.get(invoice["decision_id"])):
            invoice["relationship"] = relationship
    metadata = export_options(company, request.user, CONFIRMED_EXPORT, invoices, invoice_range=invoice_range)
    workbook = workbook_for(documents, export_info=(metadata, invoices), invoice_snapshots=snapshots)
    try:
        archive_export(workbook, company=company, actor=request.user, template_version=TEMPLATE_VERSION,
                       rules_version=CONFIRMED_RULES_VERSION, calculation_options=metadata, documents=invoices)
    except OSError:
        messages.error(request, gettext("Excel could not be saved to history. Try the download again."))
        return redirect("invoice-period" if invoice_range else "register")
    return excel_download(workbook, export_filename(CONFIRMED_EXPORT))


@login_required
@require_GET
@never_cache
def processing_history(request):
    company = company_for(request)
    batches = UploadBatch.objects.filter(company=company).order_by("-created_at", "id")
    exports = (
        Export.objects.filter(company=company).select_related("actor", "batch")
        .annotate(invoice_count=JSONArrayLength("documents")).defer("documents")
        .order_by("-created_at", "-id")
    )
    section = request.GET.get("section")
    if section not in {"batches", "exports"}:
        section = "exports" if request.GET.get("exports") and not request.GET.get("batches") else "batches"
    filter_params = {name: value for name in HistoryFilters.base_fields
                     if (value := request.GET.get(name, "").strip())}
    filters = HistoryFilters(filter_params or None)
    filters.fields["q"].widget.attrs["placeholder"] = gettext(
        "Batch ID, file, or user" if section == "exports" else "Batch ID or file"
    )
    batches, exports = filters.filter(batches, exports)
    batches = batches.annotate(file_count=batch_file_count()).alias(
        processed_rank=Case(When(completed_at__isnull=True, then=Value(0)), default=Value(1))
    )
    requested_sort = request.GET.get("sort", "")
    batches, batch_sort = sort_table(
        batches, requested_sort if section == "batches" else "",
        {"batch": "pk", "date": "created_at", "files": "file_count", "status": "processed_rank"},
        default="-date", aliases={"oldest": "date"},
    )
    exports, export_sort = sort_table(
        exports, requested_sort if section == "exports" else "",
        {"date": "created_at", "user": Lower("actor__username"), "invoices": "invoice_count", "batch": "batch_id"},
        default="-date", aliases={"oldest": "date"},
    )
    batch_page = Paginator(batches, 6).get_page(request.GET.get("batches"))
    export_page = Paginator(exports, 6).get_page(request.GET.get("exports"))
    active_page = export_page if section == "exports" else batch_page
    sort = export_sort if section == "exports" else batch_sort
    page_params = {**filter_params, "section": section}
    if sort:
        page_params["sort"] = sort
    return render(request, "register/reporting/history.html", {
        "company": company, "filters": filters, "filter_query": urlencode(filter_params),
        "section": section, "batches": batch_page, "exports": export_page, "active_page": active_page,
        "sort": sort, "page_query": urlencode(page_params),
        "page_numbers": active_page.paginator.get_elided_page_range(active_page.number, on_each_side=1, on_ends=1),
    })


@login_required
@require_GET
def download_export(request, export_id):
    record = get_object_or_404(Export, pk=export_id, company=company_for(request))
    if not record.file:
        raise Http404(gettext("The saved workbook is unavailable."))
    try:
        workbook = record.file.open("rb")
    except FileNotFoundError as error:
        raise Http404(gettext("The saved workbook is unavailable.")) from error
    return excel_download(workbook, export_filename(record.calculation_options.get("purpose"), record.batch_id))
