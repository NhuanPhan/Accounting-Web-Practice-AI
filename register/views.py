from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods, require_safe

from .calculations import batch_accounting, batch_totals
from .costing import InvalidAllocation, batch_costing, document_cost, purchase_cost
from .forms import HeaderForm, LineFormSet, PurchaseCostForm, ReconciliationForm
from .invoices import HEADER_LABELS, LINE_LABELS, MAX_BATCH_FILES, MAX_FILE_BYTES, batch_validation, invoice_warnings
from .models import Document, Export, Membership, Review, UploadBatch
from .processing import (BATCH_RULES_VERSION, BATCH_TEMPLATE_VERSION, EXPORTABLE_STATUSES, TEMPLATE_VERSION,
                         archive_export, batch_results, calculation_options, ingest,
                         matching_documents, process_batch, workbook_for)
from .reconciliation import MAX_WORKBOOK_ROWS, InvalidRegister, read_register, reconcile, template_workbook


def company_for(request, write=False, owner=False):
    membership = Membership.objects.select_related("company").filter(user=request.user).first()
    if membership is None:
        raise PermissionDenied(gettext("Ask your administrator to add you to a company workspace."))
    if (owner and not membership.can_manage) or (write and not membership.can_process):
        raise PermissionDenied(gettext("Your workspace role does not allow this action."))
    return membership.company


@login_required
@require_GET
def utilities(request):
    return render(request, "register/utilities.html", {"company": company_for(request)})


