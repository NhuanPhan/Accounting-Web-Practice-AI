from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods, require_safe

from ..models import Document, UploadBatch
from ..reporting.costing import document_cost
from ..reporting.forms import PurchaseCostForm
from ..workspace.access import company_for
from .batch_links import related_batches
from .forms import HeaderForm, LineFormSet
from .ingestion import EXPORTABLE_STATUSES, ingest, matching_documents
from .invoice import HEADER_LABELS, LINE_LABELS, MAX_BATCH_FILES, MAX_FILE_BYTES, batch_validation, invoice_warnings
from .review import save_purchase_cost, save_review

DOCUMENT_PAGE_SIZE = 6


@login_required
@require_GET
def dashboard(request, documents_only=False):
    company = company_for(request)
    documents = Document.objects.filter(company=company)
    counts = {row["status"]: row["count"] for row in documents.values("status").annotate(count=Count("id"))}
    query = request.GET.get("q", "").strip()[:100]
    status = request.GET.get("status", "")
    date_from, date_to = request.GET.get("from", ""), request.GET.get("to", "")
    if query:
        documents = documents.filter(Q(seller_name__icontains=query) | Q(seller_tax_code__icontains=query) |
                                     Q(invoice_number__icontains=query) | Q(filename__icontains=query))
    if status in Document.Status.values:
        documents = documents.filter(status=status)
    try:
        if date_from:
            documents = documents.filter(invoice_date__gte=date.fromisoformat(date_from))
        if date_to:
            documents = documents.filter(invoice_date__lte=date.fromisoformat(date_to))
    except ValueError:
        messages.error(request, gettext("Enter filter dates in YYYY-MM-DD format."))
    return render(request, "register/dashboard.html", {
        "company": company, "page": Paginator(documents, DOCUMENT_PAGE_SIZE).get_page(request.GET.get("page")),
        "query": query, "status": status, "statuses": Document.Status.choices,
        "approved_count": counts.get(Document.Status.APPROVED, 0),
        "review_count": counts.get(Document.Status.REVIEW, 0),
        "failed_count": counts.get(Document.Status.INVALID, 0) + counts.get(Document.Status.UNSUPPORTED, 0),
        "ready_count": counts.get(Document.Status.READY, 0) + counts.get(Document.Status.APPROVED, 0),
        "recent_batches": UploadBatch.objects.filter(company=company).annotate(file_count=Count("items"))
        .order_by("-created_at", "id")[:4],
        "documents_only": documents_only,
        "date_from": date_from, "date_to": date_to,
        "has_filters": bool(query or status or date_from or date_to),
    })


@require_safe
def download_invoice_example(request):
    sample = settings.BASE_DIR / "samples" / "example-invoice.xml"
    try:
        return FileResponse(sample.open("rb"), as_attachment=True, filename=sample.name, content_type="application/xml")
    except FileNotFoundError as error:
        raise Http404 from error


