from django.contrib.auth import views as auth_views
from django.urls import path
from django.views.i18n import set_language

from ..administration.login import SmartLedgerLoginView
from . import views

urlpatterns = [
    path("login/", SmartLedgerLoginView.as_view(), name="login"),
    path("sign-up/", views.sign_up, name="sign-up"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("profile/", views.profile, name="profile"),
    path("settings/password/", views.change_password, name="change-password"),
    path("utilities/", views.utilities, name="utilities"),
    path("utilities/theme/", views.set_theme, name="set-theme"),
    path("language/", set_language, name="set_language"),
    path("settings/calculations/", views.calculation_settings, name="calculation-settings"),
    path("people/", views.people, name="people"),
    path("people/<int:member_id>/role/", views.change_role, name="change-role"),
]
