"""UI check for the customer site using Playwright with a stateful mocked API.

Run:  python tests/ui_customer_check.py [screenshot_dir]
No real provider or production API is ever contacted: every request to the API host is
answered by the mock below.
"""
import functools
import http.server
import json
import os
import re
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "tests", "shots")
os.makedirs(SHOTS, exist_ok=True)
API = "https://zenith-boost-api.onrender.com"
NOW = "2026-12-18T10:00:00+00:00"

USER = {"id": 1, "username": "tunde", "email": "tunde@example.com", "is_admin": False, "created_at": "2026-11-01T09:00:00+00:00"}
SERVICES = [
    {"id": "101", "name": "Instagram Followers (Real)", "platform": "Instagram", "category": "Followers", "price_per_1000": 1950.0, "min": 100, "max": 50000, "refill": True, "currency": "NGN"},
    {"id": "102", "name": "Instagram Likes", "platform": "Instagram", "category": "Likes", "price_per_1000": 600.0, "min": 50, "max": 20000, "refill": False, "currency": "NGN"},
    {"id": "201", "name": "TikTok Views", "platform": "TikTok", "category": "Views", "price_per_1000": 150.0, "min": 500, "max": 1000000, "refill": False, "currency": "NGN"},
]
CATALOG = {
    "global": [
        {"ref": 12, "name": "WhatsApp", "country": "Canada", "price_ngn": 500.0, "price_kobo": 50000, "stock": 14, "available": True},
        {"ref": 13, "name": "Telegram", "country": "Nigeria", "price_ngn": 640.0, "price_kobo": 64000, "stock": None, "available": True},
        {"ref": 14, "name": "Google", "country": "India", "price_ngn": 420.0, "price_kobo": 42000, "stock": 0, "available": False},
    ],
    "usa": [{"ref": 40, "name": "Instagram", "country": "USA", "price_ngn": 900.0, "price_kobo": 90000, "stock": 5, "available": True}],
}
COUNTRIES = [{"value": "canada", "label": "Canada"}, {"value": "nigeria", "label": "Nigeria"}]


