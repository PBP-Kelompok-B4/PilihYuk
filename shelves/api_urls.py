from django.urls import path

from shelves import api_views

app_name = "shelves_api"

urlpatterns = [
    path("", api_views.shelf_list, name="list"),
    path("mine/", api_views.shelf_mine, name="mine"),
    path("<int:pk>/", api_views.shelf_detail, name="detail"),
    path("<int:pk>/candidates/", api_views.shelf_candidates, name="candidates"),
    path("<int:pk>/products/", api_views.shelf_item_add, name="item_add"),
    path("<int:pk>/products/order/", api_views.shelf_item_order, name="item_order"),
    path("<int:pk>/products/<int:product_id>/", api_views.shelf_item_remove, name="item_remove"),
    path("<int:pk>/duplicate/", api_views.shelf_duplicate, name="duplicate"),
    path("<int:pk>/save/", api_views.shelf_save, name="save"),
]
