"""UI check for the admin dashboard (Playwright, stateful MOCKED API; nothing real is contacted).
Run: python tests/ui_admin_check.py [screenshot_dir]"""
import functools, http.server, json, os, re, sys, threading
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "tests", "shots-admin")
os.makedirs(SHOTS, exist_ok=True)
API = "https://zenith-boost-api.onrender.com"
ADMIN = {"id": 1, "username": "owner", "email": "owner@example.com", "is_admin": True, "created_at": "2026-10-01T09:00:00+00:00"}
T = "2026-12-18T10:00:00+00:00"


def mkpay(i, status, order_id):
    return {"id": i, "order_id": order_id, "customer": f"c{i}@example.com", "username": f"cust{i}", "service_name": "WhatsApp", "country": "Canada", "amount_ngn": 500.0,
            "payment_code": f"ZV-CODE{i}", "payment_reference": f"OPAY{i}", "sender_name": "Ada Obi", "payment_note": "", "status": status,
            "order_status": "Payment Submitted" if status == "Submitted" else "Ready", "admin_note": None, "created_at": T, "submitted_at": T, "verified_at": None}


def mkorder(i, st, pay="Verified", **kw):
    o = {"id": i, "customer": f"c{i}@example.com", "username": f"cust{i}", "service_name": "WhatsApp", "country": "Canada", "provider_service_id": "12", "provider_price_ngn": 250.0,
         "customer_price_ngn": 500.0, "payment_status": pay, "order_status": st, "activation_status": None, "phone_number": None, "provider_session_id": None,
         "provider_order_number": None, "expires_at": None, "created_at": T, "updated_at": T, "last_error": None, "refund_status": "None", "refunded_ngn": None,
         "refund_note": None, "admin_note": None, "payment": mkpay(i, pay, i)}
    o.update(kw)
    return o


