from django.urls import path

from . import views

urlpatterns = [
    path("history/", views.processing_history, name="history"),
    path("history/exports/<int:export_id>/", views.download_export, name="download-export"),
    path("export/", views.export_register, name="export"),
]
