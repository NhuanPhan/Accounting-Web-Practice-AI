from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="trade-home"),
    path("export/", views.export, name="trade-export"),
    path("catalog/<slug:catalog_type>/", views.catalog, name="trade-catalog"),
    path("catalog/<slug:catalog_type>/<int:record_id>/", views.catalog, name="trade-catalog-edit"),
    path("create/<slug:kind>/", views.create, name="trade-create"),
    path("<uuid:transaction_id>/", views.detail, name="trade-detail"),
    path("<uuid:transaction_id>/status/", views.transition, name="trade-transition"),
]