class Mock:
    def __init__(self):
        self.pays = [mkpay(1, "Submitted", 1), mkpay(2, "Submitted", 2)]
        self.orders = {1: mkorder(1, "Payment Submitted", "Submitted"), 2: mkorder(2, "Payment Submitted", "Submitted"),
                       3: mkorder(3, "Submission Uncertain", last_error="Provider result unknown (503): timeout"),
                       4: mkorder(4, "Active", phone_number="+1 604 555 0142", provider_session_id="s4", provider_order_number="MC4", activation_status="waiting", expires_at="2099-01-01T00:00:00Z")}
        self.log = []

    def handle(self, method, path, q, body):
        self.log.append((method, path))
        if path == "/api/me": return 200, ADMIN
        if path == "/api/login": return 200, {"user": ADMIN, "username": "owner"}
        if path == "/api/admin/overview": return 200, {"customers": 42, "orders": 130, "pending_payments": 1, "vn_pending_payments": sum(p["status"] == "Submitted" for p in self.pays), "vn_awaiting_get_number": 0, "vn_active": 1, "vn_uncertain": 1, "markup_percent": 50, "multiplier": 1.5}
        if path == "/api/admin/virtual-numbers/status":
            c = {k: 0 for k in "pending_payment submitted awaiting_get_number active completed failed uncertain cancelled expired rejected refund_review".split()}
            c["submitted"] = sum(p["status"] == "Submitted" for p in self.pays); c["active"] = 1; c["uncertain"] = 1
            return 200, {"configured": True, "mode": "live", "live_ready": True, "counts": c, "total": 4, "message": "Virtual-number supplier connection is ready."}
        if path == "/api/admin/virtual-numbers/payments": return 200, {"payments": self.pays}
        m = re.match(r"/api/admin/virtual-numbers/payments/(\d+)/(confirm|reject)$", path)
        if m:
            p = next(x for x in self.pays if x["id"] == int(m[1]))
            if m[2] == "reject" and not (body.get("admin_note") or "").strip(): return 400, {"message": "Enter a reason for rejecting this payment."}
            p["status"] = "Verified" if m[2] == "confirm" else "Rejected"
            self.orders[p["order_id"]]["payment_status"] = p["status"]
            self.orders[p["order_id"]]["order_status"] = "Ready" if m[2] == "confirm" else "Payment Rejected"
            return 200, {"message": "ok"}
        if path == "/api/admin/virtual-numbers/orders":
            st = (q.get("state") or ["all"])[0]
            rows = list(self.orders.values())
            if st == "active": rows = [o for o in rows if o["order_status"] == "Active"]
            if st == "uncertain": rows = [o for o in rows if o["order_status"] in ("Submission Uncertain", "Submitting")]
            return 200, {"orders": rows}
        m = re.match(r"/api/admin/virtual-numbers/orders/(\d+)$", path)
        if m: o = dict(self.orders[int(m[1])]); o["messages"] = [{"text": "Your code is 481516", "otp": "481516", "received_at": T}] if o["id"] == 4 else []; o["provider_response"] = '{"session":{"id":"s4"}}'; return 200, {"order": o}
        m = re.match(r"/api/admin/virtual-numbers/orders/(\d+)/(note|refund|resolve)$", path)
        if m:
            o = self.orders[int(m[1])]
            if m[2] == "note": o["admin_note"] = "[x] " + body.get("note", "")
            if m[2] == "refund": o["refund_status"] = "Refunded"; o["refunded_ngn"] = body.get("amount_ngn")
            if m[2] == "resolve" and body.get("action") == "not_purchased": o["order_status"] = "Ready"
            return 200, {"message": "Order updated.", "order": o}
        if path == "/api/admin/virtual-numbers/reconcile":
            if body.get("provider_order_number"): return 200, {"mode": "single", "provider_order": {"number": body["provider_order_number"], "status": "processing", "total_minor": 80000}}
            return 200, {"mode": "list", "provider_orders": [{"number": "MC4", "status": "processing", "total_ngn": 500.0, "linked": True}, {"number": "MC9", "status": "processing", "total_ngn": 500.0, "linked": False}]}
        if path == "/api/admin/virtual-numbers/refresh": return 200, {"message": "Virtual numbers catalogue refreshed."}
        if path == "/api/admin/customers": return 200, {"customers": [{"id": 1, "username": "owner", "email": "owner@example.com", "is_admin": True, "created_at": T}]}
        if path == "/api/admin/orders": return 200, {"orders": [{"id": 9, "customer": "a@b.c", "provider": "Lytax", "platform": "Instagram", "service": "Followers", "link": "https://x.y", "quantity": 100, "customer_total": 195.0, "charge": 1, "status": "Pending", "upstream_id": "L9", "payment": {"status": "Verified"}, "created_at": T}]}
        if path == "/api/admin/payments": return 200, {"payments": [{"id": 5, "order_id": 9, "customer": "a@b.c", "username": "a", "service": "Followers", "quantity": 100, "amount": 195.0, "payment_code": "ZB-1", "payment_reference": "R1", "sender_name": "A", "payment_note": "", "status": "Submitted", "order_status": "Awaiting Payment Verification", "created_at": T, "submitted_at": T}]}
        if path == "/api/services": return 200, {"services": [{"id": "101", "name": "IG Followers", "platform": "Instagram", "category": "Followers", "price_per_1000": 1950.0, "min": 100, "max": 5000, "refill": True}]}
        if path == "/api/admin/announcements": return 200, {"announcements": [], "id": 1, "message": "ok"}
        if path == "/api/wallet": return 200, {"currency": "NGN", "balance": 12345.6}
        if path == "/api/logout": return 200, {"message": "bye"}
        return 404, {"message": "unmocked " + path}


