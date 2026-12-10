# Open bugs: website (`pilihyuk`)

Found on 10 December 2026 by reading every file of both repos (not only the diffs). All items are open on `dev`. Items marked "confirmed" were checked in the code by hand, the rest come from reviewers and are not yet checked. The mobile bugs are in `BUGS.md` of the Flutter repo.

Grouped by person, then module, then worst first. Every item here is backend.

# Daffaa

## Auth and Akun (web backend)

[HIGH] Session lost after password change (confirmed)
- Where it lives: `accounts/api_views.py` `password_change`, with the fix in the Flutter repo (`lib/api.dart:36` `sendJson`)
- How/why it could happen: Django rotates the session cookie on `update_session_auth_hash`. The Android app ignores Set-Cookie on writes, so it keeps the deleted session id and every later call is anonymous.
- How and where to fix it: Fix it in `sendJson` (see the mobile `BUGS.md`). On this side, add an API test of a password change followed by an authenticated call in the same client.

[MEDIUM] Non-object JSON body gives 500 (confirmed)
- Where it lives: `accounts/api_views.py:72, 86, 107` (login, password_reset, register)
- How/why it could happen: `request.data` goes straight into the form. A body like `[]` makes the form call `.get` on a list and raise.
- How and where to fix it: Reuse the `isinstance(request.data, dict)` and `not_text` checks from the profile view in these three views. Add tests for the bad bodies.

[MEDIUM] Lockout answers HTML (likely, not run)
- Where it lives: `pilihyuk/settings.py:197` `AXES_LOCKOUT_TEMPLATE`
- How/why it could happen: Axes renders `locked.html` unless the request is AJAX, so the app gets a 429 with an HTML body it cannot parse.
- How and where to fix it: Set an `AXES_LOCKOUT_CALLABLE` that returns `JsonResponse({"status": False, "message": ...}, status=429)` for `/api/` paths. Add an API lockout test.

[MEDIUM] No guess limit on the web password forms
- Where it lives: `accounts/views.py:92-114` (profile and password change views)
- How/why it could happen: Only the API has `PASSWORD_LIMIT`. Someone with a borrowed session can guess the current password, then change the email.
- How and where to fix it: Call `too_many(f"accounts:password:{user.pk}", PASSWORD_LIMIT)` in both views.

[LOW] Default DRF auth left on
- Where it lives: `pilihyuk/settings.py` (no `REST_FRAMEWORK`), `pilihyuk/urls.py:253`
- How/why it could happen: Basic auth, the browsable API and `/api-auth/login/` stay available on PWS as extra login surfaces.
- How and where to fix it: Set `DEFAULT_AUTHENTICATION_CLASSES` to Session and JSON-only renderers when `PRODUCTION`.

[LOW] Account with an empty email cannot edit its name
- Where it lives: `accounts/forms.py:218`, `accounts/api_views.py:426`
- How/why it could happen: The email field is required, so a `createsuperuser` admin without an email gets a 400 on any profile edit.
- How and where to fix it: Make email optional when the account has none.

[LOW] Weak auth tests
- Where it lives: `accounts/tests_api.py:13-18, 48-57`
- How/why it could happen: A duplicate `setUp` means `cache.clear()` never runs, so counters leak between tests. The CSRF test accepts any non-403.
- How and where to fix it: Merge the two `setUp` methods and assert the exact status.

## Shelf (web backend)

[MEDIUM] Inactive products fill hidden shelf slots
- Where it lives: `shelves/api_views.py:152` `shelf_item_order`, `shelves/forms.py:50, 264` (cap), `shelves/views.py:142, 174` `move_item`
- How/why it could happen: The detail JSON hides inactive products, but the reorder PUT needs every item id and the 12 cap counts them. The mobile client always gets 400 on reorder, an add can fail with "maksimal 12" on a shelf showing 11, and up and down can swap with an invisible neighbor.
- How and where to fix it: Count and order only active items (keep inactive ones last), or drop inactive items from the shelf when a product is deactivated.

[LOW-MEDIUM] CSV formula injection
- Where it lives: `shelves/views.py:214-217`
- How/why it could happen: Product names, origin and packaging come from OFF or manual adds. A name like `=HYPERLINK(...)` runs when someone opens a public shelf's CSV in Excel.
- How and where to fix it: Prefix cells starting with `= + - @ \t \r` with `'` when writing rows.

[LOW] Web candidate search ignores an invalid query
- Where it lives: `shelves/views.py:286-287`
- How/why it could happen: A `q` over 100 characters makes the form invalid, so the query becomes empty and everything is returned. The API truncates instead.
- How and where to fix it: Truncate the query in the web view too.

