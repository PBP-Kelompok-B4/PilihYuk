from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.tests import make_user
from product_catalog.models import Product

from .models import Shelf, ShelfItem
from .views import PAGE_SIZE


class ShelfListApiTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.public = Shelf.objects.create(name="Mie instan", store_context="Alfamart", owner=self.owner)
        Shelf.objects.create(name="Rahasia", owner=self.owner, is_private=True)
        ShelfItem.objects.create(shelf=self.public, product=Product.objects.create(product_name="A", source="manual"))
        ShelfItem.objects.create(shelf=self.public, product=Product.objects.create(
            product_name="B", source="manual", is_active=False))

    def test_lists_public_shelves_without_email(self):
        r = self.client.get(reverse("shelves_api:list"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["count"], 1)
        shelf = r.json()["results"][0]
        self.assertEqual((shelf["name"], shelf["owner"], shelf["item_count"]), ("Mie instan", "Rani Ayu", 1))
        self.assertNotIn("rani@email.com", r.content.decode())

    def test_search_and_pagination(self):
        Shelf.objects.bulk_create(Shelf(name=f"Kopi {i}", owner=self.owner) for i in range(PAGE_SIZE))
        r = self.client.get(reverse("shelves_api:list"), {"q": "kopi", "page": 2})
        self.assertEqual((r.json()["count"], r.json()["num_pages"], r.json()["page"]), (PAGE_SIZE, 1, 1))
        self.assertEqual(self.client.get(reverse("shelves_api:list"), {"q": "alfa"}).json()["count"], 1)

    def test_anonymous_cannot_write(self):
        self.assertEqual(self.client.post(reverse("shelves_api:list"), {"name": "X"}).status_code, 403)
        self.assertEqual(self.client.delete(reverse("shelves_api:detail", args=[self.public.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("shelves_api:mine")).status_code, 403)


class ShelfWriteApiTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.other = make_user(email="budi@email.com", name="Budi")
        self.shelf = Shelf.objects.create(name="Mie instan", owner=self.owner)
        self.secret = Shelf.objects.create(name="Rahasia", owner=self.owner, is_private=True)
        self.a = Product.objects.create(product_name="A", source="manual", proteins_100g=5)
        self.b = Product.objects.create(product_name="B", source="manual", proteins_100g=9)
        self.client.force_login(self.owner)

    def test_create_edit_delete(self):
        r = self.client.post(reverse("shelves_api:list"), {"name": "Kopi", "is_private": True}, format="json")
        self.assertEqual(r.status_code, 201)
        pk = r.json()["id"]
        self.assertTrue(Shelf.objects.get(pk=pk, owner=self.owner).is_private)
        url = reverse("shelves_api:detail", args=[pk])
        r = self.client.put(url, {"name": "Kopi pagi", "store_context": "Kantin"}, format="json")
        self.assertEqual((r.status_code, r.json()["name"]), (200, "Kopi pagi"))
        self.assertEqual(self.client.put(url, {"name": ""}, format="json").json()["errors"].keys(), {"name"})
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertFalse(Shelf.objects.filter(pk=pk).exists())

    def test_put_keeps_omitted_fields_and_rejects_non_object(self):
        self.secret.notes = "Murah"
        self.secret.save()
        url = reverse("shelves_api:detail", args=[self.secret.pk])
        self.assertEqual(self.client.put(url, {"name": "Baru"}, format="json").status_code, 200)
        self.secret.refresh_from_db()
        self.assertEqual((self.secret.name, self.secret.is_private, self.secret.notes), ("Baru", True, "Murah"))
        self.assertEqual(self.client.put(url, ["x"], format="json").status_code, 400)
        self.assertEqual(self.client.post(reverse("shelves_api:list"), "x", format="json").status_code, 400)

    def test_other_user_cannot_edit_or_see_private(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.put(reverse("shelves_api:detail", args=[self.shelf.pk]),
                                         {"name": "Diubah"}, format="json").status_code, 404)
        self.assertEqual(self.client.get(reverse("shelves_api:detail", args=[self.secret.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("shelves_api:item_add", args=[self.shelf.pk]),
                                          {"product": self.a.pk}).status_code, 404)

    def test_items_and_comparison(self):
        add = reverse("shelves_api:item_add", args=[self.shelf.pk])
        self.assertEqual(self.client.post(add, {"product": self.a.pk}, format="json").status_code, 201)
        self.assertEqual(self.client.post(add, {"product": self.b.pk}, format="json").json()["item_count"], 2)
        self.assertEqual(self.client.post(add, {"product": self.a.pk}, format="json").status_code, 400)
        r = self.client.get(reverse("shelves_api:detail", args=[self.shelf.pk]), {"compare": [self.a.pk, self.b.pk]})
        self.assertEqual((r.json()["compared"], r.json()["is_owner"]), ([self.a.pk, self.b.pk], True))
        protein = next(row for row in r.json()["rows"] if row["label"] == "Protein")
        self.assertEqual([cell["best"] for cell in protein["cells"]], [False, True])
        cands = self.client.get(reverse("shelves_api:candidates", args=[self.shelf.pk]), {"q": "a"}).json()
        self.assertTrue(cands["results"][0]["in_shelf"])
        r = self.client.delete(reverse("shelves_api:item_remove", args=[self.shelf.pk, self.a.pk]))
        self.assertEqual(r.json()["item_count"], 1)

    def test_save_and_mine(self):
        self.client.force_login(self.other)
        url = reverse("shelves_api:save", args=[self.shelf.pk])
        self.assertEqual(self.client.put(url).json(), {"saved": True, "save_count": 1})
        mine = self.client.get(reverse("shelves_api:mine")).json()
        self.assertEqual((mine["own"]["count"], mine["saved"]["results"][0]["id"]), (0, self.shelf.pk))
        self.assertEqual((mine["saved"]["results"][0]["saved"], mine["saved"]["results"][0]["own"]), (True, False))
        self.client.force_login(self.owner)
        own = self.client.get(reverse("shelves_api:mine")).json()["own"]["results"][0]
        self.assertEqual((own["own"], own["saved"]), (True, False))
        self.client.force_login(self.other)
        self.assertEqual(self.client.delete(url).json()["saved"], False)
        self.assertEqual(self.client.put(reverse("shelves_api:save", args=[self.secret.pk])).status_code, 404)


class ShelfSortAndOrderApiTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.other = make_user(email="budi@email.com", name="Budi")
        self.small = Shelf.objects.create(name="Kecil", owner=self.owner)
        self.big = Shelf.objects.create(name="Besar", owner=self.owner)
        self.products = [Product.objects.create(product_name=n, source="manual") for n in "ABC"]
        for p in self.products:
            self.client.force_login(self.owner)
            self.client.post(reverse("shelves_api:item_add", args=[self.big.pk]), {"product": p.pk}, format="json")
        self.small.save()
        self.small.saves.create(user=self.other)

    def names(self, urutan):
        r = self.client.get(reverse("shelves_api:list"), {"urutan": urutan})
        return [s["name"] for s in r.json()["results"]]

    def test_sorts_by_newest_popular_and_product_count(self):
        self.assertEqual(self.names("terbaru"), ["Kecil", "Besar"])
        self.assertEqual(self.names("populer"), ["Kecil", "Besar"])
        self.assertEqual(self.names("produk"), ["Besar", "Kecil"])
        self.assertEqual(self.names("asal"), ["Kecil", "Besar"])

    def test_new_products_go_last_and_owner_can_reorder(self):
        url = reverse("shelves_api:item_order", args=[self.big.pk])
        a, b, c = (p.pk for p in self.products)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.put(url, {"products": [c, a, b]}, format="json").status_code, 200)
        detail = self.client.get(reverse("shelves_api:detail", args=[self.big.pk])).json()
        self.assertEqual([p["id"] for p in detail["products"]], [c, a, b])
        d = Product.objects.create(product_name="D", source="manual")
        self.client.post(reverse("shelves_api:item_add", args=[self.big.pk]), {"product": d.pk}, format="json")
        detail = self.client.get(reverse("shelves_api:detail", args=[self.big.pk])).json()
        self.assertEqual([p["id"] for p in detail["products"]], [c, a, b, d.pk])

    def test_reorder_rejects_partial_lists_and_other_users(self):
        url = reverse("shelves_api:item_order", args=[self.big.pk])
        a, b, c = (p.pk for p in self.products)
        self.client.force_login(self.owner)
        for body in ({"products": [a, b]}, {"products": [a, a, b]}, {"products": "abc"}, ["x"]):
            self.assertEqual(self.client.put(url, body, format="json").status_code, 400, body)
        self.client.force_login(self.other)
        self.assertEqual(self.client.put(url, {"products": [a, b, c]}, format="json").status_code, 404)


class ShelfImagesContextDuplicateApiTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.other = make_user(email="budi@email.com", name="Budi")
        self.shelf = Shelf.objects.create(name="Mie instan", store_context="Alfamart dekat kos", owner=self.owner)
        Shelf.objects.create(name="Kopi", store_context="Kantor", owner=self.owner)
        for i, image in enumerate(["a.jpg", "", "b.jpg", "c.jpg", "d.jpg"]):
            ShelfItem.objects.create(shelf=self.shelf, position=i, product=Product.objects.create(
                product_name=f"P{i}", source="manual", image_url=image and f"https://img/{image}"))
        self.secret = Shelf.objects.create(name="Rahasia", owner=self.owner, is_private=True)

    def test_list_has_up_to_three_images(self):
        r = self.client.get(reverse("shelves_api:list"), {"q": "alfamart"})
        self.assertEqual([s["name"] for s in r.json()["results"]], ["Mie instan"])
        self.assertEqual(r.json()["results"][0]["images"], ["https://img/a.jpg", "https://img/b.jpg", "https://img/c.jpg"])

    def test_duplicate_copies_a_visible_shelf_as_private(self):
        self.client.force_login(self.other)
        r = self.client.post(reverse("shelves_api:duplicate", args=[self.shelf.pk]))
        self.assertEqual(r.status_code, 201)
        copy = Shelf.objects.get(pk=r.json()["id"])
        self.assertEqual((copy.owner, copy.name, copy.is_private, copy.store_context),
                         (self.other, "Mie instan (salinan)", True, "Alfamart dekat kos"))
        self.assertEqual([i.product.product_name for i in copy.items.all()], ["P0", "P1", "P2", "P3", "P4"])
        self.assertEqual(self.client.post(reverse("shelves_api:duplicate", args=[self.secret.pk])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.post(reverse("shelves_api:duplicate", args=[self.shelf.pk])).status_code, 403)
