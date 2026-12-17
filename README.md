# ZENITH BOOST — NovaSolution SMM integration

This package preserves the existing Flask shop, customer website, admin dashboard, manual bank-transfer verification, Lytax integration, and database. It adds NovaSolution SMM catalogue/pricing and provider-aware order fulfillment.

## Pricing

- Lytax: existing fixed 50% markup (1.5×).
- NovaSolution: fixed 100% markup (2×).
- NovaSolution catalogue uses `price_minor` in kobo per 1,000. Example: `25000` = ₦250 provider cost; customer price = ₦500 per 1,000.
- No USD conversion is used for NovaSolution SMM prices.

## Render environment

Keep credentials server-side in the API service environment. Never put API keys in `index.html`, `admin.html`, or any public file.

For sandbox catalogue testing:

- `MONEYCODES_KEY=sk_test_...`
- `MONEYCODES_MODE=sandbox`

The admin dashboard has a **Test NovaSolution sandbox catalogue** action. It reads `/catalog/smm` and does not create an order. Sandbox services are deliberately not listed as purchasable on the customer site.

Before accepting real NovaSolution orders, deliberately switch the Render API environment to:

- `MONEYCODES_KEY=sk_live_...`
- `MONEYCODES_MODE=live`

The backend refuses to submit NovaSolution orders unless both conditions are met. Customer orders still require manual payment submission and admin verification before provider submission. A sandbox key can never submit a live order.

Keep the existing `API_KEY` for Lytax. Do not replace it with the NovaSolution key.

## Deploy

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`
- Preserve the existing Render PostgreSQL `DATABASE_URL` and all existing environment variables.
- Do not delete or recreate the production database. The app adds a safe `provider` column to existing orders with a default of `lytax`.

## Files

- `app.py` — Flask API and existing application routes
- `novasolution_integration.py` — NovaSolution SMM catalogue, price calculation, sandbox test, live-order safety, status lookup
- `index.html` — customer website
- `admin.html` — admin dashboard with NovaSolution catalogue test
- `paystack_wallet.py` — existing optional wallet integration source, retained unchanged
- `requirements.txt`, `Procfile`, `.env.example`

## Important safety notes

- No provider order is created by the sandbox test.
- No real payment is auto-approved. Admin must verify the actual bank credit.
- Do not retry a NovaSolution submission marked uncertain until its presence/absence is checked in the NovaSolution dashboard.
