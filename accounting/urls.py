from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path
from django.views.i18n import set_language

from register import accounts, views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("sign-up/", accounts.sign_up, name="sign-up"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("profile/", accounts.profile, name="profile"),
    path("utilities/", views.utilities, name="utilities"),
    path("language/", set_language, name="set_language"),
    path("samples/example-invoice.xml", views.download_invoice_example, name="invoice-example"),
    path("settings/calculations/", accounts.calculation_settings, name="calculation-settings"),
    path("people/", accounts.people, name="people"),
    path("people/<int:member_id>/role/", accounts.change_role, name="change-role"),
    path("", views.dashboard, name="register"),
    path("documents/", views.dashboard, {"documents_only": True}, name="documents"),
    path("imports/", views.import_documents, name="import"),
    path("batches/import/", views.import_batch, name="import-batch"),
    path("batches/<uuid:batch_id>/", views.batch_result, name="batch"),
    path("batches/<uuid:batch_id>/calculations/", views.batch_result, {"calculation_only": True}, name="batch-calculations"),
    path("batches/<uuid:batch_id>/export/", views.export_batch, name="batch-export"),
    path("batches/<uuid:batch_id>/documents/<uuid:document_id>/", views.review_document, name="batch-review"),
    path("batches/invoice-template/", views.download_invoice_template, name="invoice-template"),
    path("history/", views.processing_history, name="history"),
    path("history/exports/<int:export_id>/", views.download_export, name="download-export"),
    path("documents/<uuid:document_id>/", views.review_document, name="review"),
    path("documents/<uuid:document_id>/original/", views.download_original, name="original"),
    path("export/", views.export_register, name="export"),
    path("reconcile/", views.reconcile_register, name="reconcile"),
    path("reconcile/template/", views.download_reconciliation_template, name="reconcile-template"),
]