class Mock:
    def __init__(self):
        self.logged_in = False
        self.log = []
        self.lytax = []
        self.vn = None
        self.vn_msgs = []

    def vn_json(self):
        o = self.vn
        s = o["order_status"]
        pay = {"status": o["payment_status"], "payment_code": "ZV-ABC123DEF4", "amount_ngn": 500.0, "payment_reference": o.get("ref"), "sender_name": o.get("sender")}
        out = {
            "id": 7, "service_name": "WhatsApp", "country": "Canada", "price_ngn": 500.0, "price_kobo": 50000,
            "payment_status": o["payment_status"], "order_status": s, "activation_status": "waiting" if s == "Active" else None,
            "phone_number": "+1 604 555 0142" if s == "Active" else None, "expires_at": o.get("expires_at"),
            "server_time": NOW, "created_at": NOW, "can_get_number": s == "Ready",
            "can_cancel": (s == "Active" and not self.vn_msgs) or s == "Awaiting Payment",
            "can_submit_payment": s == "Awaiting Payment",
            "next_step": {"Ready": "Your payment has been verified. Tap Get Number whenever you're ready.", "Active": "Use the number below."}.get(s, "Transfer the exact amount."),
            "refund_status": None, "messages": list(self.vn_msgs), "payment": pay,
        }
        if o["payment_status"] in ("Pending", "Submitted"):
            out["payment_instructions"] = {"bank_name": "OPay", "account_name": "ZENITH BOOST", "account_number": "8012345678", "method": "Bank transfer"}
        if s == "Ready":
            out["verified_message"] = "Your payment has been verified. Tap Get Number whenever you're ready."
        return out

    def handle(self, method, path, body):
        """Return (status, json)."""
        if path == "/api/config":
            return 200, {"support": {"telegram": "https://t.me/zenithboost", "whatsapp": "", "email": "help@example.com"}}
        if path == "/api/announcements":
            return 200, {"announcements": [{"id": 1, "title": "Faster verification", "body": "Payments are now checked within the hour.", "created_at": NOW}]}
        if path == "/api/me":
            return (200, USER) if self.logged_in else (401, {"message": "Please log in first."})
        if path in ("/api/login", "/api/register") and method == "POST":
            self.logged_in = True
            return 200, {"message": "ok", "username": "tunde", "user": USER}
        if path == "/api/logout":
            self.logged_in = False
            return 200, {"message": "bye"}
        if not self.logged_in:
            return 401, {"message": "Please log in first."}
        if path == "/api/payment-info":
            return 200, {"enabled": True, "bank_name": "OPay", "account_name": "ZENITH BOOST", "account_number": "8012345678"}
        if path == "/api/services":
            return 200, {"services": SERVICES}
        if path == "/api/orders" and method == "POST":
            o = {"id": 3, "platform": "Instagram", "service": "Instagram Likes", "link": body["link"], "quantity": body["quantity"], "status": "Awaiting Payment", "remains": None,
                 "customer_total": body["quantity"] * 0.6, "charge": None, "created_at": NOW, "payment": {"status": "Pending", "payment_code": "ZB-11AA22BB33", "amount": body["quantity"] * 0.6}}
            self.lytax = [o]
            return 201, {"message": "Order created.", "order_id": 3, "status": o["status"], "customer_total": o["customer_total"], "payment": o["payment"],
                         "payment_instructions": {"bank_name": "OPay", "account_name": "ZENITH BOOST", "account_number": "8012345678"}}
        if path == "/api/orders":
            return 200, {"orders": self.lytax}
        m = re.fullmatch(r"/api/orders/(\d+)", path)
        if m:
            return 200, {"order": self.lytax[0]}
        if re.fullmatch(r"/api/orders/\d+/payment", path):
            self.lytax[0]["payment"]["status"] = "Submitted"
            return 200, {"message": "Payment details submitted.", "status": "Submitted"}
        if path.startswith("/api/virtual-numbers/catalog"):
            scope = "usa" if "scope=usa" in path else "global"
            return 200, {"scope": scope, "country_filter": None, "countries": COUNTRIES if scope == "global" else [], "services": CATALOG[scope], "services_total": len(CATALOG[scope]), "select_country": False, "hint": ""}
        if path == "/api/virtual-numbers/orders" and method == "POST":
            self.vn = {"payment_status": "Pending", "order_status": "Awaiting Payment"}
            return 201, {"message": "Order created.", "order": self.vn_json()}
        if path == "/api/virtual-numbers/orders":
            return 200, {"orders": [self.vn_json()] if self.vn else []}
        m = re.fullmatch(r"/api/virtual-numbers/orders/7(?:/(\w+))?", path)
        if m and self.vn:
            act = m.group(1)
            if act is None:
                return 200, {"order": self.vn_json()}
            if act == "payment":
                self.vn.update(payment_status="Submitted", order_status="Payment Submitted", ref=body.get("payment_reference"), sender=body.get("sender_name"))
                return 200, {"message": "Payment details submitted.", "order": self.vn_json()}
            if act == "activate":
                assert self.vn["order_status"] == "Ready", "activate called before verification"
                self.vn.update(order_status="Active", expires_at="2026-12-18T10:20:00+00:00")
                return 200, {"message": "Your number is ready.", "order": self.vn_json()}
            if act == "poll":
                return 200, {"order": self.vn_json(), "polled": True}
            if act == "cancel":
                self.vn["order_status"] = "Cancelled"
                return 200, {"message": "Cancelled", "order": self.vn_json()}
        return 404, {"message": "Not found: " + path}


