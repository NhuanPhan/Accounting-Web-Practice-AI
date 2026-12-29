from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from ..administration.access import platform_role
from ..administration.services import (
    AccountChangeError, audit_account_change, can_manage_status, locked_users,
)
from ..models import Company, CompanyJoinRequest, Membership, PlatformAccess, PlatformAuditEvent, company_registration_key
from .registration import registration_company


def pending_company_requests(company):
    return company.join_requests.filter(status=CompanyJoinRequest.Status.PENDING)


def is_company_manager(actor, company_id, *, owner_only=False):
    membership = Membership.objects.filter(user=actor, company_id=company_id, disabled_at__isnull=True).first()
    if not actor.is_active or not membership:
        return False
    return membership.role == Membership.Role.OWNER if owner_only else membership.can_manage_people


def can_grant_company_role(actor, company_id):
    return actor.is_active and (
        platform_role(actor) == PlatformAccess.Role.OWNER or is_company_manager(actor, company_id, owner_only=True)
    )


@transaction.atomic
def rename_company(actor_id, company_id, name):
    actor = locked_users(actor_id)[actor_id]
    if not is_company_manager(actor, company_id, owner_only=True):
        raise PermissionDenied
    company = Company.objects.select_for_update().get(pk=company_id)
    if company.archived_at:
        raise AccountChangeError(gettext("Restore this company before changing its name."))
    if company.name == name:
        return False
    try:
        duplicate = registration_company(name, exclude_id=company_id)
    except ValidationError:
        duplicate = True
    if duplicate:
        raise AccountChangeError(gettext("This company name is already in use."))
    previous = company.name
    company.name = name
    company.registration_key = company_registration_key(name)
    company.save(update_fields=["name", "registration_key"])
    PlatformAuditEvent.objects.create(
        actor=actor, actor_name=actor.username, company=company, target_name=name,
        action=PlatformAuditEvent.Action.RENAME_COMPANY, before=previous, after=name,
    )
    return True


@transaction.atomic
def set_invoice_approval_mode(actor_id, company_id, mode):
    actor = locked_users(actor_id)[actor_id]
    if not is_company_manager(actor, company_id, owner_only=True):
        raise PermissionDenied
    company = Company.objects.select_for_update().get(pk=company_id)
    if company.archived_at or mode not in Company.ApprovalMode.values:
        raise PermissionDenied
    if company.approval_mode == mode:
        return
    previous = company.approval_mode
    company.approval_mode = mode
    company.save(update_fields=["approval_mode"])
    PlatformAuditEvent.objects.create(
        actor=actor, actor_name=actor.username, company=company, target_name=company.name,
        action=PlatformAuditEvent.Action.INVOICE_POLICY, before=previous, after=mode,
    )


@transaction.atomic
def set_tax_identifier(actor_id, company_id, tax_identifier):
    actor = locked_users(actor_id)[actor_id]
    if not is_company_manager(actor, company_id, owner_only=True):
        raise PermissionDenied
    company = Company.objects.select_for_update().get(pk=company_id)
    if company.archived_at:
        raise PermissionDenied
    if company.tax_identifier == tax_identifier:
        return
    previous = company.tax_identifier
    company.tax_identifier = tax_identifier
    company.save(update_fields=["tax_identifier"])
    PlatformAuditEvent.objects.create(
        actor=actor, actor_name=actor.username, company=company, target_name=company.name,
        action=PlatformAuditEvent.Action.TAX_IDENTIFIER, before=f"••••{previous[-4:]}" if previous else "",
        after=f"••••{tax_identifier[-4:]}" if tax_identifier else "",
    )


@transaction.atomic
def set_company_role(actor_id, target_id, new_role, *, company_id=None):
    users = locked_users(actor_id, target_id)
    actor, target = users[actor_id], users[target_id]
    matches = Membership.objects.filter(user=target)
    if company_id is None:
        candidates = list(matches[:2])
        membership = candidates[0] if len(candidates) == 1 else None
    else:
        membership = matches.filter(company_id=company_id).first()
    if (not membership or not can_grant_company_role(actor, membership.company_id)
            or not can_manage_status(actor, target) or membership.role == Membership.Role.OWNER
            or new_role not in {Membership.Role.ADMIN, Membership.Role.PROCESSOR, Membership.Role.VIEWER}):
        raise PermissionDenied
    company = Company.objects.select_for_update().get(pk=membership.company_id)
    if company.archived_at:
        raise AccountChangeError(gettext("Restore this company before updating member roles."))
    if membership.role == new_role:
        return
    before = membership.role
    membership.role = new_role
    membership.save(update_fields=["role"])
    audit_account_change(actor, target, PlatformAuditEvent.Action.COMPANY_ROLE,
                         before=before, after=new_role, company=company)


@transaction.atomic
def decide_join_request(actor_id, company_id, request_id, *, approve):
    join_request = CompanyJoinRequest.objects.get(pk=request_id, company_id=company_id)
    users = locked_users(actor_id, join_request.user_id)
    actor, target = users[actor_id], users[join_request.user_id]
    if not is_company_manager(actor, company_id, owner_only=True):
        raise PermissionDenied
    company = Company.objects.select_for_update().get(pk=company_id)
    join_request = CompanyJoinRequest.objects.select_for_update().get(pk=request_id, company=company)
    if company.archived_at:
        raise AccountChangeError(gettext("Restore this company before reviewing join requests."))
    if join_request.status != CompanyJoinRequest.Status.PENDING:
        raise AccountChangeError(gettext("This join request has already been reviewed."))
    if approve:
        if (not can_manage_status(actor, target) or not target.is_active
                or Membership.objects.filter(user=target, company=company).exists()):
            raise AccountChangeError(gettext("This account cannot join the company."))
        if Membership.objects.filter(company=company).count() >= company.max_members:
            raise AccountChangeError(gettext("The company has reached its member limit. Ask the system owner to increase it."))
        if join_request.requested_role not in {Membership.Role.PROCESSOR, Membership.Role.VIEWER}:
            raise AccountChangeError(gettext("This account cannot join the company."))
        Membership.objects.create(company=company, user=target, role=join_request.requested_role)
        status = CompanyJoinRequest.Status.APPROVED
        action = PlatformAuditEvent.Action.APPROVE_JOIN
    else:
        status = CompanyJoinRequest.Status.DECLINED
        action = PlatformAuditEvent.Action.DECLINE_JOIN
    join_request.status = status
    join_request.reviewer = actor
    join_request.reviewed_at = timezone.now()
    join_request.save(update_fields=["status", "reviewer", "reviewed_at"])
    audit_account_change(actor, target, action, after=status, company=company)
