from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from .workspace import Company, CompanyJoinRequest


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
        INVOICE_POLICY = "invoice_policy", _("Changed invoice approval mode")
        TAX_IDENTIFIER = "tax_identifier", _("Changed company tax identifier")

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


class RemovedCompanyFile(models.Model):
    company_reference = models.PositiveBigIntegerField(db_index=True)
    kind = models.CharField(max_length=12)
    name = models.CharField(max_length=255)
