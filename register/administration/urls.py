from django.urls import path

from . import views

urlpatterns = [
    path("users/", views.users, name="platform-users"),
    path("users/<int:user_id>/", views.user_detail, name="platform-user"),
    path("users/<int:user_id>/update/", views.update_user, name="platform-user-update"),
    path("audit/", views.audit, name="platform-audit"),
]
