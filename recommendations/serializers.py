from rest_framework import serializers

from product_catalog.models import Product

from .models import Recommendation


class RecommendationProductSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="product_name")

    class Meta:
        model = Product
        fields = ("id", "name", "brand", "category", "nutrition_grade", "environmental_grade", "nova_group")


class RecommendationSerializer(serializers.ModelSerializer):
    source_product = RecommendationProductSerializer(read_only=True)
    replacement_product = RecommendationProductSerializer(read_only=True)
    agree_count = serializers.IntegerField(read_only=True)
    neutral_count = serializers.IntegerField(read_only=True)
    disagree_count = serializers.IntegerField(read_only=True)
    score = serializers.IntegerField(read_only=True)
    viewer_vote = serializers.IntegerField(read_only=True, allow_null=True)
    is_owner = serializers.SerializerMethodField()
    can_vote = serializers.SerializerMethodField()

    class Meta:
        model = Recommendation
        fields = (
            "id", "source_product", "replacement_product", "reason", "agree_count", "neutral_count",
            "disagree_count", "score", "viewer_vote", "is_owner", "can_vote", "created_at", "updated_at",
        )

    def get_is_owner(self, item):
        return item.author_id == self.context["user"].pk

    def get_can_vote(self, item):
        return self.context["user"].is_authenticated and not self.get_is_owner(item)
