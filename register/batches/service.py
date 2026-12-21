from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Value
from django.db.models.functions import Least

from ..documents.formats import INPUT_TYPES, source_type
from ..documents.ingestion import EXPORTABLE_STATUSES, ingest, matching_documents
from ..documents.invoice import MAX_FILE_BYTES, batch_validation, normalized_invoice
from ..documents.workbook_register import WORKBOOK_REGISTER_VERSION
from ..models import Document, UploadBatchItem

REPEATED_FILE = "The same file appears earlier in this batch."


def batch_file_count():
    workbook_item = Q(items__document__schema_version=WORKBOOK_REGISTER_VERSION)
    return Count("items", filter=~workbook_item) + Least(Value(1), Count("items", filter=workbook_item))


def process_batch(batch, user, files):
    seen = set()
    items = []
    for position, file in enumerate(files, start=1):
        document = None
        reason = ""
        if source_type(file.name) not in INPUT_TYPES or file.size > MAX_FILE_BYTES:
            reason = "Choose an XML, PDF, or XLSX file no larger than 2 MB."
        else:
            try:
                document, _ = ingest(batch.company, user, file.name, file.read(MAX_FILE_BYTES + 1))
            except OSError:
                reason = "The file could not be saved. Upload it again."
        if document is not None:
            if document.pk in seen:
                reason = REPEATED_FILE
            seen.add(document.pk)
        items.append(UploadBatchItem(batch=batch, position=position, filename=file.name,
                                     document=document, skipped_reason=reason))
    UploadBatchItem.objects.bulk_create(items)
    mark_batch_items_ready(items)


def mark_batch_items_ready(items):
    for item in items:
        document = item.document
        if (item.skipped_reason or document.status != Document.Status.REVIEW
                or document.approval_state != Document.ApprovalState.DRAFT
                or batch_validation(document.current) or matching_documents(document).exists()):
            continue
        try:
            with transaction.atomic():
                Document.objects.filter(pk=document.pk, status=Document.Status.REVIEW,
                                        approval_state=Document.ApprovalState.DRAFT,
                                        revision=document.revision).update(
                    status=Document.Status.READY, normalized=normalized_invoice(document.current))
        except IntegrityError:
            if not matching_documents(document).filter(status__in=EXPORTABLE_STATUSES).exists():
                raise


def batch_results(batch):
    rows, documents = [], []
    for item in batch.items.select_related("document"):
        document = item.document
        removed = document is not None and document.deleted_at is not None
        included = document is not None and not removed and not item.skipped_reason and document.status in EXPORTABLE_STATUSES
        duplicate = ""
        if included:
            documents.append(document)
            status, reasons = "Ready", []
        elif removed:
            status, reasons = "Excluded", ["This document was deleted from the workspace."]
        elif item.skipped_reason:
            status, reasons = "Excluded", [item.skipped_reason]
            if item.skipped_reason == REPEATED_FILE:
                duplicate = "identical"
        elif document.approval_state == Document.ApprovalState.EXCLUDED:
            status, reasons = "Excluded", []
        elif document.approval_state == Document.ApprovalState.PENDING:
            status, reasons = Document.ApprovalState.PENDING.label, []
        elif document.status == Document.Status.REVIEW:
            status, reasons = document.get_status_display(), batch_validation(document.current)
            if matching_documents(document).exists():
                duplicate = "invoice"
                reasons.append("Another file has the same seller tax code, invoice symbol and invoice number.")
            if not reasons:
                reasons.append("Open the invoice and save it to run the checks again.")
        else:
            status, reasons = document.get_status_display(), [document.error]
        rows.append({"item": item, "included": included, "removed": removed, "status": status, "reasons": reasons,
                     "duplicate": duplicate})
    return rows, documents
