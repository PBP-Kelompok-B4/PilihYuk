# Flutter Web and CORS

This change is prepared on `fix/mobile-web-cors` from `origin/dev`. It adds
`django-cors-headers` and scopes CORS to `/api/v1/`. The middleware runs before
security, WhiteNoise and CommonMiddleware. Allowed origins are explicit and
credentialed responses echo the matching origin. Django's CSRF checks remain
separate from CORS.

Local development trusts `http://localhost:8080` and `http://127.0.0.1:8080`.
Set `FRONTEND_ORIGINS` to a comma-separated list of exact origins to add other
frontends. Those origins are also added to `CSRF_TRUSTED_ORIGINS` alongside the
existing PWS origin. Production defaults to no cross-origin frontend. To allow
the two development origins against PWS, explicitly set:

```text
FRONTEND_ORIGINS=http://localhost:8080,http://127.0.0.1:8080
CROSS_SITE_COOKIES=True
```

Trusting localhost on PWS allows scripts served from those ports to make
credentialed requests when the browser supplies a session. Set this only when
the team intends that access. Production `CROSS_SITE_COOKIES=True` sets both
cookies to `SameSite=None; Secure`. The default remains `Lax`, and local HTTP
does not enable secure cookies. `SESSION_COOKIE_HTTPONLY` remains Django's
default true, `CSRF_COOKIE_HTTPONLY` remains false, and both cookie domains
remain host-only. `SECURE_PROXY_SSL_HEADER` stays unchanged.

Browsers may block third-party cookies even with these settings. A same-site
HTTPS frontend or same-origin reverse proxy avoids depending on third-party
cookies. Such a topology still needs the correct trusted origin for CSRF.

The existing shared auth endpoints use DRF `authentication_classes([])` for
login, registration and logout. DRF therefore does not enforce session CSRF
on those endpoints. This pre-existing behavior is outside this CORS change and
requires team security review. Product mutations use `SessionAuthentication`
and still require CSRF. Login rotates the token. The catalog fetches a fresh
masked token from `/api/v1/products/csrf/` for each mutation and sends it in
`csrfmiddlewaretoken` with the shared session.

`CookieRequest` 0.4.0 enables browser credentials but cannot read Set-Cookie
headers in JavaScript. The new read-only `/api/v1/auth/me/` endpoint reports the
server's session state and only returns display name and curator flag. The
mobile startup screen waits for this response, uses guest mode only when the
server reports an anonymous session, and offers retry on network or malformed
responses. The change also validates the existing native CookieRequest session
at startup. Native CookieRequest stores cookies in its own shared-preferences-backed jar.
The package exposes GET and POST, plus POST JSON; it has no PATCH or DELETE
methods and does not expose HTTP status to the catalog adapter.

Local setup, using a separate checkout and disposable database:

```powershell
python -m pip install -r requirements.txt
$env:PRODUCTION='False'
$env:SECRET_KEY='local-only-change-me'
python manage.py migrate
python manage.py seed_products
python manage.py runserver localhost:8000
```

In the mobile checkout, run `flutter run -d chrome --web-port=8080
--dart-define=API_BASE_URL=http://localhost:8000`. Use the same `localhost` host
for both servers so browser cookies are same-site during local HTTP testing.
PWS still needs the product API deployment before production catalog testing.

Chrome against the local servers restored the logged-in UI after a page reload.
The browser retained a host-only `HttpOnly; SameSite=Lax` session cookie. Prior
browser fetch tests also confirmed that a token from before login is rejected,
while a fresh token permits a local create, edit, and soft delete. Authentication
endpoints retain their existing behavior and need separate team security review.
