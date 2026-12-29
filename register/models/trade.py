import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from .documents import Document, Review
from .workspace import Company


code_validator = RegexValidator(r"^[A-Za-z0-9_.-]+\Z", _("Use letters, numbers, periods, hyphens or underscores."))


class CatalogRecord(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE)
    code = models.CharField(max_length=30, validators=[code_validator])
    name = models.CharField(max_length=150)
    is_active = models.BooleanField(_("Active"), default=True)

    class Meta:
        abstract = True
        ordering = ["code", "pk"]
        constraints = [models.UniqueConstraint(
            "company", Lower("code"), name="%(app_label)s_%(class)s_code_unique",
        )]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Partner(CatalogRecord):
    is_supplier = models.BooleanField(_("Supplier"), default=False)
    is_customer = models.BooleanField(_("Customer"), default=False)
    tax_identifier = models.CharField(_("Tax identifier"), max_length=30, blank=True)

    class Meta(CatalogRecord.Meta):
        constraints = [
            *CatalogRecord.Meta.constraints,
            models.CheckConstraint(condition=models.Q(is_supplier=True) | models.Q(is_customer=True),
                                   name="trade_partner_has_role"),
            models.UniqueConstraint("company", Lower("tax_identifier"),
                                    condition=~models.Q(tax_identifier=""), name="trade_partner_tax_unique"),
        ]


class CatalogItem(CatalogRecord):
    class Kind(models.TextChoices):
        SERVICE = "service", _("Service")
        GOODS = "goods", _("Goods")

    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.SERVICE)
    unit = models.CharField(_("Unit of measure"), max_length=30)


class ExpenseCategory(CatalogRecord):
    pass


class BusinessTransaction(models.Model):
    class Kind(models.TextChoices):
        PURCHASE = "purchase", _("Purchase")
        SALE = "sale", _("Sale")

    class Status(models.TextChoices):
        DRAFT = "draft", _("Draft")
        PENDING = "pending", _("Awaiting approval")
        APPROVED = "approved", _("Approved")
        CANCELLED = "cancelled", _("Cancelled")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    reference = models.CharField(max_length=40, validators=[code_validator])
    issued_on = models.DateField()
    currency = models.CharField(max_length=3, validators=[RegexValidator(r"^[A-Z]{3}\Z")])
    partner = models.ForeignKey(Partner, on_delete=models.PROTECT)
    product = models.ForeignKey(CatalogItem, null=True, blank=True, on_delete=models.PROTECT)
    expense_category = models.ForeignKey(ExpenseCategory, null=True, blank=True, on_delete=models.PROTECT)
    source_document = models.ForeignKey(Document, null=True, blank=True, on_delete=models.PROTECT)
    source_review = models.ForeignKey(Review, null=True, blank=True, on_delete=models.PROTECT)
    catalog_snapshot = models.JSONField(default=dict)
    description = models.CharField(max_length=250, blank=True)
    quantity = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    unit_price = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    tax_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True,
                                   validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))])
    subtotal = models.DecimalField(max_digits=26, decimal_places=8)
    tax = models.DecimalField(max_digits=26, decimal_places=8)
    total = models.DecimalField(max_digits=26, decimal_places=8)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-issued_on", "-created_at", "id"]
        indexes = [models.Index(fields=["company", "status", "issued_on"], name="trade_company_period_idx")]
        constraints = [
            models.UniqueConstraint("company", "kind", Lower("reference"), name="trade_reference_unique"),
            models.UniqueConstraint(
                fields=["source_document"], condition=~models.Q(status="cancelled"),
                name="trade_live_source_unique",
            ),
            models.CheckConstraint(
                condition=(models.Q(kind="purchase", source_document__isnull=False, source_review__isnull=False)
                           | models.Q(kind="sale", source_document__isnull=True, source_review__isnull=True,
                                      product__isnull=False, quantity__isnull=False, quantity__gt=0,
                                      unit_price__isnull=False, unit_price__gt=0, tax_rate__isnull=False,
                                      tax_rate__gte=0, tax_rate__lte=100)),
                name="trade_source_matches_kind",
            ),
            models.CheckConstraint(condition=models.Q(subtotal__gte=0, tax__gte=0, total__gt=0),
                                   name="trade_amounts_nonnegative"),
            models.CheckConstraint(
                condition=models.Q(status="approved", approved_at__isnull=False)
                | models.Q(status__in=["draft", "pending", "cancelled"], approved_at__isnull=True),
                name="trade_approval_timestamp",
            ),
        ]

    def __str__(self):
        return self.reference


class BusinessTransactionEvent(models.Model):
    document = models.ForeignKey(BusinessTransaction, on_delete=models.CASCADE, related_name="events")
    status = models.CharField(max_length=10, choices=BusinessTransaction.Status.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    note = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
