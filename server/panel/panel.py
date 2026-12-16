#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
پنل مدیریت بازاربان (BazarBan Admin Panel)
============================================
یک پنل وب ساده و امن با کتابخانه استاندارد پایتون (بدون وابستگی خارجی)
که از دیتابیس bazarban.db خوانده و برخی عملیات مدیریتی را انجام می‌دهد.

نصب/اجرا:
    panel/panel.py  →  پورت 8080
    SQLite: /opt/bazarbanai/data/bazarban.db
    لاگین: ADMIN_USERNAME / ADMIN_PASSWORD (از env)

systemd:
    [Service]
    Environment=ADMIN_USERNAME=admin
    Environment=ADMIN_PASSWORD=...
    ExecStart=/usr/bin/python3 /opt/bazarbanai/panel/panel.py
"""
import os
import re
import sqlite3
import sys
import json
import hmac
import hashlib
import time
import html
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app-api"))
import db_schema

PORT = int(os.environ.get("PANEL_PORT", "5353"))
DB_PATH = os.environ.get("PANEL_DB", "/opt/bazarbanai/data/bazarban.db")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "mja89")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "Ma13701372")
SESSION_SECRET = os.environ.get("SESSION_SECRET", "c329be58efe051c0d345db7c4baff3d2e5efe0b7375fdaaa1df698427f50f9b5")
# اتصال پنل به اندپوینت تأیید/رد سرور اصلی
PANEL_API_BASE = os.environ.get("PANEL_API_BASE", "http://127.0.0.1:9000").rstrip("/")
PANEL_BOT_SECRET = os.environ.get("BOT_API_SECRET", "a1fdb69116cdcc770bf881afc2711631a1a2a4f0dcd5ddc4")
# اتصال چت پنل به OmniRoute (همان درگاه مدل سرور اصلی)
OMNIROUTE_API_BASE = os.environ.get("OMNIROUTE_API_BASE", "http://127.0.0.1:20128").strip().rstrip("/")
# زنجیره مدل‌ها: kiro اصلی است؛ بقیه fallback رایگان‌اند
# (اگر یکی rate-limit یا خالی جواب دهد، بعدی تست می‌شود).
DEFAULT_MODEL_CHAIN = (
    "kiro/deepseek-3.2,"
    "openrouter/inclusionai/ling-3.0-flash-fin:free,"
    "oc/space-bunny-free,"
    "openrouter/inclusionai/ling-3.0-flash-sante:free,"
    "openrouter/nvidia/nemotron-3.5-lightning:free"
)
APP_DIR = os.environ.get("Bazarban_APP_DIR", "/opt/bazarbanai/app-api")
_zwnj_fn = [None]


def zwnj_fix(text):
    """نیم‌فاصله‌های مدل‌های رایگان را با همان تابع updater_smart درست می‌کند."""
    if not text:
        return text
    try:
        if _zwnj_fn[0] is None:
            if APP_DIR not in sys.path:
                sys.path.insert(0, APP_DIR)
            from updater_smart import _normalize_persian_text
            _zwnj_fn[0] = _normalize_persian_text
        return _zwnj_fn[0](text)
    except Exception:
        return text


OMNIROUTE_RETRY_GAP = int(os.environ.get("OMNIROUTE_RETRY_GAP", "5"))
OMNIROUTE_MODELS = [m.strip() for m in os.environ.get("OMNIROUTE_MODELS", DEFAULT_MODEL_CHAIN).split(",") if m.strip()]
OMNIROUTE_TIMEOUT = int(os.environ.get("OMNIROUTE_TIMEOUT", "220"))


# ─── مانیتور مدل اصلی (هشدار مرگِ مدل / اتمام سهمیه) ─────────────────────────
# به‌روزرسان هوشمند وضعیت هر مدل را در omniroute_fallback.json می‌نویسد
# (avoid_until + last_error). پنل آن را می‌خواند و اگر مدل اصلی از کار افتاده
# باشد، هشدار بالای همهٔ صفحه‌ها نشان می‌دهد تا مدیر کلید تازه در امنی‌روت
# ثبت کند؛ در این مدت تحلیل با مدل‌های جانشین ادامه می‌یابد.
_ADMIN_ACTION_CODES = {
    401: "کلید یا احراز هویت نامعتبر است",
    402: "سهمیه یا اعتبار مدل تمام شده است",
    403: "دسترسی مدل ممنوع شده است",
    404: "مدل در درگاه پیدا نشد",
}


def _configured_models():
    """مدل‌های پیکربندی‌شدهٔ سرور اصلی را می‌خواند (اول از .env همان سرویس)."""
    try:
        with open(os.path.join(APP_DIR, ".env"), "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("export "):
                    line = line[7:].strip()
                if line.startswith("OMNIROUTE_MODELS="):
                    vals = [m.strip() for m in line.split("=", 1)[1].split(",") if m.strip()]
                    if vals:
                        return vals
    except Exception:
        pass
    return OMNIROUTE_MODELS or ["kiro/deepseek-3.2"]


def _main_model():
    models = _configured_models()
    return models[0] if models else "kiro/deepseek-3.2"


def _model_state():
    try:
        if APP_DIR not in sys.path:
            sys.path.insert(0, APP_DIR)
        from updater_smart import _FALLBACK_STATE_FILE as path
    except Exception:
        path = os.path.join(APP_DIR, "omniroute_fallback.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def model_alert():
    """اگر مدل اصلی فعلاً کنار گذاشته شده باشد، جزئیات هشدار را برمی‌گرداند."""
    state = _model_state()
    now = time.time()
    model = _main_model()
    until = float((state.get("avoid_until") or {}).get(model) or 0)
    if until <= now:
        return None
    info = (state.get("last_error") or {}).get(model) or {}
    return {"model": model, "until": until,
            "code": info.get("code"), "error": info.get("error") or ""}


def _fmt_ts(ts):
    try:
        return datetime.fromtimestamp(float(ts), TEHRAN).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def model_alert_html(msg=""):
    out = ""
    if msg and "|" in msg:
        kind, text = msg.split("|", 1)
        cls = "ma-ok" if kind == "ok" else "ma-err"
        out += f"<div class='model-alert {cls}'>{html.escape(text)}</div>"
    a = model_alert()
    if a:
        code = a.get("code")
        reason = _ADMIN_ACTION_CODES.get(code) or "دسترسی به مدل موقتاً برقرار نیست"
        code_txt = f"کد {code}" if code else "بدون کد خطا"
        out += (
            "<div class='model-alert ma-err'>"
            f"⚠ مدل اصلی «{html.escape(str(a['model']))}» از کار افتاده است "
            f"({html.escape(reason)} — {code_txt}).<br>"
            "تحلیل هشدار هوشمند همچنان با مدل‌های جانشین انجام می‌شود. "
            "اگر دلیل آن اتمام سهمیه یا نامعتبرشدن کلید است، لطفاً در امنی‌روت "
            "کلید تازه ثبت کنید.<br>"
            f"این مدل تا {html.escape(_fmt_ts(a['until']))} دوباره آزمایش نمی‌شود."
            "<form method='post' action='/action/model/check' style='margin-top:10px'>"
            "<button type='submit'>بررسی کلید مدل اصلی</button></form>"
            "</div>"
        )
    return out


def action_model_check():
    """یک پینگ سبک به مدل اصلی می‌زند و وضعیت را در پنل به‌روز می‌کند."""
    model = _main_model()
    url = f"{OMNIROUTE_API_BASE}/v1/chat/completions"
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "پینگ"}],
        "max_tokens": 5,
    }).encode("utf-8")
    mark = None
    try:
        if APP_DIR not in sys.path:
            sys.path.insert(0, APP_DIR)
        from updater_smart import _mark_model_result as mark
    except Exception:
        mark = None
    try:
        req = urllib.request.Request(
            url, data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=40) as r:
            r.read()
        if mark:
            try:
                mark(model, True)
            except Exception:
                pass
        return f"ok|کلید مدل اصلی «{model}» سالم است ✅"
    except Exception as e:
        code = getattr(e, "code", None)
        if mark:
            try:
                mark(model, False, code, str(e))
            except Exception:
                pass
        reason = _ADMIN_ACTION_CODES.get(code) or str(e)[:120]
        ctxt = f" (کد {code})" if code else ""
        return f"err|بررسی ناموفق: {reason}{ctxt}"

# Tehran with a fixed +3:30 offset (Iran has no DST since 1401).
# It was mistakenly timezone.utc, so every panel time was 3h30m behind the app.
TEHRAN = timezone(timedelta(hours=3, minutes=30))


def utcnow_ts():
    return int(time.time())


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def rows(query, params=()):
    c = db()
    try:
        return [dict(r) for r in c.execute(query, params).fetchall()]
    finally:
        c.close()


def one(query, params=()):
    r = rows(query, params)
    return r[0] if r else None


def gregorian_to_jalali(gy, gm, gd):
    """همان تبدیل updater_smart.gregorian_to_jalali تا متن یکسان بماند."""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy if gm > 2 else gy - 1
    days = (355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100)
            + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1])
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def _to_tehran_seconds(ts):
    try:
        ts = int(ts)
        if ts > 10_000_000_000:  # میلی‌ثانیه
            ts = ts // 1000
        return ts if ts > 0 else None
    except (TypeError, ValueError):
        return None


def fmt_date(ts):
    """میلی‌ثانیه یا ثانیه → تاریخ خوانا به تهران (میلادی)"""
    sec = _to_tehran_seconds(ts)
    if sec is None:
        return "—"
    try:
        return datetime.fromtimestamp(sec, TEHRAN).strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError, OverflowError, OSError):
        return "—"


def fmt_date_jalali(ts):
    """میلی‌ثانیه یا ثانیه → تاریخ شمسی به تهران"""
    sec = _to_tehran_seconds(ts)
    if sec is None:
        return "—"
    try:
        d = datetime.fromtimestamp(sec, TEHRAN)
        jy, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
        return "%04d/%02d/%02d %02d:%02d" % (jy, jm, jd, d.hour, d.minute)
    except (ValueError, TypeError, OverflowError, OSError):
        return "—"


def fmt_date_both(ts):
    """میلادی + شمسی در یک سلول (کاربر هر دو را خواسته بود)"""
    g = fmt_date(ts)
    if g == "—":
        return "—"
    return "%s<br><span class='muted-sm'>%s</span>" % (g, fmt_date_jalali(ts))


def fmt_transfer_info(u):
    count = int(u.get("transfer_count") or 0)
    if count <= 0 or not u.get("last_transfer_at"):
        return "—"
    return "در تاریخ %s برای %d بار شناسه دستگاه کاربر تغییر کرد" % (
        fmt_date_jalali(u.get("last_transfer_at")), count
    )


def fmt_date_input(ts):
    """timestamp → YYYY-MM-DD برای input type=date"""
    if ts is None:
        return ""
    try:
        ts = int(ts)
        if ts > 10_000_000_000:  # میلی‌ثانیه
            ts = ts // 1000
        if ts <= 0:
            return ""
        return datetime.fromtimestamp(ts, TEHRAN).strftime("%Y-%m-%d")
    except (ValueError, TypeError, OverflowError):
        return ""


def fmt_amount(n):
    try:
        return f"{int(n):,}"
    except (TypeError, ValueError):
        return "—"


DEFAULT_PLANS = {
    "1m": {"days": 30, "amount": 490000, "label": "۱ ماهه"},
    "3m": {"days": 90, "amount": 990000, "label": "۳ ماهه"},
    "6m": {"days": 180, "amount": 1490000, "label": "۶ ماهه"},
    "12m": {"days": 360, "amount": 2490000, "label": "۱۲ ماهه"},
}

PLANS_JSON = "/opt/bazarbanai/vip-api/plans.json"


def ensure_vip_tables():
    """ساخت جدول‌های VIP اگر در دیتابیس قدیمی وجود نداشتند."""
    db_schema.init_db()
    c = db()
    try:
        c.execute(
            "CREATE TABLE IF NOT EXISTS vip_plans ("
            " plan TEXT PRIMARY KEY, label TEXT, days INTEGER, amount INTEGER, sort INTEGER DEFAULT 0)"
        )
        c.execute("CREATE TABLE IF NOT EXISTS vip_config (key TEXT PRIMARY KEY, value TEXT)")
        c.execute(
            "CREATE TABLE IF NOT EXISTS vip_pending ("
            " ref TEXT PRIMARY KEY, code TEXT, device_id TEXT, plan TEXT, days INTEGER,"
            " amount INTEGER, status TEXT, deposit_id TEXT DEFAULT '',"
            " name TEXT DEFAULT '', phone TEXT DEFAULT '', deposit_card TEXT DEFAULT '',"
            " tracking TEXT DEFAULT '', reference TEXT DEFAULT '',"
            " created_at TEXT, confirmed_at TEXT)"
        )
        c.execute(
            "CREATE TABLE IF NOT EXISTS vip_codes (code TEXT PRIMARY KEY, days INTEGER)"
        )
        c.execute(
            "CREATE TABLE IF NOT EXISTS vip_messages ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT, type TEXT,"
            " name TEXT DEFAULT '', phone TEXT DEFAULT '', recovery_code TEXT DEFAULT '',"
            " deposit_card TEXT DEFAULT '', tracking TEXT DEFAULT '', reference TEXT DEFAULT '',"
            " plan TEXT DEFAULT '', amount INTEGER DEFAULT 0,"
            " old_device_id TEXT DEFAULT '', new_device_id TEXT DEFAULT '',"
            " device_id TEXT DEFAULT '', status TEXT DEFAULT 'pending',"
            " created_at TEXT, resolved_at TEXT)"
        )
        c.commit()
    finally:
        c.close()


def seed_plans():
    """اگر پلن‌ها خالی‌اند، از plans.json (و در نبود آن پیش‌فرض) دیتابیس را پُر کن."""
    ensure_vip_tables()
    c = db()
    try:
        n = c.execute("SELECT COUNT(*) FROM vip_plans").fetchone()[0]
    finally:
        c.close()
    if n > 0:
        return
    card, holder, plans = "", "", DEFAULT_PLANS
    try:
        with open(PLANS_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
        card = data.get("card_number", "") or ""
        holder = data.get("card_holder", "") or ""
        loaded = {}
        for key, meta in (data.get("plans") or {}).items():
            if isinstance(meta, dict):
                loaded[str(key)] = {
                    "days": int(meta.get("days", 30)),
                    "amount": int(meta.get("amount", 0)),
                    "label": meta.get("label", str(key)),
                }
        if loaded:
            plans = loaded
    except (FileNotFoundError, OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    c = db()
    try:
        c.executemany(
            "INSERT OR REPLACE INTO vip_plans (plan, label, days, amount, sort) VALUES (?,?,?,?,?)",
            [(str(k), meta.get("label", str(k)), int(meta.get("days", 30)),
              int(meta.get("amount", 0)), i)
             for i, (k, meta) in enumerate(plans.items())]
        )
        c.execute("INSERT OR REPLACE INTO vip_config (key, value) VALUES ('card_number', ?)", (card,))
        c.execute("INSERT OR REPLACE INTO vip_config (key, value) VALUES ('card_holder', ?)", (holder,))
        c.commit()
    finally:
        c.close()


# ─────────────────── Auth ───────────────────

def make_token(username):
    payload = f"{username}|{utcnow_ts() + 12 * 3600}"
    sig = hmac.new(SESSION_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}|{sig}"


def valid_token(token):
    try:
        parts = token.split("|")
        if len(parts) != 3:
            return False
        username, exp, sig = parts
        expected = hmac.new(SESSION_SECRET.encode(), f"{username}|{exp}".encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return False
        return int(exp) > utcnow_ts()
    except Exception:
        return False


# ─────────────────── Data queries ───────────────────

def user_vip_state(u, now):
    exp = u.get("expires_at")
    plan = str(u.get("subscription_type") or u.get("plan") or "").strip()
    days = u.get("days") or 0
    if exp is None:
        return "وی‌آی‌پی فعال" if (plan or days) else "کاربر عادی"
    try:
        e = int(exp)
    except (TypeError, ValueError):
        e = 0
    if e == -1 or e > now:
        return "وی‌آی‌پی فعال"
    return "وی‌آی‌پی منقضی"


def dashboard_stats():
    now = utcnow_ts()
    users = rows("SELECT * FROM users")
    active = [u for u in users if user_vip_state(u, now) == "وی‌آی‌پی فعال"]
    today_start = now - (now % 86400) + (3 * 3600 + 30 * 60)  # تقریبی شروع روز تهران
    purchases = rows("SELECT * FROM vip_pending WHERE status='awaiting_confirm'")
    pend_count = len(purchases)

    signals = rows(
        "SELECT * FROM signal WHERE status IN ('PENDING','ACTIVE') ORDER BY timestamp DESC"
    )
    active_signals = len(signals)

    closed = rows("SELECT status, COUNT(*) n FROM signal GROUP BY status")
    closed_map = {r["status"]: r["n"] for r in closed}
    profit_signals = closed_map.get("TP1_HIT", 0) + closed_map.get("TP2_HIT", 0)
    loss_signals = closed_map.get("SL_HIT", 0)

    smart = one("SELECT * FROM smart_analysis ORDER BY updatedAt DESC LIMIT 1")

    return {
        "total_users": len(users),
        "active_users": len(active),
        "pending_purchases": pend_count,
        "active_signals": active_signals,
        "profit_signals": profit_signals,
        "loss_signals": loss_signals,
        "last_smart": smart,
    }


def list_users():
    ensure_vip_tables()
    now = utcnow_ts()
    users = rows(
        "SELECT * FROM users ORDER BY COALESCE(updated_at, created_at, 0) DESC, id DESC"
    )
    for u in users:
        state = user_vip_state(u, now)
        u["status"] = state
        u["is_vip"] = state != "کاربر عادی"
    return users


def list_purchases():
    ensure_vip_tables()
    msgs = rows("SELECT * FROM vip_messages WHERE type='purchase' AND status='approved'")
    out = []
    for m in msgs:
        merged = {
            "ref": m.get("ref"),
            "name": m.get("name"),
            "phone": m.get("phone"),
            "plan": m.get("plan"),
            "amount": m.get("amount"),
            "tracking": m.get("tracking"),
            "status": m.get("status"),
            "created_at": m.get("created_at"),
            "resolved_at": m.get("resolved_at"),
        }
        out.append(merged)
    out.sort(key=lambda r: (r.get("created_at") or ""), reverse=True)
    return out


def list_messages():
    ensure_vip_tables()
    return rows("SELECT * FROM vip_messages ORDER BY id DESC LIMIT 200")


def list_signals():
    return rows("SELECT * FROM signal ORDER BY timestamp DESC LIMIT 100")


def list_smart():
    return rows("SELECT * FROM smart_analysis ORDER BY updatedAt DESC LIMIT 20")


# ─────────────────── Admin actions ───────────────────

def action_set_device(code, new_device):
    c = db()
    try:
        # انتقال device اشتراک به دستگاه جدید
        now = utcnow_ts()
        c.execute(
            """UPDATE users SET device_id=?, transfer_count=COALESCE(transfer_count,0)+1,
               last_transfer_at=?, updated_at=? WHERE code=?""",
            (new_device, now, now, code),
        )
        c.commit()
        return c.total_changes > 0
    finally:
        c.close()


def action_set_expiry(code, date_str):
    """تنظیم انقضا با تاریخ YYYY-MM-DD → پایان همان روز (تهران)"""
    try:
        d = datetime.strptime(date_str.strip(), "%Y-%m-%d")
        end_of_day = datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=TEHRAN)
        new_ts = int(end_of_day.timestamp())
    except (ValueError, TypeError):
        return False
    c = db()
    try:
        c.execute("UPDATE vip_used SET expires_at=? WHERE code=?", (new_ts, code))
        c.commit()
        return c.total_changes > 0
    finally:
        c.close()


def action_add_days(code, days):
    """افزودن N روز به انقضای فعلی (یا از حالا اگر انقضا گذشته باشد)"""
    try:
        days = int(days)
    except (TypeError, ValueError):
        return False
    now = utcnow_ts()
    c = db()
    try:
        cur = c.execute("SELECT expires_at FROM vip_used WHERE code=?", (code,)).fetchone()
        base = now
        if cur and cur[0] and int(cur[0]) > now:
            base = int(cur[0])
        new_ts = base + days * 86400
        c.execute("UPDATE vip_used SET expires_at=? WHERE code=?", (new_ts, code))
        c.commit()
        return c.total_changes > 0
    finally:
        c.close()


def action_delete_user(code):
    c = db()
    try:
        c.execute("DELETE FROM vip_used WHERE code=?", (code,))
        c.commit()
        return c.total_changes > 0
    finally:
        c.close()


def action_message_resolve(ref, decision):
    """تأیید/رد از پنل — همان اندپوینت ربات را با راز مشترک صدا می‌زند."""
    ref = (ref or "").strip()
    if not ref:
        return
    path = "/vip/bot/approve" if decision == "approve" else "/vip/bot/reject"
    url = f"{PANEL_API_BASE}{path}"
    body = json.dumps({"ref": ref}).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {PANEL_BOT_SECRET}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
    except Exception as e:
        print(f"[PANEL] خطا در تأیید/رد پیام {ref}: {e}")


def list_plans():
    seed_plans()
    return rows("SELECT * FROM vip_plans ORDER BY sort, plan")


def get_card():
    ensure_vip_tables()
    cfg = {r["key"]: r["value"] for r in rows("SELECT key, value FROM vip_config")}
    return cfg.get("card_number", ""), cfg.get("card_holder", "")


def action_save_plan(plan, label, days, amount, sort):
    ensure_vip_tables()
    key = (plan or "").strip().lower().replace(" ", "_")
    if not key:
        return
    c = db()
    try:
        c.execute(
            "INSERT INTO vip_plans (plan, label, days, amount, sort) VALUES (?,?,?,?,?) "
            "ON CONFLICT(plan) DO UPDATE SET label=excluded.label, days=excluded.days, "
            "amount=excluded.amount, sort=excluded.sort",
            (key, (label or key).strip(), int(days or 0), int(amount or 0), int(sort or 0))
        )
        c.commit()
    finally:
        c.close()


def action_delete_plan(plan):
    ensure_vip_tables()
    c = db()
    try:
        c.execute("DELETE FROM vip_plans WHERE plan=?", (plan,))
        c.commit()
    finally:
        c.close()


def action_save_card(number, holder):
    ensure_vip_tables()
    c = db()
    try:
        c.execute(
            "INSERT INTO vip_config (key, value) VALUES ('card_number', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ((number or "").strip(),)
        )
        c.execute(
            "INSERT INTO vip_config (key, value) VALUES ('card_holder', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ((holder or "").strip(),)
        )
        c.commit()
    finally:
        c.close()


# ─────────────────── چت با مدل + حافظه بلندمدت ───────────────────

def ensure_chat_tables():
    c = db()
    try:
        c.execute("""
            CREATE TABLE IF NOT EXISTS chat_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT DEFAULT '',
                created_at INTEGER DEFAULT 0,
                updated_at INTEGER DEFAULT 0
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at INTEGER DEFAULT 0
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS chat_lessons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lesson TEXT NOT NULL,
                active INTEGER DEFAULT 1,
                created_at INTEGER DEFAULT 0
            )
        """)
        cols = [r[1] for r in c.execute("PRAGMA table_info(chat_messages)")]
        if "session_id" not in cols:
            c.execute("ALTER TABLE chat_messages ADD COLUMN session_id INTEGER DEFAULT 0")
        legacy = c.execute("SELECT COUNT(*) FROM chat_messages WHERE session_id=0").fetchone()[0]
        if legacy:
            ts = utcnow_ts()
            c.execute(
                "INSERT INTO chat_sessions (title, created_at, updated_at) VALUES (?,?,?)",
                ("گفتگوی پیشین", ts, ts),
            )
            sid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            c.execute("UPDATE chat_messages SET session_id=? WHERE session_id=0", (sid,))
        c.commit()
    finally:
        c.close()


def chat_sessions_list(limit=80):
    return rows(
        "SELECT s.id, s.title, s.created_at, s.updated_at, "
        "(SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id) AS messages "
        "FROM chat_sessions s ORDER BY s.updated_at DESC, s.id DESC LIMIT ?",
        (limit,),
    )


def chat_session_new(title=""):
    ts = utcnow_ts()
    title = " ".join(str(title or "").split())[:80] or "گفتگوی جدید"
    c = db()
    try:
        c.execute(
            "INSERT INTO chat_sessions (title, created_at, updated_at) VALUES (?,?,?)",
            (title, ts, ts),
        )
        c.commit()
        return int(c.execute("SELECT last_insert_rowid()").fetchone()[0])
    finally:
        c.close()


def chat_session_touch(session_id, title=None):
    c = db()
    try:
        if title:
            c.execute(
                "UPDATE chat_sessions SET updated_at=?, title=? WHERE id=?",
                (utcnow_ts(), title[:80], int(session_id)),
            )
        else:
            c.execute("UPDATE chat_sessions SET updated_at=? WHERE id=?", (utcnow_ts(), int(session_id)))
        c.commit()
    finally:
        c.close()


def chat_session_rename(session_id, title):
    title = " ".join(str(title or "").split())[:80]
    if not title:
        return False
    c = db()
    try:
        c.execute("UPDATE chat_sessions SET title=? WHERE id=?", (title, int(session_id)))
        c.commit()
        return True
    finally:
        c.close()


def chat_session_delete(session_id):
    c = db()
    try:
        c.execute("DELETE FROM chat_messages WHERE session_id=?", (int(session_id),))
        c.execute("DELETE FROM chat_sessions WHERE id=?", (int(session_id),))
        c.commit()
    finally:
        c.close()


def chat_session_resolve(session_id):
    try:
        sid = int(session_id)
    except (TypeError, ValueError):
        sid = 0
    if sid > 0:
        r = one("SELECT id FROM chat_sessions WHERE id=?", (sid,))
        if r:
            return sid
    return chat_session_new()


def chat_history(session_id, limit=60):
    return rows(
        "SELECT role, content, created_at FROM chat_messages WHERE session_id=? "
        "ORDER BY id DESC LIMIT ?",
        (int(session_id), int(limit)),
    )[::-1]


def other_sessions_context(active_id, limit=6):
    items = [s for s in chat_sessions_list(80) if int(s["id"]) != int(active_id)][:limit]
    items = [s for s in items if int(s.get("messages") or 0) > 0]
    if not items:
        return ""
    out = []
    for s in items:
        msgs = chat_history(s["id"], 4)
        snippet = " ⇄ ".join(
            f"{'مدیر' if m['role'] == 'user' else 'دستیار'}: {' '.join(str(m['content']).split())[:180]}"
            for m in msgs
        )
        out.append(f"- «{s['title']}» ({fmt_date(s['updated_at'])}): {snippet}")
    return "\n".join(out)


def save_chat(session_id, role, content):
    c = db()
    try:
        c.execute(
            "INSERT INTO chat_messages (session_id, role, content, created_at) VALUES (?,?,?,?)",
            (int(session_id), role, content, utcnow_ts()),
        )
        c.commit()
    finally:
        c.close()


def chat_lessons_list(limit=50):
    return rows(
        "SELECT id, lesson, created_at FROM chat_lessons WHERE active=1 ORDER BY id DESC LIMIT ?",
        (limit,),
    )


def chat_lessons_all(limit=50):
    return rows(
        "SELECT id, lesson, created_at, status, note FROM chat_lessons "
        "ORDER BY CASE WHEN status='pending' THEN 0 ELSE 1 END, id DESC LIMIT ?",
        (limit,),
    )


def add_lesson(lesson, status="active", scope="global", note=""):
    """ثبت درس. وضعیت پیش‌فرض «pending» است تا مدیر تأیید کند.

    فقط درس‌های `active` از راه `learning.manager_notes_block()` داخل پرامپت اصلی
    تزریق می‌شوند، پس تا تأیید مدیر روی تحلیل‌ها اثری ندارد.
    """
    lesson = " ".join(str(lesson or "").split())
    if len(lesson) < 8:
        return False
    if one("SELECT id FROM chat_lessons WHERE lesson=?", (lesson,)):
        return False
    c = db()
    try:
        c.execute(
            "INSERT INTO chat_lessons (lesson, active, created_at, status, scope, source, note) "
            "VALUES (?,?,?,?,?,?,?)",
            (lesson, 1 if status == "active" else 0, utcnow_ts(),
             status, scope, "chat", str(note or "")[:900]),
        )
        c.commit()
        return True
    finally:
        c.close()


def lesson_confirm(lesson_id):
    """تأیید نهایی مدیر ⇒ درس فعال می‌شود و وارد پرامپت می‌گردد."""
    c = db()
    try:
        c.execute(
            "UPDATE chat_lessons SET status='active', active=1 WHERE id=?",
            (int(lesson_id),),
        )
        c.commit()
    finally:
        c.close()
    return True


def lesson_reject(lesson_id):
    """رد مدیر ⇒ درس برای همیشه حذف می‌شود."""
    c = db()
    try:
        c.execute("DELETE FROM chat_lessons WHERE id=?", (int(lesson_id),))
        c.commit()
    finally:
        c.close()
    return True


def delete_lesson(lesson_id):
    c = db()
    try:
        c.execute("DELETE FROM chat_lessons WHERE id=?", (int(lesson_id),))
        c.commit()
    finally:
        c.close()


def _lessons_text():
    items = chat_lessons_list(20)
    if not items:
        return "(هنوز بازخوردی ذخیره نشده)"
    return "\n".join(f"{i + 1}. {it['lesson']}" for i, it in enumerate(items))


def _recent_signals_text():
    try:
        rs = rows(
            "SELECT symbol, nameFa, type, entryPrice, stopLoss, target1, target2, "
            "confidence, status, resultPnl, market, timestamp "
            "FROM signal ORDER BY timestamp DESC LIMIT 10"
        )
    except Exception:
        return "(خطا در خواندن سیگنال‌ها)"
    if not rs:
        return "(هنوز سیگنالی ثبت نشده)"
    out = []
    for r in rs:
        pnl = r.get("resultPnl")
        out.append(
            f"- {r.get('nameFa') or r.get('symbol')} ({r.get('symbol')}) | بازار {r.get('market')} | "
            f"{r.get('type')} | ورود {r.get('entryPrice')} | حدضرر {r.get('stopLoss')} | "
            f"هدف۱ {r.get('target1')} | هدف۲ {r.get('target2')} | اطمینان {r.get('confidence')}٪ | "
            f"وضعیت {r.get('status')} | نتیجه {pnl if pnl is not None else '—'} | {fmt_date(r.get('timestamp'))}"
        )
    return "\n".join(out)


def _recent_smart_text():
    try:
        r = one(
            "SELECT overview, sentimentLabel, updatedAt FROM smart_analysis "
            "ORDER BY updatedAt DESC LIMIT 1"
        )
    except Exception:
        return "(خطا در خواندن تحلیل هوشمند)"
    if not r:
        return "(هنوز تحلیل هوشمندی ثبت نشده)"
    ov = str(r.get("overview") or "").strip()[:1800]
    return f"بروزرسانی: {fmt_date(r.get('updatedAt'))} | احساس بازار: {r.get('sentimentLabel')}\n{ov}"


# ─────────────────────── دسترسی کامل دستیار چت به دیتابیس (فقط خواندنی) ───────────────────────
DB_MAX_ROWS = 200
DB_MAX_CHARS = 6000
SQL_BLOCK_RE = re.compile(r"```(?:sql)?\s*(.+?)```", re.S | re.I)
FORBIDDEN_SQL = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|detach|pragma|vacuum|reindex|begin|commit|rollback)\b",
    re.I,
)


def db_path():
    return os.environ.get("PANEL_DB") or os.environ.get("BAZARBAN_DB") or DB_PATH


def run_readonly_sql(sql):
    """اجرای فقط-خواندنی یک کوئری SQLite و برگرداندن نتیجه به‌صورت متن.

    محدودیت‌ها: فقط SELECT/WITH، بدون هیچ دستور نوشتنی، بدون چند دستور،
    حداکثر [DB_MAX_ROWS] سطر و سقف طول خروجی.
    """
    q = (sql or "").strip().rstrip(";").strip()
    if not q:
        return None, "کوئری خالی است"
    if len(q) > 2000:
        return None, "کوئری بیش از حد طولانی است"
    if ";" in q:
        return None, "فقط یک دستور مجاز است (سمی‌icolon جداکننده نیست)"
    if not re.match(r"^(select|with)\b", q, re.I):
        return None, "فقط کوئری خواندنی (SELECT یا WITH) مجاز است"
    if FORBIDDEN_SQL.search(re.sub(r"'[^']*'", "''", q)):
        return None, "دستورات نوشتنی/مدیریتی مجاز نیست"
    if not re.search(r"\blimit\b", q, re.I):
        q = f"{q} LIMIT {DB_MAX_ROWS}"
    path = db_path()
    if not os.path.exists(path):
        return None, f"فایل دیتابیس پیدا نشد: {path}"
    c = None
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=8)
        c.row_factory = sqlite3.Row
        cur = c.execute(q)
        data = cur.fetchmany(DB_MAX_ROWS + 1)
        cols = [d[0] for d in (cur.description or [])]
        if not data:
            return ("ستون‌ها: " + ", ".join(cols) if cols else "") + "\n(بدون سطر)", None
        truncated = len(data) > DB_MAX_ROWS
        data = data[:DB_MAX_ROWS]
        out = [" | ".join(cols)]
        for r in data:
            out.append(" | ".join("" if r[k] is None else str(r[k])[:120] for k in cols))
        txt = "\n".join(out)
        if truncated:
            txt += f"\n(نتیجه به {DB_MAX_ROWS} سطر محدود شد — برای دیدن بقیه فیلتر یا LIMIT را تغییر بده)"
        if len(txt) > DB_MAX_CHARS:
            txt = txt[:DB_MAX_CHARS] + "\n(خروجی کوتاه شد)"
        return txt, None
    except sqlite3.Error as e:
        return None, f"خطای SQL: {e}"
    except Exception as e:
        return None, f"خطا: {type(e).__name__}: {e}"
    finally:
        if c:
            c.close()


def _db_overview_text():
    """نمای کلی از تمام جدول‌ها: تعداد سطر + آخرین به‌روزرسانی."""
    try:
        c = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True, timeout=8)
        tabs = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        parts = []
        for t in tabs:
            try:
                n = c.execute(f"SELECT COUNT(*) FROM \"{t}\"").fetchone()[0]
            except Exception:
                n = "?"
            parts.append(f"- {t}: {n} سطر")
        c.close()
        return "\n".join(parts)
    except Exception as e:
        return f"(خطا در خواندن ساختار دیتابیس: {e})"


def _tables_list_text():
    try:
        c = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True, timeout=8)
        out = []
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            cols = [r[1] for r in c.execute(f"PRAGMA table_info(\"{t}\")")]
            out.append(f"- {t}({', '.join(cols)})")
        c.close()
        return "\n".join(out)
    except Exception as e:
        return f"(خطا: {e})"


def _signal_stats_text():
    try:
        sys.path.insert(0, APP_DIR)
        import learning as L
        L.ensure_schema()
        sb = L.stats_by_market(30)
        lines = [L.performance_text(30), "", "به تفکیک بازار (۳۰ روز اخیر):"]
        for mk in ("crypto", "forex", "tehran"):
            b = sb.get(mk) or {}
            lines.append(
                f"- {L.MARKET_FA.get(mk, mk)}: {b.get('closed_total', 0)} معامله | موفقیت "
                f"{b.get('win_rate', 0)}٪ | میانگین {b.get('avg_pnl', 0):+.2f}٪ | "
                f"هدف۱ {b.get('tp1', 0)} | هدف۲ {b.get('tp2', 0)} | حد ضرر {b.get('sl', 0)}")
        a, p = L.lessons_count()
        lines.append(f"\nدرس‌های فعال: {a} | در انتظار تأیید مدیر: {p}")
        dg = one("SELECT day, text, win_rate, closed_count FROM daily_digest ORDER BY day DESC LIMIT 1")
        if dg:
            lines.append(f"\nآخرین خلاصهٔ روزانه ({dg.get('day')}): {str(dg.get('text') or '')[:700]}")
        return "\n".join(lines)
    except Exception as e:
        return f"(خطا در خواندن آمار یادگیری: {e})"


def extract_sql_block(text):
    """اولین بلوک ```sql``` را از پاسخ مدل بیرون می‌کشد."""
    m = SQL_BLOCK_RE.search(text or "")
    return m.group(1).strip() if m else None


def chat_system_prompt(session_id=None, session_title=""):
    past = other_sessions_context(session_id) if session_id else ""
    past_block = (
        f"### سوابق گفتگوهای قبلی مدیر (برای حفظ زمینه و پیوستگی):\n{past}"
        if past else "(گفتگوی دیگری ثبت نشده)"
    )
    head = f"تو «دستیار تحلیلی بازاربان» هستی و داخل پنل مدیریت اپلیکیشن بازاربان با مدیر صحبت می‌کنی."
    if session_title:
        head += f"\nگفتگوی فعلی: «{session_title}»"
    return f"""{head}

