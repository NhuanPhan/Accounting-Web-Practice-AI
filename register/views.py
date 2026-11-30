from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .forms import HeaderForm, LineFormSet, ReconciliationForm
from .invoices import HEADER_LABELS, LINE_LABELS, MAX_FILE_BYTES, invoice_warnings
from .models import Document, Export, Membership, Review
from .processing import TEMPLATE_VERSION, ingest, workbook_for
from .reconciliation import MAX_WORKBOOK_ROWS, InvalidRegister, read_register, reconcile, template_workbook


def company_for(request):
    membership = Membership.objects.select_related("company").filter(user=request.user).first()
    if membership is None:
        raise PermissionDenied("Ask your administrator to add you to a company workspace.")
    return membership.company


@login_required
@require_GET
def dashboard(request):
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
        messages.error(request, "Enter filter dates in YYYY-MM-DD format.")
    filters = request.GET.copy()
    filters.pop("page", None)
    return render(request, "register/dashboard.html", {
        "company": company, "page": Paginator(documents, 20).get_page(request.GET.get("page")),
        "query": query, "status": status, "statuses": Document.Status.choices,
        "approved_count": counts.get(Document.Status.APPROVED, 0),
        "review_count": counts.get(Document.Status.REVIEW, 0),
        "failed_count": counts.get(Document.Status.INVALID, 0) + counts.get(Document.Status.UNSUPPORTED, 0),
        "date_from": date_from, "date_to": date_to, "filters": filters.urlencode(),
    })


@login_required
@require_POST
def import_documents(request):
    company = company_for(request)
    files = request.FILES.getlist("files")
    if not files or len(files) > 20:
        messages.error(request, "Select 1 to 20 XML files.")
        return redirect("register")
    stored = repeated = 0
    for file in files:
        if not file.name.lower().endswith(".xml") or file.size > MAX_FILE_BYTES:
            messages.error(request, f"{file.name}: select an XML file no larger than 2 MB.")
            continue
        try:
            document = ingest(company, request.user, file.name, file.read(MAX_FILE_BYTES + 1))
        except OSError:
            messages.error(request, f"{file.name}: storage failed. Try uploading it again.")
            continue
        if document is None:
            repeated += 1
        else:
            stored += 1
    if stored:
        messages.success(request, f"Added {stored} document(s). See each result in the register.")
    if repeated:
        messages.info(request, f"Skipped {repeated} file(s) already in this workspace.")
    return redirect("register")


def matching_documents(document):
    if not all((document.seller_tax_code, document.invoice_symbol, document.invoice_number)):
        return Document.objects.none()
    return Document.objects.filter(company=document.company, seller_tax_code=document.seller_tax_code,
                                   invoice_symbol=document.invoice_symbol,
                                   invoice_number=document.invoice_number).exclude(pk=document.pk)


def save_review(document, user, header_form, lines, approve):
    invoice = {"header": header_form.invoice_header(),
               "lines": [{key: form.cleaned_data.get(key, "") for key in LINE_LABELS} for form in lines]}
    note = header_form.cleaned_data["note"]
    if (invoice != document.current or (approve and invoice_warnings(invoice))) and not note:
        header_form.add_error("note", "Describe your correction or how you resolved the exception.")
        return False

    with transaction.atomic():
        locked = Document.objects.select_for_update().get(pk=document.pk)
        if locked.status != Document.Status.REVIEW or locked.revision != header_form.cleaned_data["revision"]:
            header_form.add_error(None, "This invoice changed while you were reviewing it. Reload the page.")
            return False
        locked.index_invoice(invoice)
        if approve and matching_documents(locked).filter(status=Document.Status.APPROVED).exists():
            header_form.add_error(None, "An invoice with this seller tax code, symbol, and number is already approved.")
            return False
        locked.reviewed = invoice
        locked.revision += 1
        if approve:
            locked.status = Document.Status.APPROVED
        updated = Document.objects.filter(pk=locked.pk, revision=locked.revision - 1,
                                          status=Document.Status.REVIEW).update(
            invoice_number=locked.invoice_number, invoice_symbol=locked.invoice_symbol,
            seller_name=locked.seller_name, seller_tax_code=locked.seller_tax_code,
            invoice_date=locked.invoice_date, reviewed=locked.reviewed, revision=locked.revision,
            status=locked.status)
        if not updated:
            header_form.add_error(None, "This invoice changed while you were reviewing it. Reload the page.")
            return False
        Review.objects.create(document=locked, actor=user, note=note, snapshot=invoice, approved=approve)
    return True