def main():
    mock = Mock()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    results, errors = [], []
    def check(name, ok): results.append((name, bool(ok))); print(("PASS " if ok else "FAIL ") + name)
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for label, vp, dsf in (("mobile", {"width": 390, "height": 844}, 2), ("desktop", {"width": 1366, "height": 800}, 1)):
            ctx = br.new_context(viewport=vp, device_scale_factor=dsf)
            page = ctx.new_page()
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(str(e)))
            def api_route(route):
                u = urlparse(route.request.url)
                try: body = json.loads(route.request.post_data or "{}")
                except Exception: body = {}
                if route.request.method == "OPTIONS": return route.fulfill(status=204, headers={"access-control-allow-origin": base, "access-control-allow-credentials": "true", "access-control-allow-headers": "content-type"})
                code, data = mock.handle(route.request.method, u.path, parse_qs(u.query), body)
                route.fulfill(status=code, content_type="application/json", body=json.dumps(data), headers={"access-control-allow-origin": base, "access-control-allow-credentials": "true"})
            page.route(API + "/**", api_route)
            page.goto(base + "/admin.html"); page.wait_for_selector("#app:not(.hidden)", timeout=8000)
            check(f"{label}: dashboard loads for admin", True)
            def go(h):
                page.evaluate(f"location.hash='#/{h}'"); page.wait_for_timeout(500)
            def noscroll(n): check(f"{label}: no horizontal scroll on {n}", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
            noscroll("overview"); page.screenshot(path=f"{SHOTS}/{label}-overview.png")
            for sec in ("num-payments", "num-orders", "activations", "reconcile", "lytax-payments", "lytax-orders", "lytax-services", "customers", "announcements", "settings"):
                go(sec); noscroll(sec)
                if sec in ("num-payments", "num-orders", "reconcile"): page.screenshot(path=f"{SHOTS}/{label}-{sec}.png")
            if label == "desktop":
                go("num-payments")
                check("number payments queue lists 2 submitted", page.locator("[data-act='np-confirm']").count() == 2)
                page.locator("[data-act='np-confirm']").first.click(); page.wait_for_timeout(300)
                dlg = page.locator("[role=dialog]")
                check("confirm shows modal with OPay warning", dlg.count() > 0 and "opay" in dlg.first.inner_text().lower())
                page.get_by_role("button", name=re.compile("^confirm", re.I)).last.click(); page.wait_for_timeout(600)
                check("confirming moved payment to verified (API state)", mock.pays[0]["status"] == "Verified")
                check("confirm never called any provider-buy endpoint", not any("activate" in p for _, p in mock.log))
                page.locator("[data-act='np-reject']").first.click(); page.wait_for_timeout(300)
                page.get_by_role("button", name=re.compile("^reject", re.I)).last.click(); page.wait_for_timeout(300)
                check("reject without reason is blocked", mock.pays[1]["status"] == "Submitted")
                page.locator("#mDialog textarea, [role=dialog] textarea").first.fill("No credit in OPay")
                page.get_by_role("button", name=re.compile("^reject", re.I)).last.click(); page.wait_for_timeout(600)
                check("reject with reason works", mock.pays[1]["status"] == "Rejected")
                go("num-orders"); page.locator("[data-act='no-open']").first.click(); page.wait_for_timeout(500)
                check("inspect drawer opens", page.locator(".drawer").count() > 0)
                page.screenshot(path=f"{SHOTS}/desktop-drawer.png")
                page.keyboard.press("Escape"); page.wait_for_timeout(300)
                go("reconcile"); page.get_by_role("button", name=re.compile("Load provider orders", re.I)).click(); page.wait_for_timeout(500)
                check("reconcile lists provider orders with linked flag", "MC9" in page.inner_text("#providerList"))
                page.screenshot(path=f"{SHOTS}/desktop-reconcile-loaded.png")
            ctx.close()
        br.close()
    srv.shutdown()
    bad = [e for e in errors if "unmocked" not in e]
    check("no console/page errors", not bad)
    if bad: print("\n".join(bad[:8]))
    ok = all(r for _, r in results); print(f"\n{sum(r for _, r in results)}/{len(results)} passed")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