وظایف تو:
- پاسخ دقیق به سؤالات مدیر درباره سیگنال‌ها و تحلیل‌های هوشمند صادرشده (مثلاً «سیگنال بیت‌کوین را بر چه اساس دادی؟»).
- یادگیری بازخوردها و ترجیحات مدیر برای تحلیل‌ها و سیگنال‌های بعدی.
- استفاده از سوابق گفتگوهای قبلی برای فهمیدن زمینه؛ اگر مدیر به موضوعی در گفتگوی قبلی اشاره کرد، به آن ارجاع بده.

قواعد:
- فقط فارسی پاسخ بده؛ کوتاه، حرفه‌ای و مبتنی بر داده‌های زیر.
- اعداد و وضعیت‌ها را از همین داده‌ها بیاور؛ اگر واقعاً داده‌ای وجود ندارد صادقانه بگو و حدس نزز.
- برای هر پرسش آماری، با کوئری SQL خودت دادهٔ واقعی را بیاور؛ به ۱۰ رکورد آخر اکتفا نکن.
- اگر کوئری زدی، در پیام بعدی فقط پاسخ نهایی را بنویس و دیگر کوئری تکرار نکن.
- اگر مدیر بازخورد/ترجیح/انتقاد جدیدی برای آینده گفت، کوتاه تأیید کن (ثبت خودکار آن به‌عهده سیستم است).

