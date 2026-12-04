from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from ..models import Document, Export, UploadBatch, UploadBatchItem
from ..workspace.access import company_for
from .batch_links import related_batches
from .ingestion import EXPORTABLE_STATUSES

RECORDS = {
    "document": (Document, _("Delete document"), _("Document deleted."), "documents"),
    "batch": (UploadBatch, _("Delete batch"), _("Batch deleted."), "history"),
    "export": (Export, _("Delete Excel export"), _("Excel export deleted."), "history"),
}


class DeleteImportForm(forms.Form):
    confirm = forms.BooleanField(
        label=_("I confirm this deletion."),
        error_messages={"required": _("Confirm the deletion before continuing.")},
    )
    delete_documents = forms.BooleanField(label=_("Also delete the documents listed below"), required=False)


def unshared_documents(batch):
    shared = UploadBatchItem.objects.filter(
        document_id=OuterRef("pk"), batch__deleted_at__isnull=True,
    ).exclude(batch=batch)
    return Document.objects.filter(company_id=batch.company_id, uploadbatchitem__batch=batch).exclude(
        Exists(shared),
    ).distinct().order_by("pk")


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
@transaction.atomic
def delete_record(request, record_id, kind):
    company = company_for(request, owner=True)
    model, title, success, return_view = RECORDS[kind]
    return_url = reverse(return_view, query={"section": "exports"} if kind == "export" else None)
    posted = request.method == "POST"
    records = model.objects.select_for_update() if posted else model.objects
    record = get_object_or_404(records, pk=record_id, company=company)
    candidates = list(unshared_documents(record)) if kind == "batch" else []
    affected_batches = list(related_batches(record)) if kind == "document" else []
    form = DeleteImportForm(request.POST if posted else None)
    if form.is_valid():
        remove_documents = kind == "batch" and form.cleaned_data["delete_documents"]
        candidate_ids = [str(document.pk) for document in candidates]
        if remove_documents and candidate_ids != request.POST.getlist("documents"):
            form.add_error(None, _("The documents linked to this batch changed. Review the list and confirm again."))
        elif kind == "document" and [str(batch.pk) for batch in affected_batches] != request.POST.getlist("batches"):
            form.add_error(None, _("The batches using this document changed. Review the list and confirm again."))
        else:
            deleted_at = timezone.now()
            if remove_documents:
                unshared_documents(record).filter(pk__in=candidate_ids).update(
                    deleted_at=deleted_at, deleted_by=request.user,
                )
            record.deleted_at = deleted_at
            record.deleted_by = request.user
            record.save(update_fields=["deleted_at", "deleted_by"])
            messages.success(request, success)
            return redirect(return_url)
    return render(request, "register/documents/delete_import.html", {
        "company": company, "title": title, "kind": kind, "record": record,
        "candidates": candidates, "form": form, "return_url": return_url,
        "related_batches": affected_batches,
        "document_exportable": kind == "document" and record.status in EXPORTABLE_STATUSES,
    })
