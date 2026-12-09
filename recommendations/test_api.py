from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.utils.dateparse import parse_datetime

from product_catalog.models import Product

from .models import Recommendation, RecommendationVote


class RecommendationApiTests(TestCase):
    url = "/api/v1/recommendations/"

    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user(username="owner@example.com")
        cls.voter = get_user_model().objects.create_user(username="voter")
        cls.source = Product.objects.create(source="manual", product_name="Soda", category="Drinks")
        cls.alt = Product.objects.create(source="manual", product_name="Water", category="Drinks")
        cls.item = Recommendation.objects.create(author=cls.owner, source_product=cls.source,
                                                 replacement_product=cls.alt, reason="Less sugar")
        cls.detail = f"{cls.url}{cls.item.pk}/"
        cls.vote = cls.detail + "vote/"

    def test_vote_sets_switches_and_withdraws_with_session_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.voter)
        token = client.get("/api/v1/products/csrf/").json()["token"]
        for method in (client.put, client.delete):
            self.assertEqual(method(self.vote, {"value": 1}, content_type="application/json").status_code, 403)
        for value, counts in [(1, (1, 0, 0)), (1, (1, 0, 0)), (0, (0, 1, 0)), (-1, (0, 0, 1))]:
            item = client.put(self.vote, {"value": value}, content_type="application/json",
                              HTTP_X_CSRFTOKEN=token)
            self.assertEqual(item.status_code, 200)
            data = item.json()
            self.assertEqual(data["viewer_vote"], value)
            self.assertEqual(tuple(data[key] for key in ("agree_count", "neutral_count", "disagree_count")), counts)
            self.assertEqual(data["score"], value)
            self.assertEqual(RecommendationVote.objects.filter(recommendation=self.item).count(), 1)
            self.assertEqual(client.get(self.detail).json(), data)
        for _ in range(2):
            item = client.delete(self.vote, HTTP_X_CSRFTOKEN=token)
            self.assertEqual(item.status_code, 200)
            self.assertIsNone(item.json()["viewer_vote"])
        self.assertFalse(RecommendationVote.objects.filter(recommendation=self.item).exists())

    def test_vote_rejects_invalid_values_and_non_voters(self):
        for user in (None, self.owner):
            if user is not None:
                self.client.force_login(user)
            self.assertEqual(self.client.put(self.vote, {"value": 1}, content_type="application/json").status_code, 403)
            self.assertEqual(self.client.delete(self.vote).status_code, 403)
        self.client.force_login(self.voter)
        for value in (2, None, False, "1"):
            response = self.client.put(self.vote, {"value": value}, content_type="application/json")
            self.assertEqual(response.status_code, 400)
            self.assertIn("value", response.json())
        self.assertEqual(self.client.delete(self.url + "999999/vote/").status_code, 404)
        self.assertFalse(RecommendationVote.objects.filter(recommendation=self.item).exists())

    def test_public_list_and_detail_share_schema_and_private_flags(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual((result["page"], result["num_pages"]), (1, 1))
        detail = self.client.get(self.detail)
        item = detail.json()
        self.assertEqual(result["results"], [item])
        for resp in (response, detail):
            for directive in ("private", "no-store"):
                self.assertIn(directive, resp["Cache-Control"])
            self.assertNotContains(resp, self.owner.username)
        expected = {"id": self.item.pk, "reason": "Less sugar", "agree_count": 0, "neutral_count": 0,
                    "disagree_count": 0, "score": 0, "viewer_vote": None, "is_owner": False, "can_vote": False}
        self.assertEqual({key: item[key] for key in expected}, expected)
        for key, obj in [("source_product", self.source), ("replacement_product", self.alt)]:
            self.assertEqual(item[key], {"id": obj.pk, "name": obj.product_name, "category": "Drinks",
                                         "brand": "", "nutrition_grade": "unknown",
                                         "environmental_grade": "unknown", "nova_group": None})
        for key in ("created_at", "updated_at"):
            self.assertIsNotNone(parse_datetime(item[key]))
        for user, owner in [(self.owner, True), (self.voter, False)]:
            self.client.force_login(user)
            item = self.client.get(self.detail).json()
            self.assertIs(item["is_owner"], owner)
            self.assertIs(item["can_vote"], not owner)

    def test_product_picker_search_page_and_eligible_alternatives(self):
        pick = self.url + "products/"
        for i in range(11):
            Product.objects.create(source="manual", product_name=f"Tea {i:02}", category="Drinks", brand="Leaf")
        other = Product.objects.create(product_name="Snack", category="Food")
        inactive = Product.objects.create(product_name="Hidden", category="Drinks", is_active=False)
        empty = Product.objects.create(product_name="No category")
        result = self.client.get(pick, {"q": "leAF", "page": 2})
        self.assertEqual(result.status_code, 200)
        self.assertEqual((result.json()["page"], result.json()["num_pages"]), (2, 2))
        self.assertEqual([p["name"] for p in result.json()["results"]], ["Tea 10"])
        for query, expected in [("Snack", [other.pk]), ("Hidden", []), ("No category", []), ("Soda", [self.source.pk])]:
            self.assertEqual([p["id"] for p in self.client.get(pick, {"q": query}).json()["results"]], expected)
        params = {"source_product": self.source.pk}
        for query in ("Snack", "Hidden", "No category", "Soda", "Water"):
            self.assertEqual(self.client.get(pick, {**params, "q": query}).json()["results"], [])
        self.assertEqual(self.client.get(pick, {**params, "q": "Tea 02"}).json()["results"][0]["name"], "Tea 02")
        for pk in (inactive.pk, empty.pk, 999999):
            self.assertEqual(self.client.get(pick, {"source_product": pk}).status_code, 404)
        self.assertEqual(self.client.get(pick, {"source_product": "abc"}).status_code, 400)

    def test_list_search_sort_pagination_and_visibility(self):
        RecommendationVote.objects.create(recommendation=self.item, user=self.voter, value=1)
        for i in range(10):
            alt = Product.objects.create(product_name=f"Juice {i}")
            newest = Recommendation.objects.create(source_product=self.source, replacement_product=alt,
                                                   author=self.owner, reason="New choice")
        ids = lambda params: [r["id"] for r in self.client.get(self.url, params).json()["results"]]
        self.assertEqual(ids({"q": "waTEr"}), [self.item.pk])
        self.assertEqual(ids({"q": "soda", "urutan": "terbaru"})[0], newest.pk)
        self.assertEqual(ids({"urutan": "skor"})[0], self.item.pk)
        self.assertEqual(ids({"page": 2}), [self.item.pk])
        self.source.is_active = False
        self.source.save()
        self.assertEqual(ids({}), [])
        self.assertEqual(self.client.get(self.detail).status_code, 404)

    def test_owner_lifecycle_and_real_session_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        client.get(self.detail.replace("/api/v1/recommendations/", "/rekomendasi/"))
        token = client.cookies["csrftoken"].value
        def checked_write(method, url, data, expected):
            send = getattr(client, method)
            denied = send(url, data, content_type="application/json")
            self.assertEqual(denied.status_code, 403)
            self.assertIn("CSRF", denied.json()["detail"])
            response = send(url, data, content_type="application/json", HTTP_X_CSRFTOKEN=token)
            self.assertEqual(response.status_code, expected, response.content)
            return response
        data = {"source_product": self.alt.pk, "replacement_product": self.source.pk, "reason": "  A reason  "}
        item = checked_write("post", self.url, data, 201).json()
        url = f"{self.url}{item['id']}/"
        self.assertTrue(item["is_owner"])
        self.assertFalse(item["can_vote"])
        self.assertEqual(item["reason"], "A reason")
        self.assertEqual(client.get(url).json(), item)
        item = checked_write("patch", url, {"reason": "Edited"}, 200).json()
        self.assertEqual(item["reason"], "Edited")
        self.assertEqual(client.get(url).json(), item)
        self.assertEqual(checked_write("delete", url, {}, 204).content, b"")
        self.assertEqual(client.get(url).status_code, 404)

    def test_create_validates_product_pair_reason_and_body(self):
        self.client.force_login(self.voter)
        snack = Product.objects.create(product_name="Snack", category="Food")
        inactive = Product.objects.create(product_name="Hidden", category="Drinks", is_active=False)
        empty = Product.objects.create(product_name="No category")
        data = {"source_product": self.alt.pk, "replacement_product": self.source.pk, "reason": "Good"}
        for changes, field, status in [
            ({"source_product": self.source.pk, "replacement_product": self.alt.pk}, "replacement_product", 400),
            ({"replacement_product": self.alt.pk}, "replacement_product", 400),
            ({"replacement_product": snack.pk}, "replacement_product", 400),
            ({"replacement_product": inactive.pk}, "replacement_product", 400),
            ({"source_product": empty.pk}, "detail", 404), ({"source_product": inactive.pk}, "detail", 404),
            ({"source_product": 999999}, "detail", 404),
            ({"source_product": True}, "source_product", 400),
            ({"replacement_product": False}, "replacement_product", 400),
            ({"reason": " "}, "reason", 400), ({"reason": "x" * 1001}, "reason", 400),
            ({"reason": ["text"]}, "reason", 400),
        ]:
            with self.subTest(changes=changes):
                response = self.client.post(self.url, {**data, **changes}, content_type="application/json")
                self.assertEqual(response.status_code, status)
                self.assertIn(field, response.json())
        for invalid in ([], {}, "{not json"):
            response = self.client.post(self.url, invalid, content_type="application/json")
            self.assertEqual(response.status_code, 400)
            self.assertTrue(response.json())
        self.assertEqual(Recommendation.objects.count(), 1)

    def test_write_permissions_unknown_objects_and_immutable_fields(self):
        for method, url in [("post", self.url), ("patch", self.detail), ("delete", self.detail)]:
            response = getattr(self.client, method)(url, {}, content_type="application/json")
            self.assertEqual(response.status_code, 403)
            self.assertIn("detail", response.json())
        self.client.force_login(self.voter)
        for method in ("patch", "delete"):
            response = getattr(self.client, method)(self.detail, {"reason": "Oops"}, content_type="application/json")
            self.assertEqual(response.status_code, 403)
        self.client.force_login(self.owner)
        for field, value in [("reason", None), ("reason", " "), ("source_product", self.alt.pk), ("author", self.voter.pk)]:
            response = self.client.patch(self.detail, {field: value}, content_type="application/json")
            self.assertEqual(response.status_code, 400)
            self.assertIn(field, response.json())
        self.assertEqual(self.client.get(self.detail).json()["reason"], self.item.reason)
        for method in ("get", "patch", "delete"):
            response = getattr(self.client, method)(self.url + "999999/")
            self.assertEqual(response.status_code, 404)
            self.assertIn("detail", response.json())
