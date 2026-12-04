import uuid

from django.conf import settings
from django.db import models

from .batches import UploadBatch
from .imports import ImportRecord
from .workspace import Company


def export_path(export, filename):
    return f"exports/{export.company_id}/{uuid.uuid4()}.xlsx"


class Export(ImportRecord):
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    batch = models.ForeignKey(UploadBatch, null=True, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    template_version = models.CharField(max_length=30)
    rules_version = models.CharField(max_length=30, blank=True)
    calculation_options = models.JSONField(default=dict)
    file = models.FileField(upload_to=export_path, blank=True)
    documents = models.JSONField()
