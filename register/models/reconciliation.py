import uuid

from django.conf import settings
from django.db import models

from .workspace import Company


class ReconciliationRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    invoice_date_from = models.DateField()
    invoice_date_to = models.DateField()
    workbook_name = models.CharField(max_length=255)
    worksheet = models.CharField(max_length=31)
    matched_count = models.PositiveIntegerField()
    exception_count = models.PositiveIntegerField()
    snapshot = models.JSONField()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["company", "-created_at", "-id"], name="reconcile_company_recent_idx")]
