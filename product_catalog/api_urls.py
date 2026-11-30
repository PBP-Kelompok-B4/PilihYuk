"""Mobile JSON routes backed by the same catalog rules as the web views."""
from django.urls import path

from . import views
from .api_views import endpoint, csrf

urlpatterns = [
    path("csrf/", csrf),
    path("", endpoint(views.product_list, ["GET"])),
    path("filters/", endpoint(views.product_filter_options, ["GET"])),
    path("lookup/", endpoint(views.product_lookup, ["GET", "POST"])),
    path("manual/", endpoint(views.product_add_manual, ["GET", "POST"])),
    path("history/", endpoint(views.product_history, ["GET"])),
    path("<int:pk>/", endpoint(views.product_detail, ["GET"])),
    path("<int:pk>/edit/", endpoint(views.product_edit, ["GET", "POST"])),
    path("<int:pk>/delete/", endpoint(views.product_delete, ["POST"])),
]
