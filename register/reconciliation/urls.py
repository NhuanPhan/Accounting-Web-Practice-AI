from django.urls import path

from . import views

urlpatterns = [
    path("", views.reconcile_register, name="reconcile"),
    path("template/", views.download_reconciliation_template, name="reconcile-template"),
]
