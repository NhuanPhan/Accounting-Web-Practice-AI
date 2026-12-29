from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="ledger"),
    path("settings/", views.settings, name="ledger-settings"),
    path("draft/", views.draft, name="ledger-draft"),
    path("entries/<int:entry_id>/", views.entry_detail, name="ledger-entry"),
    path("entries/<int:entry_id>/post/", views.post, name="ledger-post"),
    path("entries/<int:entry_id>/cancel/", views.cancel, name="ledger-cancel"),
    path("entries/<int:entry_id>/reverse/", views.reverse, name="ledger-reverse"),
    path("periods/<int:period_id>/close/", views.close_period, name="ledger-close-period"),
    path("periods/<int:period_id>/", views.period_report, name="ledger-period"),
    path("periods/<int:period_id>/accounts/<int:account_id>/", views.account_report, name="ledger-account"),
]
