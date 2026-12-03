from datetime import timedelta
from secrets import token_urlsafe

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext
from django.views.decorators.debug import sensitive_variables

from ..models import CompanyCreationCode, CompanyCreationRequest, PlatformAuditEvent
from ..workspace.registration import hash_code, registration_company
from .access import require_platform_role
from .services import AccountChangeError, locked_users


def pending_company_code_requests():
    return CompanyCreationRequest.objects.filter(creation_code__used_at__isnull=True).filter(
        Q(creation_code__isnull=True) | Q(creation_code__expires_at__lte=timezone.now()),
    )


@sensitive_variables("code")
@transaction.atomic
def issue_company_code(actor_id, request_id, *, replace=False):
    actor = locked_users(actor_id)[actor_id]
    require_platform_role(actor, owner_only=True)
    application = CompanyCreationRequest.objects.select_for_update().get(pk=request_id)
    current = CompanyCreationCode.objects.select_for_update().filter(creation_request=application).first()
    now = timezone.now()
    if current and current.used_at:
        raise AccountChangeError(gettext("This request has already been used to create a company."))
    if current and current.expires_at > now and not replace:
        raise AccountChangeError(gettext("A valid code has already been issued for this request."))
    try:
        existing_company = registration_company(application.company_name)
    except ValidationError:
        existing_company = True
    if existing_company or get_user_model().objects.filter(username__iexact=application.username).exists():
        raise AccountChangeError(gettext("The company name or username is already in use."))
    code = token_urlsafe(24)
    CompanyCreationCode.objects.update_or_create(creation_request=application, defaults={
        "code_hash": hash_code(code), "issued_by": actor, "expires_at": now + timedelta(days=7),
    })
    PlatformAuditEvent.objects.create(
        actor=actor, actor_name=actor.username, target_name=application.company_name,
        action=PlatformAuditEvent.Action.ISSUE_COMPANY_CODE, after=application.username,
    )
    return code