# Yasmin

## Katalog (web backend)

[MEDIUM] 62 seeded products can't be found by barcode
- Where it lives: `product_catalog/views.py:43`, `product_catalog/seed/seed_dataset.py:19-25`
- How/why it could happen: The 62 overrides are in the exclusion list and also seeded. `lookup_result()` checks the exclusion for any stored product, so scanning one says "use manual add", which creates a duplicate without a barcode.
- How and where to fix it: Apply the exclusion only to products not yet stored, or subtract the overrides at runtime. Add a test for an override code.

[MEDIUM] OFF lookup can outlast gunicorn's 30 s timeout
- Where it lives: `product_catalog/open_food_facts.py:75-99`, `views.py:84`, `Procfile:2`
- How/why it could happen: Three timeouts of 10 s plus waits of 2 s and 5 s take 37 s. The worker is killed after the quota slot is spent, and the user gets a 502.
- How and where to fix it: Cut the view's retries or timeout so the total stays under about 20 s, or set `--timeout` in the Procfile.

[MEDIUM] HTML 200 from OFF reported as 503
- Where it lives: `product_catalog/views.py:104-109`, `open_food_facts.py:99`
- How/why it could happen: `requests`' `JSONDecodeError` is a `RequestException`, caught before `ValueError`. The user sees "cannot reach OFF" and the wrong log line. The tests mock a plain `ValueError` and hide it.
- How and where to fix it: Catch `requests.exceptions.JSONDecodeError` in `get_json` and re-raise as `ValueError`. Test with the real exception.

[LOW-MEDIUM] `partial=1` leaks into pagination links
- Where it lives: `product_catalog/views.py:176-177`, `templates/.../_product_results.html:27-29`
- How/why it could happen: `query.pop("page")` keeps `partial`. Open in a new tab shows a bare fragment with no layout.
- How and where to fix it: `query.pop("partial", None)`.

[LOW-MEDIUM] No range check on nutrients
- Where it lives: `product_catalog/seed/off_mapping.py:248-250`, `lookup.py:174-189`, `forms.py:132-136`
- How/why it could happen: OFF imports store negative values, and the manual form has no upper bound. One bad row can decide a "best" tag in shelf comparisons.
- How and where to fix it: Add model validators: 0 to 100 for per-100g nutrients and a sane maximum for kcal.

[LOW] All-zero barcode spends a lookup slot
- Where it lives: `product_catalog/forms.py:69-76`
- How/why it could happen: `0000000000000` passes the GTIN check, calls OFF, uses one of the 3 slots and returns 404.
- How and where to fix it: Reject an all-zero code in the form.

[LOW] No cap on manual product creation
- Where it lives: `product_catalog/views.py:128-150`
- How/why it could happen: Any logged-in user can create unlimited products with unbounded `ingredients_text`, and they all show in the public list and filters.
- How and where to fix it: Add a per-user write limit and field length limits.

[LOW] Failed edit returns the draft values
- Where it lives: `product_catalog/views.py:264-267`
- How/why it could happen: `ModelForm._post_clean` applies submitted values to `product` before validation fails, so the 400 shows the draft as the current product.
- How and where to fix it: Serialize a fresh `Product.objects.get(pk=...)`.

[LOW] Exclusions file re-read on every call
- Where it lives: `product_catalog/views.py:28-32, 43, 74`, `lookup.py:184`
- How/why it could happen: Each call parses the JSON and normalizes 889 codes, up to three times per lookup. The call at `lookup.py:184` is outside the error handling, so a missing file gives a 500 instead of a 503.
- How and where to fix it: Memoize with `functools.lru_cache`.

[LOW] Any OFF 404 means "not found"
- Where it lives: `product_catalog/open_food_facts.py:112-115`
- How/why it could happen: A 404 HTML page from a proxy looks the same, so the user is told the product does not exist and the slot is spent.
- How and where to fix it: Check the content type or JSON shape before treating a 404 as not found.

[LOW] Soft delete vs add-to-shelf race
- Where it lives: `product_catalog/views.py:275-286`
- How/why it could happen: Delete locks the product row, but adding a `ShelfItem` or recommendation does not, so a concurrent add can leave an inactive product in a shelf (theoretical at this traffic).
- How and where to fix it: Lock the product row in the add paths, or ignore it.

