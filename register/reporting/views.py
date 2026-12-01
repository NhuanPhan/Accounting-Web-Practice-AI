from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ..models import Document, Export, UploadBatch
from ..workspace.access import company_for
from .exports import archive_export, excel_download
from .workbooks import TEMPLATE_VERSION, workbook_for


@login_required
@require_POST
def export_register(request):
    company = company_for(request, write=True)
    documents = list(Document.objects.filter(company=company, status=Document.Status.APPROVED)
                     .order_by("invoice_date", "seller_name", "invoice_number", "id"))
    if not documents:
        messages.info(request, gettext("Approve an invoice before exporting."))
        return redirect("register")
    workbook = workbook_for(documents)
    try:
        archive_export(workbook, company=company, actor=request.user, template_version=TEMPLATE_VERSION,
                       documents=[{"id": str(document.id), "revision": document.revision} for document in documents])
    except OSError:
        messages.error(request, gettext("Excel could not be saved to history. Try the download again."))
        return redirect("register")
    return excel_download(workbook, "purchase-register.xlsx")


@login_required
@require_GET
@never_cache
def processing_history(request):
    company = company_for(request)
    batches = UploadBatch.objects.filter(company=company).annotate(file_count=Count("items")).order_by("-created_at", "id")
    exports = Export.objects.filter(company=company).select_related("actor", "batch").order_by("-created_at", "-id")
    return render(request, "register/history.html", {
        "company": company,
        "batches": Paginator(batches, 20).get_page(request.GET.get("batches")),
        "exports": Paginator(exports, 20).get_page(request.GET.get("exports")),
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
    filename = f"invoice-batch-{record.batch_id}.xlsx" if record.batch_id else "purchase-register.xlsx"
    return excel_download(workbook, filename)
