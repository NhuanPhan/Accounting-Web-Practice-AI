from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, F, OuterRef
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
        company_id=membership.company_id, role=Membership.Role.OWNER, user__is_active=True, disabled_at__isnull=True,
    ).exclude(pk=membership.pk).exists()


def sole_membership(user):
    memberships = list(Membership.objects.filter(user=user).select_related("company")[:2])
    return memberships[0] if len(memberships) == 1 else None


def active_company_ownerships(user):
    return Membership.objects.filter(
        user=user, role=Membership.Role.OWNER, disabled_at__isnull=True, company__archived_at__isnull=True,
    )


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
    if new_role == Role.ADMIN and not Membership.objects.filter(user=target).exists() and target.join_requests.exists():
        raise AccountChangeError(gettext("A join applicant must be approved before receiving admin access."))
    if previous == new_role:
        return
    access.role = new_role
    access.save(update_fields=["role"])
    action = Action.GRANT_ADMIN if new_role == Role.ADMIN else Action.REVOKE_ADMIN
    membership = sole_membership(target)
    audit_account_change(actor, target, action, before=previous, after=new_role,
                         company=membership.company if membership else None)


@transaction.atomic
def change_status(actor_id, target_id, active, reason, *, company_id=None):
    users = locked_users(actor_id, target_id)
    actor, target = users[actor_id], users[target_id]
    action = Action.UNLOCK if active else Action.LOCK
    if company_id is not None:
        company = Company.objects.select_for_update().get(pk=company_id)
        members = Membership.objects.filter(company=company).select_related("user")
        actor_membership = members.filter(user=actor, disabled_at__isnull=True).first()
        membership = members.filter(user=target).first()
        if (not actor.is_active or not actor_membership or not membership
                or not can_manage_company_account(actor_membership, membership)):
            raise PermissionDenied(gettext("You cannot lock or unlock this account."))
        if company.archived_at:
            raise AccountChangeError(gettext_noop("Restore this company before changing the account status."))
        if (membership.disabled_at is None) == active:
            return
        membership.disabled_at = None if active else timezone.now()
        membership.save(update_fields=["disabled_at"])
        audit_account_change(actor, target, action, before="locked" if active else "active",
                             after="active" if active else "locked", reason=reason, company=company)
        return

    require_platform_role(actor)
    if not can_manage_status(actor, target):
        raise PermissionDenied(gettext("You cannot lock or unlock this account."))
    membership = sole_membership(target)
    target_company_ids = Membership.objects.filter(user=target).values("company_id")
    companies = list(Company.objects.select_for_update().filter(pk__in=target_company_ids).order_by("pk"))
    if companies and all(company.archived_at for company in companies):
        raise AccountChangeError(gettext_noop("Restore this company before changing the account status."))
    if target.is_active == active:
        return
    if not active and any(not has_other_active_owner(owner) for owner in active_company_ownerships(target)):
        raise AccountChangeError(gettext_noop("Transfer company ownership before locking its last active owner."))
    target.is_active = active
    target.save(update_fields=["is_active"])
    if not active:
        access, _ = PlatformAccess.objects.get_or_create(user=target)
        access.session_version += 1
        access.save(update_fields=["session_version"])
    audit_account_change(actor, target, action, before="locked" if active else "active",
                         after="active" if active else "locked", reason=reason,
                         company=membership.company if membership else None)


@transaction.atomic
def transfer_company_owner(actor_id, target_id, successor_id, *, company_id=None):
    users = locked_users(actor_id, target_id, successor_id)
    actor, target, successor = users[actor_id], users[target_id], users[successor_id]
    require_platform_role(actor, owner_only=True)
    current = (Membership.objects.filter(user=target, company_id=company_id).first()
               if company_id is not None else sole_membership(target))
    replacement = (Membership.objects.filter(user=successor, company_id=current.company_id,
                                              disabled_at__isnull=True).first() if current else None)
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
        # Revoke sessions that had no other usable workspace during the archive.
        other_workspace = Membership.objects.filter(
            user_id=OuterRef("user_id"), disabled_at__isnull=True, company__archived_at__isnull=True,
        ).exclude(company=company)
        exclusive = Membership.objects.filter(company=company).filter(~Exists(other_workspace))
        missing_access = exclusive.filter(user__platformaccess__isnull=True)
        PlatformAccess.objects.bulk_create(
            [PlatformAccess(user_id=user_id) for user_id in missing_access.values_list("user_id", flat=True)],
            ignore_conflicts=True,
        )
        PlatformAccess.objects.filter(user_id__in=exclusive.values("user_id"), role=Role.USER).update(
            session_version=F("session_version") + 1,
        )
    PlatformAuditEvent.objects.create(
        actor=actor, actor_name=actor.username, company=company, target_name=company.name,
        action=Action.ARCHIVE_COMPANY if archive else Action.RESTORE_COMPANY,
        before="active" if archive else "archived", after="archived" if archive else "active", reason=reason,
    )
