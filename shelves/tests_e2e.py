import importlib.util
import os
import unittest

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase

from product_catalog.models import Product

from .models import Shelf

ENABLED = os.getenv("PILIHYUK_BROWSER_TESTS") == "1" and importlib.util.find_spec("selenium")


@unittest.skipUnless(ENABLED, "Tes browser memerlukan PILIHYUK_BROWSER_TESTS=1, Selenium, dan Chrome.")
class ShelfEndToEndTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from selenium import webdriver

        options = webdriver.ChromeOptions()
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1440,1000")
        # Chrome's leaked-password warning pops up after a login and swallows every later click.
        options.add_argument("--disable-features=PasswordLeakDetection")
        options.add_experimental_option("prefs", {"credentials_enable_service": False, "profile.password_manager_enabled": False,
                                                  "profile.password_manager_leak_detection": False})
        cls.browser = webdriver.Chrome(options=options)

    @classmethod
    def tearDownClass(cls):
        cls.browser.quit()
        super().tearDownClass()

    def setUp(self):
        Product.objects.create(product_name="Mie Goreng Satu", source="manual")
        Product.objects.create(product_name="Mie Kuah Dua", source="manual")
        from selenium.webdriver.support.ui import WebDriverWait

        self.browser.delete_all_cookies()
        # base.html reloads the first page once to store the time zone cookie; get that out of the way.
        self.open("/")
        WebDriverWait(self.browser, 10).until(lambda b: b.get_cookie("tz"))

    def open(self, path):
        self.browser.get(self.live_server_url + path)

    def fill(self, **fields):
        for name, value in fields.items():
            box = self.browser.find_element("id", f"id_{name}")
            box.clear()
            box.send_keys(value)

    def click(self, element):
        self.browser.execute_script("arguments[0].scrollIntoView({block: 'center'})", element)
        element.click()

    def submit(self, label):
        self.click(self.browser.find_element("xpath", f"//button[normalize-space()='{label}']"))

    def wait_text(self, text):
        from selenium.webdriver.support.ui import WebDriverWait

        WebDriverWait(self.browser, 10).until(lambda b: text in b.find_element("tag name", "body").text)

    def wait_left(self, path):
        from selenium.webdriver.support.ui import WebDriverWait

        WebDriverWait(self.browser, 10).until(lambda b: not b.current_url.endswith(path))

    def item_names(self):
        rows = self.browser.find_elements("css selector", "[data-items] li")
        return [row.text.split("\n")[0] for row in rows]

    def test_owner_builds_compares_reorders_and_duplicates_a_shelf(self):
        from selenium.common.exceptions import StaleElementReferenceException
        from selenium.webdriver.support.ui import WebDriverWait

        self.open("/daftar/")
        self.fill(display_name="Budi", email="budi@example.com", password1="rahasia123", password2="rahasia123")
        self.submit("Buat Akun")
        self.wait_left("/daftar/")

        self.open("/shelf/buat/")
        self.fill(name="Mie instan kantor", store_context="Kantor")
        self.submit("Buat Shelf")
        self.wait_text("Mie instan kantor")
        shelf = Shelf.objects.get(name="Mie instan kantor")
        self.assertFalse(shelf.is_private)

        self.open(f"/shelf/{shelf.pk}/ubah/")
        self.fill(q="Mie")
        self.wait_text("Mie Kuah Dua")
        for button in self.browser.find_elements("css selector", "[data-candidates] [data-add]"):
            self.click(button)
        self.wait_text("2 / 12 produk")

        self.assertEqual(self.item_names(), ["Mie Goreng Satu", "Mie Kuah Dua"])
        self.click(self.browser.find_element("css selector", "[aria-label='Turunkan Mie Goreng Satu']"))
        WebDriverWait(self.browser, 10, ignored_exceptions=(StaleElementReferenceException,)).until(
            lambda b: self.item_names() == ["Mie Kuah Dua", "Mie Goreng Satu"]
        )

        self.open(f"/shelf/{shelf.pk}/")
        for box in self.browser.find_elements("css selector", "input[name='banding']"):
            if not box.is_selected():
                self.click(box)
        WebDriverWait(self.browser, 10).until(lambda b: "Perbandingan 2 produk" in b.page_source)
        self.wait_text("Pilih ini")

        self.submit("Duplikat shelf")
        self.wait_text("Mie instan kantor (salinan)")
        copy = Shelf.objects.get(name="Mie instan kantor (salinan)")
        self.assertTrue(copy.is_private)
        self.assertEqual(copy.items.count(), 2)

    def test_visitor_logs_in_and_saves_a_public_shelf(self):
        owner = get_user_model().objects.create_user("pemilik", first_name="Sari")
        Shelf.objects.create(name="Teh kemasan", owner=owner)
        Shelf.objects.create(name="Rahasia", owner=owner, is_private=True)
        get_user_model().objects.create_user("tamu@example.com", "tamu@example.com", "rahasia123", first_name="Tamu")

        self.open("/masuk/")
        self.fill(username="tamu@example.com", password="rahasia123")
        self.submit("Masuk")
        self.wait_left("/masuk/")

        self.open("/shelf/")
        self.wait_text("Teh kemasan")
        self.assertNotIn("Rahasia", self.browser.find_element("tag name", "body").text)
        self.submit("Simpan ke Shelf Saya")
        self.wait_text("Hapus dari Shelf Saya")

        self.open("/shelf/saya/")
        self.wait_text("Teh kemasan")

        private = Shelf.objects.get(name="Rahasia")
        self.open(f"/shelf/{private.pk}/")
        self.assertNotIn("Rahasia", self.browser.title)
