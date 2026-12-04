from django.urls import path

from . import notifications, views

urlpatterns = [
    path("users/", views.users, name="platform-users"),
    path("users/<int:user_id>/", views.user_detail, name="platform-user"),
    path("users/<int:user_id>/update/", views.update_user, name="platform-user-update"),
    path("companies/<int:company_id>/", views.company_detail, name="platform-company"),
    path("companies/<int:company_id>/update/", views.update_company, name="platform-company-update"),
    path("companies/<int:company_id>/member-limit/", views.update_member_limit, name="platform-company-member-limit"),
    path("companies/<int:company_id>/activity/", views.company_activity, name="platform-company-activity"),
    path("company-codes/", views.company_creation_codes, name="platform-company-codes"),
    path("company-codes/<int:request_id>/", views.company_code_request, name="platform-company-code-request"),
    path("notifications/", notifications.notifications, name="platform-notifications"),
    path("notifications/read-all/", notifications.read_all_notifications, name="platform-notifications-read-all"),
    path("notifications/<str:kind>/<int:object_id>/read/", notifications.read_notification, name="platform-notification-read"),
    path("companies/<int:company_id>/remove/", views.remove_archived_company, name="platform-company-remove"),
    path("audit/", views.audit, name="platform-audit"),
]
