from django.contrib import admin
from django.urls import include, path

handler403 = "register.workspace.views.permission_denied"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("system/", include("register.administration.urls")),
    path("", include("register.workspace.urls")),
    path("", include("register.documents.urls")),
    path("batches/", include("register.batches.urls")),
    path("", include("register.reporting.urls")),
    path("reconcile/", include("register.reconciliation.urls")),
    path("trade/", include("register.trade.urls")),
    path("ledger/", include("register.ledger.urls")),
]