def main():
    mock = Mock()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    results = []

    def check(name, ok, extra=""):
        results.append((name, bool(ok)))
        print(("PASS " if ok else "FAIL ") + name + (" — " + str(extra) if extra else ""))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        origin = base

        def api_route(route):
            req = route.request
            cors = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true", "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Allow-Methods": "GET, POST, OPTIONS"}
            if req.method == "OPTIONS":
                return route.fulfill(status=204, headers=cors)
            path = req.url[len(API):]
            body = {}
            try:
                body = req.post_data_json or {}
            except Exception:
                pass
            mock.log.append((req.method, path))
            status, data = mock.handle(req.method, path, body)
            route.fulfill(status=status, headers=cors, content_type="application/json", body=json.dumps(data))

        page.route(API + "/**", api_route)

        def shot(name):
            page.wait_for_timeout(350)
            page.screenshot(path=os.path.join(SHOTS, name + ".png"))

        def no_hscroll(label):
            w = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
            check(f"no horizontal scroll: {label}", w[0] <= w[1], w)

        # ---- landing (logged out, zero API calls except lazy support config)
        page.goto(base + "/index.html")
        page.wait_for_selector("text=Create account")
        shot("m-landing"); no_hscroll("landing")
        check("logo image loaded", page.evaluate("document.getElementById('logo').naturalWidth > 0"))
        check("landing makes no /api/me call when logged out", ("GET", "/api/me") not in mock.log, mock.log)

        # ---- register -> home
        page.click("text=Create account >> nth=0")
        page.fill("#ru", "tunde"); page.fill("#re", "tunde@example.com"); page.fill("#rp", "correct-horse-1"); page.fill("#rc", "correct-horse-1")
        mock.log.clear()
        page.click("button[type=submit]")
        page.wait_for_selector("text=Hi, tunde")
        shot("m-home"); no_hscroll("home")
        calls = [c for c in mock.log]
        check("register response used directly (no /api/me)", ("GET", "/api/me") not in calls, calls)
        check("login/register path did not preload services or catalogue", not any(("services" in c[1] or "catalog" in c[1]) for c in calls), calls)

        # ---- logout then login: exactly one login call, dashboard from response
        page.click("a.av"); page.click("text=Log out")
        page.wait_for_selector("text=Create account")
        page.click("text=Log in >> nth=0")
        page.fill("#le", "tunde@example.com"); page.fill("#lp", "correct-horse-1")
        mock.log.clear()
        page.click("button[type=submit]")
        page.wait_for_selector("text=Hi, tunde")
        page.wait_for_timeout(500)
        logins = [c for c in mock.log if c[1] == "/api/login"]
        check("exactly one login request", len(logins) == 1, mock.log)
        check("no /api/me, /api/services or catalogue on login", not any(c[1] in ("/api/me", "/api/services") or "catalog" in c[1] for c in mock.log), mock.log)

        # ---- services (lazy) and new order
        page.click("#tabbar >> text=Services")
        page.wait_for_selector("text=Instagram Followers (Real)")
        check("services requested when Services opens", ("GET", "/api/services") in mock.log)
        shot("m-services"); no_hscroll("services")
        page.click("[data-act=svplat][data-v=TikTok]")
        check("platform chip filters services", page.locator("#svList .card").count() == 1)
        page.click("[data-act=svplat][data-v='']")
        page.locator("text=Order >> nth=1").first.click() if False else page.locator("#svList a.btn:has-text('Order')").nth(1).click()
        page.wait_for_selector("#oq")
        page.fill("#ol", "https://instagram.com/tunde"); page.fill("#oq", "1000")
        check("live price preview", "600.00" in page.inner_text("#oprice"), page.inner_text("#oprice"))
        shot("m-new-order")
        page.click("button:has-text('Place order')")
        page.wait_for_selector("text=Pay for order #3")
        check("payment card shows bank, amount and code", all(t in page.inner_text("#noPay") for t in ("OPay", "8012345678", "ZB-11AA22BB33", "600.00")))
        shot("m-lytax-pay")
        page.fill("#noPay input[name=sender_name]", "Tunde A"); page.fill("#noPay input[name=payment_reference]", "REF123456")
        page.click("text=I have made the transfer")
        page.wait_for_selector("text=Checking payment")

        # ---- virtual numbers marketplace
        page.click("#tabbar >> text=Numbers")
        page.wait_for_selector("text=WhatsApp")
        shot("m-numbers"); no_hscroll("numbers")
        body = page.inner_text("#vgrid")
        check("customer view hides provider terms", not re.search(r"novasolution|provider|server|health", body, re.I))
        check("out-of-stock hidden by default, shown when filter off", "Google" not in body)
        page.click("[data-act=vavail]")
        check("filter off reveals out-of-stock (button disabled)", page.locator("button[data-act=vorder][disabled]").count() == 1)
        page.click("[data-act=vavail]")
        page.fill("#vq", "telegram")
        check("search filters cards", page.locator("#vgrid article").count() == 1)
        page.fill("#vq", "")
        page.click("[data-act=vscope][data-v=usa]")
        page.wait_for_selector("text=Instagram")
        page.click("[data-act=vscope][data-v=global]")
        page.wait_for_selector("text=WhatsApp")
        page.locator("button[data-act=vorder]").first.click()
        shot("m-order-sheet")
        page.click("[data-act=vconfirm]")
        page.wait_for_selector("text=Pay by bank transfer")
        shot("m-num-awaiting-payment"); no_hscroll("number order awaiting")
        check("number order shows exact amount, bank, code, order number", all(t in page.inner_text("#nb") for t in ("500.00", "8012345678", "ZV-ABC123DEF4", "Order #7")))
        page.fill("#nb input[name=sender_name]", "Tunde A"); page.fill("#nb input[name=payment_reference]", "OPAY-998877")
        page.click("text=I have made the transfer")
        page.wait_for_selector("text=checking your transfer")
        shot("m-num-submitted")
        check("no Get Number before verification", page.locator("button[data-act=nactivate]").count() == 0)

        # ---- admin verifies (mocked), customer page picks it up on its poll
        mock.vn.update(payment_status="Verified", order_status="Ready")
        page.wait_for_selector("text=GET NUMBER", timeout=9000)
        check("exact verified message", "Your payment has been verified. Tap Get Number whenever you're ready." in page.inner_text("#nb"))
        shot("m-num-ready")
        page.click("button[data-act=nactivate]")
        page.wait_for_selector("text=+1 604 555 0142")
        check("phone number shown from provider data", True)
        mock.vn_msgs.append({"text": "Your WhatsApp code is 482913", "otp": "482913", "received_at": NOW})
        page.click("text=Refresh messages")
        page.wait_for_selector("text=482913")
        check("OTP message displayed", True)
        check("expiry countdown present (from expires_at)", re.search(r"\d+:\d\d|Expired", page.inner_text("#cd")) is not None, page.inner_text("#cd"))
        shot("m-num-active"); no_hscroll("number active")
        check("GET NUMBER activate called once", sum(1 for c in mock.log if c[1].endswith("/activate")) == 1)

        # ---- orders (separate tabs)
        page.click("#tabbar >> text=Orders")
        page.wait_for_selector("text=Instagram Likes")
        page.click("[data-act=otab][data-v=numbers]")
        page.wait_for_selector("text=WhatsApp")
        check("orders tabs are separate", "Instagram Likes" not in page.inner_text("#ol"))
        shot("m-orders-numbers")

        # ---- desktop
        page.set_viewport_size({"width": 1280, "height": 800})
        page.evaluate("location.hash='#/home'")
        page.wait_for_selector("text=Hi, tunde")
        check("desktop top nav visible, tab bar hidden", page.locator("#dnav").is_visible() and not page.locator("#tabbar").is_visible())
        shot("d-home")
        page.evaluate("location.hash='#/numbers'"); page.wait_for_selector("text=WhatsApp"); shot("d-numbers"); no_hscroll("desktop numbers")
        page.evaluate("location.hash='#/numbers/order/7'"); page.wait_for_selector("text=+1 604 555 0142"); shot("d-num-active")
        page.evaluate("location.hash='#/services'"); page.wait_for_selector("text=TikTok Views"); shot("d-services")

        # ---- session expiry -> login
        mock.logged_in = False
        page.evaluate("location.hash='#/numbers/order/7'")  # uncached GET => real 401
        page.wait_for_selector("text=Welcome back")
        check("401 returns to login", True)

        # ---- small phone
        page.set_viewport_size({"width": 360, "height": 740})
        page.evaluate("location.hash='#/'"); page.wait_for_selector("text=Create account"); no_hscroll("360px landing")

        real = [e for e in errors if "401" not in e]  # the deliberate session-expiry step logs one browser 401
        check("no console errors", not real, real)
        browser.close()
    srv.shutdown()
    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
