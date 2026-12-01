from django.urls import path

from ..documents.cleanup import delete_record

from . import views

urlpatterns = [
    path("import/", views.import_batch, name="import-batch"),
    path("invoice-template/", views.download_invoice_template, name="invoice-template"),
    path("<uuid:batch_id>/", views.batch_result, name="batch"),
    path("<uuid:batch_id>/calculations/", views.batch_result, {"calculation_only": True}, name="batch-calculations"),
    path("<uuid:batch_id>/export/", views.export_batch, name="batch-export"),
    path("<uuid:record_id>/delete/", delete_record, {"kind": "batch"}, name="delete-batch"),
]
