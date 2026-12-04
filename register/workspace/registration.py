from hashlib import sha256

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext
from django.views.decorators.debug import sensitive_variables

from ..models import Company, CompanyCreationCode, Invitation, Membership, company_registration_key


def hash_code(code):
    return sha256(code.encode("utf-8")).hexdigest()


@sensitive_variables("code")
def available_invitations(code, now):
    return Invitation.objects.filter(
        code_hash=hash_code(code), used_at__isnull=True, expires_at__gt=now,
        role__in=(Membership.Role.PROCESSOR, Membership.Role.VIEWER), company__archived_at__isnull=True,
    )


@sensitive_variables("code")
def claim_invitation(code):
    now = timezone.now()
    available = available_invitations(code, now)
    invitation = available.first()
    if invitation is None:
        return None
    company = Company.objects.select_for_update().filter(pk=invitation.company_id, archived_at__isnull=True).first()
    if company is None or not available.filter(pk=invitation.pk).update(used_at=now):
        return None
    return company, invitation.role


@sensitive_variables("code")
def claim_company_code(code, company_name, username):
    now = timezone.now()
    available = CompanyCreationCode.objects.filter(
        code_hash=hash_code(code), used_at__isnull=True, expires_at__gt=now,
    )
    code_record = available.select_for_update().first()
    if not code_record:
        return None
    application = code_record.creation_request
    if application and (application.company_key != company_registration_key(company_name)
                        or application.username != username):
        return None
    if not available.filter(pk=code_record.pk).update(used_at=now):
        return None
    return code_record


def registration_company(name, *, exclude_id=None):
    companies = Company.objects.exclude(pk=exclude_id) if exclude_id is not None else Company.objects.all()
    exact = companies.filter(name=name).first()
    if exact:
        return exact
    key = company_registration_key(name)
    registered = companies.filter(registration_key=key).first()
    if registered:
        return registered
    legacy = companies.filter(registration_key__isnull=True).only("id", "name", "archived_at")
    matches = [company for company in legacy.iterator() if company_registration_key(company.name) == key]
    if len(matches) > 1:
        raise ValidationError(gettext("More than one company uses this name. Ask for an invitation code."))
    return matches[0] if matches else None