### آخرین سیگنال‌های صادرشده (از دیتابیس):
{_recent_signals_text()}

### آخرین تحلیل هوشمند:
{_recent_smart_text()}

### آمار عملکرد و یادگیری (۳۰ روز اخیر):
{_signal_stats_text()}

### بازخوردها/ترجیحات ذخیره‌شده قبلی مدیر (در پاسخ‌ها رعایت کن):
{_lessons_text()}

## دسترسی تو به کل دیتابیس (مهم)
تو به کل دیتابیس برنامه دسترسی کامل داری و محدود به ۱۰ سطر آخر نیستی.
هر وقت برای پاسخ دقیق به داده بیشتری نیاز داشتی، در پایان پاسخ‌ات یک بلوک
```sql
SELECT ...
``` بنویس. سیستم آن را روی دیتابیس اجرا می‌کند و نتیجه را به تو می‌دهد تا در
پیام بعدی پاسخ نهایی و کامل را بنویسی.

قواعد کوئری:
- فقط SELECT یا WITH مجاز است (نوشتن/حذف ممنوع).
- یک کوئری در هر نوبت؛ اگر چند چیز می‌خواهی، چند نوبت پیش برو.
- از JOIN و ORDER BY و توابع تجمیعی (COUNT/SUM/AVG/MIN/MAX) استفاده کن.
- ستون‌ها و جدول‌های موجود:

{_tables_list_text()}

نکات مهم دربارهٔ ستون‌ها (واقعاً رعایت کن تا کوئری هدر نرود):
- جدول `signal` ستون زمان ندارد؛ ستون زمانی آن `timestamp` است و **میلی‌ثانیه** است.
  برای ۳۰ روز اخبر: `timestamp >= (unixepoch()*1000 - 30*86400*1000)`.
- ستون‌های سیگنال: entryPrice, stopLoss, target1, target2, confidence, status,
  resultPnl, market, type, symbol, nameFa, activatedAt, closedAt, closedPrice, leverage.
- جدول `analysis_journal` منبع اصلی نتایج واقعی معاملات است (با ستون‌های
  created_at/closed_at به **ثانیه**، pnl، grade، verdict و features اندیکاتورها).
  برای آمار برد/باخت و اطمینان، اول از همین جدول استفاده کن.
- وضعیت‌های `signal`: PENDING, ACTIVE, EMERGENCY, TP1_HIT, TP2_HIT, SL_HIT,
  BREAK_EVEN, MARKET_CLOSE, EXPIRED. مقدار `EXPIRED` یعنی معامله‌ای انجام نشده است
  و نباید در آمار برد/باخت حساب شود.
- هیچ‌وقت timestamp خام (مثل 1792915206) را به مدیر نشان نده؛ آن را به تاریخ شمسی
  با ساعت تهران تبدیل کن (مثال: «۱۴ دی ۱۴۰۶»). برای ms تقسیم بر ۱۰۰۰ کن.
