# ZENITH BOOST

Flask-based social promotion panel using the Lytax API. The Lytax API credential stays server-side in `API_KEY` and is never returned to browser code.

## Environment variables

- `SECRET_KEY` — required, long random Flask session secret.
- `DATABASE_URL` — PostgreSQL URL recommended for production; SQLite is a local fallback.
- `API_KEY` — server-side Lytax API credential.
- `ADMIN_EMAIL` — owner account email. Existing matching account is promoted on startup; a newly registered matching email is made admin.
- `BANK_NAME`, `BANK_ACCOUNT_NAME`, `BANK_ACCOUNT_NUMBER` — customer transfer destination. Use the exact account holder name and only an account whose provider permits the intended business collections. These values are never hardcoded in the source.
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` — optional; when both are configured, new payment submissions trigger an alert.
- `CORS_ORIGINS` — optional comma-separated list of trusted browser origins.
- `COOKIE_SECURE` — defaults to `true`; set `false` only for local HTTP development.
- `PORT` — supplied by most hosts; defaults to `5000` locally.

## Local run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export SECRET_KEY='replace-with-a-long-random-secret'
export DATABASE_URL='sqlite:///zenith_boost.db'
export API_KEY='your-lytax-api-key'
export ADMIN_EMAIL='owner@example.com'
export BANK_NAME='OPay'
export BANK_ACCOUNT_NAME='Exact registered account name'
export BANK_ACCOUNT_NUMBER='Your account number'
export COOKIE_SECURE='false'
python app.py
```

Create the owner account using the exact `ADMIN_EMAIL`, then visit `/admin`.

## Render deployment

1. Use the existing backend web service and set build command `pip install -r requirements.txt` and start command `gunicorn app:app`.
2. Set `SECRET_KEY`, `DATABASE_URL`, `API_KEY`, `ADMIN_EMAIL`, `BANK_NAME`, `BANK_ACCOUNT_NAME`, and `BANK_ACCOUNT_NUMBER` in the host's environment settings.
3. Optionally set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` for alerts. Never put these secrets in HTML or commit them to GitHub.
4. Keep `COOKIE_SECURE=true` in production and retain the existing trusted `CORS_ORIGINS`.
5. Deploy and check `/health`, then sign in with the owner account and open `/admin`.

## Order and payment workflow

1. The customer selects a live service and creates an order. The panel calculates the customer price using the current selling price and quantity.
2. The order is saved as `Awaiting Payment`. It is **not** sent to Lytax at this stage.
3. The customer transfers the exact amount to the configured bank account, using the unique `ZB-...` payment code in the narration when possible, then submits the sender name and transfer reference.
4. The admin receives an optional Telegram alert and checks the actual incoming transaction in the bank app outside this panel.
5. Only after the admin confirms the money actually arrived does the backend submit the order to Lytax using the persisted UUID `request_id`.
6. If provider submission fails safely, the verified order can be retried by an admin. If a timeout makes the result uncertain, check the Lytax dashboard before any retry; the panel blocks automatic retries in that state.
7. Rejected payments remain unprocessed. A customer-entered reference or screenshot is not treated as proof of payment.

Payment verification is manual; the app does not connect to OPay or independently detect incoming transfers. The receiving account holder must authorize the use and confirm that the account type and provider terms permit these customer payments. Do not collect or store a bank PIN, OTP, BVN, or NIN.

## Tests

```bash
python -m unittest discover -s tests -v
```

## Before going live

- Configure all three bank detail environment variables and verify the account holder's permission for the intended business use.
- Configure Telegram alerts if desired and test them with a private chat.
- Verify the Lytax service catalogue, pricing, quantity limits and the owner's funded provider balance.
- Test a low-value order end-to-end: create, transfer, submit reference, verify the actual incoming credit, then confirm from `/admin`.
- Confirm no Lytax order exists before payment verification and exactly one provider order exists afterward.
- Test a rejected payment and a failed provider submission. Check Lytax manually before retrying any uncertain submission.
- Verify normal customers cannot access `/admin` or admin API endpoints.
