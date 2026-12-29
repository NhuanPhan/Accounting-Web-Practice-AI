from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from .workspace import Company


class LedgerAccount(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="ledger_accounts")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("code", "pk")
        constraints = [models.UniqueConstraint(fields=("company", "code"), name="ledger_account_company_code")]

    def __str__(self):
        return f"{self.code} · {self.name}"


class LedgerPeriod(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="ledger_periods")
    name = models.CharField(max_length=80)
    start = models.DateField()
    end = models.DateField()
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="closed_ledger_periods")

    class Meta:
        ordering = ("-start", "-pk")
        constraints = [
            models.CheckConstraint(condition=models.Q(start__lte=models.F("end")), name="ledger_period_dates_ordered"),
            models.UniqueConstraint(fields=("company", "name"), name="ledger_period_company_name"),
        ]

    def __str__(self):
        return f"{self.name} ({self.start.isoformat()} – {self.end.isoformat()})"


class LedgerEntry(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", _("Draft")
        POSTED = "posted", _("Posted")
        CANCELED = "canceled", _("Canceled draft")

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="ledger_entries")
    period = models.ForeignKey(LedgerPeriod, on_delete=models.RESTRICT, related_name="entries")
    source = models.ForeignKey("register.BusinessTransaction", on_delete=models.RESTRICT, null=True, blank=True,
                               related_name="ledger_entries")
    reverses = models.OneToOneField("self", on_delete=models.RESTRICT, null=True, blank=True,
                                    related_name="reversal")
    posting_date = models.DateField()
    description = models.CharField(max_length=250)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   related_name="prepared_ledger_entries")
    created_at = models.DateTimeField(auto_now_add=True)
    finalized_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="finalized_ledger_entries")
    finalized_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-posting_date", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(source__isnull=False, reverses__isnull=True)
                | models.Q(source__isnull=True, reverses__isnull=False),
                name="ledger_entry_exactly_one_origin",
            ),
            models.CheckConstraint(
                condition=models.Q(status="draft", finalized_at__isnull=True)
                | models.Q(status__in=("posted", "canceled"), finalized_at__isnull=False),
                name="ledger_entry_finalized_status",
            ),
            models.UniqueConstraint(fields=("source",),
                                    condition=models.Q(source__isnull=False) & ~models.Q(status="canceled"),
                                    name="ledger_entry_one_active_per_source"),
        ]

    @property
    def reference(self):
        return f"GL-{self.pk:06d}"


class LedgerLine(models.Model):
    class Side(models.TextChoices):
        DEBIT = "debit", _("Debit")
        CREDIT = "credit", _("Credit")

    entry = models.ForeignKey(LedgerEntry, on_delete=models.CASCADE, related_name="lines")
    account = models.ForeignKey(LedgerAccount, on_delete=models.RESTRICT, related_name="lines")
    account_code = models.CharField(max_length=20)
    account_name = models.CharField(max_length=120)
    side = models.CharField(max_length=6, choices=Side.choices)
    amount = models.DecimalField(max_digits=15, decimal_places=0)

    class Meta:
        ordering = ("pk",)
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="ledger_line_positive_amount"),
            models.CheckConstraint(condition=models.Q(side__in=("debit", "credit")), name="ledger_line_valid_side"),
        ]
