from django.urls import path

from . import api_views

app_name = "recommendations_api"

urlpatterns = [
    path("", api_views.RecommendationList.as_view(), name="list"),
    path("products/", api_views.ProductList.as_view(), name="products"),
    path("<int:pk>/", api_views.RecommendationDetail.as_view(), name="detail"),
    path("<int:pk>/vote/", api_views.RecommendationVoteDetail.as_view(), name="vote"),
]
