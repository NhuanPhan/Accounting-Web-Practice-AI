from hashlib import sha256

from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_noop

from ..batches.service import mark_batch_items_ready
from ..models import Company, Document, Membership, UploadBatch, UploadBatchItem
from ..models.workspace import WorkbookColumnMapping
from .classification import infer_direction
from .invoice import indexable_invoice
from .workbook_register import WORKBOOK_REGISTER_VERSION


ALREADY_IMPORTED = gettext_noop("This workbook invoice is already in the workspace.")


def import_workbook_batch(company, actor, filename, raw, mapped_invoices, *, saved_mapping=None):
    """Store the unmodified workbook once and link every imported invoice to it."""
    original = None
    try:
        with transaction.atomic():
            company = Company.objects.select_for_update().get(pk=company.pk)
            member = Membership.objects.select_related("user").filter(company=company, user=actor).first()
            if company.archived_at or member is None or not member.user.is_active or not member.can_process:
                raise PermissionDenied
            batch = UploadBatch.objects.create(company=company, uploaded_by=actor)
            file_digest = sha256(raw).hexdigest()
            items = []
            for position, mapped in enumerate(mapped_invoices, start=1):
                invoice = mapped.invoice
                source = invoice["source_provenance"]
                unique_row = f"{file_digest}\0{source['worksheet']}\0{mapped.rows[0]}"
                digest = sha256(unique_row.encode()).hexdigest()
                document = Document.objects.filter(company=company, digest=digest).first()
                reason = ""
                if document is None:
                    document = Document(
                        company=company, uploaded_by=actor, filename=filename, digest=digest,
                        status=Document.Status.REVIEW, schema_version=WORKBOOK_REGISTER_VERSION, extracted=invoice,
                        direction=infer_direction(invoice, company.tax_identifier),
                    )
                    document.index_invoice(indexable_invoice(invoice))
                    if original is None:
                        document.original.save(filename, ContentFile(raw), save=False)
                        original = document.original
                    else:
                        document.original = original.name
                    document.save(force_insert=True)
                else:
                    reason = ALREADY_IMPORTED
                items.append(UploadBatchItem(batch=batch, position=position, filename=filename,
                                             document=document, skipped_reason=reason))
            UploadBatchItem.objects.bulk_create(items)
            mark_batch_items_ready(items)
            batch.completed_at = timezone.now()
            batch.save(update_fields=["completed_at"])
            if saved_mapping:
                signature, mapping, numeric_style = saved_mapping
                WorkbookColumnMapping.objects.update_or_create(
                    company=company, header_signature=signature,
                    defaults={"mapping": mapping, "numeric_style": numeric_style, "updated_by": actor},
                )
    except Exception:
        if original is not None:
            original.delete(save=False)
        raise
    return batch
