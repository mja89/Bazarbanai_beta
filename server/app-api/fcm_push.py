"""
ارسال نوتیفیکیشن FCM به کلاینت‌ها.

توکن‌های دستگاه‌ها در جدول fcm_tokens ذخیره می‌شوند.
هنگام صدور سیگنال جدید یا رویدادهای دیگر، تابع send_push فراخوانی می‌شود.
"""
import json
import os
import sys
import threading
import urllib.request
import urllib.parse
from pathlib import Path

import db_helper

try:
    import jwt
    from cryptography.hazmat.primitives import serialization
    HAS_CRYPTO = True
except ImportError:
    HAS_CRYPTO = False

SERVICE_ACCOUNT_FILE = str(Path(__file__).parent / "firebase-service-account.json")
PROJECT_ID = "bazarbanai-8b2c8"
FCM_ENDPOINT = f"https://fcm.googleapis.com/v1/projects/{PROJECT_ID}/messages:send"

_lock = threading.Lock()
_service_account = None
_token_cache = {"token": None, "expires": 0}


def _fcm_disabled():
    flag = os.environ.get("DISABLE_FCM", "").strip().lower()
    if flag in ("1", "true", "yes", "on"):
        return True
    db_path = os.environ.get("BAZARBAN_DB", "")
    if db_path and (db_path.startswith("/tmp/") or "/tmp/" in db_path):
        return True
    script = os.path.basename(sys.argv[0] or "")
    return script.startswith("test_") or script.startswith("backtest")


def _load_service_account():
    global _service_account
    if _service_account is None:
        with open(SERVICE_ACCOUNT_FILE, "r", encoding="utf-8") as f:
            _service_account = json.load(f)
    return _service_account


def _make_access_token():
    """ساخت OAuth2 access token با استفاده از service account (JWT)."""
    import time
    now = int(time.time())
    if _token_cache["token"] and _token_cache["expires"] - now > 60:
        return _token_cache["token"]

    if not HAS_CRYPTO:
        raise RuntimeError("jwt/cryptography not installed")

    sa = _load_service_account()
    now = int(time.time())
    payload = {
        "iss": sa["client_email"],
        "scope": "https://www.googleapis.com/auth/firebase.messaging",
        "aud": "https://oauth2.googleapis.com/token",
        "exp": now + 3600,
        "iat": now,
    }
    private_key = serialization.load_pem_private_key(
        sa["private_key"].encode("utf-8"), password=None
    )
    assertion = jwt.encode(payload, private_key, algorithm="RS256")

    data = urllib.parse.urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": assertion,
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        result = json.loads(resp.read().decode("utf-8"))

    _token_cache["token"] = result["access_token"]
    _token_cache["expires"] = now + int(result.get("expires_in", 3600))
    return _token_cache["token"]


