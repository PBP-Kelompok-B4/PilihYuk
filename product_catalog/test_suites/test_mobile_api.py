from django.test import TestCase

from product_catalog.models import Product


class MobileCatalogApiTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(product_name="Susu Uji", brand="Merek Uji", source="manual")

    def test_list_filter_detail_and_options(self):
        response = self.client.get("/api/v1/products/", {"brand": "Merek Uji"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["id"], self.product.pk)
        self.assertFalse(response.json()["results"][0]["can_edit"])
        self.assertEqual(self.client.get("/api/v1/products/filters/").json()["brand"], ["Merek Uji"])
        self.assertEqual(self.client.get(f"/api/v1/products/{self.product.pk}/").json()["product_name"], "Susu Uji")

    def test_private_routes_require_login(self):
        for path in ("history/", "lookup/", "manual/"):
            self.assertEqual(self.client.get("/api/v1/products/" + path).status_code, 401)

    def test_session_mutations_require_csrf_and_owner(self):
        from django.contrib.auth import get_user_model
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        owner = get_user_model().objects.create_user(username="owner")
        other = get_user_model().objects.create_user(username="other")
        client.force_login(owner)
        root = "/api/v1/products/"
        self.assertEqual(client.post(root + "manual/", {"product_name": "A"}).status_code, 403)
        token = client.get(root + "csrf/").json()["token"]
        fields = {"product_name": "A", "sodium_100g": "0", "csrfmiddlewaretoken": token}
        created = client.post(root + "manual/", fields)
        self.assertEqual(created.status_code, 201)
        detail = root + str(created.json()["id"]) + "/"
        self.assertTrue(client.get(detail).json()["can_delete"])
        self.assertEqual(client.get(root + "history/").json()["count"], 1)
        self.assertEqual(client.post(detail + "edit/", fields | {"product_name":"B"}).json()["product_name"], "B")
        client.force_login(other)
        csrf = {"csrfmiddlewaretoken": client.get(root + "csrf/").json()["token"]}
        self.assertEqual(client.post(detail + "delete/", csrf).status_code, 403)
        self.assertEqual(client.get(root + "history/").json()["count"], 0)
        client.force_login(owner)
        csrf = {"csrfmiddlewaretoken": client.get(root + "csrf/").json()["token"]}
        self.assertTrue(client.post(detail + "delete/", csrf).json()["deleted"])
        self.assertFalse(Product.objects.get(pk=created.json()["id"]).is_active)
