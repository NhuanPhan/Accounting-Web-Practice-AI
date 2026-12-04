import uuid

from django.conf import settings
from django.db import models

from .documents import Document
from .imports import ImportRecord
from .workspace import Company


class UploadBatch(ImportRecord):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at", "id"]


class UploadBatchItem(models.Model):
    batch = models.ForeignKey(UploadBatch, related_name="items", on_delete=models.PROTECT)
    position = models.PositiveIntegerField()
    filename = models.CharField(max_length=255)
    document = models.ForeignKey(Document, null=True, on_delete=models.PROTECT)
    skipped_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["batch", "position"], name="unique_item_position_per_batch"),
            models.UniqueConstraint(fields=["batch", "document"], condition=models.Q(skipped_reason=""),
                                    name="unique_included_document_per_batch"),
            models.CheckConstraint(condition=models.Q(document__isnull=False) | ~models.Q(skipped_reason=""),
                                   name="batch_item_document_or_skip_reason"),
        ]
