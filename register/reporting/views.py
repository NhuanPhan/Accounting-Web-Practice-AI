from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Case, Value, When
from django.db.models.functions import Lower
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ..batches.service import batch_file_count
from ..models import Document, Export, UploadBatch
from ..table_sort import JSONArrayLength, sort_table
from ..workspace.access import company_for
from .exports import (
    CONFIRMED_EXPORT, approved_documents, archive_export, excel_download, export_filename, export_options, exported_invoice,
    purchase_register_documents,
)
from .history_filters import HistoryFilters
from .workbooks import TEMPLATE_VERSION, workbook_for


@login_required
@require_POST
def export_register(request):
    company = company_for(request, write=True)
    scope = purchase_register_documents(Document.objects.filter(company=company))
    documents = list(approved_documents(scope)
                     .order_by("invoice_date", "seller_name", "invoice_number", "id"))
    if not documents:
        messages.info(request, gettext("Approve an invoice before exporting."))
        return redirect("register")
    invoices = [exported_invoice(document) for document in documents]
    metadata = export_options(company, request.user, CONFIRMED_EXPORT, invoices)
    workbook = workbook_for(documents, export_info=(metadata, invoices))
    try:
        archive_export(workbook, company=company, actor=request.user, template_version=TEMPLATE_VERSION,
                       calculation_options=metadata, documents=invoices)
    except OSError:
        messages.error(request, gettext("Excel could not be saved to history. Try the download again."))
        return redirect("register")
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
