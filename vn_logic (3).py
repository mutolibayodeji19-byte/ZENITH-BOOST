"""Pure (framework-free) logic for ZENITH BOOST Virtual Numbers.

Nothing in this module touches the database, Flask or the network, so it can be
unit-tested anywhere. It covers:

* price maths (provider kobo -> customer kobo, fixed 100% markup)
* catalogue normalisation
* classification of provider HTTP failures (definitely-not-purchased vs uncertain)
* defensive parsing of provider session / poll responses

IMPORTANT: NovaSolution has not supplied a response schema for
``POST /numbers/sessions`` or ``POST /numbers/sessions/{id}/poll``. Parsing below
only reads keys that are present in the payload and never fabricates values. The
whole raw payload is stored by the caller so nothing is lost. If a payload has no
recognisable phone number the activation is flagged for admin review instead of
being shown to the customer as if it worked.
"""
import hashlib
import re
from datetime import datetime, timezone

NUMBERS_MARKUP_MULTIPLIER = 2  # fixed 100% markup, integer maths in kobo

# ---- order / payment state names (single source of truth) -------------------
PAY_PENDING = "Pending"
PAY_SUBMITTED = "Submitted"
PAY_VERIFIED = "Verified"
PAY_REJECTED = "Rejected"

ST_AWAITING_PAYMENT = "Awaiting Payment"
ST_PAYMENT_SUBMITTED = "Payment Submitted"
ST_PAYMENT_REJECTED = "Payment Rejected"
ST_READY = "Ready"  # payment verified, waiting for customer to tap Get Number
ST_SUBMITTING = "Submitting"
ST_UNCERTAIN = "Submission Uncertain"
ST_ACTIVE = "Active"
ST_COMPLETED = "Completed"
ST_CANCELLED = "Cancelled"
ST_EXPIRED = "Expired"
ST_FAILED = "Failed"

TERMINAL_STATES = {ST_COMPLETED, ST_CANCELLED, ST_EXPIRED, ST_FAILED, ST_PAYMENT_REJECTED}

VERIFIED_MESSAGE = "Your payment has been verified. Tap Get Number whenever you're ready."


def customer_price_kobo(provider_price_kobo):
    """provider kobo -> customer kobo. Integer maths, never floats."""
    value = int(provider_price_kobo)
    if value < 0:
        raise ValueError("negative price")
    return value * NUMBERS_MARKUP_MULTIPLIER


def kobo_to_naira(kobo):
    return int(kobo) / 100.0


def parse_price_minor(raw):
    """Provider price_minor -> int kobo, or None if unusable."""
    try:
        if isinstance(raw, bool):
            return None
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value != value or value <= 0 or value > 10 ** 12:
        return None
    return int(round(value))


_UNAVAILABLE_HEALTH = {"down", "offline", "unavailable", "disabled", "outage", "failing"}


def normalise_catalog_service(item):
    """Provider catalogue row -> internal row (kobo ints). None if unusable."""
    if not isinstance(item, dict) or item.get("id") is None:
        return None
    # NovaSolution docs: rank_price_minor is what this account is charged; price_minor is the list price.
    kobo = parse_price_minor(item.get("rank_price_minor"))
    if kobo is None:
        kobo = parse_price_minor(item.get("price_minor"))
    if kobo is None:
        return None
    stock = item.get("stock")
    if isinstance(stock, bool) or not isinstance(stock, (int, float)):
        stock = None
    else:
        stock = int(stock)
    health = str(item.get("health") or "").strip().lower()
    available = not (stock is not None and stock <= 0) and health not in _UNAVAILABLE_HEALTH
    return {
        "service_id": item["id"],
        "name": str(item.get("name") or "Virtual number")[:160],
        "country": str(item.get("country") or "")[:60],
        "stock": stock,
        "available": available,
        "provider_price_kobo": kobo,
        "customer_price_kobo": customer_price_kobo(kobo),
    }


def public_service(row):
    """What a customer may see. No provider ids/prices/servers."""
    return {
        "ref": row["service_id"],
        "name": row["name"],
        "country": row["country"],
        "price_ngn": kobo_to_naira(row["customer_price_kobo"]),
        "price_kobo": row["customer_price_kobo"],
        "stock": row["stock"],
        "available": row["available"],
    }


