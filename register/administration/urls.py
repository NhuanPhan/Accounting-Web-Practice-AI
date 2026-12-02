from django.urls import path

from . import views

urlpatterns = [
    path("users/", views.users, name="platform-users"),
    path("users/<int:user_id>/", views.user_detail, name="platform-user"),
    path("users/<int:user_id>/update/", views.update_user, name="platform-user-update"),
    path("companies/<int:company_id>/", views.company_detail, name="platform-company"),
    path("companies/<int:company_id>/update/", views.update_company, name="platform-company-update"),
    path("companies/<int:company_id>/remove/", views.remove_archived_company, name="platform-company-remove"),
    path("audit/", views.audit, name="platform-audit"),
]