[LOW] Test and admin gaps
- Where it lives: `product_catalog/test_suites/test_catalog_complete.py:165-175`, `test_runtime.py:232-263`, `management/commands/seed_products.py:296`, `models.py`, `admin.py`
- How/why it could happen: The soft-delete test uses a `Mock`. The compare-and-swap test runs on SQLite only. `seed_products --fixture` can end in a traceback. The model has no `__str__` and is not registered in the admin.
- How and where to fix it: Test a delete against a real `ShelfItem`, convert `ValidationError` to `CommandError`, and add `__str__` and `admin.register`.

# Rafael

## Rekomendasi (web backend)

[LOW] Concurrent duplicate create gives 500
- Where it lives: `recommendations/views.py:97`
- How/why it could happen: Two simultaneous identical POSTs both pass `clean()`, and the second hits the unique constraint. The API catches `IntegrityError`, the web view does not.
- How and where to fix it: Catch `IntegrityError` after `form.save` and show a form error.

[LOW] Web and API vote differently
- Where it lives: `recommendations/views.py:160-172`
- How/why it could happen: The web view toggles (the same value deletes the vote) and returns JSON 400 even to a plain form post. The API `PUT` keeps the vote, so Flutter and web differ.
- How and where to fix it: Pick one behavior (idempotent `PUT`) and answer plain forms with a redirect.

# Rayyan

## Koreksi (web backend)

[MEDIUM] No duplicate or rate limit on corrections
- Where it lives: `data_correction/services.py:84` `submit_correction`, `views.py` `submit`, `api_views.py` `my_corrections`
- How/why it could happen: Nothing checks for an existing pending item on the same product and field. One account looping POST (or POST then DELETE) floods the curator queue and the stats, and two identical proposals can both be approved.
- How and where to fix it: Reuse the preferences-style per-user write limit and reject a field that already has a pending item from the same user.

[MEDIUM] Public queue scans the whole catalog per request
- Where it lives: `data_correction/incomplete.py`, `contribution.py:170, 193`, `views.py:473`, `api_views.py:173`
- How/why it could happen: It loads every active product and checks it in Python, and `sort=terbaru` loads the whole Product table. An anonymous client costs O(N) per hit (fine at about 400 rows).
- How and where to fix it: Cache briefly, or push the emptiness filter into the database.

[LOW] `review_note` has no max length
- Where it lives: `data_correction/forms.py:236`
- How/why it could happen: A curator can store a note of any size, which shows in list pages.
- How and where to fix it: Add `max_length` to the form field and the model.

# Jonathan

## Preferensi (web backend)

[MEDIUM] `/keputusan/?bulan=x` returns 500 (confirmed)
- Where it lives: `preferences/views.py:219`, `preferences/forms.py:108`
- How/why it could happen: The `bulan` ChoiceField has no label, so the invalid-filter notice calls `None.lower()`. It also hits `/keputusan/ekspor/` and the history and export APIs. Only `bulan=ini` is tested.
- How and where to fix it: Give `bulan` a label (for example "bulan"), or use `filters[key].label`. Add a test with an invalid `bulan`.

[LOW] Combined preview loads every product
- Where it lives: `preferences/views.py:90`
- How/why it could happen: `list(products.filter(known).order_by("pk"))` runs on each toggle (debounced 200 ms) and has no rate limit, so it grows with the catalog.
- How and where to fix it: Take the top 3 in the query and add `rate_limit`.

[LOW] Concurrent duplicate create gives 500
- Where it lives: web `preference_create` in `preferences/views.py`
- How/why it could happen: There is no user lock, so two simultaneous identical POSTs hit the unique constraint. The API locks the user row.
- How and where to fix it: Lock the user row or catch `IntegrityError`.

[LOW] Inactive product id leaks in web decision JSON
- Where it lives: `preferences/views.py:190` `decision_item`
- How/why it could happen: It returns `item.product_id` even when the product is hidden. `DecisionSerializer` nulls it, so the shapes differ. Only the id leaks, not the name or URL.
- How and where to fix it: Null `product_id` the same way as the serializer.

[LOW] Unused ranking helper and gated browser tests
- Where it lives: `preferences/ranking.py` `order_metric_rows`, the preferences browser tests
- How/why it could happen: `order_metric_rows` is used only by its own test. The browser tests only run with `PILIHYUK_BROWSER_TESTS=1` and Chrome, so the three JS files have no coverage in a normal `manage.py test`.
- How and where to fix it: Remove or use `order_metric_rows`, and run the browser tests in CI.

## Known and left out

- The decisions list, decision options and CSV export have no page limit (Jonathan was told).