def normalise_country_list(raw):
    out = []
    if not isinstance(raw, list):
        return out
    for c in raw:
        if isinstance(c, str) and c.strip():
            out.append({"value": c.strip().lower(), "label": c.strip()})
        elif isinstance(c, dict):
            value = c.get("slug") or c.get("code") or c.get("id") or c.get("name")
            label = c.get("name") or c.get("label") or value
            if value is not None and label is not None:
                out.append({"value": str(value).lower(), "label": str(label)})
    return out


# ---- provider failure classification ---------------------------------------
def classify_create_failure(status):
    """Return 'definite' if the provider certainly did NOT create a session, else 'uncertain'.

    4xx (auth, validation, insufficient balance, rate limit, not found) are decisive
    rejections. Anything else - timeouts, connection loss, 5xx, 0/None - may have
    purchased a number, so the order must go to Submission Uncertain and never be
    retried automatically.
    """
    try:
        status = int(status)
    except (TypeError, ValueError):
        return "uncertain"
    # 409 = "an order with the same Idempotency-Key is still processing" (NovaSolution docs): it may exist, so uncertain.
    if 400 <= status < 500 and status not in (408, 409):
        return "definite"
    return "uncertain"


def is_no_stock_error(perr):
    """True for the supplier's "No live number on this server right now. Try another server." style 422."""
    if not isinstance(perr, dict) or int(perr.get("status") or 0) not in (422,):
        return False
    m = str(perr.get("message") or "").lower()
    return int(perr.get("status") or 0) == 422 and any(w in m for w in ("no live number", "another server", "out of stock", "no stock", "not in stock", "unavailable"))


def customer_error_for_status(status):
    """Customer-safe text. Never leaks provider names or raw provider messages."""
    try:
        status = int(status)
    except (TypeError, ValueError):
        status = 0
    if status == 402:
        return "This service is temporarily unavailable. Your payment is safe - please try again later or contact support."
    if status in (400, 404, 405, 410, 422):
        return "This number is not available right now. Your payment is safe - please try again shortly or contact support."
    if status == 429:
        return "Too many requests. Please wait a moment and try again."
    if status in (401, 403):
        return "This service is temporarily unavailable. Your payment is safe - please contact support."
    return "We could not confirm your number yet. Please do not pay again - our team is checking and will resolve it."


# ---- parsing helpers --------------------------------------------------------
def _unwrap(payload):
    """Providers often nest the object under data/session/order. Return the richest dict."""
    if not isinstance(payload, dict):
        return {}
    for key in ("session", "data", "order", "activation"):
        inner = payload.get(key)
        if isinstance(inner, dict):
            merged = dict(payload)
            merged.update(inner)
            return merged
    return payload


def _first(d, keys):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return None


