from django.contrib.auth import get_user_model
from django.test import Client, TestCase


class BrowserCorsTests(TestCase):
    origin = 'http://localhost:8080'
    url = '/api/v1/products/'

    def test_allowed_origin_and_credentials_are_scoped_to_api(self):
        response = self.client.get(self.url, HTTP_ORIGIN=self.origin)
        self.assertEqual(response['Access-Control-Allow-Origin'], self.origin)
        self.assertEqual(response['Access-Control-Allow-Credentials'], 'true')
        self.assertNotIn('Access-Control-Allow-Origin', self.client.get('/katalog/', HTTP_ORIGIN=self.origin))

    def test_untrusted_origin_gets_no_access_header(self):
        response = self.client.get(self.url, HTTP_ORIGIN='https://untrusted.example')
        self.assertNotIn('Access-Control-Allow-Origin', response)

    def test_preflight_allows_methods_and_csrf_header(self):
        response = self.client.options(self.url, HTTP_ORIGIN=self.origin,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type,x-csrftoken')
        self.assertEqual(response.status_code, 200)
        self.assertIn('POST', response['Access-Control-Allow-Methods'])
        self.assertIn('x-csrftoken', response['Access-Control-Allow-Headers'])
        self.assertEqual(response['Access-Control-Allow-Credentials'], 'true')

    def test_mutation_requires_current_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        user = get_user_model().objects.create_user(username='cors-owner', password='LocalTest421')
        client.force_login(user)
        headers = {'HTTP_ORIGIN': self.origin}
        token = client.get(self.url + 'csrf/', **headers).json()['token']
        self.assertEqual(client.post(self.url + 'manual/', {'product_name': 'Tes'}, **headers).status_code, 403)
        self.assertEqual(client.post(self.url + 'manual/', {'product_name': 'Tes', 'csrfmiddlewaretoken': 'invalid'}, **headers).status_code, 403)
        self.assertEqual(client.post(self.url + 'manual/', {'product_name': 'Tes', 'csrfmiddlewaretoken': token}, **headers).status_code, 201)
        self.assertEqual(client.post(self.url + 'manual/', {'product_name': 'Tes', 'csrfmiddlewaretoken': token}, HTTP_ORIGIN='https://untrusted.example').status_code, 403)

    def test_login_rotates_token_and_fresh_token_succeeds(self):
        client = Client(enforce_csrf_checks=True)
        get_user_model().objects.create_user(username='csrf-owner', password='LocalTest421')
        headers = {'HTTP_ORIGIN': self.origin}
        old_token = client.get(self.url + 'csrf/', **headers).json()['token']
        self.assertEqual(client.post('/api/v1/auth/login/', {'username': 'csrf-owner', 'password': 'LocalTest421'}, **headers).status_code, 200)
        self.assertEqual(client.post(self.url + 'manual/', {'product_name': 'Tes', 'csrfmiddlewaretoken': old_token}, **headers).status_code, 403)
        token = client.get(self.url + 'csrf/', **headers).json()['token']
        self.assertEqual(client.post(self.url + 'manual/', {'product_name': 'Tes', 'csrfmiddlewaretoken': token}, **headers).status_code, 201)

    def test_current_user_tracks_session_without_exposing_username(self):
        client = Client(enforce_csrf_checks=True)
        get_user_model().objects.create_user(username='browser-user', password='LocalTest421', first_name='Tester')
        headers = {'HTTP_ORIGIN': self.origin}
        self.assertFalse(client.get('/api/v1/auth/me/', **headers).json()['authenticated'])
        client.post('/api/v1/auth/login/', {'username': 'browser-user', 'password': 'LocalTest421'}, **headers)
        response = client.get('/api/v1/auth/me/', **headers)
        self.assertEqual(response.json(), {'authenticated': True, 'display_name': 'Tester', 'is_staff': False})
        self.assertIn('no-store', response['Cache-Control'])
        client.post('/api/v1/auth/logout/', **headers)
        self.assertFalse(client.get('/api/v1/auth/me/', **headers).json()['authenticated'])
