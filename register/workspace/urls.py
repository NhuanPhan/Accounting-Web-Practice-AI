from django.contrib.auth import views as auth_views
from django.urls import path
from django.views.i18n import set_language

from ..administration.login import SmartLedgerLoginView
from . import activity, notifications, signup, views

urlpatterns = [
    path("login/", SmartLedgerLoginView.as_view(), name="login"),
    path("sign-up/", signup.sign_up, name="sign-up"),
    path("sign-up/company/", signup.check_company, name="signup-company"),
    path("sign-up/invitation/", signup.check_invitation, name="signup-invitation"),
    path("sign-up/username/", signup.check_username, name="signup-username"),
    path("join-status/", signup.join_status, name="join-status"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("workspaces/", views.workspace_chooser, name="workspace-chooser"),
    path("profile/", views.profile, name="profile"),
    path("settings/password/", views.change_password, name="change-password"),
    path("utilities/", views.utilities, name="utilities"),
    path("utilities/theme/", views.set_theme, name="set-theme"),
    path("language/", set_language, name="set_language"),
    path("settings/calculations/", views.calculation_settings, name="calculation-settings"),
    path("settings/invoice-approval/", views.invoice_approval_settings, name="invoice-approval-settings"),
    path("settings/tax-identifier/", views.company_tax_settings, name="company-tax-settings"),
    path("people/", views.people, name="people"),
    path("people/activity/", activity.company_activity, name="company-activity"),
    path("people/alerts/", views.company_alerts, name="company-alerts"),
    path("people/notifications/", notifications.notifications, name="company-notifications"),
    path("people/notifications/read-all/", notifications.read_all_notifications, name="company-notifications-read-all"),
    path("people/notifications/<int:object_id>/read/", notifications.read_notification, name="company-notification-read"),
    path("people/company-name/", views.update_company_name, name="update-company-name"),
    path("people/<int:member_id>/role/", views.change_role, name="change-role"),
    path("people/<int:member_id>/status/", views.company_member_status, name="company-member-status"),
    path("people/requests/", views.join_requests, name="company-join-requests"),
    path("people/requests/<int:request_id>/", views.review_join_request, name="review-join-request"),
]
