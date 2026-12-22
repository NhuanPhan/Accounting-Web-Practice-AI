import uuid

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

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


class ReconciliationFollowUp(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        IN_PROGRESS = "in_progress", pgettext_lazy("reconciliation follow-up status", "In progress")
        RESOLVED = "resolved", _("Resolved")

    run = models.ForeignKey(ReconciliationRun, on_delete=models.CASCADE, related_name="follow_ups")
    position = models.PositiveIntegerField()
    status = models.CharField(max_length=11, choices=Status.choices, default=Status.OPEN)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    revision = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "position"], name="reconcile_follow_up_position_unique")]


class ReconciliationFollowUpEvent(models.Model):
    follow_up = models.ForeignKey(ReconciliationFollowUp, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    actor_name = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)
    before_status = models.CharField(max_length=11, choices=ReconciliationFollowUp.Status.choices)
    after_status = models.CharField(max_length=11, choices=ReconciliationFollowUp.Status.choices)
    before_assignee = models.CharField(max_length=150, blank=True)
    after_assignee = models.CharField(max_length=150, blank=True)
    note = models.CharField(max_length=500)

    class Meta:
        ordering = ["-created_at", "-pk"]
