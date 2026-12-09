from django.urls import path

from . import api_views

app_name = "preferences_api"

urlpatterns = [
    path("", api_views.preference_list, name="preference-list"),
    path("<int:pk>/", api_views.preference_detail, name="preference-detail"),
    path("draft/", api_views.preference_draft, name="preference-draft"),
    path("preview/", api_views.preference_preview, name="preference-preview"),
    path("preview/combined/", api_views.preference_combined_preview, name="preference-combined-preview"),
    path("decisions/", api_views.decision_list, name="decision-list"),
    path("decisions/<int:pk>/", api_views.decision_detail, name="decision-detail"),
    path("decisions/history/", api_views.decision_history, name="decision-history"),
    path("decisions/export/", api_views.decision_export, name="decision-export"),
    path("decisions/options/", api_views.decision_options, name="decision-options"),
    path("decisions/bulk-delete/", api_views.decision_bulk_delete, name="decision-bulk-delete"),
]
