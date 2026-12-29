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
    class ApprovalMode(models.TextChoices):
        SOLO = "solo", _("Self-confirmation")
        TWO_STEP = "two_step", _("Two-step approval")

    name = models.CharField(max_length=150, unique=True)
    registration_key = models.CharField(max_length=64, null=True, unique=True, editable=False)
    group_by_supplier = models.BooleanField(default=False)
    include_source_tax = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    max_members = models.PositiveIntegerField(default=2, validators=[MinValueValidator(1)])
    approval_mode = models.CharField(max_length=12, choices=ApprovalMode.choices, default=ApprovalMode.SOLO)
    tax_identifier = models.CharField(max_length=30, blank=True)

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

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="memberships", related_query_name="membership")
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.PROCESSOR)
    disabled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "company"], name="membership_one_per_company"),
        ]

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

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="join_requests", related_query_name="join_request")
    company = models.ForeignKey(Company, null=True, on_delete=models.SET_NULL, related_name="join_requests")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    requested_role = models.CharField(max_length=12, choices=Membership.Role.choices, default=Membership.Role.PROCESSOR)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["user", "company"], condition=models.Q(status="pending"),
                                    name="one_pending_company_join_per_account"),
        ]


class Invitation(models.Model):
    company = models.ForeignKey(Company, related_name="invitations", on_delete=models.CASCADE)
    role = models.CharField(max_length=12, choices=Membership.Role.choices)
    code_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)


class WorkbookColumnMapping(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE)
    header_signature = models.CharField(max_length=64)
    mapping = models.JSONField(default=dict)
    numeric_style = models.CharField(max_length=5)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["company", "header_signature"], name="workbook_mapping_per_company_layout",
        )]
