import uuid

from django.conf import settings
from django.db import models


class Company(models.Model):
    name = models.CharField(max_length=150, unique=True)

    def __str__(self):
        return self.name


class Membership(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    company = models.ForeignKey(Company, on_delete=models.PROTECT)

    def __str__(self):
        return f"{self.user} · {self.company}"


def original_path(document, filename):
    return f"{document.company_id}/{document.id}.xml"


class Document(models.Model):
    class Status(models.TextChoices):
        REVIEW = "review", "Needs review"
        APPROVED = "approved", "Approved"
        INVALID = "invalid", "Invalid XML"
        UNSUPPORTED = "unsupported", "Unsupported"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    filename = models.CharField(max_length=255)
    original = models.FileField(upload_to=original_path)
    digest = models.CharField(max_length=64)
    status = models.CharField(max_length=15, choices=Status.choices)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    invoice_number = models.CharField(max_length=50, blank=True)
    invoice_symbol = models.CharField(max_length=50, blank=True)
    seller_tax_code = models.CharField(max_length=30, blank=True)
    seller_name = models.CharField(max_length=300, blank=True)
    invoice_date = models.DateField(null=True)
    schema_version = models.CharField(max_length=50, blank=True)
    extracted = models.JSONField(default=dict)
    reviewed = models.JSONField(default=dict)
    error = models.CharField(max_length=255, blank=True)
    revision = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-uploaded_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["company", "digest"], name="unique_original_per_company"),
            models.UniqueConstraint(
                fields=["company", "seller_tax_code", "invoice_symbol", "invoice_number"],
                condition=models.Q(status="approved"),
                name="unique_approved_invoice_per_company",
            ),
        ]

    @property
    def current(self):
        return self.reviewed or self.extracted

    def index_invoice(self, invoice):
        header = invoice["header"]
        self.invoice_number = header["number"].upper()
        self.invoice_symbol = header["symbol"].upper()
        self.seller_tax_code = header["seller_tax_code"].upper()
        self.seller_name = header["seller_name"]
        self.invoice_date = header["date"] or None


class Review(models.Model):
    document = models.ForeignKey(Document, related_name="reviews", on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=500, blank=True)
    snapshot = models.JSONField()
    approved = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at", "-pk"]


class Export(models.Model):
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    template_version = models.CharField(max_length=30)
    documents = models.JSONField()
