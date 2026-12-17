# ZENITH BOOST — Support, Announcements & Payment Status Update

This update is based on the current ZENITH BOOST Flask/PostgreSQL application and the dark iOS bubble customer interface.

## Included
- Customer order list displays payment as ACCEPTED, DECLINED, or its current review status.
- Opening an order displays the administrator's decline reason/message.
- Payment approval remains manual. Submitting a transfer reference does not approve or send an order to Lytax.
- Admin can write, publish, hide, and republish customer announcements.
- Announcements appear on the public home page and signed-in customer dashboard.
- Customer support link opens `https://t.me/ZENITHBOOSTSUPPORT_bot`.
- Telegram webhook forwards customer bot messages to the configured administrator chat. Admin replies using `/reply CUSTOMER_CHAT_ID your message`.
- Admin receives Telegram alerts when a payment is accepted or declined.
- Existing database tables and customer/order records are retained. A new announcements table is created automatically; no database reset is required.

## Deploy
Replace the repository's `app.py`, `index.html`, and `admin.html` with the files in this package. Keep the existing Render PostgreSQL database and all existing environment variables. The included `requirements.txt` and `Procfile` are compatible with the Flask app.

Do not delete or recreate the Render database. Do not commit real API keys or bot tokens to GitHub.

## Render environment
Keep the existing `SECRET_KEY`, `DATABASE_URL`, `API_KEY`, `ADMIN_EMAIL`, bank details, `COOKIE_SECURE`, and `CORS_ORIGINS`. Ensure these Telegram variables exist:
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

The Telegram bot token must remain private.

## Connect Telegram support after deployment
1. Open the deployed backend's `/admin` page and sign in with the owner account.
2. In **Telegram customer support**, click **Connect support bot**. This registers the webhook with Telegram.
3. Open `https://t.me/ZENITHBOOSTSUPPORT_bot` using the administrator Telegram account and press **Start** once so the bot is allowed to message that account.
4. Ask a second Telegram account to open the support bot, press **Start**, and send a test message. The administrator chat should receive it.
5. Reply from the administrator chat using `/reply CUSTOMER_CHAT_ID your reply`. The bot sends that response to the customer.

The Telegram bot cannot initiate a conversation with a customer until that customer has opened it and pressed Start.

## Customer payment status
Customers sign in, open **My orders**, and select **Details**. Their payment status is shown as ACCEPTED or DECLINED. If declined, the admin's reason is shown there. This is an in-site status update, not a separate push notification to their Telegram account.

## Announcements
Open `/admin`, enter a title and message in **Announcements**, and click **Publish announcement**. Use Hide/Publish in the list to control visibility.