@login_required
@require_http_methods(["GET", "POST"])
def review_document(request, document_id):
    company = company_for(request)
    document = get_object_or_404(Document, pk=document_id, company=company)
    current = document.current
    editable = document.status == Document.Status.REVIEW
    header_form = line_forms = None
    if request.method == "POST" and not editable:
        return redirect("review", document_id=document.id)
    if editable:
        data = request.POST if request.method == "POST" else None
        header_form = HeaderForm(data, initial={**current["header"], "revision": document.revision})
        line_forms = LineFormSet(data, initial=current["lines"], prefix="lines")
        if request.method == "POST" and all([header_form.is_valid(), line_forms.is_valid()]):
            if len(line_forms.forms) != len(current["lines"]) or line_forms.initial_form_count() != len(current["lines"]):
                header_form.add_error(None, "Line counts changed. Reload this invoice and try again.")
            else:
                approve = request.POST.get("action") == "approve"
                try:
                    saved = save_review(document, request.user, header_form, line_forms, approve)
                except IntegrityError:
                    header_form.add_error(None, "An invoice with this seller tax code, symbol, and number is already approved.")
                else:
                    if saved:
                        messages.success(request, "Invoice approved." if approve else "Corrections saved.")
                        return redirect("review", document_id=document.id)
    source = document.extracted
    return render(request, "register/review.html", {
        "company": company, "document": document, "current": current, "header_form": header_form,
        "line_forms": line_forms, "warnings": invoice_warnings(current) if current else [],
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
        raise Http404("Original file unavailable.") from error
    response = FileResponse(original, as_attachment=True, filename=document.filename,
                            content_type="application/octet-stream")
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_POST
def export_register(request):
    company = company_for(request)
    documents = list(Document.objects.filter(company=company, status=Document.Status.APPROVED)
                     .order_by("invoice_date", "seller_name", "invoice_number", "id"))
    if not documents:
        messages.info(request, "Approve an invoice before exporting.")
        return redirect("register")
    workbook = workbook_for(documents)
    Export.objects.create(company=company, actor=request.user, template_version=TEMPLATE_VERSION,
                          documents=[{"id": str(document.id), "revision": document.revision} for document in documents])
    return excel_download(workbook, "purchase-register.xlsx")


def excel_download(workbook, filename):
    response = FileResponse(workbook, as_attachment=True, filename=filename,
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def reconcile_register(request):
    company = company_for(request)
    submitted = request.method == "POST"
    form = ReconciliationForm(request.POST if submitted else None, request.FILES if submitted else None)
    result = None
    if submitted and form.is_valid():
        start, end, workbook = (form.cleaned_data[key] for key in ("start", "end", "workbook"))
        try:
            rows, issues, unresolved_keys, outside_period = read_register(workbook.read(), start, end)
        except InvalidRegister as error:
            form.add_error("workbook", str(error))
        else:
            documents = list(Document.objects.filter(
                company=company, status=Document.Status.APPROVED, invoice_date__range=(start, end)
            )[:MAX_WORKBOOK_ROWS + 1])
            if len(documents) > MAX_WORKBOOK_ROWS:
                form.add_error("end", f"Choose a shorter period with up to {MAX_WORKBOOK_ROWS:,} approved invoices.")
            else:
                matched, exceptions = reconcile(documents, rows, unresolved_keys)
                result = {"matched": matched, "exceptions": exceptions, "issues": issues,
                          "outside_period": outside_period, "approved": len(documents), "usable": len(rows)}
    return render(request, "register/reconcile.html", {"company": company, "form": form, "result": result})


@login_required
@require_GET
def download_reconciliation_template(request):
    company_for(request)
    return excel_download(template_workbook(), "reconciliation-template.xlsx")
