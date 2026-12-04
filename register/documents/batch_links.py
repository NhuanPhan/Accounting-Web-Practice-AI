from django.db.models import Exists, OuterRef

from ..models import UploadBatch, UploadBatchItem


def related_batches(document):
    items = UploadBatchItem.objects.filter(batch_id=OuterRef("pk"), document=document)
    return UploadBatch.objects.filter(company_id=document.company_id).filter(Exists(items)).annotate(
        has_source_row=Exists(items.filter(skipped_reason="")),
    ).order_by("-created_at", "id")