@require_safe
def download_invoice_example(request):
    sample = settings.BASE_DIR / "samples" / "example-invoice.xml"
    try:
        return FileResponse(sample.open("rb"), as_attachment=True, filename=sample.name, content_type="application/xml")
    except FileNotFoundError as error:
        raise Http404 from error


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
    filters = request.GET.copy()
    filters.pop("page", None)
    return render(request, "register/dashboard.html", {
        "company": company, "page": Paginator(documents, 20).get_page(request.GET.get("page")),
        "query": query, "status": status, "statuses": Document.Status.choices,
        "approved_count": counts.get(Document.Status.APPROVED, 0),
        "review_count": counts.get(Document.Status.REVIEW, 0),
        "failed_count": counts.get(Document.Status.INVALID, 0) + counts.get(Document.Status.UNSUPPORTED, 0),
        "ready_count": counts.get(Document.Status.READY, 0) + counts.get(Document.Status.APPROVED, 0),
        "recent_batches": UploadBatch.objects.filter(company=company).annotate(file_count=Count("items"))
        .order_by("-created_at", "id")[:8],
        "documents_only": documents_only,
        "date_from": date_from, "date_to": date_to, "filters": filters.urlencode(),
    })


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
    return render(request, "register/batch.html", {
        "company": company, "batch": batch, "rows": rows, "included_count": len(documents),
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
    workbook = workbook_for(documents, batch_rows=rows, options=options)
    try:
        archive_export(workbook, company=company, batch=batch, actor=request.user,
                       template_version=BATCH_TEMPLATE_VERSION, rules_version=BATCH_RULES_VERSION,
                       calculation_options=options,
                       documents=[{"id": str(document.id), "revision": document.revision} for document in documents])
    except OSError:
        messages.error(request, gettext("Excel could not be saved to history. Try the download again."))
        return redirect("batch", batch_id=batch.pk)
    return excel_download(workbook, f"invoice-batch-{batch.pk}.xlsx")


def save_purchase_cost(document, user, form):
    with transaction.atomic():
        locked = Document.objects.select_for_update().get(pk=document.pk)
        revision = form.cleaned_data["revision"]
        changed_message = gettext("This invoice changed while you were reviewing it. Reload the page.")
        if locked.revision != revision:
            form.add_error(None, changed_message)
            return False

        invoice = locked.current
        parameters = form.parameters(invoice["header"]["currency"].upper())
        if parameters:
            try:
                purchase_cost(invoice, parameters)
            except InvalidAllocation as error:
                form.add_error(None, gettext(str(error)))
                return False
        if parameters != locked.costing:
            updated = Document.objects.filter(pk=locked.pk, revision=revision).update(
                costing=parameters, revision=revision + 1,
            )
            if not updated:
                form.add_error(None, changed_message)
                return False
            Review.objects.create(document=locked, actor=user, snapshot={"costing": parameters})
    return True


def save_review(document, user, header_form, lines, approve, batch_mode=False):
    invoice = {"header": header_form.invoice_header(),
               "lines": [{key: form.cleaned_data.get(key, "") for key in LINE_LABELS} for form in lines]}
    note = header_form.cleaned_data["note"]
    warnings = batch_validation(invoice) if batch_mode else invoice_warnings(invoice)
    if (invoice != document.current or (approve and warnings)) and not note:
        header_form.add_error("note", gettext("Describe your correction or how you resolved the exception."))
        return False

    with transaction.atomic():
        locked = Document.objects.select_for_update().get(pk=document.pk)
        initial_status = locked.status
        editable_statuses = (Document.Status.REVIEW, Document.Status.READY) if batch_mode else (Document.Status.REVIEW,)
        if initial_status not in editable_statuses or locked.revision != header_form.cleaned_data["revision"]:
            header_form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
            return False
        locked.index_invoice(invoice)
        matches = matching_documents(locked)
        if approve and matches.filter(status__in=EXPORTABLE_STATUSES).exists():
            header_form.add_error(None, gettext("An invoice with this seller tax code, symbol, and number is already approved or ready to export."))
            return False
        if batch_mode and approve and not note and matches.exists():
            header_form.add_error("note", gettext("Explain why this invoice should be used for the duplicate key."))
            return False
        locked.reviewed = invoice
        locked.revision += 1
        if approve:
            locked.status = Document.Status.APPROVED
        elif batch_mode:
            locked.status = Document.Status.READY if not warnings and not matches.exists() else Document.Status.REVIEW
        updated = Document.objects.filter(pk=locked.pk, revision=locked.revision - 1,
                                          status=initial_status).update(
            invoice_number=locked.invoice_number, invoice_symbol=locked.invoice_symbol,
            seller_name=locked.seller_name, seller_tax_code=locked.seller_tax_code,
            invoice_date=locked.invoice_date, reviewed=locked.reviewed, revision=locked.revision,
            status=locked.status)
        if not updated:
            header_form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
            return False
        Review.objects.create(document=locked, actor=user, note=note, snapshot=invoice, approved=approve)
    return True


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def review_document(request, document_id, batch_id=None):
    company = company_for(request, write=request.method == "POST")
    document = get_object_or_404(Document, pk=document_id, company=company)
    batches = UploadBatch.objects.filter(company=company, completed_at__isnull=False,
                                        items__document=document, items__skipped_reason="")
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


def excel_download(workbook, filename):
    response = FileResponse(workbook, as_attachment=True, filename=filename,
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_GET
@never_cache
def processing_history(request):
    company = company_for(request)
    batches = UploadBatch.objects.filter(company=company).annotate(file_count=Count("items")).order_by("-created_at", "id")
    exports = Export.objects.filter(company=company).select_related("actor").order_by("-created_at", "-id")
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


@login_required
@require_GET
def download_invoice_template(request):
    company_for(request)
    return excel_download(workbook_for([], input_template=True), "invoice-upload-template.xlsx")


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def reconcile_register(request):
    company = company_for(request, write=True)
    submitted = request.method == "POST"
    form = ReconciliationForm(request.POST if submitted else None, request.FILES if submitted else None)
    result = None
    if submitted and form.is_valid():
        start, end, workbook = (form.cleaned_data[key] for key in ("start", "end", "workbook"))
        try:
            rows, issues, unresolved_keys, outside_period = read_register(workbook.read(), start, end)
        except InvalidRegister as error:
            form.add_error("workbook", gettext(str(error)))
        else:
            documents = list(Document.objects.filter(
                company=company, status__in=EXPORTABLE_STATUSES, invoice_date__range=(start, end)
            )[:MAX_WORKBOOK_ROWS + 1])
            if len(documents) > MAX_WORKBOOK_ROWS:
                form.add_error("end", gettext("Choose a shorter period with up to %(count)s workspace invoices.") %
                               {"count": f"{MAX_WORKBOOK_ROWS:,}"})
            else:
                matched, exceptions = reconcile(documents, rows, unresolved_keys)
                result = {"matched": matched, "exceptions": exceptions, "issues": issues,
                          "outside_period": outside_period, "workspace_count": len(documents), "usable": len(rows)}
    return render(request, "register/reconcile.html", {"company": company, "form": form, "result": result})


@login_required
@require_GET
def download_reconciliation_template(request):
    company_for(request)
    return excel_download(template_workbook(), "reconciliation-template.xlsx")
