import uuid
from hashlib import sha256
from unicodedata import normalize

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


def company_registration_key(name):
    identity = " ".join(normalize("NFC", name).split()).casefold()
    return sha256(identity.encode("utf-8")).hexdigest()


class Company(models.Model):
    name = models.CharField(max_length=150, unique=True)
    registration_key = models.CharField(max_length=64, null=True, unique=True, editable=False)
    group_by_supplier = models.BooleanField(default=False)
    include_source_tax = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    max_members = models.PositiveIntegerField(default=2, validators=[MinValueValidator(1)])

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(max_members__gte=1), name="company_member_limit_positive")]

    def save(self, *args, **kwargs):
        fields = kwargs.get("update_fields")
        if self.registration_key and (fields is None or "name" in fields):
            self.registration_key = company_registration_key(self.name)
            if fields is not None:
                kwargs["update_fields"] = {*fields, "registration_key"}
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Membership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        ADMIN = "admin", _("Company admin")
        PROCESSOR = "processor", "Processor"
        VIEWER = "viewer", "Viewer"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.PROCESSOR)

    @property
    def can_manage(self):
        return self.role == self.Role.OWNER or self.user.is_superuser

    @property
    def can_process(self):
        return self.role != self.Role.VIEWER or self.can_manage

    @property
    def can_manage_people(self):
        return self.can_manage or self.role == self.Role.ADMIN

    def __str__(self):
        return f"{self.user} · {self.company}"


class CompanyJoinRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", _("In progress")
        APPROVED = "approved", _("Approved")
        DECLINED = "declined", _("Declined")

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="join_request")
    company = models.ForeignKey(Company, null=True, on_delete=models.SET_NULL, related_name="join_requests")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    requested_role = models.CharField(max_length=12, choices=Membership.Role.choices, default=Membership.Role.PROCESSOR)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class PlatformAccess(models.Model):
    class Role(models.TextChoices):
        USER = "user", _("User")
        ADMIN = "admin", _("System admin")
        OWNER = "owner", _("System owner")

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    role = models.CharField(max_length=8, choices=Role.choices, default=Role.USER)
    session_version = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role"], condition=models.Q(role="owner"),
                                    name="register_single_platform_owner"),
        ]


class PlatformAuditEvent(models.Model):
    class Action(models.TextChoices):
        BOOTSTRAP = "bootstrap", _("Designated system owner")
        GRANT_ADMIN = "grant_admin", _("Granted admin")
        REVOKE_ADMIN = "revoke_admin", _("Revoked admin")
        LOCK = "lock", _("Locked account")
        UNLOCK = "unlock", _("Unlocked account")
        TRANSFER = "transfer", _("Transferred company ownership")
        ARCHIVE_COMPANY = "archive_company", _("Archived company")
        RESTORE_COMPANY = "restore_company", _("Restored company")
        REMOVE_COMPANY = "remove_company", _("Removed company")
        COMPANY_ROLE = "company_role", _("Changed company role")
        APPROVE_JOIN = "approve_join", _("Approved join request")
        DECLINE_JOIN = "decline_join", _("Declined join request")
        REQUEST_JOIN = "request_join", _("Submitted join request")
        CREATE_COMPANY = "create_company", _("Created company")
        RENAME_COMPANY = "rename_company", _("Renamed company")
        MEMBER_LIMIT = "member_limit", _("Changed member limit")
        ISSUE_COMPANY_CODE = "issue_co_code", _("Issued company creation code")
        ISSUE_INVITATION = "issue_invite", _("Generated company invitation")

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    target = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    company = models.ForeignKey(Company, null=True, blank=True, on_delete=models.SET_NULL)
    actor_name = models.CharField(max_length=150, blank=True)
    target_name = models.CharField(max_length=150)
    action = models.CharField(max_length=16, choices=Action.choices)
    before = models.CharField(max_length=150, blank=True)
    after = models.CharField(max_length=150, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class Invitation(models.Model):
    company = models.ForeignKey(Company, related_name="invitations", on_delete=models.CASCADE)
    role = models.CharField(max_length=12, choices=Membership.Role.choices)
    code_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)


class CompanyCreationRequest(models.Model):
    company_name = models.CharField(max_length=150)
    company_key = models.CharField(max_length=64)
    username = models.CharField(max_length=150)
    contact_email = models.EmailField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_key", "username", "contact_email"], name="unique_company_code_request",
            ),
        ]


class CompanyCreationCode(models.Model):
    creation_request = models.OneToOneField(
        CompanyCreationRequest, null=True, on_delete=models.CASCADE, related_name="creation_code",
    )
    code_hash = models.CharField(max_length=64, unique=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)


class PlatformNotificationRead(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    creation_request = models.ForeignKey(CompanyCreationRequest, null=True, on_delete=models.CASCADE,
                                         related_name="notification_reads")
    join_request = models.ForeignKey(CompanyJoinRequest, null=True, on_delete=models.CASCADE,
                                     related_name="notification_reads")

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(creation_request__isnull=False, join_request__isnull=True)
                | models.Q(creation_request__isnull=True, join_request__isnull=False),
                name="notification_read_has_one_request",
            ),
            models.UniqueConstraint(fields=["user", "creation_request"], name="notification_read_creation_unique"),
            models.UniqueConstraint(fields=["user", "join_request"], name="notification_read_join_unique"),
        ]


def original_path(document, filename):
    suffix = filename.rsplit(".", 1)[-1].lower()
    return f"{document.company_id}/{document.id}.{suffix}"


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


class Document(ImportRecord):
    class Status(models.TextChoices):
        REVIEW = "review", "Needs review"
        READY = "ready", "Ready to export"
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
    normalized = models.JSONField(default=dict)
    reviewed = models.JSONField(default=dict)
    costing = models.JSONField(default=dict, blank=True)
    error = models.CharField(max_length=255, blank=True)
    revision = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-uploaded_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["company", "digest"], condition=models.Q(deleted_at__isnull=True),
                                    name="unique_original_per_company"),
            models.UniqueConstraint(
                fields=["company", "seller_tax_code", "invoice_symbol", "invoice_number"],
                condition=models.Q(deleted_at__isnull=True, status__in=["approved", "ready"]),
                name="unique_exportable_invoice_per_company",
            ),
        ]

    @property
    def current(self):
        return self.reviewed or self.normalized or self.extracted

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


class RemovedCompanyFile(models.Model):
    company_reference = models.PositiveBigIntegerField(db_index=True)
    kind = models.CharField(max_length=12)
    name = models.CharField(max_length=255)
