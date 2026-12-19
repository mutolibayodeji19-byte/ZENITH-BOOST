# ZENITH BOOST

Nigerian digital services marketplace: **Virtual Numbers** (NovaSolution) and **Social Media Boosting** (Lytax).
Flask + Flask-SQLAlchemy + PostgreSQL on Render. Payment is manual bank transfer (OPay) verified by an admin.

## Provider split
- **Lytax** (`API_KEY`) is the only social-media-boosting provider. Markup 50% (1.5x). Unchanged.
- **NovaSolution** (`MONEYCODES_KEY`, `MONEYCODES_MODE=live`) is used **only** for virtual numbers (`/catalog/numbers`, `/numbers/sessions`, `/poll`, `/cancel`, `/orders`). Markup 100% (2x) in kobo. The NovaSolution SMM integration has been removed.
- Orders created earlier with a `nova:` service id are kept and shown read-only as "Archived"; nothing is deleted.

## Environment variables
See `.env.example`. Required: `SECRET_KEY`, `DATABASE_URL`, `API_KEY`, `MONEYCODES_KEY`, `MONEYCODES_MODE=live`, `BANK_NAME`, `BANK_ACCOUNT_NAME`, `BANK_ACCOUNT_NUMBER`.
New and optional: `SUPPORT_TELEGRAM_URL`, `SUPPORT_WHATSAPP_URL`, `SUPPORT_EMAIL`.
Removed (no longer used): nothing needs deleting, but `ADMIN_API_KEY`/engine settings were never used by the app.

## Database / migrations
Safe and automatic on boot: `db.create_all()` creates the new tables `number_order`, `number_payment_verification`, `number_activation_message` **only if missing**. Existing tables, users and orders are not altered or dropped. Do not reset the database.

## Deploy (Render)
- Build: `pip install -r requirements.txt`
- Start: `gunicorn app:app --workers 2 --threads 4 --timeout 60` (already in `Procfile`; the 60s timeout matters for provider calls)
- Keep your existing PostgreSQL `DATABASE_URL`. Only `/assets` is served publicly now.

## Virtual number flow
Order (no purchase) -> customer pays exact amount + submits reference -> admin verifies in **Number payments** -> customer sees "Your payment has been verified. Tap Get Number whenever you're ready." -> **Get Number** (atomic claim, one provider purchase per order) -> poll for SMS/OTP.
Timeouts/5xx/unrecognised responses become **Submission Uncertain**: never auto-retried; resolve in admin **Reconciliation**.
Cancelling never auto-refunds; admin records refunds manually.

## Tests
- `python -m pytest -q tests/test_vn_logic.py` : pure logic (pricing, parsing, failure classification), no dependencies.
- `python -m pytest -q tests/test_routes.py` : route tests with a mocked provider (needs `pip install -r requirements.txt pytest`).
- `python tests/ui_customer_check.py` and `python tests/ui_admin_check.py` : browser tests with a mocked API (need Playwright + Chromium).

## Number creation endpoint
`POST /api/v1/numbers/sessions` is rejected by NovaSolution (405, GET/HEAD only), so numbers are created with
`POST /api/v1/orders` and body `{"type": "numbers", "service_id": N}` (the provider's confirmed body; `/orders` is the same order route the account already used with a `type` field). This is inferred, not from official docs. If NovaSolution gives a different route, set `NOVA_NUMBERS_CREATE_PATH` in Render (default `/orders`). Polling uses `POST /numbers/sessions/{id}/poll` when a session id is returned, otherwise `GET /orders/{number}`.

## Known open item
NovaSolution has not documented the response bodies of create-session / poll. `vn_logic.parse_session_payload` reads only fields that are present and flags unrecognised responses for admin review instead of guessing. Send the official response schema to tighten it.
