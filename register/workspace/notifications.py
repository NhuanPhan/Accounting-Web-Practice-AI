from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ..administration.notifications import mark_all_notifications_read, notification_response
from ..models import PlatformNotificationRead
from .access import company_for


@login_required
@require_GET
@never_cache
def notifications(request):
    company = company_for(request, people=True)
    return notification_response(request, include_items=request.GET.get("panel") == "1", company=company)


@login_required
@require_POST
@never_cache
def read_notification(request, object_id):
    company = company_for(request, people=True)
    application = get_object_or_404(company.join_requests, pk=object_id)
    PlatformNotificationRead.objects.get_or_create(user=request.user, join_request=application)
    return redirect(reverse("company-join-requests", query={"request": application.pk}))


@login_required
@require_POST
@never_cache
def read_all_notifications(request):
    company = company_for(request, people=True)
    mark_all_notifications_read(request.user, company=company)
    if request.headers.get("Accept") == "application/json":
        return notification_response(request, include_items=True, company=company)
    return redirect("people")
