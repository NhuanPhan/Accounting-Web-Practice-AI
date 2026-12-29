from itertools import chain

from django.contrib.auth.decorators import login_required
from django.db.models import Exists, OuterRef
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ..models import CompanyCreationRequest, CompanyJoinRequest, Membership, PlatformNotificationRead
from ..workspace.membership import pending_company_requests
from .access import SYSTEM_MANAGERS, platform_role, require_platform_role
from .provisioning import pending_company_code_requests

NOTIFICATION_LIMIT = 6


def actionable_join_requests():
    existing = Membership.objects.filter(user_id=OuterRef("user_id"), company_id=OuterRef("company_id"))
    return CompanyJoinRequest.objects.filter(
        status=CompanyJoinRequest.Status.PENDING, user__is_active=True,
        company__isnull=False, company__archived_at__isnull=True,
    ).filter(~Exists(existing))


def pending_join_request_count(company=None):
    return (pending_company_requests(company) if company else actionable_join_requests()).count()


def unread_requests(user, *, company=None):
    codes = (CompanyCreationRequest.objects.none() if company else
             pending_company_code_requests().exclude(notification_reads__user=user))
    joins = actionable_join_requests().exclude(notification_reads__user=user)
    if company:
        joins = joins.filter(company=company)
    return codes, joins


def notification_preview(requests, fields, *, include_items):
    if not include_items:
        return (), requests.count()
    preview = list(requests.values(*fields)[:NOTIFICATION_LIMIT + 1])
    if len(preview) <= NOTIFICATION_LIMIT:
        return preview, len(preview)
    return preview[:NOTIFICATION_LIMIT], requests.count()


def notification_snapshot(user, *, include_items, company=None):
    codes, joins = unread_requests(user, company=company)
    codes, code_count = notification_preview(codes, ("id", "company_name", "created_at"), include_items=include_items)
    joins, join_count = notification_preview(
        joins, ("id", "user__username", "company__name", "created_at"), include_items=include_items,
    )
    counts = {"codes": code_count, "joins": join_count, "total": code_count + join_count}
    snapshot = {"counts": counts, "scope": "company" if company else "system"}
    if include_items:
        items = chain(
            ({"kind": "company-code", "id": row["id"], "title": row["company_name"],
              "created_at": row["created_at"]} for row in codes),
            ({"kind": "join", "id": row["id"], "title": row["company__name"],
              "username": row["user__username"], "created_at": row["created_at"]} for row in joins),
        )
        snapshot["items"] = sorted(items, key=lambda item: item["created_at"], reverse=True)[:NOTIFICATION_LIMIT]
    return snapshot


def notification_response(request, *, include_items, company=None):
    snapshot = notification_snapshot(request.user, include_items=include_items, company=company)
    response = {"counts": snapshot["counts"], "pending_joins": pending_join_request_count(company)}
    if company is None:
        response["pending_codes"] = pending_company_code_requests().count()
    elif platform_role(request.user) in SYSTEM_MANAGERS:
        response["system_counts"] = notification_snapshot(request.user, include_items=False)["counts"]
    if include_items:
        response["panel"] = render_to_string(
            "register/administration/notification_panel.html", {"notifications": snapshot}, request=request,
        )
    return JsonResponse(response)


@login_required
@require_GET
@never_cache
def notifications(request):
    require_platform_role(request.user)
    return notification_response(request, include_items=request.GET.get("panel") == "1")


@login_required
@require_POST
@never_cache
def read_notification(request, kind, object_id):
    require_platform_role(request.user)
    if kind == "company-code":
        application = get_object_or_404(CompanyCreationRequest, pk=object_id)
        PlatformNotificationRead.objects.get_or_create(user=request.user, creation_request=application)
        return redirect("platform-company-code-request", request_id=application.pk)
    if kind == "join":
        application = get_object_or_404(CompanyJoinRequest, pk=object_id)
        PlatformNotificationRead.objects.get_or_create(user=request.user, join_request=application)
        query = ({"application": application.pk}
                 if CompanyJoinRequest.objects.filter(user_id=application.user_id).exclude(pk=application.pk).exists()
                 else None)
        return redirect(reverse("platform-user", kwargs={"user_id": application.user_id}, query=query))
    raise Http404


def mark_all_notifications_read(user, *, company=None):
    codes, joins = unread_requests(user, company=company)
    user_id = user.pk
    receipts = [
        PlatformNotificationRead(user_id=user_id, creation_request_id=pk)
        for pk in codes.values_list("pk", flat=True)
    ]
    receipts.extend(
        PlatformNotificationRead(user_id=user_id, join_request_id=pk)
        for pk in joins.values_list("pk", flat=True)
    )
    PlatformNotificationRead.objects.bulk_create(receipts, ignore_conflicts=True)


@login_required
@require_POST
@never_cache
def read_all_notifications(request):
    require_platform_role(request.user)
    mark_all_notifications_read(request.user)
    if request.headers.get("Accept") == "application/json":
        return notification_response(request, include_items=True)
    return redirect("platform-users")