@login_required
@require_POST
def import_documents(request):
    company = company_for(request, write=True)
    files = request.FILES.getlist("files")
    if not files or len(files) > MAX_BATCH_FILES:
        messages.error(request, gettext("Select 1 to 20 XML files."))
        return redirect("register")
    stored = repeated = 0
    for file in files:
        if not file.name.lower().endswith(".xml") or file.size > MAX_FILE_BYTES:
            messages.error(request, gettext("%(filename)s: select an XML file no larger than 2 MB.") % {"filename": file.name})
            continue
        try:
            _, created = ingest(company, request.user, file.name, file.read(MAX_FILE_BYTES + 1))
        except OSError:
            messages.error(request, gettext("%(filename)s: storage failed. Try uploading it again.") % {"filename": file.name})
            continue
        if created:
            stored += 1
        else:
            repeated += 1
    if stored:
        messages.success(request, gettext("Added %(count)s document(s). See each result in the register.") % {"count": stored})
    if repeated:
        messages.info(request, gettext("Skipped %(count)s file(s) already in this workspace.") % {"count": repeated})
    return redirect("register")


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def review_document(request, document_id, batch_id=None):
    company = company_for(request, write=request.method == "POST")
    document = get_object_or_404(Document, pk=document_id, company=company)
    linked_batches = related_batches(document)
    batches = linked_batches.filter(completed_at__isnull=False, has_source_row=True)
    batch = batches.first()
    if batch_id is not None:
        batch = get_object_or_404(batches, pk=batch_id)
    view = "batch-review" if batch else "review"
    params = {"document_id": document.pk}
    if batch:
        params["batch_id"] = batch.pk
    current = document.current
    cost_requested = request.method == "POST" and request.POST.get("action") == "costing"
    cost_editable = bool(current and request.user.membership.can_process)
    cost_form = None
    if cost_editable:
        cost_form = PurchaseCostForm(
            request.POST if cost_requested else None, prefix="cost",
            initial={**document.costing, "revision": document.revision},
        )
    if cost_requested:
        if cost_form is None:
            return redirect(view, **params)
        if cost_form.is_valid() and save_purchase_cost(document, request.user, cost_form):
            messages.success(request, gettext("Purchase cost saved."))
            return redirect(reverse(view, kwargs=params) + "#purchase-cost")

    editable = request.user.membership.can_process and (
        document.status == Document.Status.REVIEW or (batch and document.status == Document.Status.READY)
    )
    header_form = line_forms = None
    correction_post = request.method == "POST" and not cost_requested
    if correction_post and not editable:
        return redirect(view, **params)
    if editable:
        data = request.POST if correction_post else None
        header_form = HeaderForm(data, initial={**current["header"], "revision": document.revision})
        line_forms = LineFormSet(data, initial=current["lines"], prefix="lines")
        if correction_post and all([header_form.is_valid(), line_forms.is_valid()]):
            if len(line_forms.forms) != len(current["lines"]) or line_forms.initial_form_count() != len(current["lines"]):
                header_form.add_error(None, gettext("Line counts changed. Reload this invoice and try again."))
            else:
                approve = request.POST.get("action") == "approve"
                try:
                    saved = save_review(document, request.user, header_form, line_forms, approve, batch_mode=batch is not None)
                except IntegrityError:
                    header_form.add_error(None, gettext("An invoice with this seller tax code, symbol, and number is already approved or ready to export."))
                else:
                    if saved:
                        if batch:
                            messages.success(request, gettext("Invoice confirmed.") if approve else gettext("Corrections saved. Batch checks updated."))
                            return redirect("batch", batch_id=batch.pk)
                        messages.success(request, gettext("Invoice approved.") if approve else gettext("Corrections saved."))
                        return redirect(view, **params)
    source = document.extracted
    warnings = (batch_validation(current) if batch else invoice_warnings(current)) if current else []
    return render(request, "register/review.html", {
        "company": company, "document": document, "batch": batch, "current": current, "header_form": header_form,
        "related_batches": linked_batches, "document_exportable": document.status in EXPORTABLE_STATUSES,
        "line_forms": line_forms, "warnings": warnings,
        "cost_form": cost_form, "purchase_cost": document_cost(document),
        "matches": matching_documents(document), "history": document.reviews.select_related("actor"),
        "line_labels": LINE_LABELS.values(),
        "display_header": [(label, current["header"][key]) for key, label in HEADER_LABELS.items()] if current else [],
        "display_lines": [[line[key] for key in LINE_LABELS] for line in current.get("lines", [])],
        "source_header": [(label, source["header"][key]) for key, label in HEADER_LABELS.items()] if source else [],
        "source_lines": [[line[key] for key in LINE_LABELS] for line in source.get("lines", [])],
    })


@login_required
@require_GET
def download_original(request, document_id):
    document = get_object_or_404(Document, pk=document_id, company=company_for(request))
    try:
        original = document.original.open("rb")
    except FileNotFoundError as error:
        raise Http404(gettext("Original file unavailable.")) from error
    response = FileResponse(original, as_attachment=True, filename=document.filename,
                            content_type="application/octet-stream")
    response["Cache-Control"] = "private, no-store"
    return response
