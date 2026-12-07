from rest_framework import serializers

from .models import Shelf
from .views import owner_name


class ShelfSerializer(serializers.ModelSerializer):
    owner = serializers.SerializerMethodField()
    item_count = serializers.IntegerField(read_only=True)
    save_count = serializers.IntegerField(read_only=True)
    images = serializers.SerializerMethodField()
    saved = serializers.SerializerMethodField()
    own = serializers.SerializerMethodField()

    class Meta:
        model = Shelf
        fields = ["id", "name", "store_context", "description", "is_private", "owner",
                  "item_count", "save_count", "created_at", "updated_at", "images", "saved", "own"]

    def get_saved(self, shelf):
        ids = self.context.get("saved_ids")
        return None if ids is None else shelf.pk in ids

    def get_own(self, shelf):
        return shelf.owner_id == self.context["user_id"] if "user_id" in self.context else None

    def get_images(self, shelf):
        return [item.product.image_url for item in shelf.items.all() if item.product.image_url][:3]

    def get_owner(self, shelf):
        return owner_name(shelf.owner)