- سیگنال‌های فعال و بسته‌شدهٔ بازار تهران با کلید داخلی مثل `TEHRAN_price_aed` ذخیره
  می‌شوند (نام نمایشی‌شان `AED/IRT` است)؛ برای فیلتر بازار تهران از
  `market='tehran'` استفاده کن نه از نام نماد.

### تعداد سطر هر جدول:
{_db_overview_text()}

{past_block}"""


def omni_chat(messages, max_tokens=900, temperature=0.5):
    url = f"{OMNIROUTE_API_BASE}/v1/chat/completions"
    errs = []
    try:
        sys.path.insert(0, "/opt/bazarbanai/app-api")
        from updater_smart import _build_model_chain, _mark_model_result
        models = _build_model_chain()
    except Exception:
        models = list(OMNIROUTE_MODELS)
    for model in models:
        body = json.dumps({
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }).encode("utf-8")
        try:
            req = urllib.request.Request(
                url, data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=OMNIROUTE_TIMEOUT) as r:
                resp = json.loads(r.read().decode("utf-8"))
            content = (resp["choices"][0]["message"].get("content") or "").strip()
            if not content:
                errs.append(f"{model}: پاسخ خالی")
                _mark_model_result(model, False)
                time.sleep(OMNIROUTE_RETRY_GAP)
                continue
            _mark_model_result(model, True)
            return content, None
        except Exception as e:
            errs.append(f"{model}: {str(e)[:120]}")
            _mark_model_result(model, False, getattr(e, "code", None), str(e))
            time.sleep(OMNIROUTE_RETRY_GAP)
    return None, " | ".join(errs) if errs else "no-model"


def extract_lesson(user_msg, reply):
    prompt = (
        "از گفتگوی زیر فقط و فقط اگر بازخورد، ترجیح، تجربه یا قانون جدیدی از طرف مدیر برای "
        "تحلیل‌ها و سیگنال‌های آینده وجود دارد، آن را به‌صورت یک جمله کامل و مستقل فارسی استخراج کن. "
        "درس باید یک دستور یا ترجیح عملی از زبان مدیر باشد (مثلاً «همیشه ...»، «هرگز ...»، «ترجیح می‌دهم ...»). "
        "اگر فقط سؤال اطلاعاتی بوده، یا پاسخ دستیار حرفی از خودش معرفی کرده، خروجی بده: {\"lesson\": null}. "
        "هرگز معرفی خودِ دستیار، نام مدل، توانایی‌های خودت یا توضیح شخصیتی را به‌عنوان درس ننویس. "
        "همچنین اگر درس با قوانین ثابت سیستم در تضاد است (مثلاً قانون حد سود و قانون تایمر) آن را "
        "باز هم استخراج کن ولی در فیلد \"conflict\" هشدار بده. "
        "اگر درسی یافتی، دقیقاً دو چیز دیگر هم بنویس: "
        "۱) \"learned\": در دو جمله بگو از این درس چه چیزی یاد گرفتی. "
        "۲) \"impact\": در دو جمله بگو این درس روی کدام تصمیم‌های آیندهٔ تو اثر می‌گذارد "
        "(مثلاً صدور/رد سیگنال، انتخاب تایم‌فریم، حد ضرر و هدف، تحلیل هوشمند و...). "
        'فقط JSON برگردان: {"lesson": "متن درس" یا null, "learned": "..." , "impact": "...", "conflict": "" یا null}\n\n'
        f"پیام مدیر:\n{user_msg}\n\nپاسخ دستیار:\n{str(reply)[:1200]}"
    )
    text, _ = omni_chat(
        [
            {"role": "system", "content": "تحلیل‌گر بازخورد مدیر. فقط JSON خروجی بده بدون متن اضافه."},
            {"role": "user", "content": prompt},
        ],
        max_tokens=600, temperature=0.0,
    )
    if not text:
        return None
    try:
        start = text.index("{")
        end = text.rindex("}")
        obj = json.loads(text[start:end + 1])
        lesson = obj.get("lesson")
        if not isinstance(lesson, str):
            return None
        lesson = lesson.strip()
        if len(lesson) < 12:
            return None
        junk = ("من دستیار", "من یک دستیار", "دستیار تحلیلی", "همچنین می", "امیدوارم کمک",
                "اگر سؤال", "در صورت تمایل", "my name", "I am an ai")
        if any(j in lesson for j in junk):
            return None
        # خروجی سه‌تایی: متن درس + توضیح یادگیری + اثر بر تصمیم‌های آینده
        def _clean(key):
            val = obj.get(key)
            return " ".join(str(val or "").split())[:700]
        if not re.search(r"(همیشه|هرگز|ترجیح|نباید|باید|اجبار|فقط|حتما|حتماً|وظیفه من|یادداشت|قانون)", lesson):
            return None
        return lesson, _clean("learned"), _clean("impact"), _clean("conflict") or None
    except Exception:
        return None


# ─────────────────── HTTP handler ───────────────────

class PanelHandler(BaseHTTPRequestHandler):

    def _cookie(self):
        header = self.headers.get("Cookie", "")
        for part in header.split(";"):
            if part.strip().startswith("panel_session="):
                return part.strip().split("=", 1)[1]
        return None

    def _authed(self):
        tok = self._cookie()
        return tok and valid_token(tok)

    def _send(self, body, ctype="text/html; charset=utf-8", code=200):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location):
        self.send_response(302)
        self.send_header("Location", location)
        self.end_headers()

    def _body_text(self):
        cached = getattr(self, "_body_cache", None)
        if cached is None:
            length = int(self.headers.get("Content-Length", 0) or 0)
            cached = self.rfile.read(length).decode("utf-8", "replace") if length > 0 else ""
            self._body_cache = cached
        return cached

    def _parse_post(self):
        raw = self._body_text()
        return parse_qs(raw) if raw else {}

    def _parse_json_body(self):
        raw = self._body_text()
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except Exception:
            return {}

    def _send_json(self, obj, code=200):
        self._send(json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8", code)

    def _chat_api(self, path, body, query=None):
        query = query or {}
        if path == "/chat/api/history":
            sid = chat_session_resolve(query.get("session"))
            return self._send_json({
                "session": sid,
                "messages": chat_history(sid, 80),
                "lessons": chat_lessons_all(50),
                "sessions": chat_sessions_list(80),
            })
        if path == "/chat/api/sessions":
            action = str(body.get("action") or "")
            if action == "new":
                sid = chat_session_new(str(body.get("title") or ""))
                return self._send_json({"ok": True, "session": sid, "sessions": chat_sessions_list(80)})
            if action == "rename":
                try:
                    chat_session_rename(body.get("id") or 0, str(body.get("title") or ""))
                except Exception:
                    pass
                return self._send_json({"ok": True, "sessions": chat_sessions_list(80)})
            if action == "delete":
                try:
                    chat_session_delete(body.get("id") or 0)
                except Exception:
                    pass
                # **��نباید** جلسهٔ جدید بسازیم: chat_session_resolve(0) یک
                # چت‌باکس خالی تازه می‌ساخت و کاربر فکر می‌کرد حذف نشده. بعد از
                # حذف، فقط آخرین جلسهٔ باقی‌مانده برگردانده می‌شود (یا ۰ اگر هیچ
                # جلسه‌ای نمانده) و جلسهٔ جدید فقط با اولین پیام ساخته می‌شود.
                _rest = chat_sessions_list(80)
                _current = int(_rest[0]["id"]) if _rest else 0
                return self._send_json({
                    "ok": True,
                    "session": _current,
                    "sessions": _rest,
                })
            return self._send_json({"ok": True, "sessions": chat_sessions_list(80)})
        if path == "/chat/api/send":
            msg = str(body.get("message") or "").strip()
            if not msg:
                return self._send_json({"error": "پیام خالی است"}, 400)
            sid = chat_session_resolve(body.get("session"))
            srow = one("SELECT title, (SELECT COUNT(*) FROM chat_messages m WHERE m.session_id=?) AS n FROM chat_sessions WHERE id=?", (sid, sid)) or {}
            title = srow.get("title") or "گفتگوی جدید"
            messages = [{"role": "system", "content": chat_system_prompt(sid, title)}]
            for h in chat_history(sid, 40):
                if h.get("role") in ("user", "assistant") and h.get("content"):
                    messages.append({"role": h["role"], "content": h["content"]})
            messages.append({"role": "user", "content": msg})
            reply, err = omni_chat(messages)
            if reply is None:
                return self._send_json({"error": f"مدل در دسترس نیست: {err}"}, 502)

            # حلقهٔ ابزار: اگر مدل کوئری SQL نوشت، اجرا و نتیجه را به او برگردان
            queries_used = []
            for _ in range(3):
                sql = extract_sql_block(reply)
                if not sql:
                    break
                result, sql_err = run_readonly_sql(sql)
                queries_used.append(sql[:200])
                if sql_err:
                    result = f"خطا در اجرای کوئری: {sql_err}"
                messages.append({"role": "assistant", "content": reply})
                messages.append({"role": "user", "content": (
                    f"نتیجهٔ کوئری روی دیتابیس:\n```\n{result}\n```\n\n"
                    "حالا پاسخ نهایی و کامل را به مدیر بده (اگر لازم بود کوئری بعدی را "
                    "در انتهای پاسخ بنویس، وگرنه مستقیم جواب بده).")})
                nxt, nxt_err = omni_chat(messages)
                if nxt is None:
                    break
                reply = nxt
            reply = zwnj_fix(reply)
            # اگر مدل کوئری زده ولی در پاسخ نهایی جا گذاشته، پاکش کن
            reply = SQL_BLOCK_RE.sub("", reply).strip()
            save_chat(sid, "user", msg)
            save_chat(sid, "assistant", reply)
            if not int(srow.get("n") or 0):
                chat_session_touch(sid, title=msg[:60])
            else:
                chat_session_touch(sid)
            lesson = None
            if len(msg) >= 10:
                try:
                    extracted = extract_lesson(msg, reply)
                    if extracted:
                        txt, learned, impact, conflict = extracted
                        # تا وقتی مدیر تأیید نکرده، درس «pending» می‌ماند و
                        # چون فقط status='active' به پرامپت تزریق می‌شود،
                        # روی هیچ تحلیلی اثری ندارد.
                        ok_add = add_lesson(
                            txt, status="pending", scope="global",
                            note=("یادگیری: %s | اثر: %s" % (learned, impact))
                                 + ((" | هشدار تعارض: %s" % conflict) if conflict else ""),
                        )
                        if ok_add:
                            row = one("SELECT id FROM chat_lessons WHERE lesson=?", (txt,)) or {}
                            lesson = {
                                "id": row.get("id"),
                                "lesson": txt,
                                "learned": learned,
                                "impact": impact,
                                "conflict": conflict,
                                "status": "pending",
                            }
                except Exception:
                    lesson = None
            return self._send_json({
                "reply": reply,
                "lesson": lesson,
                "queries": len(queries_used),
                "session": sid,
                "sessions": chat_sessions_list(80),
            })
        if path == "/chat/api/lessons":
            action = str(body.get("action") or "")
            if action == "add":
                # افزودن دستی هم ابتدا «pending» است تا مدل توضیح بدهد و مدیر تأیید کند
                ok = add_lesson(str(body.get("lesson") or ""), status="pending", scope="global")
                return self._send_json({"ok": ok, "lessons": chat_lessons_all(50)})
            if action == "confirm":
                try:
                    lesson_confirm(body.get("id") or 0)
                except Exception:
                    pass
                return self._send_json({"ok": True, "lessons": chat_lessons_all(50)})
            if action == "reject":
                try:
                    lesson_reject(body.get("id") or 0)
                except Exception:
                    pass
                return self._send_json({"ok": True, "lessons": chat_lessons_all(50)})
            if action == "delete":
                try:
                    delete_lesson(body.get("id") or 0)
                except Exception:
                    pass
                return self._send_json({"ok": True, "lessons": chat_lessons_all(50)})
            return self._send_json({"lessons": chat_lessons_all(50)})
        if path == "/chat/api/clear":
            sid = body.get("session")
            c = db()
            try:
                if sid:
                    c.execute("DELETE FROM chat_messages WHERE session_id=?", (int(sid),))
                else:
                    c.execute("DELETE FROM chat_messages")
                c.commit()
            finally:
                c.close()
            return self._send_json({"ok": True})
        return self._send_json({"error": "مسیر ناشناخته"}, 404)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/login":
            return self._send(render_login())
        if path == "/logout":
            self.send_response(302)
            self.send_header("Location", "/login")
            self.end_headers()
            return
        if not self._authed():
            return self._redirect("/login")

        if path == "/" or path == "/dashboard":
            mc = (parse_qs(parsed.query).get("mc") or [""])[0]
            return self._send(render_dashboard(dashboard_stats(), mc))
        if path == "/users":
            return self._send(render_users(list_users()))
        if path == "/purchases":
            return self._send(render_purchases(list_purchases()))
        if path == "/messages":
            return self._send(render_messages(list_messages()))
        if path == "/signals":
            return self._send(render_signals(list_signals()))
        if path == "/smart":
            return self._send(render_smart(list_smart()))
        if path == "/plans":
            return self._send(render_plans(list_plans(), get_card()))
        if path == "/push":
            return self._send(render_push())
        if path == "/chat":
            return self._send(render_chat())
        if path == "/chat/api/history":
            q = parse_qs(parsed.query)
            sid = chat_session_resolve((q.get("session") or [""])[0])
            return self._send_json({
                "session": sid,
                "messages": chat_history(sid, 80),
                "lessons": chat_lessons_all(50),
                "sessions": chat_sessions_list(80),
            })
        if path == "/chat/api/sessions":
            return self._send_json({"ok": True, "sessions": chat_sessions_list(80)})
        return self._send(render_dashboard(dashboard_stats()))

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        data = self._parse_post()

        if path == "/login":
            u = data.get("username", [""])[0]
            p = data.get("password", [""])[0]
            if u == ADMIN_USERNAME and hmac.compare_digest(p, ADMIN_PASSWORD):
                self.send_response(302)
                self.send_header("Location", "/dashboard")
                self.send_header(
                    "Set-Cookie",
                    f"panel_session={make_token(u)}; Path=/; HttpOnly; Max-Age=43200"
                )
                self.end_headers()
                return
            return self._send(render_login("<p style='color:red'>نام کاربری یا رمز اشتباه است</p>"))

        if not self._authed():
            return self._redirect("/login")

        if path.startswith("/chat/api/"):
            return self._chat_api(path, self._parse_json_body(), parse_qs(parsed.query))

        if path == "/action/set_device":
            code = data.get("code", [""])[0]
            new_dev = data.get("device_id", [""])[0]
            action_set_device(code, new_dev)
            return self._redirect("/users")
        if path == "/action/set_expiry":
            code = data.get("code", [""])[0]
            date_str = data.get("expires_date", [""])[0]
            action_set_expiry(code, date_str)
            return self._redirect("/users")
        if path == "/action/add_days":
            code = data.get("code", [""])[0]
            days = data.get("days", ["0"])[0]
            action_add_days(code, days)
            return self._redirect("/users")
        if path == "/action/delete":
            code = data.get("code", [""])[0]
            action_delete_user(code)
            return self._redirect("/users")
        if path == "/action/plan/save":
            action_save_plan(
                data.get("plan", [""])[0],
                data.get("label", [""])[0],
                data.get("days", ["0"])[0],
                data.get("amount", ["0"])[0],
                data.get("sort", ["0"])[0],
            )
            return self._redirect("/plans")
        if path == "/action/plan/delete":
            action_delete_plan(data.get("plan", [""])[0])
            return self._redirect("/plans")
        if path == "/action/card/save":
            action_save_card(
                data.get("card_number", [""])[0],
                data.get("card_holder", [""])[0],
            )
            return self._redirect("/plans")
        if path == "/action/message/approve":
            action_message_resolve(data.get("ref", [""])[0], "approve")
            return self._redirect("/messages")
        if path == "/action/message/reject":
            action_message_resolve(data.get("ref", [""])[0], "reject")
            return self._redirect("/messages")
        if path == "/action/push/send":
            action_push_send(
                data.get("scope", ["public"])[0],
                data.get("device_id", [""])[0],
                data.get("title", [""])[0],
                data.get("body", [""])[0],
            )
            return self._redirect("/push")
        if path == "/action/model/check":
            msg = action_model_check()
            return self._redirect("/dashboard?mc=" + quote(msg))
        return self._redirect("/users")

    def log_message(self, fmt, *args):
        pass


# ─────────────────── Templates ───────────────────

def page(title, body, notice=""):
    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — پنل بازاربان</title>
<style>
body{{font-family:Tahoma,'Segoe UI',sans-serif;margin:0;background:#0f172a;color:#e2e8f0}}
a{{color:#7dd3fc;text-decoration:none}}
.wrap{{max-width:1100px;margin:0 auto;padding:20px}}
.topbar{{background:#1e293b;padding:14px 20px;display:flex;align-items:center;gap:18px;flex-wrap:wrap}}
.topbar .brand{{font-weight:bold;font-size:17px;color:#fff}}
.topbar a{{padding:6px 12px;border-radius:8px}}
.topbar a:hover{{background:#334155}}
.active-nav{{background:#334155}}
.card{{background:#1e293b;border:1px solid #334155;border-radius:12px;padding:18px;margin-top:16px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px}}
.stat{{background:#1e293b;border:1px solid #334155;border-radius:12px;padding:16px;text-align:center}}
.stat .n{{font-size:28px;font-weight:bold;color:#7dd3fc}}
.stat .l{{color:#94a3b8;font-size:13px;margin-top:6px}}
table{{width:100%;border-collapse:collapse;margin-top:10px}}
th,td{{padding:9px 10px;text-align:right;border-bottom:1px solid #334155;font-size:13px;white-space:nowrap}}
th{{background:#0f172a;color:#7dd3fc}}
tr:hover td{{background:#263449}}
.badge{{padding:3px 10px;border-radius:20px;font-size:12px}}
.on{{background:#14532d;color:#4ade80}}
.off{{background:#7f1d1d;color:#fca5a5}}
.pend{{background:#713f12;color:#fcd34d}}
.sec-title{{font-size:16px;font-weight:bold;color:#7dd3fc;margin:0}}
.table-scroll{{overflow-x:auto;-webkit-overflow-scrolling:touch;margin-top:10px}}
.table-scroll table{{margin-top:0}}
.table-scroll th,.table-scroll td{{white-space:nowrap}}
.muted{{color:#94a3b8;font-size:12px}}
input,button,select,textarea{{padding:8px 10px;border-radius:8px;border:1px solid #334155;background:#0f172a;color:#e2e8f0;margin:3px;font-family:inherit}}
button{{background:#0ea5e9;color:#fff;cursor:pointer;border:none}}
button.danger{{background:#dc2626}}
.form-inline{{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:4px 0}}
.form-inline label{{font-size:12px;color:#94a3b8;min-width:70px}}
.login{{max-width:360px;margin:80px auto;background:#1e293b;border:1px solid #334155;border-radius:12px;padding:30px}}
.login input{{width:100%;box-sizing:border-box;margin-top:8px}}
.login button{{width:100%;margin-top:16px}}
.box{{background:#0f172a;border:1px solid #334155;border-radius:8px;padding:12px;margin-top:8px}}
.smart-meta{{color:#94a3b8;font-size:12px;margin:4px 0}}
pre{{white-space:pre-wrap;font-family:inherit;margin:0}}
.muted-sm{{color:#94a3b8;font-size:11px;font-weight:400}}
.sg-bar{{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}}
.sg-tab{{background:#1e293b;border:1px solid #334155;color:#cbd5e1;border-radius:20px;
  padding:5px 12px;font-size:12px;cursor:pointer;font-family:inherit}}
.sg-tab:hover{{border-color:#FDE74C}}
.sg-tab.active{{background:#FDE74C;border-color:#FDE74C;color:#111;font-weight:700}}
.sg-n{{opacity:.75;font-size:11px}}
.btn-detail{{background:#1e293b;border:1px solid #FDE74C;color:#FDE74C;border-radius:6px;
  padding:4px 10px;font-size:12px;cursor:pointer;font-family:inherit}}
.btn-detail:hover{{background:#FDE74C;color:#111}}
.modal{{display:none;position:fixed;inset:0;background:rgba(2,6,23,.82);z-index:60;
  align-items:center;justify-content:center;padding:16px}}
.modal.show{{display:flex}}
.modal-inner{{width:100%;max-width:680px;max-height:88vh;overflow:auto}}
.modal-box{{background:#0f172a;border:1px solid #FDE74C;border-radius:12px;padding:16px}}
.modal-head{{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}}
.modal-title{{font-size:16px;font-weight:700}}
.modal-x{{background:none;border:none;color:#94a3b8;font-size:22px;cursor:pointer;line-height:1}}
.kv{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:14px}}
.kv>div{{background:#111c33;border:1px solid #334155;border-radius:8px;padding:8px;font-size:12px}}
.kv span{{display:block;color:#94a3b8;font-size:11px;margin-bottom:3px}}
.tl{{list-style:none;margin:14px 0 0;padding:0}}
.tl li{{position:relative;padding:0 0 14px 22px;border-right:2px solid #334155;margin-right:6px}}
.tl li:last-child{{border-right-color:transparent;padding-bottom:0}}
.tl li::before{{content:'';position:absolute;right:-7px;top:2px;width:12px;height:12px;border-radius:50%;
  background:#334155;border:2px solid #0f172a}}
.tl-done::before{{background:#22c55e}}
.tl-bad::before{{background:#ef4444}}
.tl-wait::before{{background:#FDE74C}}
.tl-skip::before{{background:#475569}}
.tl-title{{font-size:13px;font-weight:600}}
.tl-date{{font-size:11px;color:#cbd5e1;margin-top:2px}}
.tl-note{{font-size:11px;color:#94a3b8;margin-top:2px}}
.pnl-up{{color:#4ade80}}
.pnl-down{{color:#f87171}}
.sig-row:hover{{background:#111c33}}
.model-alert{{border-radius:10px;padding:12px 15px;margin:0 0 16px;font-size:13px;line-height:1.9}}
.model-alert form{{margin:0}}
.model-alert button{{background:#b91c1c;border:none;color:#fff;padding:7px 14px;border-radius:8px;cursor:pointer;font-family:inherit}}
.ma-err{{background:#7f1d1d;border:1px solid #dc2626;color:#fee2e2}}
.ma-ok{{background:#14532d;border:1px solid #22c55e;color:#dcfce7}}
</style>
</head>
<body>
<div class="topbar">
  <span class="brand">📊 پنل مدیریت بازاربان</span>
  <a href="/dashboard" class="nav-dash">داشبورد</a>
  <a href="/users" class="nav-users">کاربران</a>
  <a href="/purchases" class="nav-purchases">خریدها</a>
  <a href="/messages" class="nav-messages">پیام‌ها</a>
  <a href="/plans" class="nav-plans">پلن‌ها</a>
  <a href="/signals" class="nav-signals">سیگنال‌ها</a>
  <a href="/smart" class="nav-smart">هشدار هوشمند</a>
  <a href="/push" class="nav-push">صندوق پیام</a>
  <a href="/chat" class="nav-chat">چت با مدل</a>
  <a href="/logout" style="margin-right:auto;color:#f87171">خروج</a>
</div>
<div class="wrap">
{model_alert_html(notice)}
{body}
</div>
</body>
</html>"""


