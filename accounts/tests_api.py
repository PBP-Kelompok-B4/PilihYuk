from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from accounts.api_views import REGISTER_LIMIT, RESET_LIMIT
from accounts.tests import PASSWORD, make_user, register_data

User = get_user_model()


class AuthApiTests(APITestCase):
    def setUp(self):
        cache.clear()

    def setUp(self):
        # pbp_django_auth tidak mengirim token CSRF, jadi tes memakai klien yang tetap memeriksanya.
        self.client = APIClient(enforce_csrf_checks=True)

    def test_login_sets_session_without_csrf_or_email(self):
        make_user()
        r = self.client.post(reverse("accounts_api:login"), {"username": "rani@email.com", "password": PASSWORD})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": True, "message": "Berhasil masuk.", "display_name": "Rani Ayu", "is_staff": False})
        self.assertIn("_auth_user_id", self.client.session)

    def test_login_wrong_password_is_401(self):
        make_user()
        r = self.client.post(reverse("accounts_api:login"), {"username": "rani@email.com", "password": "salah123"})
        self.assertEqual(r.status_code, 401)
        self.assertFalse(r.json()["status"])
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_register_creates_user_and_rejects_duplicate(self):
        r = self.client.post(reverse("accounts_api:register"), register_data())
        self.assertEqual(r.status_code, 201)
        self.assertTrue(User.objects.filter(username="rani@email.com", first_name="Rani Ayu").exists())
        r = self.client.post(reverse("accounts_api:register"), register_data())
        self.assertEqual(r.status_code, 400)
        self.assertIn("email", r.json()["errors"])

    def test_logout_ends_session(self):
        make_user()
        self.client.post(reverse("accounts_api:login"), {"username": "rani@email.com", "password": PASSWORD})
        r = self.client.post(reverse("accounts_api:logout"))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_cookie_unlocks_session_writes_over_https(self):
        # The app copies the csrftoken cookie into X-CSRFToken and sends a Referer, as lib/api.dart does.
        make_user()
        r = self.client.post(reverse("accounts_api:login"), {"username": "rani@email.com", "password": PASSWORD})
        token = r.cookies["csrftoken"].value
        url = reverse("preferences_api:decision-bulk-delete")
        headers = {"secure": True, "format": "json", "HTTP_REFERER": "https://testserver/"}
        self.assertEqual(self.client.post(url, {"ids": [1]}, **headers).status_code, 403)
        r = self.client.post(url, {"ids": [1]}, HTTP_X_CSRFTOKEN=token, **headers)
        self.assertNotEqual(r.status_code, 403)

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get(reverse("accounts_api:login")).status_code, 405)


class AuthApiRememberAndResetTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_remember_follows_the_web_login(self):
        make_user()
        url = reverse("accounts_api:login")
        self.client.post(url, {"username": "rani@email.com", "password": PASSWORD, "remember": "on"})
        self.assertEqual(self.client.session.get_expiry_age(), 30 * 24 * 3600)
        self.client.post(url, {"username": "rani@email.com", "password": PASSWORD})
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_password_reset_mails_only_real_accounts_with_one_answer(self):
        from django.core import mail
        make_user()
        url = reverse("accounts_api:password_reset")
        known = self.client.post(url, {"email": "rani@email.com"})
        unknown = self.client.post(url, {"email": "siapa@email.com"})
        self.assertEqual((known.status_code, unknown.status_code), (200, 200))
        self.assertEqual(known.json(), unknown.json())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("rani@email.com", mail.outbox[0].to)
        self.assertEqual(self.client.post(url, {"email": "bukan-email"}).status_code, 400)

    def test_password_reset_mail_failure_gives_the_same_answer(self):
        from smtplib import SMTPException
        from unittest import mock
        make_user()
        url = reverse("accounts_api:password_reset")
        for error in (SMTPException("down"), ValueError("bad header")):
            with mock.patch("django.contrib.auth.forms.PasswordResetForm.send_mail", side_effect=error):
                with self.assertLogs("accounts.api_views", level="ERROR"):
                    known = self.client.post(url, {"email": "rani@email.com"})
            cache.clear()
        unknown = self.client.post(url, {"email": "siapa@email.com"})
        self.assertEqual((known.status_code, known.json()), (unknown.status_code, unknown.json()))

    def test_password_reset_is_limited_per_email(self):
        from django.core import mail
        make_user()
        url = reverse("accounts_api:password_reset")
        codes = [self.client.post(url, {"email": "rani@email.com"}).status_code for _ in range(RESET_LIMIT + 1)]
        self.assertEqual(codes, [200] * RESET_LIMIT + [429])
        self.assertEqual(len(mail.outbox), RESET_LIMIT)
        self.assertEqual(self.client.post(url, {"email": "lain@email.com"}).status_code, 200)

    def test_register_is_limited_per_address(self):
        url = reverse("accounts_api:register")
        for i in range(REGISTER_LIMIT):
            self.client.post(url, {"email": "bad"}, REMOTE_ADDR="10.0.0.9")
        limited = self.client.post(url, {"email": "bad"}, REMOTE_ADDR="10.0.0.9")
        self.assertEqual(limited.status_code, 429)
        self.assertNotEqual(self.client.post(url, {"email": "bad"}, REMOTE_ADDR="10.0.0.10").status_code, 429)


class ProfileApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user("a@example.com", "a@example.com", "Rahasia123", first_name="Ani")
        self.client.force_login(self.user)

    def test_guest_is_refused(self):
        self.client.logout()
        self.assertIn(self.client.get("/api/v1/auth/profile/").status_code, (401, 403))

    def test_get_returns_own_data(self):
        data = self.client.get("/api/v1/auth/profile/").json()
        self.assertEqual((data["display_name"], data["email"], data["username"]), ("Ani", "a@example.com", "a@example.com"))

    def test_patch_with_a_non_object_body_is_a_400(self):
        for body in ([], [1]):
            r = self.client.patch("/api/v1/auth/profile/", body, format="json")
            self.assertEqual(r.status_code, 400)

    def test_patch_rejects_values_that_are_not_text(self):
        for field in ("display_name", "email", "current_password"):
            r = self.client.patch("/api/v1/auth/profile/", {field: ["x"]}, format="json")
            self.assertEqual((r.status_code, list(r.json()["errors"])), (400, [field]))
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Ani")

    def test_password_checks_are_limited_per_user(self):
        cache.clear()
        for _ in range(5):
            r = self.client.patch("/api/v1/auth/profile/", {"email": "b@example.com", "current_password": "salah"}, format="json")
            self.assertEqual(r.status_code, 400)
        r = self.client.patch("/api/v1/auth/profile/", {"email": "b@example.com", "current_password": "Rahasia123"}, format="json")
        self.assertEqual((r.status_code, r["Retry-After"]), (429, "60"))
        self.assertEqual(self.client.patch("/api/v1/auth/profile/", {"display_name": "Ani C"}, format="json").status_code, 200)
        for _ in range(5):
            self.client.post("/api/v1/auth/password/", {"old_password": "salah"}, format="json")
        self.assertEqual(self.client.post("/api/v1/auth/password/", {"old_password": "salah"}, format="json").status_code, 429)

    def test_password_change_rejects_bad_bodies(self):
        cache.clear()
        self.assertEqual(self.client.post("/api/v1/auth/password/", [1], format="json").status_code, 400)
        r = self.client.post("/api/v1/auth/password/", {"old_password": ["x"]}, format="json")
        self.assertEqual((r.status_code, list(r.json()["errors"])), (400, ["old_password"]))

    def test_writes_need_a_csrf_token(self):
        from rest_framework.test import APIClient
        strict = APIClient(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.patch("/api/v1/auth/profile/", {"display_name": "X"}, format="json").status_code, 403)
        self.assertEqual(strict.post("/api/v1/auth/password/", {"old_password": "x"}, format="json").status_code, 403)

    def test_taken_email_is_a_400(self):
        get_user_model().objects.create_user("c@example.com", "c@example.com", "Rahasia123")
        r = self.client.patch("/api/v1/auth/profile/", {"email": "c@example.com", "current_password": "Rahasia123"}, format="json")
        self.assertEqual((r.status_code, "email" in r.json()["errors"]), (400, True))

    def test_patch_name_keeps_email_and_changing_email_needs_password(self):
        r = self.client.patch("/api/v1/auth/profile/", {"display_name": "Ani B"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.email), ("Ani B", "a@example.com"))
        r = self.client.patch("/api/v1/auth/profile/", {"email": "b@example.com"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("current_password", r.json()["errors"])
        r = self.client.patch("/api/v1/auth/profile/", {"email": "b@example.com", "current_password": "Rahasia123"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "b@example.com")

    def test_password_change_keeps_the_session(self):
        bad = self.client.post("/api/v1/auth/password/", {"old_password": "x", "new_password1": "Baru12345", "new_password2": "Baru12345"}, format="json")
        self.assertEqual(bad.status_code, 400)
        ok = self.client.post("/api/v1/auth/password/", {"old_password": "Rahasia123", "new_password1": "Baru12345", "new_password2": "Baru12345"}, format="json")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/profile/").status_code, 200)

    def test_me_has_no_fake_name(self):
        self.user.first_name = ""
        self.user.save()
        self.assertEqual(self.client.get("/api/v1/auth/me/").json()["display_name"], "")
