from django.conf import settings
from django.db import models


class ActiveImportRecords(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class ImportRecord(models.Model):
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    objects = ActiveImportRecords()
    all_objects = models.Manager()

    class Meta:
        abstract = True
