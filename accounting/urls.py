from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from register import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", views.dashboard, name="register"),
    path("imports/", views.import_documents, name="import"),
    path("documents/<uuid:document_id>/", views.review_document, name="review"),
    path("documents/<uuid:document_id>/original/", views.download_original, name="original"),
    path("export/", views.export_register, name="export"),
    path("reconcile/", views.reconcile_register, name="reconcile"),
    path("reconcile/template/", views.download_reconciliation_template, name="reconcile-template"),
]
