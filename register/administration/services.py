from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext, gettext_noop

from ..models import Company, Membership, PlatformAccess, PlatformAuditEvent
from .access import platform_role, require_platform_role

User = get_user_model()
Role = PlatformAccess.Role
Action = PlatformAuditEvent.Action


class AccountChangeError(ValueError):
    pass


def audit_account_change(actor, target, action, *, before="", after="", reason="", company=None):
    PlatformAuditEvent.objects.create(actor=actor, target=target, action=action, company=company,
                                      actor_name=actor.username if actor else "", target_name=target.username,
                                      before=before, after=after, reason=reason)


def locked_users(*user_ids):
    users = User.objects.select_for_update().filter(pk__in=user_ids).order_by("pk")
    locked = {user.pk: user for user in users}
    if len(locked) != len(set(user_ids)):
        raise User.DoesNotExist
    return locked


def can_manage_status(actor, target):
    return (actor.pk != target.pk and platform_role(target) == Role.USER
            and not target.is_superuser and not target.is_staff)


def can_manage_company_account(actor_membership, target_membership):
    return (
        actor_membership.can_manage_people
        and actor_membership.company_id == target_membership.company_id
        and target_membership.role != Membership.Role.OWNER
        and (target_membership.role != Membership.Role.ADMIN or actor_membership.can_manage)
        and can_manage_status(actor_membership.user, target_membership.user)
    )


def has_other_active_owner(membership):
    return Membership.objects.filter(
        company_id=membership.company_id, role=Membership.Role.OWNER, user__is_active=True,
    ).exclude(pk=membership.pk).exists()


@transaction.atomic
def change_role(actor_id, target_id, new_role):
    users = locked_users(actor_id, target_id)
    actor, target = users[actor_id], users[target_id]
    require_platform_role(actor, owner_only=True)
    access, _ = PlatformAccess.objects.get_or_create(user=target)
    previous = access.role
    if previous == Role.OWNER:
        raise PermissionDenied(gettext("The system owner's role is protected."))
    if new_role not in {Role.USER, Role.ADMIN}:
        raise PermissionDenied
    if new_role == Role.ADMIN and not target.is_active:
        raise AccountChangeError(gettext_noop("Unlock this account before granting admin access."))
    if new_role == Role.ADMIN and not hasattr(target, "membership") and hasattr(target, "join_request"):
        raise AccountChangeError(gettext("A join applicant must be approved before receiving admin access."))
    if previous == new_role:
        return
    access.role = new_role
    access.save(update_fields=["role"])
    action = Action.GRANT_ADMIN if new_role == Role.ADMIN else Action.REVOKE_ADMIN
    membership = getattr(target, "membership", None)
    audit_account_change(actor, target, action, before=previous, after=new_role,
                         company=membership.company if membership else None)


@transaction.atomic
def change_status(actor_id, target_id, active, reason, *, company_id=None):
    users = locked_users(actor_id, target_id)
    actor, target = users[actor_id], users[target_id]
    membership = getattr(target, "membership", None)
    company = None
    if company_id is None:
        require_platform_role(actor)
        allowed = can_manage_status(actor, target)
    else:
        actor_membership = getattr(actor, "membership", None)
        allowed = (
            actor.is_active and actor_membership and membership and membership.company_id == company_id
            and can_manage_company_account(actor_membership, membership)
        )
    if not allowed:
        raise PermissionDenied(gettext("You cannot lock or unlock this account."))
    if membership:
        company = Company.objects.select_for_update().get(pk=membership.company_id)
        if company.archived_at:
            raise AccountChangeError(gettext_noop("Restore this company before changing the account status."))
    if target.is_active == active:
        return
    if (not active and membership and membership.role == Membership.Role.OWNER
            and not has_other_active_owner(membership)):
        raise AccountChangeError(gettext_noop("Transfer company ownership before locking its last active owner."))
    target.is_active = active
    target.save(update_fields=["is_active"])
    if not active:
        access, _ = PlatformAccess.objects.get_or_create(user=target)
        access.session_version += 1
        access.save(update_fields=["session_version"])
    action = Action.UNLOCK if active else Action.LOCK
    audit_account_change(actor, target, action, before="locked" if active else "active",
                         after="active" if active else "locked", reason=reason,
                         company=company)


@transaction.atomic
def transfer_company_owner(actor_id, target_id, successor_id):
    users = locked_users(actor_id, target_id, successor_id)
    actor, target, successor = users[actor_id], users[target_id], users[successor_id]
    require_platform_role(actor, owner_only=True)
    current = getattr(target, "membership", None)
    replacement = getattr(successor, "membership", None)
    if (not current or current.role != Membership.Role.OWNER or not replacement
            or replacement.company_id != current.company_id or replacement.pk == current.pk
            or not successor.is_active):
        raise AccountChangeError(gettext_noop("Choose an active member of the same company."))
    Company.objects.select_for_update().get(pk=current.company_id)
    replacement.role = Membership.Role.OWNER
    replacement.save(update_fields=["role"])
    current.role = Membership.Role.PROCESSOR
    current.save(update_fields=["role"])
    audit_account_change(actor, target, Action.TRANSFER, before=target.username, after=successor.username,
                         company=current.company)


@transaction.atomic
def set_member_limit(actor_id, company_id, limit):
    actor = locked_users(actor_id)[actor_id]
    require_platform_role(actor, owner_only=True)
    company = Company.objects.select_for_update().get(pk=company_id)
    if limit == company.max_members:
        return False
    previous = company.max_members
    company.max_members = limit
    company.save(update_fields=["max_members"])
    PlatformAuditEvent.objects.create(
        actor=actor, actor_name=actor.username, company=company, target_name=company.name,
        action=Action.MEMBER_LIMIT, before=str(previous), after=str(limit),
    )
    return True


@transaction.atomic
def change_company_status(actor_id, company_id, *, archive, reason):
    actor = User.objects.select_for_update().get(pk=actor_id)
    require_platform_role(actor, owner_only=True)
    company = Company.objects.select_for_update().get(pk=company_id)
    if archive and Membership.objects.filter(company=company, user=actor).exists():
        raise PermissionDenied(gettext("You cannot archive a company you belong to."))
    if bool(company.archived_at) == archive:
        return
    if not archive:
        members = Membership.objects.filter(company=company)
        if not members.filter(role=Membership.Role.OWNER).exists():
            raise AccountChangeError(gettext_noop("Assign a company owner before restoring this workspace."))
        member_count = members.count()
        if member_count > company.max_members:
            raise AccountChangeError(gettext(
                "Increase the member limit from %(limit)s to at least %(required)s before restoring this company."
            ) % {"limit": company.max_members, "required": member_count})

    company.archived_at = timezone.now() if archive else None
    company.save(update_fields=["archived_at"])
    if not archive:
        # Sessions from before archiving must stay expired after access is restored.
        missing_access = Membership.objects.filter(company=company, user__platformaccess__isnull=True)
        PlatformAccess.objects.bulk_create(
            [PlatformAccess(user_id=user_id) for user_id in missing_access.values_list("user_id", flat=True)],
            ignore_conflicts=True,
        )
        PlatformAccess.objects.filter(user__membership__company=company, role=Role.USER).update(
            session_version=F("session_version") + 1,
        )
    PlatformAuditEvent.objects.create(
        actor=actor, actor_name=actor.username, company=company, target_name=company.name,
        action=Action.ARCHIVE_COMPANY if archive else Action.RESTORE_COMPANY,
        before="active" if archive else "archived", after="archived" if archive else "active", reason=reason,
    )
