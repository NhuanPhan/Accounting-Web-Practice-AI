from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Count
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods, require_safe

from ..batches.service import batch_file_count
from ..models import Document, UploadBatch
from ..models.documents import InvoiceRelationship
from ..reporting.costing import document_cost
from ..reporting.exports import approved_documents, effective_purchase_documents
from ..reporting.forms import PurchaseCostForm
from ..search import search_contains
from ..workspace.access import company_for
from .approval import APPROVAL_ACTIONS, REVIEWABLE_STATUSES, available_approval_actions, change_approval, pending_submission, review_warnings
from .batch_links import related_batches
from .formats import source_type
from .forms import ApprovalActionForm, HeaderForm, LineFormSet
from .ingestion import EXPORTABLE_STATUSES, ingest, matching_documents
from .invoice import HEADER_LABELS, LINE_LABELS, MAX_BATCH_FILES, MAX_FILE_BYTES
from .provenance import RELATION_TYPES, document_source_fields, duplicate_sources, original_invoice_candidates
from .relationships import ApplyRelationshipForm, RelationshipUnavailable, apply_relationship, current_relationships, relationship_preview
from .review import save_purchase_cost, save_review

DOCUMENT_PAGE_SIZE = 6


@login_required
@require_GET
def dashboard(request, documents_only=False):
    company = company_for(request)
    documents = Document.objects.filter(company=company)
    approved_count = approved_documents(effective_purchase_documents(documents, company)).count()
    counts = {row["status"]: row["count"] for row in documents.values("status").annotate(count=Count("id"))}
    query = request.GET.get("q", "").strip()[:100]
    status = request.GET.get("status", "")
    approval_state = request.GET.get("approval", "")
    date_from, date_to = request.GET.get("from", ""), request.GET.get("to", "")
    if query:
        documents = documents.filter(search_contains(query, "seller_name", "seller_tax_code", "invoice_number", "filename"))
    if status == Document.Status.READY:
        documents = documents.filter(status__in=EXPORTABLE_STATUSES)
    elif status in Document.Status.values:
        documents = documents.filter(status=status)
    if approval_state in Document.ApprovalState.values:
        documents = documents.filter(approval_state=approval_state).exclude(
            status__in=(Document.Status.INVALID, Document.Status.UNSUPPORTED),
        )
    try:
        if date_from:
            documents = documents.filter(invoice_date__gte=date.fromisoformat(date_from))
        if date_to:
            documents = documents.filter(invoice_date__lte=date.fromisoformat(date_to))
    except ValueError:
        messages.error(request, gettext("Enter filter dates in YYYY-MM-DD format."))
    return render(request, "register/documents/dashboard.html", {
        "company": company, "page": Paginator(documents, DOCUMENT_PAGE_SIZE).get_page(request.GET.get("page")),
        "query": query, "status": status,
        "statuses": [(value, label) for value, label in Document.Status.choices if value != Document.Status.APPROVED],
        "approval_state": approval_state, "approval_states": Document.ApprovalState.choices,
        "approved_count": approved_count,
        "review_count": counts.get(Document.Status.REVIEW, 0),
        "failed_count": counts.get(Document.Status.INVALID, 0) + counts.get(Document.Status.UNSUPPORTED, 0),
        "ready_count": counts.get(Document.Status.READY, 0) + counts.get(Document.Status.APPROVED, 0),
        "recent_batches": UploadBatch.objects.filter(company=company).annotate(file_count=batch_file_count())
        .order_by("-created_at", "id")[:4],
        "documents_only": documents_only,
        "date_from": date_from, "date_to": date_to,
        "has_filters": bool(query or status or approval_state or date_from or date_to),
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
    member = request.workspace_member
    action = request.POST.get("action") if request.method == "POST" else None
    cost_requested = action == "costing"
    approval_requested = action in APPROVAL_ACTIONS
    relationship_requested = action == "apply_relationship"
    draft_editable = bool(current and member.can_process and document.approval_state == Document.ApprovalState.DRAFT)
    cost_editable = draft_editable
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

    submission = pending_submission(document)
    actions = available_approval_actions(document, company, member, submission)
    approval_form = None
    if actions or approval_requested:
        approval_form = ApprovalActionForm(
            request.POST if approval_requested else None, prefix="approval",
            initial={"revision": document.revision, "submission": submission.pk if submission else None},
        )
    if approval_requested and approval_form.is_valid():
        try:
            saved = change_approval(document, request.user, action, approval_form, batch_mode=batch is not None)
        except IntegrityError:
            approval_form.add_error(None, gettext("An invoice with this seller tax code, symbol, and number is already approved or ready to export."))
        else:
            if saved:
                messages.success(request, gettext("Invoice approval updated."))
                return redirect(reverse(view, kwargs=params) + "#invoice-approval")

    relationship_form = None
    if relationship_requested:
        if not member.can_manage:
            raise PermissionDenied
        relationship_form = ApplyRelationshipForm(request.POST, prefix="relationship")
        if relationship_form.is_valid() and apply_relationship(document, request.user, relationship_form):
            messages.success(request, gettext("Invoice relationship applied."))
            return redirect(reverse(view, kwargs=params) + "#invoice-relation-title")

    editable = draft_editable and document.status in REVIEWABLE_STATUSES
    header_form = line_forms = None
    correction_post = request.method == "POST" and not (cost_requested or approval_requested or relationship_requested)
    if correction_post and not editable:
        return redirect(view, **params)
    if editable:
        data = request.POST if correction_post else None
        header_form = HeaderForm(data, initial={**current["header"], "revision": document.revision,
                                              "direction": document.direction})
        line_forms = LineFormSet(data, initial=current["lines"], prefix="lines")
        if correction_post and all([header_form.is_valid(), line_forms.is_valid()]):
            if len(line_forms.forms) != len(current["lines"]) or line_forms.initial_form_count() != len(current["lines"]):
                header_form.add_error(None, gettext("Line counts changed. Reload this invoice and try again."))
            else:
                approve = action == "approve"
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
    warnings = review_warnings(document, current, batch_mode=batch is not None) if current else []
    relation = source.get("relationship")
    candidates = list(original_invoice_candidates(document)) if relation else []
    current_links = current_relationships(company)
    incoming_links = current_links.filter(original_review__document=document).select_related("related_review__document")
    relationship_history = InvoiceRelationship.objects.none()
    relationship_active = relationship_blocked = relationship_impact = None
    if relation:
        relationship_history = InvoiceRelationship.objects.filter(
            related_review__document=document, original_review__document__company=company,
        ).select_related("actor", "original_review__document", "related_review")
        relationship_active = current_links.filter(related_review__document=document).exists()
        if not relationship_active:
            try:
                relationship_impact = relationship_preview(document, candidates)
            except RelationshipUnavailable as error:
                relationship_blocked = str(error)
            else:
                if member.can_manage and relationship_form is None:
                    relationship_form = ApplyRelationshipForm(prefix="relationship", initial={
                        "original_review": relationship_impact["original_review"].pk,
                        "related_review": relationship_impact["related_review"].pk,
                    })
    return render(request, "register/documents/review.html", {
        "company": company, "document": document, "batch": batch, "current": current, "header_form": header_form,
        "related_batches": linked_batches, "document_exportable": document.status in EXPORTABLE_STATUSES,
        "line_forms": line_forms, "warnings": warnings,
        "cost_form": cost_form, "purchase_cost": document_cost(document),
        "approval_form": approval_form, "pending_submission": submission,
        "approval_actions": [(name, APPROVAL_ACTIONS[name][2]) for name in actions],
        "has_invoice_data": document.status in REVIEWABLE_STATUSES,
        "legacy_approval": document.status == Document.Status.APPROVED and document.approval_state == Document.ApprovalState.DRAFT,
        "matches": list(duplicate_sources(document, matching_documents(document)[:6])),
        "history": document.reviews.select_related("actor"),
        "line_labels": LINE_LABELS.values(),
        "display_header": [(label, current["header"][key]) for key, label in HEADER_LABELS.items()] if current else [],
        "display_lines": [[line[key] for key in LINE_LABELS] for line in current.get("lines", [])],
        "source_header": [(label, source["header"][key]) for key, label in HEADER_LABELS.items()] if source else [],
        "source_lines": [[line[key] for key in LINE_LABELS] for line in source.get("lines", [])],
        "source_type": source_type(document.filename), "source_fields": document_source_fields(source),
        "relation_label": RELATION_TYPES.get(relation["kind"]) if relation else "",
        "original_candidates": candidates, "incoming_links": incoming_links, "relationship_history": relationship_history,
        "relationship_active": relationship_active, "relationship_form": relationship_form,
        "relationship_blocked": relationship_blocked, "relationship_impact": relationship_impact,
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
