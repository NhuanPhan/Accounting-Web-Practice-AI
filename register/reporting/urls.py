from django.urls import path

from ..documents.cleanup import delete_record

from . import period_views, views

urlpatterns = [
    path("reports/invoices/", period_views.invoice_period, name="invoice-period"),
    path("history/", views.processing_history, name="history"),
    path("history/exports/<int:export_id>/", views.download_export, name="download-export"),
    path("history/exports/<int:record_id>/delete/", delete_record, {"kind": "export"}, name="delete-export"),
    path("export/", views.export_register, name="export"),
]
