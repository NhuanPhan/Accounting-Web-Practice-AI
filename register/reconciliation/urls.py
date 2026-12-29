from django.urls import path

from . import views

urlpatterns = [
    path("", views.reconcile_register, name="reconcile"),
    path("template/", views.download_reconciliation_template, name="reconcile-template"),
    path("history/", views.reconciliation_history, name="reconcile-history"),
    path("history/<uuid:run_id>/", views.reconciliation_result, name="reconcile-result"),
    path("history/<uuid:run_id>/exceptions/<int:position>/", views.reconciliation_follow_up, name="reconcile-follow-up"),
]