def _send_fcm_message(message):
    """ارسال یک پیام به FCM API v1. برمیگرداند (ok, error)."""
    if _fcm_disabled():
        return True, None
    try:
        access_token = _make_access_token()
    except Exception as e:
        print(f"[fcm] access token failed: {e}")
        return False, str(e)

    body = json.dumps({"message": message}).encode("utf-8")
    req = urllib.request.Request(
        FCM_ENDPOINT,
        data=body,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
            return True, None
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        print(f"[fcm] HTTP {e.code}: {detail[:200]}")
        if e.code in (404, 403):
            return False, "invalid_token"
        return False, detail[:200]
    except Exception as e:
        print(f"[fcm] send error: {e}")
        return False, str(e)


# ---------------------------------------------------------------------------
# ثبت/حذف توکن
# ---------------------------------------------------------------------------

def register_token(device_id, token, platform="android"):
    """ثبت یا تمدید توکن FCM یک دستگاه."""
    if _fcm_disabled():
        return {"success": True, "disabled": True}
    def _write(conn):
        conn.execute(
            "INSERT OR REPLACE INTO fcm_tokens (device_id, token, platform, updated_at) "
            "VALUES (?, ?, ?, datetime('now'))",
            (device_id, token, platform),
        )
    db_helper.atomic_update(_write)
    return {"success": True}


def unregister_token(token):
    if _fcm_disabled():
        return {"success": True, "disabled": True}
    def _write(conn):
        conn.execute("DELETE FROM fcm_tokens WHERE token = ?", (token,))
    db_helper.atomic_update(_write)
    return {"success": True}


def _tokens_for_device(device_id):
    """توکن‌های یک دستگاه خاص."""
    if _fcm_disabled():
        return []
    rows = db_helper.read_query(
        "SELECT token FROM fcm_tokens WHERE device_id = ?",
        (device_id,),
    )
    return [r["token"] for r in rows]


def _all_tokens():
    if _fcm_disabled():
        return []
    rows = db_helper.read_query("SELECT token, device_id FROM fcm_tokens")
    return [(r["token"], r["device_id"]) for r in rows]


def _delete_invalid_token(token):
    def _write(conn):
        conn.execute("DELETE FROM fcm_tokens WHERE token = ?", (token,))
    db_helper.atomic_update(_write)


# ---------------------------------------------------------------------------
# رویدادها — هر تابع زیر یک type مشخص می‌فرستد
# ---------------------------------------------------------------------------

def _build_and_send(token, msg_type, title, text, open_target, data=None):
    if _fcm_disabled():
        return True, None
    extra = data or {}
    message = {
        "token": token,
        "android": {"priority": "high"},
        "data": {
            "type": msg_type,
            "title": title,
            "text": text,
            "open": open_target,
            **extra,
        },
    }
    return _send_fcm_message(message)


# بازار کریپتو دو سطل مستقل دارد؛ اعلان باید «اسپات»/«فیوچرز» را نشان دهد
# ولی لینک عمیق همان بازار «crypto» باشد تا اپ درست باز شود.
_MARKET_APP = {
    "crypto": "crypto", "crypto_spot": "crypto", "crypto_futures": "crypto",
    "forex": "forex", "tehran": "tehran",
}
_MARKET_LABEL = {
    "crypto": "کریپتو", "crypto_spot": "اسپات", "crypto_futures": "فیوچرز",
    "forex": "فارکس", "tehran": "بازار تهران",
}


def _app_market(market):
    return _MARKET_APP.get(market, market)


def _market_label(market):
    return _MARKET_LABEL.get(market, market)


def _signal_push(msg_type, market, title, text, extra=None):
    app_market = _app_market(market)
    _broadcast(msg_type, title, text, f"signals:{app_market}",
               {"market": app_market, "bucket": market, **(extra or {})}, vip_only=True)


def send_new_signal(market, symbol, name_fa, signal_type):
    """هنگام صدور سیگنال جدید — فقط به دستگاه‌های VIP."""
    if _fcm_disabled():
        return
    direction = "فروش" if signal_type == "SELL" else "خرید"
    title = f"سیگنال {direction} جدید ({_market_label(market)})"
    text = f"{name_fa} ({symbol}) — برای جزئیات ضربه بزنید"
    _signal_push("new_signal", market, title, text)


def send_near_entry(market, symbol, name_fa, entry_price, current_price):
    if _fcm_disabled():
        return
    title = "نزدیک شدن به نقطه ورود"
    text = f"{name_fa} ({symbol}) نزدیک ورود است — آماده معامله باشید"
    _signal_push("near_entry", market, title, text)


def send_entry_touched(market, symbol, name_fa):
    if _fcm_disabled():
        return
    title = "ورود به معامله"
    text = f"{name_fa} ({symbol}) وارد معامله شد"
    _signal_push("entry_touched", market, title, text)


def send_tp_sl(market, symbol, name_fa, status, pnl=None, pips=None):
    if _fcm_disabled():
        return
    title_map = {
        "TP1_HIT": "حد سود اول فعال شد",
        "TP2_HIT": "حد سود دوم فعال شد",
        "SL_HIT": "حد ضرر فعال شد",
        "BREAK_EVEN": "معامله سر به سر بسته شد",
    }
    title = title_map.get(status, "وضعیت معامله تغییر کرد")
    if market == "forex" and pips is not None:
        pnl_text = f" (سود/زیان: {pips:.1f} پیپ)"
    elif pnl is not None:
        pnl_text = f" (سود/زیان: {pnl:.2f}٪)"
    else:
        pnl_text = ""
    text = f"{name_fa} ({symbol}){pnl_text}"
    _signal_push("tp_sl", market, title, text)


def send_vip_expiry(device_id, days):
    """یادآوری پایان اشتراک — فقط به همان دستگاه."""
    if _fcm_disabled():
        return
    if days <= 1:
        title = "پایان اشتراک نزدیک است"
        text = "اشتراک VIP شما فردا به پایان می‌رسد — تمدید کنید"
    else:
        title = "پایان اشتراک نزدیک است"
        text = f"فقط {days} روز تا پایان اشتراک VIP مانده است"
    for token in _tokens_for_device(device_id):
        _build_and_send(token, "vip_expiry", title, text, "vip")


def send_app_message(scope, device_id, title, text):
    """پیام صندوق — عمومی برای همه دستگاه‌ها، خصوصی فقط برای همان دستگاه."""
    if _fcm_disabled():
        return
    if scope == "private":
        if not device_id:
            return
        for token in _tokens_for_device(device_id):
            _build_and_send(token, "message", title, text, "messages")
    else:
        _broadcast("message", title, text, "messages", vip_only=False)


def _broadcast(msg_type, title, text, open_target, data=None, vip_only=False):
    """ارسال به همه (یا فقط VIPها)."""
    if _fcm_disabled():
        return
    rows = _all_tokens()
    if not rows:
        return
    for token, device_id in rows:
        if vip_only and not _is_vip(device_id):
            continue
        ok, err = _build_and_send(token, msg_type, title, text, open_target, data)
        if not ok and err == "invalid_token":
            _delete_invalid_token(token)


def _is_vip(device_id):
    """آیا این دستگاه اشتراک VIP فعال دارد؟"""
    rows = db_helper.read_query(
        "SELECT expires_at FROM users WHERE device_id = ? ORDER BY expires_at DESC LIMIT 1",
        (device_id,),
    )
    if not rows:
        return False
    import time
    expires_at = rows[0]["expires_at"] or 0
    return expires_at == -1 or expires_at > time.time()