def parse_datetime(value):
    """ISO-8601 string or epoch seconds/millis -> aware UTC datetime, else None."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            v = float(value)
            if v > 10 ** 11:
                v /= 1000.0
            return datetime.fromtimestamp(v, tz=timezone.utc)
        s = str(value).strip()
        if re.fullmatch(r"\d{9,13}(\.\d+)?", s):
            return parse_datetime(float(s))
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def map_provider_status(raw):
    """Map a provider status string to a local state, or None when unrecognised."""
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if not s:
        return None
    if "cancel" in s or "refund" in s:
        return ST_CANCELLED
    if "expire" in s or "timeout" in s or "timed_out" in s:
        return ST_EXPIRED
    if any(w in s for w in ("complete", "received", "success", "finish", "done", "fulfilled")):
        return ST_COMPLETED
    if any(w in s for w in ("fail", "error", "reject")):
        return ST_FAILED
    if any(w in s for w in ("wait", "pending", "active", "process", "open", "await", "running")):
        return ST_ACTIVE
    return None


def parse_session_payload(payload):
    """Extract the facts we persist from a create / poll / order response.

    Reads only keys that are present; never fabricates. ``raw_ok`` is True when the response
    carries at least a provider session id or order number (so the purchase is traceable).
    The phone number is optional: a still-pending activation has none yet and the poll fills it in.
    """
    d = _unwrap(payload)
    sess = payload.get("session") if isinstance(payload, dict) and isinstance(payload.get("session"), dict) else None
    session_id = None
    if sess:
        session_id = _first(sess, ("id", "session_id", "sessionId"))
    if session_id is None:
        session_id = _first(d, ("session_id", "sessionId"))  # a bare "id" may be an ORDER id, so it is not trusted here
    order_number = _first(d, ("order_number", "orderNumber"))
    if order_number is None and isinstance(d.get("order"), (dict, str)):
        o = d["order"]
        order_number = o if isinstance(o, str) else _first(o, ("number", "order_number", "orderNumber"))
    if order_number is None and sess is None:
        n = d.get("number")
        if isinstance(n, str) and re.search(r"[A-Za-z]", n):
            order_number = n
    phone = _first(d, ("phone_number", "phoneNumber", "phone", "msisdn", "mobile"))
    if phone is None and sess:
        n = sess.get("number")  # NovaSolution: "your number is +{session.number}" (digits, no plus)
        if isinstance(n, (str, int)) and not isinstance(n, bool) and re.fullmatch(r"\d{6,15}", str(n).strip()):
            phone = "+" + str(n).strip()
    status_text = _first(d, ("status", "state"))
    expires = parse_datetime(_first(d, ("expires_at", "expiresAt", "expiry", "expires")))
    result = {
        "provider_session_id": str(session_id) if session_id is not None else None,
        "provider_order_number": str(order_number) if order_number is not None else None,
        "phone_number": str(phone).strip()[:40] if phone is not None else None,
        "country": _first(d, ("country", "country_name")),
        "status_text": str(status_text) if status_text is not None else None,
        "expires_at": expires,
        "messages": parse_messages(payload),
    }
    result["raw_ok"] = bool(result["provider_session_id"] or result["provider_order_number"])
    return result


_OTP_RE = re.compile(r"(?<!\d)(\d{4,8})(?!\d)")


def extract_otp(text):
    m = _OTP_RE.search(text or "")
    return m.group(1) if m else None


def parse_messages(payload):
    """Return [{'provider_message_id','message_text','otp','received_at','fingerprint'}]."""
    d = _unwrap(payload)
    candidates = None
    for key in ("messages", "sms", "inbox", "codes"):
        if isinstance(d.get(key), list):
            candidates = d[key]
            break
    if candidates is None and isinstance(payload, dict) and isinstance(payload.get("messages"), list):
        candidates = payload["messages"]
    out = []
    code_holder = payload.get("session") if isinstance(payload, dict) and isinstance(payload.get("session"), dict) else d
    code = code_holder.get("code") if isinstance(code_holder, dict) else None
    if code not in (None, "") and not isinstance(code, (dict, list, bool)):
        code = str(code).strip()[:32]
        out.append({"provider_message_id": None, "message_text": "Verification code: " + code, "otp": code, "received_at": None,
                    "fingerprint": hashlib.sha256(("code|" + code).encode()).hexdigest()[:40]})
    for m in candidates or []:
        if isinstance(m, str):
            text, mid, otp, when = m, None, None, None
        elif isinstance(m, dict):
            text = _first(m, ("text", "message", "body", "sms", "content"))
            mid = _first(m, ("id", "message_id"))
            otp = _first(m, ("otp", "code"))
            when = parse_datetime(_first(m, ("received_at", "created_at", "timestamp", "date")))
        else:
            continue
        if text is None and otp is None:
            continue
        text = str(text) if text is not None else ""
        otp = str(otp) if otp is not None else None  # only what the provider supplied
        fp_src = f"{mid}|{text}|{otp}|{when.isoformat() if when else ''}"
        out.append({
            "provider_message_id": str(mid)[:100] if mid is not None else None,
            "message_text": text[:2000],
            "otp": otp[:32] if otp else None,
            "received_at": when,
            "fingerprint": hashlib.sha256(fp_src.encode()).hexdigest()[:40],
        })
    return out
