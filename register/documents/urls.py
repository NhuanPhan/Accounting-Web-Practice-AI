from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="register"),
    path("documents/", views.dashboard, {"documents_only": True}, name="documents"),
    path("documents/<uuid:document_id>/", views.review_document, name="review"),
    path("documents/<uuid:document_id>/original/", views.download_original, name="original"),
    path("batches/<uuid:batch_id>/documents/<uuid:document_id>/", views.review_document, name="batch-review"),
    path("imports/", views.import_documents, name="import"),
    path("samples/example-invoice.xml", views.download_invoice_example, name="invoice-example"),
]