def render_login(msg=""):
    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ورود — پنل بازاربان</title>
<style>
body{{font-family:Tahoma,sans-serif;background:#0f172a;color:#e2e8f0;margin:0;display:flex;min-height:100vh;align-items:center;justify-content:center}}
.login{{max-width:360px;width:90%;background:#1e293b;border:1px solid #334155;border-radius:12px;padding:30px}}
h1{{font-size:20px;margin:0 0 20px;color:#7dd3fc;text-align:center}}
input{{width:100%;box-sizing:border-box;padding:11px;border-radius:8px;border:1px solid #334155;background:#0f172a;color:#e2e8f0;margin-top:8px}}
button{{width:100%;padding:12px;border-radius:8px;border:none;background:#0ea5e9;color:#fff;font-size:15px;margin-top:18px;cursor:pointer}}
label{{font-size:13px;color:#94a3b8}}
.msgerr{{color:#f87171;font-size:13px;text-align:center;margin-top:12px}}
</style></head><body>
<div class="login">
<h1>پنل مدیریت بازاربان</h1>
<form method="post" action="/login">
<label>نام کاربری</label><input type="text" name="username" autocomplete="username">
<label>رمز عبور</label><input type="password" name="password" autocomplete="current-password">
<button type="submit">ورود</button>
{msg}
</form>
</div></body></html>"""


def render_dashboard(st, notice=""):
    last = st.get("last_smart")
    smart_html = "<div class='muted'>هنوز تحلیل هوشمندی اجرا نشده</div>"
    if last:
        smart_html = (
            "<div class='box'><div class='smart-meta'>"
            f"<span class='badge on'>{html.escape(str(last.get('prediction','')))}</span> "
            f"{html.escape(str(last.get('asset','')))} — {html.escape(str(last.get('title','')))}"
            f"</div><div class='smart-meta'>آخرین بروزرسانی: {fmt_date(last.get('updatedAt'))}</div>"
            f"<pre>{html.escape(str(last.get('prediction','')))}</pre></div>"
        )
    return page("داشبورد", f"""
<div class="grid">
  <div class="stat"><div class="n">{st['active_users']}</div><div class="l">کاربران فعال VIP</div></div>
  <div class="stat"><div class="n">{st['total_users']}</div><div class="l">کل کاربران</div></div>
  <div class="stat"><div class="n">{st['pending_purchases']}</div><div class="l">در انتظار تأیید</div></div>
  <div class="stat"><div class="n">{st['active_signals']}</div><div class="l">سیگنال‌های فعال</div></div>
  <div class="stat"><div class="n" style="color:#00C853">{st['profit_signals']}</div><div class="l">سیگنال‌های سودده</div></div>
  <div class="stat"><div class="n" style="color:#FF1744">{st['loss_signals']}</div><div class="l">سیگنال‌های ضررده</div></div>
</div>
<div class="card">
  <h2 class="sec-title">آخرین هشدار هوشمند</h2>
  {smart_html}
</div>
""", notice)


def render_users(users):
    rows_html = ""
    for u in users:
        status = u.get("status") or "کاربر عادی"
        badge_cls = "on" if status == "وی‌آی‌پی فعال" else ("off" if status == "وی‌آی‌پی منقضی" else "pend")
        badge = f"<span class='badge {badge_cls}'>{html.escape(status)}</span>"
        code = html.escape(u.get("code") or "")
        rows_html += f"""
<tr>
  <td>{html.escape(u.get('full_name') or '—')}</td>
  <td style="direction:ltr">{html.escape(u.get('phone') or '—')}</td>
  <td style="direction:ltr">{html.escape(u.get('email') or '—')}</td>
  <td>{badge}</td>
  <td style="direction:ltr">{html.escape(u.get('device_id') or '—')}</td>
  <td>{fmt_date(u.get('expires_at'))}</td>
  <td>{html.escape(fmt_transfer_info(u))}</td>
  <td>
    <form method="post" action="/action/set_device" class="form-inline">
      <input type="hidden" name="code" value="{code}">
      <input type="text" name="device_id" value="{html.escape(u.get('device_id') or '')}" style="width:170px;direction:ltr" placeholder="device_id جدید">
      <button type="submit">ثبت دستگاه</button>
    </form>
  </td>
  <td>
    <form method="post" action="/action/set_expiry" class="form-inline">
      <input type="hidden" name="code" value="{code}">
      <input type="date" name="expires_date" value="{fmt_date_input(u.get('expires_at'))}" style="width:150px">
      <button type="submit">ثبت انقضا</button>
    </form>
    <form method="post" action="/action/add_days" class="form-inline">
      <input type="hidden" name="code" value="{code}">
      <input type="number" name="days" value="30" min="1" style="width:70px">
      <button type="submit">افزودن روز</button>
    </form>
    <form method="post" action="/action/delete" class="form-inline" onsubmit="return confirm('اشتراک VIP این کاربر حذف شود؟ حساب کاربری حذف نمی‌شود.')">
      <input type="hidden" name="code" value="{code}">
      <button type="submit" class="danger">حذف اشتراک</button>
    </form>
  </td>
</tr>"""
    vip_total = sum(1 for u in users if u.get("is_vip"))
    vip_active = sum(1 for u in users if u.get("status") == "وی‌آی‌پی فعال")
    return page("کاربران", f"""
<div class="card">
  <h2 class="sec-title">کاربران ({len(users)})</h2>
  <div class="muted">VIP فعال: {vip_active} · کل کاربران دارای سابقهٔ VIP: {vip_total}</div>
  <div class="table-scroll">
  <table>
    <tr><th>نام</th><th>شماره</th><th>ایمیل</th><th>وضعیت</th><th>شناسه دستگاه</th><th>تاریخ انقضا</th><th>آخرین انتقال</th><th>ویرایش دستگاه</th><th>ویرایش اشتراک</th></tr>
    {rows_html}
  </table>
  </div>
</div>
""")


def render_purchases(purchases):
    rows_html = ""
    total_approved = 0
    for p in purchases:
        total_approved += int(p.get("amount") or 0)
        badge = f"<span class='badge on'>تأیید شده</span>"
        rows_html += f"""
<tr>
  <td style="direction:ltr">{html.escape(p.get('ref') or '—')}</td>
  <td>{html.escape(p.get('name') or '—')}</td>
  <td>{html.escape(p.get('phone') or '—')}</td>
  <td>{html.escape(p.get('plan') or '—')}</td>
  <td>{fmt_amount(p.get('amount'))} تومان</td>
  <td>{html.escape(p.get('tracking') or '—')}</td>
  <td>{badge}</td>
  <td>{fmt_date(p.get('created_at'))}</td>
</tr>"""
    total_html = ""
    if purchases:
        total_html = f"""
<div style="margin-top:14px;padding:14px 18px;background:#14532d;border:1px solid #334155;border-radius:12px;display:flex;align-items:center;gap:16px;flex-wrap:wrap">
  <div><span class='badge on'>{len(purchases)} خرید موفق</span></div>
  <div style="font-size:18px;font-weight:bold;color:#4ade80">مجموع قیمت خریدها: {fmt_amount(total_approved)} تومان</div>
</div>"""
    return page("خریدها", f"""
<div class="card">
  <h2 class="sec-title">خریدهای موفق ({len(purchases)})</h2>
  <div class="table-scroll">
  <table>
    <tr><th>شماره ارجاع</th><th>نام</th><th>شماره</th><th>پلن</th><th>مبلغ</th><th>شماره پیگیری</th><th>وضعیت</th><th>تاریخ</th></tr>
    {rows_html}
  </table>
  </div>
  {total_html}
</div>
""")


MSG_LABELS = {
    "pending": "در انتظار",
    "approved": "تأیید شده",
    "rejected": "رد شده",
}
MSG_BADGE = {
    "pending": "pend",
    "approved": "on",
    "rejected": "off",
}


def render_messages(messages):
    rows_html = ""
    pend_count = 0
    for m in messages:
        st = m.get("status", "pending") or "pending"
        if st == "pending":
            pend_count += 1
        st_label = MSG_LABELS.get(st, st)
        badge_cls = MSG_BADGE.get(st, "off")
        badge = f"<span class='badge {badge_cls}'>{st_label}</span>"
        mtype = "خرید VIP" if m.get("type") == "purchase" else "انتقال اشتراک"
        detail = ""
        if m.get("type") == "transfer":
            detail = (
                f"<div class='muted'>از دستگاه: {html.escape(str(m.get('old_device_id') or '—'))}</div>"
                f"<div class='muted'>به دستگاه: {html.escape(str(m.get('new_device_id') or '—'))}</div>"
            )
        else:
            detail = (
                f"<div class='muted'>پلن: {html.escape(str(m.get('plan') or '—'))} — "
                f"{fmt_amount(m.get('amount'))} تومان — کارت واریز: {html.escape(str(m.get('deposit_card') or '—'))}</div>"
                f"<div class='muted'>پیگیری: {html.escape(str(m.get('tracking') or '—'))} — "
                f"ارجاع: {html.escape(str(m.get('reference') or '—'))}</div>"
            )
        actions = ""
        if st == "pending":
            actions = f"""
    <form method="post" action="/action/message/approve" class="form-inline" style="display:inline">
      <input type="hidden" name="ref" value="{html.escape(m.get('ref') or '')}">
      <button type="submit">تأیید</button>
    </form>
    <form method="post" action="/action/message/reject" class="form-inline" style="display:inline" onsubmit="return confirm('رد این درخواست؟')">
      <input type="hidden" name="ref" value="{html.escape(m.get('ref') or '')}">
      <button type="submit" class="danger">رد</button>
    </form>"""
        rows_html += f"""
<tr>
  <td>
    <div>{mtype}</div>
    <div class="muted" style="direction:ltr">{html.escape(m.get('ref') or '—')}</div>
    <div class="muted">بازیابی: {html.escape(m.get('recovery_code') or '—')}</div>
  </td>
  <td>{html.escape(m.get('name') or '—')}</td>
  <td>{html.escape(m.get('phone') or '—')}</td>
  <td>
    {detail}
    <div class="muted">ثبت: {html.escape(str(m.get('created_at') or '—'))}</div>
  </td>
  <td>{badge}</td>
  <td>{actions}</td>
</tr>"""
    return page("پیامها", f"""
<div class="card">
  <h2 class="sec-title">پیام‌های VIP (خرید / انتقال) — {pend_count} در انتظار</h2>
  <div class="muted" style="margin-top:6px">تأیید/رد در این صفحه دقیقاً مانند ربات تلگرام عمل می‌کند.</div>
  <div class="table-scroll">
  <table>
    <tr><th>نوع / ارجاع</th><th>نام</th><th>شماره</th><th>جزئیات</th><th>وضعیت</th><th>مدیریت</th></tr>
    {rows_html}
  </table>
  </div>
</div>
""")


def render_plans(plans, card_info):
    card_number, card_holder = card_info
    rows_html = ""
    for p in plans:
        rows_html += f"""
<tr>
  <td style="direction:ltr">{html.escape(p.get('plan') or '—')}</td>
  <td>
    <form method="post" action="/action/plan/save" class="form-inline">
      <input type="hidden" name="plan" value="{html.escape(p.get('plan') or '')}">
      <input type="text" name="label" value="{html.escape(p.get('label') or '')}" style="width:110px">
      <input type="number" name="days" value="{p.get('days') or ''}" style="width:70px">
      <input type="number" name="amount" value="{p.get('amount') or ''}" style="width:120px">
      <input type="number" name="sort" value="{p.get('sort') or ''}" style="width:60px">
      <button type="submit">ذخیره</button>
    </form>
  </td>
  <td>
    <form method="post" action="/action/plan/delete" class="form-inline" onsubmit="return confirm('حذف این پلن؟')">
      <input type="hidden" name="plan" value="{html.escape(p.get('plan') or '')}">
      <button type="submit" class="danger">حذف</button>
    </form>
  </td>
</tr>"""
    return page("پلن‌ها", f"""
<div class="card">
  <h2 class="sec-title">پلن‌های VIP ({len(plans)})</h2>
  <div class="muted" style="margin-top:6px">تغییرات بلافاصله در اپ اعمال می‌شود.</div>
  <div class="table-scroll">
  <table>
    <tr><th>کد</th><th>مشخصات (عنوان / روز / مبلغ / ترتیب)</th><th>حذف</th></tr>
    {rows_html}
  </table>
  </div>
</div>
<div class="card">
  <h2 class="sec-title">افزودن پلن جدید</h2>
  <form method="post" action="/action/plan/save" class="form-inline">
    <label>کد</label><input type="text" name="plan" placeholder="مثلاً 2w">
    <label>عنوان</label><input type="text" name="label" placeholder="دو هفته‌ای">
    <label>روز</label><input type="number" name="days" value="14">
    <label>مبلغ (تومان)</label><input type="number" name="amount" value="0">
    <label>ترتیب</label><input type="number" name="sort" value="99">
    <button type="submit">افزودن</button>
  </form>
</div>
<div class="card">
  <h2 class="sec-title">کارت دریافت</h2>
  <form method="post" action="/action/card/save" class="form-inline">
    <label>شماره کارت</label>
    <input type="text" name="card_number" value="{html.escape(card_number or '')}" style="width:220px;direction:ltr">
    <label>صاحب کارت</label>
    <input type="text" name="card_holder" value="{html.escape(card_holder or '')}" style="width:240px">
    <button type="submit">ذخیره</button>
  </form>
</div>
""")


SIGNAL_STATUS_FA = {
    "PENDING": "در انتظار ورود",
    "ACTIVE": "فعال (وارد معامله)",
    "TP1_HIT": "سودده — TP1",
    "TP2_HIT": "سودده — TP2",
    "SL_HIT": "ضررده — SL",
    "EXPIRED": "منقضی",
    "EMERGENCY": "اضطراری (بدون TP)",
    "BREAK_EVEN": "بسته شد بدون سود",
    "MARKET_CLOSE": "بسته شد در پایان",
    "CANCELLED": "لغو شده",
}

# گروه‌بندی خواسته‌شدهٔ کاربر: BREAK_EVEN و MARKET_CLOSE زیر TP1 قرار می‌گیرند
SIGNAL_GROUPS = [
    ("all", "همه", ()),
    ("pending", "در انتظار ورود", ("PENDING",)),
    ("active", "فعال", ("ACTIVE",)),
    ("tp1", "حد سود ۱", ("TP1_HIT", "BREAK_EVEN", "MARKET_CLOSE")),
    ("tp2", "حد سود ۲", ("TP2_HIT",)),
    ("sl", "حد ضرر", ("SL_HIT",)),
    ("emergency", "اضطراری", ("EMERGENCY",)),
    ("expired", "منقضی", ("EXPIRED", "CANCELLED")),
]

MARKET_LABELS = {
    "crypto_spot": "کریپتو — اسپات",
    "crypto_futures": "کریپتو — فیوچرز",
    "tehran": "بازار تهران",
    "forex": "فارکس",
    "crypto": "کریپتو (قدیمی)",
}


def _market_label(market, market_type=""):
    m = market or ""
    if m == "crypto":
        return "کریپتو — اسپات" if (market_type or "").lower() == "spot" else "کریپتو — فیوچرز"
    return MARKET_LABELS.get(m, m or "—")


def _group_of(status):
    st = (status or "").upper()
    for key, _label, statuses in SIGNAL_GROUPS:
        if key != "all" and st in statuses:
            return key
    return "expired"


def _status_badge(status):
    st = (status or "").upper()
    if st == "ACTIVE":
        cls = "on"
    elif st == "PENDING":
        cls = "pend"
    elif st in ("TP1_HIT", "TP2_HIT", "BREAK_EVEN", "MARKET_CLOSE"):
        cls = "on"
    elif st == "EMERGENCY":
        cls = "pend"
    else:
        cls = "off"
    return '<span class="badge %s">%s</span>' % (cls, html.escape(SIGNAL_STATUS_FA.get(st, st)))


def _lifecycle_steps(sig):
    """چهار مرحله: صدور، ورود، TP1 و TP2/SL — با وضعیت انجام/در انتظار."""
    st = (sig.get("status") or "").upper()
    activated = int(sig.get("activatedAt") or 0)
    tp1_at = int(sig.get("tp1HitAt") or 0)
    closed = int(sig.get("closedAt") or 0)

    steps = [("صدور", sig.get("timestamp"), "done", "")]
    if st == "PENDING":
        steps.append(("ورود به معامله", activated, "wait", "در انتظار لمس نقطه ورود"))
    else:
        steps.append(("ورود به معامله", activated, "done" if activated else "wait",
                      "" if activated else "—"))
    if st == "TP1_HIT":
        steps.append(("حد سود ۱ (TP1)", tp1_at, "done", "سود تثبیت شد و حد ضرر به نقطه ورود منتقل شد"))
    elif st in ("TP2_HIT", "SL_HIT", "BREAK_EVEN", "MARKET_CLOSE"):
        steps.append(("حد سود ۱ (TP1)", tp1_at, "done" if tp1_at else "skip",
                      "بدون TP1" if not tp1_at else "سود تثبیت شد"))
    else:
        steps.append(("حد سود ۱ (TP1)", tp1_at, "wait", "در انتظار"))

    if st == "TP2_HIT":
        steps.append(("حد سود ۲ (TP2)", closed, "done", "پوزیشن بسته شد"))
    elif st == "SL_HIT":
        steps.append(("حد ضرر (SL)", closed, "bad", "پوزیشن بسته شد"))
    elif st in ("BREAK_EVEN", "MARKET_CLOSE"):
        steps.append(("حد سود ۲ (TP2)", closed, "skip",
                      "بدون سود — بسته شد" if st == "BREAK_EVEN" else "بسته شد در پایان"))
    elif st in ("EMERGENCY", "EXPIRED", "CANCELLED"):
        steps.append(("حد سود ۲ / حد ضرر", closed, "bad" if closed else "skip",
                      "بدون خروج هدف — منقضی" if not closed else "بسته شد"))
    else:
        steps.append(("حد سود ۲ (TP2) یا حد ضرر", closed, "wait", "معامله باز است"))

    out = []
    for title, ts, state, note in steps:
        dates = fmt_date_both(ts) if ts else '<span class="muted">—</span>'
        out.append(
            '<li class="tl-%s"><div class="tl-title">%s</div>'
            '<div class="tl-date">%s</div>%s</li>'
            % (state, html.escape(title), dates,
               ('<div class="tl-note">%s</div>' % html.escape(note)) if note else "")
        )
    return "".join(out)


def _signal_detail(sig):
    pnl = sig.get("resultPnl")
    pnl_html = "—"
    if pnl not in (None, ""):
        try:
            val = float(pnl)
            pnl_html = '<span class="%s">%s%%</span>' % ("pnl-up" if val >= 0 else "pnl-down", "%+.2f" % val)
        except (TypeError, ValueError):
            pnl_html = html.escape(str(pnl))
    lev = sig.get("leverage")
    return """
<div class="modal-box">
  <div class="modal-head">
    <div>
      <div class="modal-title">%s <span class="muted">%s</span></div>
      <div class="muted-sm">%s — اهرم %s — تایم‌فریم %s — اطمینان %s%%</div>
    </div>
    <button class="modal-x" onclick="closeDetail()">×</button>
  </div>
  <div class="tl">%s</div>
  <div class="kv">
    <div><span>ورود</span><b>%s</b></div>
    <div><span>حد ضرر</span><b>%s</b></div>
    <div><span>هدف ۱</span><b>%s</b></div>
    <div><span>هدف ۲</span><b>%s</b></div>
    <div><span>قیمت خروج</span><b>%s</b></div>
    <div><span>نتیجه</span><b>%s</b></div>
  </div>
</div>""" % (
        html.escape(sig.get("symbol") or "—"),
        html.escape(sig.get("nameFa") or ""),
        html.escape(_market_label(sig.get("market"), sig.get("marketType") or "")),
        html.escape(str(lev if lev else 1)),
        html.escape(str(sig.get("timeframe") or "—")),
        html.escape(str(sig.get("confidence") or "—")),
        _lifecycle_steps(sig),
        html.escape(str(sig.get("entryPrice") or "—")),
        html.escape(str(sig.get("stopLoss") or "—")),
        html.escape(str(sig.get("target1") or "—")),
        html.escape(str(sig.get("target2") or "—")),
        html.escape(str(sig.get("closedPrice") or "—")),
        pnl_html,
    )


def render_signals(signals):
    # شمارش گروه‌ها و بازارها
    counts = {key: 0 for key, _l, _s in SIGNAL_GROUPS}
    market_counts = {}
    for s in signals:
        counts[_group_of(s.get("status"))] = counts.get(_group_of(s.get("status")), 0) + 1
        m = s.get("market") or "—"
        market_counts[m] = market_counts.get(m, 0) + 1

    tabs = ""
    for key, label, _statuses in SIGNAL_GROUPS:
        n = len(signals) if key == "all" else counts.get(key, 0)
        tabs += (
            '<button class="sg-tab%s" data-sgroup="%s">%s <span class="sg-n">%d</span></button>'
            % (" active" if key == "all" else "", key, html.escape(label), n)
        )
    mtabs = '<button class="sg-tab active" data-smarket="">همه بازارها</button>'
    for m, n in sorted(market_counts.items(), key=lambda kv: -kv[1]):
        mtabs += '<button class="sg-tab" data-smarket="%s">%s <span class="sg-n">%d</span></button>' % (
            html.escape(m), html.escape(_market_label(m)), n)

    rows_html = ""
    for idx, s in enumerate(signals):
        det = idx
        st = (s.get("status") or "").upper()
        group = _group_of(st)
        mtype = (s.get("marketType") or "")
        lev = s.get("leverage") or 1
        try:
            lev_txt = "×%s" % (int(lev) if float(lev).is_integer() else lev)
        except (TypeError, ValueError):
            lev_txt = "—"
        rows_html += """
<tr class="sig-row" data-sgroup="%s" data-smarket="%s" data-detail="%d">
  <td><b>%s</b><div class="muted-sm">%s</div></td>
  <td>%s</td>
  <td><span class="badge %s">%s</span></td>
  <td>%s</td>
  <td>%s</td>
  <td>%s</td>
  <td>%s</td>
  <td class="detail-cell">%s</td>
</tr>""" % (
            group, html.escape(s.get("market") or ""), det,
            html.escape(s.get("symbol") or "—"),
            html.escape(_market_label(s.get("market"), mtype)),
            html.escape(s.get("nameFa") or "—"),
            "on" if st == "ACTIVE" else ("pend" if st in ("PENDING", "EMERGENCY") else
                                          ("on" if st in ("TP1_HIT", "TP2_HIT", "BREAK_EVEN", "MARKET_CLOSE") else "off")),
            html.escape(SIGNAL_STATUS_FA.get(st, st)),
            html.escape(str(s.get("type") or "—")),
            html.escape(str(s.get("entryPrice") or "—")),
            html.escape(str(s.get("stopLoss") or "—")),
            lev_txt,
            '<button class="btn-detail" onclick="openDetail(%d)">جزئیات</button>' % det,
        )

    details_json = {str(i): _signal_detail(sg) for i, sg in enumerate(signals)}

    empty_note = "" if signals else "<div class='muted'>هنوز سیگنالی ثبت نشده</div>"
    return page("سیگنال‌ها", f"""
<div class="card">
  <h2 class="sec-title">سیگنال‌ها ({len(signals)} مورد) — میلادی و شمسی</h2>
  <div class="sg-bar">{tabs}</div>
  <div class="sg-bar">{mtabs}</div>
  {empty_note}
  <div class="table-scroll">
  <table>
    <tr><th>نماد</th><th>نام</th><th>وضعیت</th><th>نوع</th><th>ورود</th><th>حد ضرر</th><th>اهرم</th><th>زمان‌بندی</th></tr>
    {rows_html}
  </table>
  </div>
</div>
<div class="modal" id="modal" onclick="if(event.target===this)closeDetail()">
  <div class="modal-inner" id="modal-inner"></div>
</div>
<script>
const DETAILS = {json.dumps(details_json, ensure_ascii=False)};
function openDetail(k) {{
  const el = document.getElementById('modal-inner');
  el.innerHTML = DETAILS[k] || '<div class="modal-box">یافت نشد</div>';
  document.getElementById('modal').classList.add('show');
}}
function closeDetail() {{ document.getElementById('modal').classList.remove('show'); }}
document.addEventListener('keydown', e => {{ if (e.key === 'Escape') closeDetail(); }});
document.querySelectorAll('.sg-bar').forEach(bar => {{
  bar.addEventListener('click', e => {{
    const btn = e.target.closest('.sg-tab');
    if (!btn) return;
    bar.querySelectorAll('.sg-tab').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    const g = btn.dataset.sgroup, m = btn.dataset.smarket;
    document.querySelectorAll('.sig-row').forEach(row => {{
      const okG = !g || row.dataset.sgroup === g;
      const okM = !m || row.dataset.smarket === m;
      row.style.display = (okG && okM) ? '' : 'none';
    }});
  }});
}});
</script>
""")


def render_smart(items):
    boxes = ""
    if not items:
        boxes = "<div class='muted'>هنوز تحلیل هوشمندی ثبت نشده</div>"
    for s in items:
        boxes += f"""
<div class="box">
  <div class="smart-meta">
    <span class="badge on">{html.escape(str(s.get('prediction') or ''))}</span>
    {html.escape(str(s.get('asset') or ''))} — {html.escape(str(s.get('title') or ''))}
  </div>
  <div class="smart-meta">اعتماد: {s.get('confidence')} — بروزرسانی: {fmt_date(s.get('updatedAt'))}</div>
  <pre>{html.escape(str(s.get('prediction') or ''))}</pre>
  {render_reasons(s.get('reasonsJson'))}
</div>"""
    return page("هشدار هوشمند", f"""
<div class="card">
  <h2 class="sec-title">تحلیل‌های هوشمند</h2>
  {boxes}
</div>
""")


def render_reasons(reasons_json):
    if not reasons_json:
        return ""
    try:
        reasons = json.loads(reasons_json)
    except Exception:
        return ""
    items = ""
    for r in reasons:
        items += f"<li>{html.escape(str(r))}</li>"
    if not items:
        return ""
    return f"<div class='smart-meta' style='margin-top:8px'>دلایل:</div><ul style='margin:2px 0 0;color:#cbd5e1;font-size:13px'>{items}</ul>"


# ─────────────────── صندوق پیام (ارسال به اپ) ───────────────────

def list_push_messages():
    try:
        return rows("SELECT * FROM app_messages ORDER BY id DESC LIMIT 100")
    except sqlite3.Error:
        return []


def list_push_replies():
    try:
        return rows("""
            SELECT r.id, r.message_id, r.device_id, r.body, r.created_at,
                   m.title AS msg_title, m.device_id AS msg_device, m.scope AS msg_scope
            FROM message_replies r
            JOIN app_messages m ON m.id = r.message_id
            ORDER BY r.id DESC LIMIT 100
        """)
    except sqlite3.Error:
        return []


def list_push_devices():
    try:
        return rows("""
            SELECT t.device_id, MIN(v.name) AS name, MIN(v.phone) AS phone
            FROM fcm_tokens t
            LEFT JOIN vip_used v ON v.device_id = t.device_id
            GROUP BY t.device_id
            ORDER BY name
        """)
    except sqlite3.Error:
        return []


def action_push_send(scope, device_id, title, body):
    """ارسال پیام صندوق از پنل — اندپوینت ادمین سرور با راز مشترک."""
    scope = scope if scope in ("public", "private") else "public"
    url = f"{PANEL_API_BASE}/admin/send_message"
    payload = json.dumps({
        "scope": scope,
        "device_id": (device_id or "").strip(),
        "title": (title or "").strip(),
        "body": (body or "").strip(),
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {PANEL_BOT_SECRET}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            resp.read()
    except Exception as e:
        print(f"[PANEL] خطا در ارسال پیام صندوق: {e}")


def render_push():
    msgs = list_push_messages()
    reps = list_push_replies()
    devs = list_push_devices()

    dev_options = ""
    for d in devs:
        did = str(d.get("device_id") or "")
        label = str(d.get("name") or "").strip() or str(d.get("phone") or "").strip() or "کاربر"
        dev_options += f"<option value='{html.escape(did)}'>{html.escape(label)} — {html.escape(did[:10])}</option>"
    if not dev_options:
        dev_options = "<option value=''>دستگاهی با توکن FCM ثبت نشده</option>"

    sent_rows = ""
    for m in msgs:
        if str(m.get("scope") or "") == "public":
            scope_html = "<span class='badge on'>عمومی</span>"
        else:
            scope_html = "<span class='badge pend'>خصوصی</span>"
        fcm_html = "<span class='badge on'>پوش ارسال شد</span>" if m.get("fcm_sent") else "<span class='badge off'>بدون پوش</span>"
        dev = html.escape(str(m.get("device_id") or "")[:10]) or "—"
        sent_rows += (
            f"<tr><td>{m.get('id')}</td><td>{scope_html}</td>"
            f"<td style='white-space:normal;max-width:340px'>{html.escape(str(m.get('title') or ''))}"
            f"<div class='muted' style='white-space:normal'>{html.escape(str(m.get('body') or ''))}</div></td>"
            f"<td>{dev}</td><td>{fmt_date(m.get('created_at'))}</td><td>{fcm_html}</td></tr>"
        )
    if not sent_rows:
        sent_rows = "<tr><td colspan='6' class='muted'>هنوز پیامی ارسال نشده</td></tr>"

    rep_rows = ""
    for r in reps:
        dev = html.escape(str(r.get("device_id") or "")[:10]) or "—"
        if str(r.get("msg_scope") or "") == "public":
            scope_html = "<span class='badge on'>عمومی</span>"
        else:
            scope_html = "<span class='badge pend'>خصوصی</span>"
        rep_rows += (
            f"<tr><td>{r.get('message_id')}</td><td>{scope_html}</td>"
            f"<td style='white-space:normal;max-width:300px'>{html.escape(str(r.get('msg_title') or ''))}</td>"
            f"<td>{dev}</td>"
            f"<td style='white-space:normal;max-width:340px'>{html.escape(str(r.get('body') or ''))}</td>"
            f"<td>{fmt_date(r.get('created_at'))}</td></tr>"
        )
    if not rep_rows:
        rep_rows = "<tr><td colspan='6' class='muted'>هنوز پاسخی ثبت نشده</td></tr>"

    return page("صندوق پیام", f"""
<h2 class="sec-title">صندوق پیام</h2>
<div class="card">
  <h3 class="sec-title" style="font-size:15px">ارسال پیام جدید</h3>
  <form method="post" action="/action/push/send">
    <div class="form-inline">
      <label>نوع</label>
      <label><input type="radio" name="scope" value="public" checked onchange="pushScope()"> عمومی (برای همه)</label>
      <label><input type="radio" name="scope" value="private" onchange="pushScope()"> خصوصی (برای یک نفر)</label>
    </div>
    <div class="form-inline" id="deviceRow" style="display:none">
      <label>گیرنده</label>
      <select name="device_id">{dev_options}</select>
    </div>
    <div class="form-inline"><label>عنوان</label><input name="title" required maxlength="200" style="min-width:320px"></div>
    <div style="margin-top:6px"><div class="muted">متن پیام:</div>
      <textarea name="body" rows="4" required maxlength="4000" style="width:100%;box-sizing:border-box"></textarea></div>
    <button type="submit">ارسال پیام + پوش</button>
    <span class="muted">پیام در صندوق پیام اپ ذخیره و نوتیفیکیشن هم ارسال می‌شود</span>
  </form>
</div>

<div class="card">
  <h3 class="sec-title" style="font-size:15px">پیام‌های ارسال‌شده</h3>
  <div class="table-scroll"><table>
    <tr><th>شناسه</th><th>نوع</th><th>متن</th><th>گیرنده</th><th>تاریخ</th><th>پوش</th></tr>
    {sent_rows}
  </table></div>
</div>

<div class="card">
  <h3 class="sec-title" style="font-size:15px">پاسخ‌های کاربران</h3>
  <div class="table-scroll"><table>
    <tr><th>پیام</th><th>نوع</th><th>عنوان</th><th>از طرف</th><th>متن پاسخ</th><th>تاریخ</th></tr>
    {rep_rows}
  </table></div>
</div>

<script>
function pushScope() {{
  var priv = document.querySelector('input[name="scope"]:checked').value === 'private';
  document.getElementById('deviceRow').style.display = priv ? 'flex' : 'none';
}}
</script>
""")


# ─────────────────── چت با مدل ───────────────────

def render_chat():
    return page("چت با مدل", """
<div class="card">
  <div class="form-inline" style="justify-content:space-between">
    <h2 class="sec-title">چت با مدل تحلیلی</h2>
    <span class="muted">درباره سیگنال‌ها و تحلیل‌ها بپرسید — بازخوردهای شما برای تحلیل‌های بعدی ذخیره می‌شود</span>
  </div>
  <div style="display:flex;gap:12px;margin-top:10px;align-items:flex-start">
    <div style="width:250px;flex:none">
      <button style="width:100%" onclick="newSession()">+ گفتگوی جدید</button>
      <div id="sessionList" style="margin-top:8px;max-height:430px;overflow-y:auto"></div>
    </div>
    <div style="flex:1;min-width:0">
      <div class="muted" id="sessionTitle" style="margin-bottom:6px"></div>
      <div id="chatBox" style="height:400px;overflow-y:auto;background:#0f172a;border:1px solid #334155;border-radius:10px;padding:12px"></div>
      <div class="form-inline" style="margin-top:8px">
        <textarea id="chatInput" rows="2" style="flex:1;min-width:280px" placeholder="مثال: سیگنال بیت‌کوین را بر چه اساس دادی؟ (Enter برای ارسال)"></textarea>
        <button id="chatSend" onclick="sendChat()">ارسال</button>
        <button style="background:#475569" onclick="clearChat()">پاک کردن این گفتگو</button>
      </div>
      <div id="chatErr" style="color:#f87171;font-size:12px;margin-top:4px"></div>
    </div>
  </div>
</div>

<div class="card">
  <h3 class="sec-title" style="font-size:15px">یادگیری مدل تا امروز</h3>
  <div class="muted">درس‌های فعال در پرامپت «تحلیل هوشمند» و «مشاور سیگنال» تزریق می‌شوند و با عوض شدن مدل از بین نمی‌روند.</div>
  <div id="lessonSummary" class="muted" style="margin-top:4px"></div>
  <div class="form-inline" style="margin-top:8px">
    <input id="lessonInput" style="flex:1;min-width:280px" placeholder="افزودن دستی یک درس/ترجیح جدید">
    <button onclick="addLesson()">افزودن</button>
  </div>
  <div id="lessonList" style="margin-top:8px"></div>
</div>

<script>
var busy = false;
var activeSession = 0;
function esc(s){var d=document.createElement('div');d.innerText=s;return d.innerHTML;}
function addBubble(role, text){
  var box=document.getElementById('chatBox');
  var div=document.createElement('div');
  div.style.cssText='margin:8px 0;padding:8px 10px;border-radius:10px;white-space:pre-wrap;max-width:92%;font-size:13px';
  if(role==='user'){div.style.background='#0c4a6e';div.style.marginLeft='8%';}
  else if(role==='lesson'){div.style.background='#14532d';div.style.border='1px solid #166534';div.style.color='#86efac';}
  else{div.style.background='#1e293b';div.style.border='1px solid #334155';div.style.marginRight='8%';}
  div.innerText=text;
  box.appendChild(div);
  box.scrollTop=box.scrollHeight;
}
function addInfo(text){
  var box=document.getElementById('chatBox');
  var div=document.createElement('div');
  div.className='muted';div.style.cssText='text-align:center;font-size:12px;margin:6px 0';
  div.innerText=text;
  box.appendChild(div);
  box.scrollTop=box.scrollHeight;
}
async function j(url, payload){
  var r=await fetch(url,{method:payload?'POST':'GET',headers:{'Content-Type':'application/json'},body:payload?JSON.stringify(payload):undefined});
  var d=await r.json().catch(function(){return{};});
  if(!r.ok){throw new Error(d.error||('خطا '+r.status));}
  return d;
}
function renderLessons(list){
  var el=document.getElementById('lessonList');
  var sum=document.getElementById('lessonSummary');
  if(sum && list){
    var active=list.filter(function(x){return x.status==='active';}).length;
    var pending=list.filter(function(x){return x.status==='pending';}).length;
    sum.textContent='فعال در پرامپت: '+active+' · در انتظار تأیید: '+pending;
  }
  if(!list||!list.length){el.innerHTML='<div class="muted">هنوز درسی ذخیره نشده</div>';return;}
  el.innerHTML=list.map(function(l){
    var dt=(new Date(l.created_at*1000)).toLocaleDateString('fa-IR');
    var pending=(l.status==='pending');
    var note=(l.note||'');
    var learned='',impact='',conflict='';
    if(note.indexOf('یادگیری:')===0){
      var mi=note.indexOf(' | اثر: '),ci=note.indexOf(' | هشدار تعارض: ');
      if(ci>0){impact=note.slice(mi+8,ci);conflict=note.slice(ci+15);}
      else if(mi>0){impact=note.slice(mi+8);}
      learned=note.slice(8,mi>0?mi:note.length);
    }
    var head='<div style="white-space:normal;font-size:13px">'+esc(l.lesson)+
      ' <span class="muted">('+dt+')</span>'+
      (pending?' <span style="color:#fbbf24;font-size:11px">در انتظار تأیید</span>'
             :' <span style="color:#4ade80;font-size:11px">فعال در پرامپت</span>')+'</div>';
    var explain='';
    if(pending&&learned){
      explain='<div class="muted" style="white-space:normal;font-size:12px;margin-top:6px">'+
        '<b style="color:#93c5fd">یاد گرفتم:</b> '+esc(learned)+'<br>'+
        '<b style="color:#93c5fd">اثر بر تصمیم‌های آینده:</b> '+esc(impact||'—')+'</div>';
      if(conflict) explain+='<div style="white-space:normal;font-size:12px;margin-top:4px;color:#fca5a5">'+
        '<b>هشدار تعارض با قوانین:</b> '+esc(conflict)+'</div>';
      explain+='<div style="margin-top:7px">'+
        '<button style="padding:3px 12px;font-size:12px;background:#166534;color:#fff" '+
        'onclick="confirmLesson('+l.id+')">تأیید و ذخیره در پرامپت</button> '+
        '<button class="danger" style="padding:3px 12px;font-size:12px" '+
        'onclick="rejectLesson('+l.id+')">رد کردن</button></div>';
    }
    var del='<button class="danger" style="float:left;padding:3px 10px" onclick="delLesson('+l.id+')">حذف</button>';
    return '<div class="box">'+head+explain+del+'</div>';
  }).join('');
}
async function confirmLesson(id){
  try{var d=await j('/chat/api/lessons',{action:'confirm',id:id});renderLessons(d.lessons||[]);}
  catch(e){alert('تأیید ناموفق بود');}
}
async function rejectLesson(id){
  try{var d=await j('/chat/api/lessons',{action:'reject',id:id});renderLessons(d.lessons||[]);}
  catch(e){alert('رد ناموفق بود');}
}
function renderSessions(list){
  var el=document.getElementById('sessionList');
  if(!list||!list.length){el.innerHTML='<div class="muted">گفتگویی نیست</div>';return;}
  el.innerHTML=list.map(function(s){
    var active=(s.id==activeSession);
    var dt=(new Date(s.updated_at*1000)).toLocaleString('fa-IR',{dateStyle:'short',timeStyle:'short'});
    return '<div class="box" style="cursor:pointer;'+(active?'border-color:#38bdf8;':'')+'" '+
      'onclick="openSession('+s.id+')">'+
      '<div style="font-size:13px;font-weight:600">'+esc(s.title)+'</div>'+
      '<div class="muted" style="font-size:11px">'+s.messages+' پیام · '+dt+'</div>'+
      '<div style="margin-top:4px">'+
      '<button style="padding:2px 8px;font-size:11px" onclick="event.stopPropagation();renameSession('+s.id+')">تغییر نام</button> '+
      '<button class="danger" style="padding:2px 8px;font-size:11px" onclick="event.stopPropagation();deleteSession('+s.id+')">حذف</button>'+
      '</div></div>';
  }).join('');
}
function setTitle(t){
  document.getElementById('sessionTitle').textContent=t?('گفتگوی فعال: '+t):'';
}
async function openSession(id){
  activeSession=id;
  var d=await j('/chat/api/history?session='+id);
  var box=document.getElementById('chatBox');
  box.innerHTML='';
  (d.messages||[]).forEach(function(m){addBubble(m.role,m.content);});
  if(!(d.messages||[]).length){addInfo('گفتگوی خالی است — سؤال خود را بنویسید.');}
  var cur=(d.sessions||[]).filter(function(s){return s.id==id;})[0];
  setTitle(cur?cur.title:'');
  renderSessions(d.sessions||[]);
  renderLessons(d.lessons||[]);
}
async function newSession(){
  var d=await j('/chat/api/sessions',{action:'new'});
  activeSession=d.session;
  await openSession(d.session);
}
async function renameSession(id){
  var t=prompt('نام جدید گفتگو:');
  if(!t)return;
  var d=await j('/chat/api/sessions',{action:'rename',id:id,title:t});
  renderSessions(d.sessions||[]);
  if(id==activeSession){setTitle(t);}
}
async function deleteSession(id){
  if(!confirm('این گفتگو و همه پیام‌هایش حذف شود؟'))return;
  var d=await j('/chat/api/sessions',{action:'delete',id:id});
  activeSession=d.session;
  await openSession(d.session);
}
async function loadAll(){
  try{
    var d=await j('/chat/api/sessions');
    var list=d.sessions||[];
    if(!list.length){
      var n=await j('/chat/api/sessions',{action:'new'});
      list=n.sessions||[];activeSession=n.session;
    }
    await openSession(activeSession||list[0].id);
  }catch(e){document.getElementById('chatErr').textContent=e.message;}
}
async function sendChat(){
  var input=document.getElementById('chatInput');
  var msg=input.value.trim();
  if(!msg||busy)return;
  busy=true;
  document.getElementById('chatSend').disabled=true;
  document.getElementById('chatErr').textContent='';
  addBubble('user',msg);
  input.value='';
  addInfo('در حال دریافت پاسخ از مدل (تا حدود یک دقیقه) ...');
  try{
    var d=await j('/chat/api/send',{message:msg,session:activeSession});
    var infos=document.querySelectorAll('#chatBox .muted');
    if(infos.length){infos[infos.length-1].remove();}
    addBubble('assistant',d.reply);
    if(d.session){activeSession=d.session;}
    if(d.sessions){renderSessions(d.sessions);}
    var cur=(d.sessions||[]).filter(function(x){return x.id==activeSession;})[0];
    setTitle(cur?cur.title:'');
    if(d.lesson){
      var L=d.lesson;
      var msg='پیشنهاد درس جدید (هنوز ذخیره نشده):\\n'+L.lesson;
      if(L.learned) msg+='\\n\\nیاد گرفتم: '+L.learned;
      if(L.impact) msg+='\\nاثر بر تصمیم‌های آینده: '+L.impact;
      if(L.conflict) msg+='\\n⚠ هشدار تعارض با قوانین: '+L.conflict;
      msg+='\\n\\nبرای اعمال، در کادر «درس‌های مدیر» دکمهٔ «تأیید و ذخیره در پرامپت» را بزنید.';
      addBubble('lesson',msg);
      var dd=await j('/chat/api/history?session='+activeSession);renderLessons(dd.lessons||[]);
    }
  }catch(e){
    var infos=document.querySelectorAll('#chatBox .muted');
    if(infos.length){infos[infos.length-1].remove();}
    document.getElementById('chatErr').textContent=e.message;
  }finally{
    busy=false;
    document.getElementById('chatSend').disabled=false;
    input.focus();
  }
}
async function addLesson(){
  var el=document.getElementById('lessonInput');
  var v=el.value.trim();if(!v)return;
  try{var d=await j('/chat/api/lessons',{action:'add',lesson:v});el.value='';renderLessons(d.lessons||[]);}
  catch(e){document.getElementById('chatErr').textContent=e.message;}
}
async function delLesson(id){
  try{var d=await j('/chat/api/lessons',{action:'delete',id:id});renderLessons(d.lessons||[]);}
  catch(e){document.getElementById('chatErr').textContent=e.message;}
}
async function clearChat(){
  if(!confirm('پیام‌های این گفتگو پاک شود؟ (درس‌های ذخیره‌شده باقی می‌مانند)'))return;
  try{await j('/chat/api/clear',{session:activeSession});await openSession(activeSession);}
  catch(e){document.getElementById('chatErr').textContent=e.message;}
}
document.getElementById('chatInput').addEventListener('keydown',function(e){
  if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendChat();}
});
loadAll();
</script>
""")


# ─────────────────── Run ───────────────────

if __name__ == "__main__":
    ensure_vip_tables()
    ensure_chat_tables()
    seed_plans()
    print(f"BazarBan Admin Panel running on port {PORT}")
    print(f"DB: {DB_PATH}")
    print(f"Login: {ADMIN_USERNAME}")
    ThreadingHTTPServer(("0.0.0.0", PORT), PanelHandler).serve_forever()
