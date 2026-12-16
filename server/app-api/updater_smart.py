#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
آپدیتر تحلیل هوشمند (OmniRoute)
================================
هر ۳۰ دقیقه اجرا می‌شود توسط systemd timer.
داده‌ها را از JSONهای آپدیترهای دیگر می‌خواند،
تحلیل هوشمند می‌سازد و در DB ذخیره می‌کند.
سابقه آخرین ۵ تحلیل + قیمت‌ها برای حفظ استمرار ذخیره می‌شود.
"""
import html as html_mod
from decimal import Decimal, ROUND_HALF_UP
import json
import logging
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))


def gregorian_to_jalali(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy if gm > 2 else gy - 1
    days = 355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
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

from db_helper import update_section
import learning
from chat_memory import manager_notes_block
from model_chain import DEFAULT_MODEL_CHAIN

LOG_FILE = "/opt/bazarbanai/app-api/logs/smart_updater.log"
DATA_DIR = "/opt/bazarbanai/app-api"
SNAPSHOTS_FILE = os.path.join(DATA_DIR, "smart_snapshots.json")
STATE_FILE = os.path.join(DATA_DIR, "smart_state.json")
MAX_SNAPSHOTS = 5
# آستانهٔ «تغییر معنادار» برای هشدار رویدادی: اگر در ۳۰ دقیقهٔ گذشته هیچ
# دارایی بیش از این درصد جابه‌جا نشده و خبر مهمی هم نیامده، مدل دوباره صدا
# زده نمی‌شود و تحلیل قبلی با برچسب زمانی تازه استفاده می‌شود.
SMART_CHANGE_PCT = float(os.environ.get("SMART_CHANGE_PCT", "0.5"))
SMART_MAX_SILENCE_MIN = int(os.environ.get("SMART_MAX_SILENCE_MIN", "60"))
NEWS_TRIGGERS = (
    "تحریم", "جنگ", "حمله", "موشک", "فدرال", "نرخ بهره", "تورم", "ETF",
    "هک", "سقوط", "جهش", "رکورد", "توافق", "برجام", "اوپک", "بایننس",
    "کاهش نرخ", "افزایش نرخ", "استعفا", "ترور", "آتش‌بس",
)

OMNIROUTE_API_BASE = os.environ.get("OMNIROUTE_API_BASE", "http://127.0.0.1:20128").strip().rstrip("/")
OMNIROUTE_MODEL = os.environ.get("OMNIROUTE_MODEL", "kiro/deepseek-3.2").strip()
OMNIROUTE_API_KEY = os.environ.get("OMNIROUTE_API_KEY", "").strip()
OMNIROUTE_ENABLED = os.environ.get("OMNIROUTE_ENABLED", "1").strip() not in ("", "0", "false", "False", "no")
OMNIROUTE_MODELS = [m.strip() for m in os.environ.get("OMNIROUTE_MODELS", DEFAULT_MODEL_CHAIN).split(",") if m.strip()]
OMNIROUTE_EXCLUDE_PROVIDERS = set(
    p.strip() for p in os.environ.get("OMNIROUTE_EXCLUDE_PROVIDERS", "openrouter").split(",") if p.strip())

os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_json(path, data):
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception as e:
        logging.error("save_json failed: %s", e)


def load_snapshots():
    data = load_json(SNAPSHOTS_FILE)
    if isinstance(data, list):
        return data[-MAX_SNAPSHOTS:]
    return []


def _price_of(key, val):
    """قیمت قابل مقایسه از ساختار market_data (هم‌راستا با save_snapshot)."""
    try:
        if "tgju_" in key:
            usd = val.get("price_usd", 0) or 0
            return usd if usd > 0 else (val.get("price_toman", 0) or 0)
        if "crypto_" in key:
            return val.get("price_usd", 0) or 0
        if "iran_" in key:
            return val.get("price_toman", 0) or 0
        if "forex_" in key:
            return val.get("rate", 0) or 0
    except Exception:
        pass
    return 0


def _material_change(snapshots, market_data):
    """آیا از آخرین تحلیل، تغییری بیش از آستانه رخ داده؟"""
    if not snapshots:
        return True, "بدون سابقه"
    last = (snapshots[-1] or {}).get("prices") or {}
    max_ch, worst, seen = 0.0, "", 0
    for key, val in (market_data or {}).items():
        p = _price_of(key, val)
        lp = (last.get(key) or {}).get("price", 0) or 0
        if p and lp:
            seen += 1
            ch = abs((p - lp) / lp * 100.0)
            if ch > max_ch:
                max_ch, worst = ch, key
    if not seen:
        return True, "دادهٔ قابل مقایسه نبود"
    return max_ch >= SMART_CHANGE_PCT, f"{worst} {max_ch:.2f}%"


def _snapshot_age_min(snapshots):
    if not snapshots:
        return 10 ** 6
    ts = str((snapshots[-1] or {}).get("timestamp", ""))[:19]
    try:
        dt = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds() / 60.0
    except Exception:
        return 10 ** 6


def _news_trigger(news_list, state):
    old = set((state or {}).get("news") or [])
    fresh = [t for t in (news_list or []) if t not in old]
    hot = [t for t in fresh if any(k in t for k in NEWS_TRIGGERS)]
    return bool(hot), hot


def save_snapshot(overview, analysis_items, market_data, now_str, sentiment_data=None, position_data=None):
    prices = {}
    for key, val in market_data.items():
        if "tgju_" in key:
            if val.get("price_usd", 0) > 0:
                prices[key] = {"price": val["price_usd"], "change": val.get("change", 0), "unit": "USD"}
            else:
                prices[key] = {"price": val.get("price_toman", 0), "change": val.get("change", 0), "unit": "toman"}
        elif "crypto_" in key:
            prices[key] = {"price": val.get("price_usd", 0), "change": val.get("change_24h", 0), "unit": "USD"}
        elif "iran_" in key:
            prices[key] = {"price": val.get("price_toman", 0), "change": val.get("change_toman", 0), "unit": "toman"}
        elif "forex_" in key:
            prices[key] = {"price": val.get("rate", 0), "change": val.get("change_24h", 0), "unit": val.get("name_fa", key)}

    snapshots = load_snapshots()
    snapshots.append({
        "timestamp": now_str,
        "overview": overview,
        "analysis": analysis_items,
        "prices": prices,
        "sentiment": sentiment_data,
        "positions": position_data,
    })
    snapshots = snapshots[-MAX_SNAPSHOTS:]
    save_json(SNAPSHOTS_FILE, snapshots)


def daily_digest(snapshots, hours=24):
    """خلاصهٔ فشردهٔ تحلیل‌های ۲۴ ساعت گذشتهٔ خود مدل.

    جایگزینِ «۵ تحلیل کامل» شد: به‌جای بردن کل تحلیل‌های یک روز (که پرامپت را
    بسیار طولانی و پرهزینه می‌کرد)، فقط سرفصل‌ها و جهت‌ها می‌آید تا مدل بداند در
    ۲۴ ساعت گذشته چه گفته و در صورت نیاز روی حرفش بماند.
    """
    if not snapshots:
        return ""
    try:
        cutoff = time.time() - hours * 3600
    except Exception:
        return ""
    recent = []
    for snap in snapshots:
        ts = str(snap.get("timestamp", ""))
        try:
            # timestamp به شکل «YYYY-MM-DD HH:MM» یا ISO است
            dt = datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            if dt.timestamp() < cutoff:
                continue
        except Exception:
            recent.append(snap)
            continue
        recent.append(snap)
    if not recent:
        return ""
    recent.sort(key=lambda s: str(s.get("timestamp", "")))
    latest = recent[-1]
    items = latest.get("analysis") or []
    if not items:
        return ""
    ts = str(latest.get("timestamp", ""))[:16].replace("T", " ")
    lines = [f"موضع ثبت‌شده در تحلیل قبلی ({ts} — {len(recent)} تحلیل در {hours} ساعت گذشته):"]
    for item in items:
        asset = str(item.get("asset", "")).strip()
        if not asset:
            continue
        pred = " ".join(str(item.get("prediction", "") or "").split())[:120]
        lines.append(
            f"- {asset}: [{item.get('type', '')}] - اطمینان {item.get('confidence', 0)}٪"
            f" - پیش‌بینی قبلی: {pred or '—'}"
        )
    return "\n".join(lines)


def format_history(snapshots, keep=3):
    """۳ تحلیل اخیر به‌صورت کامل (قیمت‌ها، دلایل و پیش‌بینی)."""
    if not snapshots:
        return "هیچ سابقه تحلیل قبلی موجود نیست."

    snapshots = snapshots[-keep:]
    lines = []
    for i, snap in enumerate(reversed(snapshots), 1):
        ts = snap.get("timestamp", "?")
        overview = snap.get("overview", "")
        lines.append(f"══════ تحلیل قبلی {i} | {ts} ══════")
        if overview:
            lines.append(f"چشم‌انداز: {overview}")

        prices = snap.get("prices", {})
        if prices:
            lines.append("قیمت‌ها در آن زمان:")
            for pkey, pval in prices.items():
                name = pkey.replace("tgju_", "").replace("crypto_", "").replace("iran_", "").replace("forex_", "")
                lines.append(f"  - {name}: {pval['price']:,.2f} ({pval.get('unit', '')}), تغییر {pval.get('change', 0):.2f}%")

        for item in snap.get("analysis", []):
            asset = item.get("asset", "")
            typ = item.get("type", "")
            title = item.get("title", "")
            conf = item.get("confidence", 0)
            pred = item.get("prediction", "")
            lines.append(f"  [{typ}] {asset}: {title} (اطمینان {conf}%) → {pred}")
        lines.append("")

    return "\n".join(lines)


# ─────────── Sentiment Engine ───────────

ASSET_KEYWORDS = {
    "طلای ۱８ عیار": ["طلا", "gold", "ounce", " ons ", " اونس ", "金价"],
    "سکه بهار آزادی": ["سکه", "coin", "sekeh"],
    "دلار به تومان": ["دلار", "dollar", "usd", "ارز", "fx", "نرخ ارز", "валюта"],
    "تتر به تومان": ["تتر", "tether", "usdt", "استیبل‌کوین", "stablecoin"],
    "نفت خام WTI": ["wti", "نفت خام", "crude oil", "shale", "پالایش"],
    "نفت برنت Brent": ["brent", "برنت", "opec", "اوپک", "نفت"],
    "انس طلا": ["انس", "ons", "ounce", "gold price", "price of gold"],
    "بیت‌کوین": ["bitcoin", "btc", "بیت‌کوین", "bit", "crypto"],
    "اتریوم": ["ethereum", "eth", "اتریوم"],
    "بورس تهران": ["بورس", "stock", "tse", "شاخص", "idx", "tedpix"],
}

BULLISH_KW = [
    "افزایش", "رشد", "صعود", "شکست", "جهش", "rière", ".ant", "mini",
    "rally", "surge", "gain", "high", "up", "bull", "recovery", "boom",
    "مذاکرات مثبت", "توافق", "رفع تحریم", "تحویل", "تقاضا",
    "hamayesh", "گزارش مثبت", "بهبود", "تحول مثبت", "حسن نیت",
    "resilience", "momentum", "uptrend", "breakout",
]
BEARISH_KW = [
    "کاهش", "ریزش", "سقوط", "نزول", "افت", "fall", "drop", "crash",
    "bear", "decline", "slump", "plunge", "sell", "low", "down",
    "تحریم", "tariff", "جنگ", "conflict", "ban", "risk", "危机",
    "unemployment", "deficit", "debt", "crisis", "panic",
    "گزارش منفی", "فشار", "تنش", "بی‌ثباتی", "نااطمینانی",
    "downtrend", "breakdown",
]

SOURCE_WEIGHTS = {
    "reuters": 0.95, "bloomberg": 0.95, "cnbc": 0.85, "bbc": 0.90,
    "aljazeera": 0.80, "irna": 0.75, "mehrnews": 0.70, "tasnim": 0.70,
    "fars": 0.70, "isna": 0.75, "donya-e-eqtesad": 0.80,
    "mehr": 0.70, "economiconline": 0.70, "google-news": 0.60,
}

# کلماتی که قبل از یک واژهٔ احساسی، جهت آن را معکوس می‌کنند
NEGATION_CONTEXT = {
    "نگران", "نگرانی", "ترس", "خطر", "ریسک", "مشکل", "مشکلات",
    "احتمال", "رکود", "فرض", "worried", "concern", "fear", "risk",
    "despite", "conflict", "اما", "ولی",
}


def score_sentiment(headlines):
    asset_scores = {}
    asset_counts = {}
    total_pos = 0
    total_neg = 0
    for h in headlines:
        hw = h.lower()
        w = 1.0
        for src, sw in SOURCE_WEIGHTS.items():
            if src in hw:
                w = sw
                break
        words = re.findall(r"[\w\u0600-\u06FF]+", hw)
        for asset_name, keywords in ASSET_KEYWORDS.items():
            relevance = sum(1 for kw in keywords if kw.lower() in hw)
            if relevance == 0:
                continue
            pos = 0
            neg = 0
            for i, word in enumerate(words):
                prev = words[max(0, i - 2):i]
                negated = any(p in NEGATION_CONTEXT for p in prev)
                if word in BULLISH_KW:
                    if negated:
                        neg += 1
                    else:
                        pos += 1
                elif word in BEARISH_KW:
                    if negated:
                        pos += 1
                    else:
                        neg += 1
            score = 0.0
            if pos + neg > 0:
                score = (pos - neg) / (pos + neg)
            weighted = score * w
            if asset_name not in asset_scores:
                asset_scores[asset_name] = 0.0
                asset_counts[asset_name] = 0
            asset_scores[asset_name] += weighted
            asset_counts[asset_name] += 1
            total_pos += pos
            total_neg += neg
    overall = 0.0
    if total_pos + total_neg > 0:
        overall = (total_pos - total_neg) / (total_pos + total_neg)
    asset_results = {}
    for a in asset_scores:
        raw = asset_scores[a] / max(asset_counts[a], 1)
        asset_results[a] = {
            "score": round(max(-1.0, min(1.0, raw)), 3),
            "label": "bullish" if raw > 0.15 else ("bearish" if raw < -0.15 else "neutral"),
            "count": asset_counts[a],
        }
    return {
        "overall_score": round(max(-1.0, min(1.0, overall)), 3),
        "overall_label": "bullish" if overall > 0.15 else ("bearish" if overall < -0.15 else "neutral"),
        "assets": asset_results,
        "headline_count": len(headlines),
    }


def calc_position_suggestion(asset, market_data, sentiment_score=0.0):
    vol = 0.0
    price = 0.0
    volume = 0.0
    market_cap = 0.0
    for key, val in market_data.items():
        if val.get("name", "") == asset or asset in key:
            if "crypto_" in key:
                price = val.get("price_usd", 0)
                chg = abs(val.get("change_24h", 0))
                volume = val.get("volume_24h", 0)
                vol = chg / 100.0 if chg else 0.02
            elif "tgju_" in key:
                price = val.get("price_usd", 0) or val.get("price_toman", 0)
                chg = abs(val.get("change", 0))
                vol = chg / 100.0 if chg else 0.015
            elif "iran_" in key:
                price = val.get("price_toman", 0)
                chg = abs(val.get("change_toman", 0))
                vol = chg / 100.0 if chg else 0.01
            elif "forex_" in key:
                price = val.get("rate", 0)
                chg = abs(val.get("change_24h", 0))
                vol = chg / 100.0 if chg else 0.005
            elif "stock_" in key:
                price = val.get("closePrice", 0)
                chg = abs(val.get("lastPriceChange", 0) or val.get("closePriceChange", 0))
                vol = chg / 100.0 if chg else 0.02
            break
    if price <= 0:
        return None
    atr = vol * price
    if atr <= 0:
        atr = price * 0.02
    sl_distance = atr * 1.5
    account_size = 10000.0
    risk_per_trade = account_size * 0.02
    if sl_distance > 0:
        size_usd = risk_per_trade / sl_distance * price
    else:
        size_usd = 0
    size_pct = min(round((size_usd / account_size) * 100, 1), 10.0)
    if sentiment_score > 0.15:
        entry = price
        sl = round(price - sl_distance, 2)
        tp1 = round(price + sl_distance * 1.5, 2)
        tp2 = round(price + sl_distance * 2.5, 2)
    elif sentiment_score < -0.15:
        entry = price
        sl = round(price + sl_distance, 2)
        tp1 = round(price - sl_distance * 1.5, 2)
        tp2 = round(price - sl_distance * 2.5, 2)
    else:
        entry = price
        sl = round(price - sl_distance, 2)
        tp1 = round(price + sl_distance * 1.2, 2)
        tp2 = round(price + sl_distance * 2.0, 2)
    rr = 0.0
    if sl_distance > 0:
        rr = round(abs(tp1 - entry) / abs(entry - sl), 1)
    kelly = max(0, round(0.25 * (rr * 0.6 - 0.4) * 100, 1))
    leverage = 1
    asset_lower = str(asset).lower()
    if "bitcoin" in asset_lower or "ethereum" in asset_lower or "btc" in asset_lower or "eth" in asset_lower or "بیت" in str(asset) or "اتریوم" in str(asset):
        leverage = 10
    return {
        "entry": entry,
        "stop_loss": sl,
        "tp1": tp1,
        "tp2": tp2,
        "risk_reward": f"1:{rr}",
        "size_pct": size_pct,
        "kelly_pct": kelly,
        "leverage": leverage,
    }


def collect_market_data():
    data = {}
    market = load_json(os.path.join(DATA_DIR, "market.json"))
    for key, val in market.get("data", {}).items():
        price_raw = val.get("price", 0)
        if key in ("ons", "oil", "oil_brent"):
            data[f"tgju_{key}"] = {
                "name": val.get("title", key),
                "price_usd": price_raw,
                "price_toman": 0,
                "change": val.get("change_percent", 0),
            }
        else:
            data[f"tgju_{key}"] = {
                "name": val.get("title", key),
                "price_usd": 0,
                "price_toman": price_raw if price_raw > 0 else 0,
                "change": val.get("change_percent", 0),
            }

    crypto = load_json(os.path.join(DATA_DIR, "crypto.json"))
    for sym, val in list(crypto.get("data", {}).items())[:15]:
        data[f"crypto_{sym}"] = {
            "name": val.get("name", sym),
            "price_usd": val.get("price", 0),
            "change_24h": val.get("change_percent_24h", 0),
            "volume_24h": val.get("volume_24h", 0),
        }

    cm = load_json(os.path.join(DATA_DIR, "crypto_market.json"))
    cm_data = cm.get("data", {})
    if isinstance(cm_data, list):
        for row in cm_data:
            if isinstance(row, dict):
                sym = row.get("symbol", "")
                name = row.get("name_fa") or row.get("name") or sym
                price_toman = row.get("price_toman", 0)
                price_usd = row.get("price_usd", 0)
                change_toman = row.get("change_toman", 0)
            elif isinstance(row, (list, tuple)) and len(row) >= 8:
                sym = row[0]
                name = row[1]
                price_toman = row[5]
                price_usd = row[6]
                change_toman = row[7]
            else:
                continue
            if sym:
                data[f"iran_{sym}"] = {
                    "name": name,
                    "price_toman": price_toman,
                    "price_usd": price_usd,
                    "change_toman": change_toman,
                }
    elif isinstance(cm_data, dict):
        for sym, val in cm_data.items():
            data[f"iran_{sym}"] = {
                "name": val.get("name", sym),
                "price_toman": val.get("price_toman", 0),
                "price_usd": val.get("price_usd", 0),
                "change_toman": val.get("change_toman", 0),
            }

    forex = load_json(os.path.join(DATA_DIR, "forex.json"))
    for pair, val in forex.get("data", {}).items():
        data[f"forex_{pair}"] = {
            "name": val.get("name_fa", pair),
            "rate": val.get("rate", 0),
            "change_24h": val.get("change_percent_24h", 0),
        }

    try:
        import sqlite3
        conn = sqlite3.connect("/opt/bazarbanai/data/bazarban.db")
        conn.row_factory = sqlite3.Row
        for row in conn.execute("SELECT symbol, name, lastPrice, lastPriceChangePercent, closePrice, closePriceChangePercent FROM stock WHERE closePrice > 0 ORDER BY tradeValue DESC LIMIT 30"):
            data[f"stock_{row['symbol']}"] = {
                "name": row["name"],
                "lastPrice": row["lastPrice"],
                "lastPriceChange": row["lastPriceChangePercent"],
                "closePrice": row["closePrice"],
                "closePriceChange": row["closePriceChangePercent"],
            }
        for row in conn.execute("SELECT code, nameFa, rate FROM currency WHERE code IN ('EUR','GBP','JPY','CHF','CAD','AUD','CNY','TRY','AED','SAR','KWD')"):
            data[f"currency_{row['code']}"] = {
                "name": row["nameFa"],
                "rate": row["rate"],
            }
        conn.close()
    except Exception:
        pass

    return data


NEWS_RSS_URLS = [
    "https://www.donya-e-eqtesad.com/fa/rss",
    "https://www.irna.ir/rss",
    "https://www.mehrnews.com/rss",
]
# پوشش فاندامنتال: فدرال رزرو، فارکس، کریپتو و سیاست آمریکا/ایران/روسیه/چین
NEWS_QUERIES = [
    "اقتصاد ایران",
    "دلار و طلا و نفت",
    "بورس تهران",
    "فدرال رزرو نرخ بهره",
    "بازار فارکس دلار یورو",
    "بیت کوین ارز دیجیتات",
    "تحریم ایران آمریکا",
    "ایران روسیه چین همکاری",
]


def _feed_items(url, timeout=8, limit=10):
    items = []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "BazarBanAI/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
        titles = []
        try:
            root = ET.fromstring(data)
            for item in root.iter("item"):
                title_el = item.find("title")
                if title_el is not None and title_el.text:
                    titles.append(title_el.text)
        except Exception:
            raw_matches = re.findall(rb"<item>.*?<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", data, re.S | re.I)
            titles = [t.decode("utf-8", "ignore") for t in raw_matches]
        for raw in titles:
            title = html_mod.unescape(re.sub(r"<[^>]+>", "", raw)).strip()
            if title and 10 < len(title) < 160:
                items.append(title)
            if len(items) >= limit:
                break
    except Exception as e:
        logging.warning("news feed %s failed: %s", url, e)
    return items


NEWS_FEEDS = NEWS_RSS_URLS + [
    "https://news.google.com/rss/search?q=" + urllib.parse.quote(q) + "&hl=fa&gl=IR&ceid=IR:fa"
    for q in NEWS_QUERIES
]


def fetch_daily_news(max_total=16):
    seen = set()
    out = []
    for url in NEWS_FEEDS:
        for title in _feed_items(url):
            key = re.sub(r"\s+", " ", title)[:80]
            if key in seen:
                continue
            seen.add(key)
            out.append(title)
            if len(out) >= max_total:
                break
        if len(out) >= max_total:
            break
    return out


def build_prompt(market_data, history_text, news_text="", sentiment_data=None,
                 position_data=None, digest_text=""):
    lines = []
    for key, val in market_data.items():
        if "tgju_" in key:
            chg = val.get("change", 0) or 0
            if val.get("price_usd", 0) > 0:
                lines.append(f"- {val['name']}: ${val['price_usd']:,.2f} (دلار), تغییر {chg:.2f}%")
            else:
                lines.append(f"- {val['name']}: {val['price_toman']:,.0f} تومان, تغییر {chg:.2f}%")
        elif "crypto_" in key:
            lines.append(f"- {val['name']} (جهانی): ${val['price_usd']:,.2f}, تغییر {val.get('change_24h', 0):.2f}%, حجم ${val.get('volume_24h', 0):,.0f}")
        elif "iran_" in key:
            lines.append(f"- {val['name']} (ایران): {val['price_toman']:,.0f} تومان, تغییر {val.get('change_toman', 0):.2f}%")
        elif "forex_" in key:
            lines.append(f"- {val['name']}: {val['rate']:.4f}, تغییر {val.get('change_24h', 0):.2f}%")
        elif "stock_" in key:
            cp = val.get("lastPriceChange", 0) or val.get("closePriceChange", 0)
            lines.append(f"- {val['name']} (بورس): {val.get('closePrice', 0):,.0f} ریال, تغییر {cp:.2f}%")
        elif "currency_" in key:
            lines.append(f"- {val['name']}: هر ۱ واحد = {val['rate']:.4f} دلار (معکوسِ نرخ همین جفت در بخش فارکس)")

    summary = "\n".join(lines)

    gold_unit_note = "\n⛔ ممنوعیت مطلق محاسبه قیمت (خیلی مهم):\n"
    gold_unit_note += "- تو حق نداری هیچ قیمتی را خودت حساب کنی. همه قیمت‌ها در بخش ۲ داده شده‌اند و فقط همان‌ها را استفاده کن.\n"
    gold_unit_note += "- ⛔ هرگز قیمت انس را در نرخ دلار ضرب نکن. هرگز تقسیم بر ۳۱.۱ نکن. هرگز در ۰.۷۵ ضرب نکن. هرگز هیچ «قیمت نظری» حساب نکن.\n"
    gold_unit_note += "- ⛔ هرگز قیمت طلای ۱۸ عیار یا مثقال بازار ایران را با هیچ عددی که خودت حساب کرده‌ای مقایسه نکن. کلماتی مثل «شکاف قیمتی»، «اختلاف با محاسبه نظری» و «فشار تعدیل» در تحلیل طلا ممنوع است.\n"
    gold_unit_note += "- واحدها فقط برای اطلاع: طلای ۱۸ عیار = هر گرم، مثقال = هر ۴.۶۰۸ گرم، انس = هر اونس تروی به دلار. این واحدها فقط برای فهمیدن است، نه برای محاسبه.\n"
    gold_unit_note += "- برای طلا فقط و فقط درصد تغییر داده‌شده در بخش ۲ را تحلیل کن (مثلاً تغییر ۰.۵٪ یعنی بازار ثابت است).\n"

    if news_text:
        news_section = "### ۲.۵. اخبار روز (از خبرگزاری‌های داخلی و بین‌المللی):\n" + news_text + "\n"
    else:
        news_section = "### ۲.۵. اخبار روز:\n(دسترسی به اینترنت برای دریافت اخبار برقرار نشد. تحلیل را فقط بر اساس داده‌های لحظه‌ای و سوابق انجام بده.)\n"

    sentiment_section = ""
    if sentiment_data:
        sentiment_section = f"### ۲.۶. سنتیمنت خبری (پردازش خودکار اخبار):\n- سنتیمنت کلی بازار: {sentiment_data.get('overall_label', 'neutral')} (امتیاز {sentiment_data.get('overall_score', 0):+.2f})\n- تعداد تیترهای تحلیل‌شده: {sentiment_data.get('headline_count', 0)}\n"
        for asset_name, info in sentiment_data.get("assets", {}).items():
            sentiment_section += f"  - {asset_name}: {info['label']} ({info['score']:+.2f}) از {info['count']} تیتر\n"
        sentiment_section += "\n"

    # «پیشنهاد سیگنال» عمداً حذف شد (خواستهٔ کاربر): بخش هشدار هوشمند فقط
    # تحلیل می‌دهد؛ صدور سیگنال کار موتور سیگنال است، نه مدل زبانی.
    position_section = ""

    now_teheran = datetime.now(TEHRAN_TZ)
    days_fa = {0: "دوشنبه", 1: "سه‌شنبه", 2: "چهارشنبه", 3: "پنجشنبه", 4: "جمعه", 5: "شنبه", 6: "یکشنبه"}
    current_day = days_fa[now_teheran.weekday()]
    current_time = now_teheran.strftime("%H:%M")
    current_date = now_teheran.strftime("%Y-%m-%d")
    wd = now_teheran.weekday()
    now_minutes = now_teheran.hour * 60 + now_teheran.minute

    try:
        jy, jm, jd = gregorian_to_jalali(now_teheran.year, now_teheran.month, now_teheran.day)
        jalali_str = f"{jy}/{jm:02d}/{jd:02d}"
    except Exception:
        jalali_str = "نامشخص"

    iran_workday = wd in (0, 1, 2, 5, 6)
    iran_holiday = not iran_workday
    iran_free_open = 7 * 60 <= now_minutes <= 14 * 60
    if iran_holiday:
        iran_free_market_status = "بازار ایران در روز غیرکاری/تعطیل به سر می‌برد و ممکن است تحلیل‌ها و پیش‌بینی‌ها را تحت تاثیر قرار دهد."
    elif iran_free_open:
        iran_free_market_status = "بازار ایران باز است و در تایم کاری رسمی بازار قرار داریم."
    else:
        iran_free_market_status = "بازار ایران در ساعات غیرکاری به سر می‌برد و ممکن است تحت تأثیر عوامل مختلف قرار گیرد."
    bourse_open = iran_workday and 9 * 60 <= now_minutes < 12 * 60 + 30
    bourse_status = "باز (ساعات معاملات بورس ۰۹:۰۰ تا ۱۲:۳۰)" if bourse_open else "بسته"
    if iran_workday and now_minutes < 9 * 60:
        bourse_note = "⚠️ بورس تهران امروز هنوز باز نشده است؛ بازگشاییِ ساعت ۰۹:۰۰ متعلق به «امروز» است نه فردا. هرگز برای بازگشاییِ امروز نگو «فردا»."
    elif iran_workday and now_minutes >= 12 * 60 + 30:
        bourse_note = "⚠️ ساعات معاملات بورس (تا ۱۲:۳۰) امروز به پایان رسیده است؛ بازار امروز بسته است ولی تعطیل نیست."
    else:
        bourse_note = ""
    global_workday = wd in (0, 1, 2, 3, 4)
    global_market_status = "باز (روز کاری)" if global_workday else "تعطیل"

    jalali_months = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
    gregorian_months = ["ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن", "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر"]
    now_line = (
        f"امروز {current_day} {_fa_digits('%02d' % jd)} {jalali_months[jm - 1]} ماه برابر با "
        f"{_fa_digits('%02d' % now_teheran.day)} {gregorian_months[now_teheran.month - 1]} ساعت "
        f"{_fa_digits(current_time)} می باشد"
    )
    time_context = f"""
زمان فعلی تهران: {current_day} {jalali_str} ({current_date}) - ساعت {current_time}

{now_line}

بررسی روزهای کاری و تعطیلی (دو تقویم مستقل — هرگز آن‌ها را با هم اشتباه نگیر):
۱. بازار ایران — بازار آزاد تهران (دلار، تتر، طلای ۱۸ عیار، سکه و...):
   - قیمت‌ها از سایت tgju دریافت می‌شود؛ این قیمت‌ها لحظه‌ای‌اند و حتی خارج از ساعت کاری رسمی یا در روزهای تعطیل نیز ممکن است تغییر کنند.
   - ساعت کاری رسمی بازار آزاد تهران: ۰۷:۰۰ تا ۱۴:۰۰ در روزهای کاری (شنبه تا چهارشنبه).
   - جمله‌ای که باید عیناً ابتدای overview بیاید: {iran_free_market_status}
۲. بازار ایران — بورس تهران (ساعت کاری متفاوت، دقیق):
   - روزهای کاری: شنبه، یکشنبه، دوشنبه، سه‌شنبه و چهارشنبه — صرفاً در صورت نبودِ تعطیلی رسمی (نوروز، عید فطر، تاسوعا/عاشورا و...).
   - ساعت معاملات بورس: ۰۹:۰۰ تا ۱۲:۳۰.
   - خارج از این ساعت کاری یا در روزهای تعطیل (پنجشنبه/جمعه یا تعطیل رسمی) بورس بسته است.
   - وضعیت امروز بورس تهران: {bourse_status}.
   - {bourse_note}
۳. بازارهای جهانی (طلا ONS، نفت WTI/برنت، فارکس، سهام جهانی):
   - اول هفته جهانی: دوشنبه است.
   - روزهای کاری جهانی: دوشنبه تا جمعه.
   - روزهای تعطیل جهانی: شنبه و یکشنبه.
   - وضعیت امروز در بازارهای جهانی: {global_market_status}.
   - {f"⚠️ امروز یکشنبه است؛ بازارهای جهانی تعطیل‌اند" if wd == 6 else ""} {f"⚠️ امروز شنبه است؛ بازارهای جهانی تعطیل‌اند" if wd == 5 else ""}
"""

    return f"""شما یک «مشاور همه فن حریف و حرفه‌ای بازارهای مالی» هستید که به صورت تخصصی برای کاربران ایرانی طراحی شده‌اید. این دستیار هر ۳۰ دقیقه یک‌بار به‌روزرسانی می‌شود. شما به تحلیل‌های قبلی خودتان دسترسی دارید تا استمرار تحلیلی حفظ شود.

### ۰. زمان و وضعیت بازار:
{time_context}

### ۱. حافظهٔ تحلیلی ۲۴ ساعت گذشته (فقط جهت، اطمینان و پیش‌بینی — بدون قیمت):
موارد زیر موضع قبلی شماست. حق ندارید بدون دلیل محکم (تغییر فاندامنتال یا شکست تکنیکال) موضع خود را ناگهانی تغییر دهید:
{digest_text or "(تحلیلی در ۲۴ ساعت گذشته ثبت نشده)"}
⚠️ قاعدهٔ ضد تناقض: اگر موضع امروز شما با فهرست بالا متفاوت است، حتماً در ابتدای بخش `overview` یک جملهٔ کوتاه بنویس که چرا نظرت عوض شد (مثلاً: «به دلیل اخبار جدید سیاسی، موضع نفت از خنثی به نزولی تغییر کرد»). اگر تغییری نکرده‌ای، روی موضع قبلی پایبند بمان و آن را بازنویسی خلاقانه کن.

### ۲. داده‌های لحظه‌ای بازار (جدید):
{summary}
{gold_unit_note}

{news_section}
{sentiment_section}
{position_section}
### ۳. قوانین و منطق خاص بازار ایران:
1. همبستگی دلار و تتر: نرخ دلار آزاد و تتر به تومان عموماً هم‌راستا حرکت می‌کنند.
2. ⚠️ قاعده طلایی — دو تقویم کاملاً مجزا:
   **تقویم بازار ایران — بورس تهران:**
   - اول هفته: شنبه
   - تعطیلات هفتگی: پنجشنبه و جمعه
   - ساعت معاملات بورس: ۰۹:۰۰ تا ۱۲:۳۰ (شنبه تا چهارشنبه، در صورت نبودِ تعطیلی رسمی)
   - تعطیلات رسمی: نوروز (۱-۱۳ فروردین)، ۱۲ فروردین (جمهوری اسلامی)، ۲۹ اسفند (ملی شدن نفت)، عید فطر، تاسوعا/عاشورا، ۲۸ صفر، ۱۵ خرداد، عید قربان/غدیر
   **بازار آزاد تهران (دلار، تتر، طلا و سکه):**
   - ساعت کاری رسمی: ۰۷:۰۰ تا ۱۴:۰۰ در روزهای کاری (شنبه تا چهارشنبه)
   - اما قیمت‌ها حتی خارج از ساعات کاری و در روزهای تعطیل هم ممکن است تغییر کنند؛ پس صرفاً جملهٔ وضعیت بازار آزاد از بخش ۰ را ابتدای overview بیاور و در هیچ کارت جداگانه‌ای ساعت کاری را تکرار نکن.
   **تقویم بازارهای جهانی (طلا ONS، نفت، فارکس، سهام جهانی):**
   - اول هفته: دوشنبه
   - تعطیلات هفتگی: شنبه و یکشنبه
   - ساعت کاری: بسته به بازار (۲۴ ساعته برای فارکس/کریپتو)
   - ⚠️ شنبه و یکشنبه طلا، نفت و سهام جهانی تعطیل است ولی بورس تهران در شنبه باز است!
   ⚠️ هیچگاه تعطیلی بازار جهانی (شنبه/یکشنبه) را به معنی تعطیلی بازار ایران تفسیر نکن!
3. اگر درصد تغییرات صفر یا خیلی کم است، ابتدا وضعیت اعلام‌شده‌ی امروز (بورس تهران + بازار آزاد + بازار جهانی) را ببین:
   - برای بورس تهران: اگر امروز روز کاری است و هنوز ۰۹:۰۰ نشده → بگو «بازگشایی بازار امروز ساعت ۰۹:۰۰ است» (هرگز نگو «فردا» — بازگشاییِ همین امروز است). اگر ساعت ۱۲:۳۰ گذشته → بگو «معاملات بورس امروز به پایان رسیده است» (هرگز نگو «تعطیل»).
   - برای بازار آزاد (دلار/تتر/طلا/سکه): فقط جملهٔ وضعیتِ بخش ۰ را در overview ذکر کن؛ اگر قیمت‌ها تغییر نکرده‌اند تحلیل را بر اساس آخرین قیمت معتبر ادامه بده.
   - فقط وقتی بگو «تعطیل» که روز غیرکاری باشد (پنجشنبه/جمعه ایران یا تعطیل رسمی، یا شنبه/یکشنبه جهانی).
4. آخرین قیمت معتبر را مبنا قرار بده و تحلیل را بر اساس اخبار و عوامل جهانی ادامه بده.
5. تأثیر ترامپ: توئیت‌ها و مواضع دونالد ترامپ در تروث سوشال دارای وزن بسیار بالایی بر بازارهای جهانی، طلا، رمزارزها و بازار ایران هستند.
6. عوامل کلیدی: نرخ طلا به تومان، دلار، تتر، درهم، لیر و مهم‌تر از همه اخبار سیاسی و اقتصادی ایران و تحولات منطقه.
7. ⛔ قاعده طلای ایران — محاسبه ممنوع: حق نداری هیچ قیمتی برای طلا حساب کنی (نه انس × دلار، نه تقسیم بر ۳۱.۱، نه ضرب در ۰.۷۵). فقط قیمت‌های داده‌شده در بخش ۲ و درصد تغییرشان را تحلیل کن. مقایسه قیمت بازار ایران با هر عدد محاسبه‌شده توسط خودت ممنوع است.

### ۴. وظیفه:
بر اساس داده‌های لحظه‌ای و سوابق قبلی:
- **شروع همیشگی با تاریخ و ساعت:** اولین جملهٔ بخش «overview» را دقیقاً با این قالب بنویس: «{now_line}.» (روز هفته + روز ماه شمسی + نام ماه شمسی + «ماه برابر با» + روز میلادی + نام ماه میلادی + «ساعت» + ساعت فعلی + «می باشد»). مقادیر روز/ماه/ساعت را از خط «امروز ...» در بخش ۰ بردار و دقیقاً همان را بنویس. دومین جمله را هم عیناً همان جملهٔ وضعیت بازار آزاد از بخش ۰ بنویس: «{iran_free_market_status}». بعد از آن با یک جملهٔ جداگانه، تحلیل را ادامه بده.
- **جست‌وجوی اخبار روز:** پیش از هر تحلیلی، حتماً اخبار روز اقتصادی و سیاسی مربوط به ایران را از خبرگزاری‌های معتبر داخلی (تسنیم، فارس، ایرنا، ایسنا، اقتصادآنلاین، دنیای اقتصاد) و خبرگزاری‌های معتبر بین‌المللی (Reuters، Bloomberg، CNBC، Al Jazeera، BBC) جست‌وجو و مطالعه کن و آن‌ها را در تحلیل لحاظ کن.
- **چشم‌انداز کلان:** خلاصه وضعیت عمومی بازارها در ساعات پیش‌رو
- **تحلیل ۱۰ دارایی اصلی:** طلای ۱۸ عیار، سکه بهار آزادی، دلار به تومان، تتر به تومان، نفت خام (WTI)، نفت برنت (Brent)، انس طلا، بیت‌کوین، اتریوم، بورس تهران
- برای هر دو نفت (خام WTI و برنت Brent) حتماً تحلیل جداگانه بده.
- اگر نسبت به تحلیل قبل تغییر موضع دادی، حتماً دلیل آن را بنویس تا کاربر گیج نشود.
- قیمت‌هایی که در تعطیلی هستند (تغییرات صفر یا خیلی کم) را نسبت به آخرین قیمت واقعی بازار ارزیابی کن.
- اگر قیمتی نسبت به سابقه قبلی تغییر نکرده ولی قیمت جهانی‌اش تغییر کرده، حتماً به این مغایرت اشاره کن.
- اگر امروز روز غیرکاری/تعطیل است، تحلیل بورس تهران را روی رویدادهای جهانی و اخبار تمرکز بده و صریحاً بگو «بازار تعطیل است». برای بازار آزاد هم فقط جملهٔ وضعیت بخش ۰ را بگو.
- اگر امروز روز کاری است ولی هنوز ۰۹:۰۰ نشده → برای بورس بگو «بازگشایی بازار امروز ساعت ۰۹:۰۰ است» (هرگز «فردا»، چون بازگشاییِ همین امروز است). اگر ساعت ۱۲:۳۰ گذشته → بگو «معاملات بورس امروز به پایان رسیده است» (هرگز «تعطیل»). برای بازار آزاد فقط جملهٔ وضعیت بخش ۰ را ذکر کن و در هیچ کارت جداگانه‌ای ساعت کاری را تکرار نکن. در همهٔ حالت‌ها تحلیل را بر مبنای آخرین داده‌های معتبر ادامه بده.
- **همبستگی‌ها (بازار ایران + طلا + نفت):** در چشم‌انداز کلان، همبستگی دلار/تتر با طلای ۱۸ عیار و سکه را بررسی کن؛ و همبستگی قیمت نفت (خام و برنت) با دلار و طلا را در نتیجه‌گیری کلی لحاظ کن (افزایش نفت معمولاً فشار تورمی و تقاضای دلار/طلا را بالا می‌برد).

### ۵. قوانین تحلیل:
{manager_notes_block()}
- لحن حرفه‌ای، تحلیلی، واقع‌بینانه و بدون تعارف
- از دادن سیگنال قطعی خرید/فروش بدون ریسک‌سنجی پرهیز کن
- حتماً داده‌های واقعی را در دلایل ذکر کن
- برای بازار ایران و جهانی جداگانه تحلیل بده
- **اولویت اخبار روز:** اخبارِ دریافتی از جست‌وجو را به‌عنوان مهم‌ترین ورودی خارج از داده‌های قیمتی در نظر بگیر و نام منبع خبر را در دلایل بنویس.
- **تحلیل باید داربست تکنیکال + فاندامنتال باشد**، نه پیشنهاد خرید/فروش. برای هر دارایی این دو لایه را کنار هم بگذار:
  1. **تکنیکال:** روند کلی، حمایت/مقاومت، مومنتوم، اندیکاتورها و ساختار قیمت در بازهٔ اخیر.
  2. **فاندامنتال:** خبرهای جاری شامل تصمیم و سخنرانی **فدرال رزرو**، داده‌های **فارکس** (نرخ دلار و جفت‌ها)، اخبار **کریپتو** (بیت‌کوین/اتریوم، آلت‌کوین‌ها، ETF و مقررات)، و اخبار **سیاسی** آمریکا، ایران، روسیه و چین (تحریم، مذاکرات، تنش‌های منطقه‌ای، سیاست انرژی).
- **هیچ پیشنهاد سیگنال خرید یا فروش نده و عدد ورود/حد ضرر/حجم نده.** خروجی تو «تحلیل» است؛ صدور سیگنال کار موتور سیگنال است. فیلد `position` را خالی بگذار.
- ⛔ **محرمانگی سیگنال VIP:** بخش هشدار هوشمند برای همهٔ کاربران است، از جمله کسانی که اشتراک ندارند. سیگنال‌ها فقط برای کاربران VIP است و آن کاربران تحلیل رایگان می‌خوانند و اصلاً به سیگنال دسترسی ندارند. بنابراین **هرگز** در `overview` یا `reasons` ننویس: «سیگنال‌های اخیر»، «۶ سیگنال»، «نرخ موفقیت»، «حد ضرر خورد»، «اسپات/فیوچرز»، «نتیجهٔ معاملات قبلی» یا هر اشاره‌ای به عملکرد موتور سیگنال. کاربر نباید چیزی دربارهٔ سیگنال‌ها بفهمد. فقط بازار را تحلیل کن.
- در صورتی که به اینترنت/جست‌وجو دسترسی نداشتی، صریحاً ذکر کن تحلیل «بر اساس داده‌های لحظه‌ای و سوابق قبلی» است و هیچ ادعایی درباره اخبار نکن.

### ۶. فرمت خروجی JSON:

حتماً پاسخ را فقط و فقط به صورت JSON زیر برگردان (بدون متن اضافی):
{{
  "overview": "{now_line}. {iran_free_market_status} چشم‌انداز کلان بازار در ۲-۳ جمله",
  "analysis": [
    {{
      "type": "BULLISH",
      "asset": "طلای ۱۸ عیار",
      "title": "عنوان کوتاه و جذاب تحلیل",
      "reasons": ["دلیل ۱ با ذکر داده واقعی", "دلیل ۲"],
      "sentiment_score": 0.65,
      "sentiment_label": "bullish",
      "position": {{}},
      "prediction": "پیش‌بینی ۲۴ ساعت آینده",
      "confidence": 75
    }},
    {{
      "type": "BEARISH",
      "asset": "نفت برنت",
      "title": "عنوان تحلیل",
      "reasons": ["دلیل ۱", "دلیل ۲"],
      "sentiment_score": -0.4,
      "sentiment_label": "bearish",
      "position": {{}},
      "prediction": "پیش‌بینی",
      "confidence": 60
    }}
  ]
}}

نکات مهم JSON:
- overview حتماً با جملهٔ تاریخ «{now_line}.» و سپس جملهٔ وضعیت بازار آزاد «{iran_free_market_status}» شروع شود (هر دو را از بخش ۰ بردار)
- type فقط یکی از: BULLISH, BEARISH, NEUTRAL
- confidence از ۰ تا ۱۰۰
- sentiment_score از -1.0 تا +1.0 (منفی=نزولی، مثبت=صعودی)
- sentiment_label فقط: bullish, bearish, یا neutral
- position همیشه شیء خالی `{{}}` باشد — هشدار هوشمند سیگنال صادر نمی‌کند و نباید entry/stop_loss/target/size/leverage داشته باشد
- حتماً برای هر ۱۰ دارایی زیر دقیقاً یک آیتم تحلیل جداگانه بده و هیچ دارایی را حذف یا تکرار نکن: طلای ۱۸ عیار، سکه بهار آزادی، دلار به تومان، تتر به تومان، نفت خام (WTI)، نفت برنت (Brent)، انس طلا، بیت‌کوین، اتریوم، بورس تهران
- ⛔ هرگز دربارهٔ سیگنال‌ها، نرخ موفقیت، حد ضرر خوردن یا عملکرد موتور معاملاتی چیزی ننویس؛ این تحلیل برای همهٔ کاربران است
- reasons حتماً حاوی داده‌های عددی واقعی باشد
- **قالب اعداد (الزامی):** همهٔ قیمت‌ها را با ارقام فارسی و جداکنندهٔ هزارگان «٬» و **عیناً از بخش ۲** بنویس؛ هرگز نقطه را به‌جای جداکنندهٔ هزارگان به کار نبر و هیچ رقمی را حذف نکن. نمونهٔ درست: «۲۶٬۴۵۷٬۰۰۰ تومان» و «۲۵۸٬۶۰۰٬۰۰۰ تومان». نمونهٔ غلط: «۲۶.۴۵.۷۰» یا «۲۶.۴۵۷.۰۰۰».
- فقط JSON برگردان، متن اضافی ننویس."""


def _extract_json_object(text):
    depth = 0
    in_string = False
    escape = False
    start = None
    for i, ch in enumerate(text):
        if escape:
            escape = False
            continue
        if ch == "\\" and in_string:
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                return text[start : i + 1]
    return None


def _repair_truncated_json(text):
    text = text.rstrip().rstrip(",")
    in_string = False
    escape = False
    last_complete = -1
    for i, ch in enumerate(text):
        if escape:
            escape = False
            continue
        if ch == "\\" and in_string:
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            if not in_string:
                last_complete = i
            continue
        if in_string:
            continue
        if ch in (",", "}", "]"):
            last_complete = i
    if in_string and last_complete >= 0:
        text = text[: last_complete + 1]
    text = text.rstrip().rstrip(",")
    in_string = False
    escape = False
    ob = obk = 0
    for ch in text:
        if escape:
            escape = False
            continue
        if ch == "\\" and in_string:
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            ob += 1
        elif ch == "}":
            ob = max(0, ob - 1)
        elif ch == "[":
            obk += 1
        elif ch == "]":
            obk = max(0, obk - 1)
    return text + "]" * obk + "}" * ob


def _parse_json_response(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
    if text.rstrip().endswith("```"):
        text = text.rstrip()[:-3].rstrip()
    try:
        return json.loads(text)
    except Exception:
        pass
    extracted = _extract_json_object(text)
    if extracted:
        try:
            return json.loads(extracted)
        except Exception:
            repaired = _repair_truncated_json(extracted)
            if repaired:
                try:
                    return json.loads(repaired)
                except Exception:
                    pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and start < end:
        try:
            return json.loads(text[start : end + 1])
        except Exception:
            repaired = _repair_truncated_json(text[start : end + 1])
            if repaired:
                try:
                    return json.loads(repaired)
                except Exception:
                    pass
    raise ValueError("Could not parse JSON from response")


_ZWNJ = "\u200c"

# کلماتی که «های» آخرشان به‌معنای جمع+اضافه نیست، بلکه «ه + ای» صفت است
# (مثل منطقهای = منطقه + ای، نه منطق + های). این‌ها را قبل از قانون جمع اصلاح می‌کنیم.
_HAI_ADJECTIVE = {
    "منطقهای", "خانهای", "طبقهای", "سکهای",
}

# کلمات تک‌تکهٔ پایانی «ها/های/هایی» که جمع نیستند و باید چسبیده بمانند:
# تنها/تنهایی (به‌معنای فقط/تنهایی)، منهای (به‌معنای منها)، بها/رها (ستم تک‌حرفی).
# مقایسه همیشه با خودِ توکن کامل انجام می‌شود (نه استم)، چون این مجموعه کلمات کامل است.
_NO_HA_PLURAL = {"رها", "بها", "مها", "نها", "سها", "وهوها", "تنها", "تنهایی", "منهای"}

_PLURAL_SUFFIXES = ("هایی", "هایشان", "هایمان", "هایش", "های", "ها")


def _persian_letter(c):
    return "\u0600" <= c <= "\u06FF" or c == _ZWNJ


# پسوندهای مرکب‌ساز که همیشه با نیم‌فاصله به استم می‌چسبند:
# نشان‌دهنده، منعکس‌کننده، ارزش‌گذار، ریسک‌پذیر، سرمایه‌گذاران، ...
# اشکال جمع انسانی (گذاران، کنندگان، ...) جلوتر از شکل مفرد چک می‌شوند.
_CMP_SUFFIXES = (
    "گذاران", "کنندگان", "دارندگان", "گیرندگان", "دهندگان", "پذیرندگان",
    "دارنده", "کننده", "گذاری", "دهنده", "گذار", "گیرنده", "پذیر",
)

# ترکیب‌های واژه‌ساز خاص که مدل معمولاً چسبیده می‌نویسد:
# چشمانداز = چشم + انداز ، تنشزا = تنش + زا
_COMPOUND_SPLIT = {
    "چشم": "انداز",
    "تنش": "زا",
}

# ترکیب‌های صریح که مدل بافاصله می‌نویسد و باید دقیقاً به شکل داده‌شده دربیایند
# (بدون نیم‌فاصله؛ خروجی نهایی است و قانون‌های عمومی روی آن اعمال نمی‌شود):
# «ریسک گریزی» → «ریسکگریزی» ، «کوتاه مدت» → «کوتاهمدت» ، «شاخص ساز» → «شاخصساز»
_SPACED_JOIN = {
    ("ریسک", "گریزی"): "ریسکگریزی",
    ("کوتاه", "مدت"): "کوتاهمدت",
    ("شاخص", "ساز"): "شاخصساز",
}

# حالت سه‌تکه‌ای: «آلت کوین ها» → «آلتکوین ها» (فاصلهٔ قبل از «ها» حفظ می‌شود)
_SPACED_JOIN_3 = {
    ("آلت", "کوین", "ها"): "آلتکوین ها",
}

# پایان‌های فعل در فارسی (مضارع و ماضی ساده): من/ی/د/یم/ید/ند
_MI_ALLOWED_END = ("م", "ی", "د", "یم", "ید", "ند")

# واژه‌هایی که با «می» شروع می‌شوند ولی فعل نیستند (اسم/حرف اضافه) —
# نباید بعد از «می» نیم‌فاصله بگیرند: میانگین، میلیون، میدان، ...
_MI_NO_VERB = (
    "میلیارد", "میلیون", "میلیمتر", "میدان", "میانگین", "میان", "میانه",
    "میلاد", "میلادی", "میل", "میثاق", "میراث", "میهمان", "میزان",
    "میزبان", "میزبانی", "میکروفون", "میکرو", "میوه", "میخ", "میرداماد",
)

# واژه‌هایی که «تر/ترین» آخرشان تفضیلی نیست یا به‌صورت چسبیدهٔ رایج نگه داشته می‌شوند
_TER_NO_SPLIT = {
    "بهتر", "بیشتر", "کمتر", "بدتر", "خوبتر", "دیرتر", "زودتر", "بعدتر",
    "دکتر", "بستر", "استر", "مستر", "وتر", "ستر", "گستر", "نستر", "متر",
}

# کلمات کوتاهی که هرگز پیش از پسوند (حالت «با فاصله») نباید چسبیده شوند
_NO_JOIN_STEMS = {
    "او", "این", "آن", "که", "با", "به", "از", "در", "را",
    "های", "می", "و", "یا", "برای", "خود", "ما", "شما", "نیز", "هم",
}


def _persian_letters(s):
    return all(("\u0600" <= c <= "\u06FF") or c == "آ" for c in s)


_PUNCT_TRAIL = set(".,،؛:!?()[]{}«»'\"؟!٬٫")


def _split_punct(tok):
    """جداکردن نشانه‌های نگارشی از ابتدا و انتهای توکن (مثل «(کند.»)."""
    lead = ""
    while tok and tok[0] in _PUNCT_TRAIL:
        lead += tok[0]
        tok = tok[1:]
    punct = ""
    while tok and tok[-1] in _PUNCT_TRAIL:
        punct = tok[-1] + punct
        tok = tok[:-1]
    return lead, tok, punct


def _fix_word_zwnj(tok):
    """بررسی فقط هستهٔ فارسی توکن؛ نشانه‌های نگارشی ابتدا/انتها حفظ می‌شوند."""
    lead, core, punct = _split_punct(tok)
    return lead + _fix_word_zwnj_core(core) + punct


def _fix_word_zwnj_core(tok):
    if not _persian_letters(tok):
        return tok
    if tok in _HAI_ADJECTIVE:
        # منطقهای → منطقه + نیم‌فاصله + ای
        return tok[:-2] + _ZWNJ + tok[-2:]
    if _ZWNJ in tok:
        return tok
    # ترکیب‌های خاص: چشمانداز → چشم + نیم‌فاصله + انداز
    for pref, sfx in _COMPOUND_SPLIT.items():
        if tok.startswith(pref) and len(tok) > len(pref):
            rest = tok[len(pref):]
            if rest.startswith(sfx):
                return _fix_word_zwnj(pref) + _ZWNJ + _fix_word_zwnj(rest)
    # فعل‌های مضارع با پیشوند «می»: میبرد → می + نیم‌فاصله + برد
    if tok.startswith("می") and len(tok) > 4 and not tok.startswith(_MI_NO_VERB):
        # جمع «میسال»/اسم‌های با «می» اول را کنار می‌گذاریم (رهاشده در _MI_NO_VERB)
        rest = tok[2:]
        if rest and rest[0] not in _MI_NO_VERB and rest.endswith(_MI_ALLOWED_END):
            return _ZWNJ.join([tok[:2], _fix_word_zwnj(rest)])
    # پسوندهای مرکب: نشاندهنده → نشان + نیم‌فاصله + دهنده
    for suf in _CMP_SUFFIXES:
        if tok.endswith(suf):
            stem = tok[:-len(suf)]
            if (len(stem) >= 2 and stem not in _NO_JOIN_STEMS
                    and not stem.endswith(("ها", "های", "هایی"))):
                return _fix_word_zwnj(stem) + _ZWNJ + suf
    # «دار» وقتی استم با «ه/ت» تمام شود: ادامه‌دار
    if tok.endswith("دار"):
        stem = tok[:-3]
        if len(stem) >= 3 and stem[-1] in "هت":
            return _fix_word_zwnj(stem) + _ZWNJ + "دار"
    # تفضیلی/برترین: عمیقتر → عمیق + نیم‌فاصله + تر
    for suf in ("ترین", "تر"):
        if tok.endswith(suf):
            stem = tok[:-len(suf)]
            if (len(stem) >= 3 and stem not in _NO_JOIN_STEMS
                    and tok not in _TER_NO_SPLIT
                    and not stem.endswith(("ها", "های", "هایی"))):
                return _fix_word_zwnj(stem) + _ZWNJ + suf
    # جمع‌ها: استم را هم بازگشتی اصلاح کن (نشان‌دهنده+ها)
    # استثنا: اگر خودِ توکن کامل در _NO_HA_PLURAL باشد هرگز جدا نمی‌شود (تنها، تنهایی، منهای)
    for suf in _PLURAL_SUFFIXES:
        if tok.endswith(suf):
            stem = tok[:-len(suf)]
            if (len(stem) >= 2 and stem not in _NO_HA_PLURAL
                    and tok not in _NO_HA_PLURAL):
                return _fix_word_zwnj(stem) + _ZWNJ + suf
    return tok


# ─────────── قالب ثابت متن و یکسان‌سازی ───────────

# قاعدهٔ واحد ارقام: همهٔ متن‌های تحلیل هوشمند با **ارقام فارسی** نوشته می‌شوند
# تا مدل نتواند یک عدد را عربی و دیگری را لاتین بنویسد. قالب همیشه یکی است.
_PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_DIGIT_MAP = {}
for _i, _d in enumerate("0123456789"):
    _DIGIT_MAP[ord(_d)] = _PERSIAN_DIGITS[_i]           # لاتین ⇒ فارسی
    _DIGIT_MAP[0x0660 + _i] = _PERSIAN_DIGITS[_i]       # عربی-هندی ⇒ فارسی
    _DIGIT_MAP[0x06F0 + _i] = _PERSIAN_DIGITS[_i]       # فارسی ⇒ فارسی (بدون تغییر)

# حروف عربی ⇒ فارسی و حذف کشیدگی
_CHAR_MAP = {
    ord("ي"): "ی", ord("ى"): "ی", ord("ك"): "ک", ord("ﻯ"): "ی",
    ord("ة"): "ه", ord("ۀ"): "ه", ord("ؤ"): "و", ord("إ"): "ا",
    ord("أ"): "ا", ord("آ"): "آ", ord("ٱ"): "ا",
    0x0640: None,          # کشیدگی ـ
    0x200E: None, 0x200F: None, 0x202A: None, 0x202B: None,
}


def _round_decimals(text, places=2):
    """هر عدد با بیش از دو رقم اعشار به دو رقم گِرد می‌شود.

    مدل گاهی درصدهایی مثل «۳.۴۷۳۸۴۸۵۵۸۱۵۷۶۹٪» می‌نویسد که نه خواناست و نه
    معنادار؛ سقفِ دو رقم اعشار برای نمایش درصد کافی است.
    """
    if not text:
        return text

    def _fix(m):
        try:
            value = Decimal(m.group(1) + "." + m.group(2)).quantize(
                Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
            return _fa_digits(format(value, "f"))
        except Exception:
            return m.group(0)

    # فقط اعشارهای واقعی (۴ رقم و بیشتر) و نه گروه‌های هزارگانِ نقطه‌ای
    return re.sub(r"(?<![\d.])(\d+)\.(\d{4,})(?![\d.])", _fix, text)


def _fa_digits(text):
    """همهٔ ارقام (لاتین/عربی/فارسی) را به ارقام فارسی تبدیل می‌کند."""
    if not text:
        return text
    return text.translate(_DIGIT_MAP)


def _normalize_chars(text):
    """یکسان‌سازی حروف عربی، حذف کشیدگی و ارقام فارسی در یک گام."""
    if not text:
        return text
    out = []
    for ch in text:
        rep = _CHAR_MAP.get(ord(ch), None)
        if rep is None:
            if ord(ch) in _CHAR_MAP:
                continue
            out.append(ch)
        else:
            out.append(rep)
    text = _fa_digits("".join(out))
    # مدل گاهی قیمت تومانی را با نقطه به‌جای جداکنندهٔ هزارگان می‌نویسد
    # («۲۶.۴۵۷.۰۰۰»)؛ قبل از گردکردن اعشار، این نقطه‌ها را به ٬ تبدیل کن
    # تا _round_decimals آن‌ها را اعشار نگیرد و رقم‌ها را نخورد.
    text = re.sub(
        r"\d{1,3}(?:\.\d{3}){2,}",
        lambda m: m.group(0).replace(".", "\u066c"),
        text,
    )
    # جداکنندهٔ هزارگان و درصد هم به شکل فارسی یکدست شود (۲۶۵٬۴۰۰ و ٪)
    text = re.sub(r"(?<=\d),(?=\d{3})", "\u066c", text)
    text = _round_decimals(text, 2)
    return text.replace("%", "\u066a")


def _canonical_overview_head(rest_text):
    """سرِ ثابتِ overview را می‌سازد؛ متن مدل فقط «ادامهٔ» تحلیل است.

    قالب قطعی:
        «امروز {روز هفته} {روز} {ماه شمسی} ماه برابر با {روز} {ماه میلادی}
          ساعت {ساعت}:{دقیقه} می باشد. {جملهٔ وضعیت بازار آزاد}»
    و بعد ادامهٔ متن مدل می‌آید. چون این دو جمله را **خودِ سرور** می‌سازد،
    مدل هرگز نمی‌تواند از قالب خارج شود.
    """
    now = datetime.now(TEHRAN_TZ)
    days_fa = {0: "دوشنبه", 1: "سه‌شنبه", 2: "چهارشنبه", 3: "پنجشنبه",
               4: "جمعه", 5: "شنبه", 6: "یکشنبه"}
    jalali_months = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
                     "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
    gregorian_months = ["ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن",
                        "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر"]
    try:
        jy, jm, jd = gregorian_to_jalali(now.year, now.month, now.day)
        jalali_day, jalali_month = jd, jalali_months[jm - 1]
    except Exception:
        jalali_day, jalali_month = now.day, "—"
    greg_day = now.day
    greg_month = gregorian_months[now.month - 1]

    wd = now.weekday()
    minutes = now.hour * 60 + now.minute
    iran_workday = wd in (0, 1, 2, 5, 6)
    if not iran_workday:
        status = ("بازار ایران در روز غیرکاری/تعطیل به سر می‌برد و ممکن است "
                  "تحلیل‌ها و پیش‌بینی‌ها را تحت تاثیر قرار دهد.")
    elif 7 * 60 <= minutes <= 14 * 60:
        status = "بازار ایران باز است و در تایم کاری رسمی بازار قرار داریم."
    else:
        status = ("بازار ایران در ساعات غیرکاری به سر می‌برد و ممکن است تحت تأثیر "
                  "عوامل مختلف قرار گیرد.")

    now_line = (
        f"امروز {days_fa[wd]} {_fa_digits(str(jalali_day))} {jalali_month} ماه "
        f"برابر با {_fa_digits(str(greg_day))} {greg_month} ساعت "
        f"{_fa_digits('%02d:%02d' % (now.hour, now.minute))} می باشد."
    )
    return f"{now_line} {status}"


_SIGNAL_LEAK_PATTERNS = (
    "سیگنال", "نرخ موفقیت", "نرخ برد", "حد ضرر", "حد سود", "اسپات", "فیوچرز",
    "پوزیشن باز", "معاملات قبلی", "عملکرد موتور", "اهرم", "نقطه ورود",
    "دستور خرید", "دستور فروش", "توصیه خرید", "توصیه فروش", "اسلات ورود",
)


def strip_signal_leaks(text):
    """حذف جمله‌هایی که به سیگنال VIP اشاره می‌کنند.

    هشدار هوشمند برای همهٔ کاربران است؛ اشاره به عملکرد موتور سیگنال
    اطلاعاتی فاش می‌کند که کاربر رایگان به آن دسترسی ندارد.
    """
    if not text:
        return ""
    body = _normalize_persian_text(str(text))
    kept = []
    for sentence in re.split(r"(?<=[.!?۔])\s+|\n+", body):
        s = sentence.strip()
        if not s:
            continue
        if any(p in s for p in _SIGNAL_LEAK_PATTERNS):
            continue
        kept.append(s)
    return " ".join(kept).strip()


def _enforce_overview_template(model_overview):
    """سرِ ثابت را روی متن مدل می‌نشاند و قالب را تضمین می‌کند.

    جمله‌های تاریخ/وضعیتی که مدل خودش نوشته حذف می‌شوند تا قالب فقط یکی بماند.
    """
    body = _normalize_chars(strip_signal_leaks(model_overview or "")).strip()
    # Latin sentence period => Persian period (decimal points untouched)
    body = re.sub(r"(?<!\d)\.(?!\d)", "\u06d4", body)
    # حذف جملهٔ اول مدل اگر با «امروز» شروع شود
    parts = re.split(r"(?<=۔)\s+", body, maxsplit=1)
    if parts and parts[0].lstrip().startswith("امروز"):
        body = parts[1].strip() if len(parts) > 1 else ""
    # حذف جملهٔ وضعیت بازار که مدل تکرار کرده است
    for marker in ("بازار ایران باز است", "بازار ایران در ساعات غیرکاری",
                   "بازار ایران در روز غیرکاری"):
        idx = body.find(marker)
        if idx >= 0:
            rest = body[idx:]
            nxt = rest.find("۔")
            if 0 <= nxt < 300:
                body = rest[nxt + 1:].strip()
    head = _canonical_overview_head(body)
    body = _normalize_persian_text(body)
    # اگر حذف جمله‌های قالب همه‌چیز را برد، متن اصلی مدل حفظ شود
    if not body.strip():
        body = re.sub(r"\s{2,}", " ", _normalize_persian_text(model_overview or "").strip())
        if body.startswith("امروز") or "بازار ایران" in body[:80]:
            body = ""
    joined = f"{head} {body}".strip() if body else head
    return re.sub(r"\s{2,}", " ", joined)


def _normalize_persian_text(text):
    """اضافه‌کردن نیم‌فاصله (U+200C) در جای درست به متنی که مدل بدون آن نوشته.

    الگوهای اصلاح‌شونده:
    ۱) جمع‌ها: «ها»، «های»، «هایی»، «هایش»، «هایشان»، «هایمان»
    ۲) صفت‌های «ه + ای» (منطقه‌ای، خانه‌ای، ...)
    ۳) پسوندهای مرکب‌ساز چسبیده یا بافاصله: نشان‌دهنده، ادامه‌دار، ارزش‌گذار
    ۴) فعل‌های مضارع: میشود، میکند، مییابد، میرود، میتواند، خواهد شد
    ۵) تفضیلی/برترین: عمیقتر، قویترین
    ۶) ترکیب‌های خاص: چشمانداز، تنشزا
    ۷) ترکیب‌های صریح: ریسکگریزی، آلتکوین ها، کوتاهمدت، شاخصساز
    استثنا: تنها، تنهایی، منهای، میرداماد هرگز جدا نمی‌شوند.
    هیچ کاراکتر دیگری را دست نمی‌زند و به متون بدون مشکل آسیبی نمی‌زند.
    """
    if not text:
        return text
    # گام صفر: یکسان‌سازی حروف عربی/کشیدگی/ارقام پیش از هر پردازش دیگر
    # detach sentence punctuation so ZWNJ fixer sees a clean word token
    text = re.sub(r"(?<=[^\s\d\u06f0-\u06f9])([\u06d4.\u060c!?\u061b])", r" \1", text)
    text = _normalize_chars(text)
    toks = text.split()
    out = []
    i = 0
    n = len(toks)
    while i < n:
        t = toks[i]
        stub = toks[i + 1] if i + 1 < n else None
        merged = False
        if stub:
            suffix = None
            stub_lead, stub_core, stub_punct = _split_punct(stub)
            # ترکیب‌های صریح (_SPACED_JOIN/_SPACED_JOIN_3) اول چک می‌شوند تا
            # قانون‌های عمومی (جمع/پسوند) روی آن‌ها اعمال نشود
            if not stub_lead and (t, stub_core) in _SPACED_JOIN:
                out.append(_SPACED_JOIN[(t, stub_core)] + stub_punct)
                i += 2
                continue
            nxt = toks[i + 2] if i + 2 < n else None
            if nxt is not None and not stub_lead and not stub_punct:
                _n_lead, nxt_core, nxt_punct = _split_punct(nxt)
                if not _n_lead and (t, stub_core, nxt_core) in _SPACED_JOIN_3:
                    out.append(_SPACED_JOIN_3[(t, stub_core, nxt_core)] + nxt_punct)
                    i += 3
                    continue
            # «می کند» → میکند (فعل مضارع با فاصله)
            if (t == "می" and len(stub_core) >= 3 and _persian_letters(stub_core)
                    and not stub_core.startswith(_MI_NO_VERB)
                    and stub_core.endswith(_MI_ALLOWED_END)):
                suffix = stub_core
            elif (stub_core in _CMP_SUFFIXES and len(t) >= 2 and _persian_letters(t)
                    and t not in _NO_JOIN_STEMS and not t.endswith(("ها", "های", "هایی"))):
                suffix = stub_core
            elif (stub_core == "دار" and len(t) >= 3 and _persian_letters(t)
                    and t[-1] in "هت" and t not in _NO_JOIN_STEMS):
                suffix = stub_core
            elif (stub_core in _PLURAL_SUFFIXES and len(t) >= 2 and _persian_letters(t)
                    and t not in _NO_JOIN_STEMS and t not in _NO_HA_PLURAL
                    and not any(t.endswith(s) for s in _PLURAL_SUFFIXES)):
                suffix = stub_core
            # «چشم انداز» → چشمانداز
            elif (t in _COMPOUND_SPLIT and stub_core
                    and stub_core.startswith(_COMPOUND_SPLIT[t])):
                suffix = stub_core
            # «عمیق تر»/«عمیق ترین» → عمیق‌تر / عمیق‌ترین
            elif (stub_core in ("تر", "ترین") and len(t) >= 3 and _persian_letters(t)
                    and t not in _NO_JOIN_STEMS
                    and (t + stub_core) not in _TER_NO_SPLIT
                    and not t.endswith(("ها", "های", "هایی"))):
                suffix = stub_core
            if suffix:
                out.append(_fix_word_zwnj(t) + _ZWNJ + suffix + stub_punct)
                i += 2
                merged = True
        if not merged:
            out.append(_fix_word_zwnj(t))
            i += 1
    return re.sub(r"\s+([\u06d4.\u060c!?\u061b])", r"\1", " ".join(out))


def _default_chat_headers(api_key):
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "BazarBan/1.0",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


# ─────────── فالبک پویا: هر مدل سالمِ OpenRouter ───────────

# کاتالوگ مدل‌های رایگان OpenRouter از خودِ OmniRoute استخراج می‌شود و در
# `openrouter_free_models.json` ذخیره می‌گردد (۱۵ مدل فعلی). چون مدل‌های
# `:free` ناپایدارند (ظرفیت مشترک و دائماً تغییر می‌کنند)، هیچ‌بار نباید به
# چند مدل ثابت تکیه کرد: هر اجرا فهرست را می‌چرخاند تا مدلی که قبلاً جواب
# داده اول امتحان شود و بقیه به‌ترتیب بعد می‌آیند.
_FALLBACK_STATE_FILE = os.path.join(DATA_DIR, "omniroute_fallback.json")
_PROVIDER_MODELS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "provider_models.json")


def _load_fallback_state():
    try:
        with open(_FALLBACK_STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {"healthy": [], "avoid_until": {}}


def _save_fallback_state(state):
    try:
        with open(_FALLBACK_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
    except Exception:
        pass


def _provider_models():
    """همهٔ مدل‌های providerهای فعال با پیشوند کامل.

    `provider_models.json` از جدول `model_capabilities` خودِ OmniRoute ساخته
    می‌شود (نه دستی)، پس provider جدیدی که مدیر اضافه کند خودکار پوشش داده
    می‌شود. ترتیب: مدل‌های سبک/رایگان هر provider اول (سریع‌تر و پایدارتر).
    """
    try:
        with open(_PROVIDER_MODELS_FILE, "r", encoding="utf-8") as f:
            catalog = json.load(f)
        if isinstance(catalog, dict):
            out = []
            for prov, ids in catalog.items():
                if ids:
                    out.extend("%s/%s" % (prov, m) for m in ids)
            return out
    except Exception:
        pass
    return []


def _learned_models():
    """مدل‌هایی که در اجراهای قبلی واقعاً جواب داده‌اند."""
    import time as _time
    state = _load_fallback_state()
    avoid = set(_avoiding(_time.time()))
    return [m for m in (state.get("healthy") or []) if m not in avoid]


def _avoiding(now_ts):
    """مدل‌هایی که در ۲۰ دقیقهٔ اخیر خطا داده‌اند."""
    state = _load_fallback_state()
    avoid = state.get("avoid_until") or {}
    return [m for m, t in avoid.items() if float(t or 0) > now_ts]


# مدت «کنار گذاشتن» هر مدل بر پایهٔ نوع خطا. خطای گذرا (قطعی/تایم‌اوت) زود بخشیده
# می‌شود، ولی خطای سهمیه/دسترسی مدت‌ها طول می‌کشد و تلاش دوباره فقط لاگ خطا را
# زیاد می‌کند. پیش‌تر همهٔ خطاها فقط ۲۰ دقیقه کنار گذاشته می‌شدند و چون
# به‌روزرسان هر ۳۰ دقیقه اجرا می‌شود، هر بار کل مدل‌های سهمیه‌تمام دوباره
# امتحان می‌شدند (سیل خطاهای ۴۰۲).
_AVOID_FOR_HTTP = {
    402: 6 * 3600,    # سهمیه/اعتبار تمام‌شده — بازگشت کوتاه‌مدت بی‌معنی است
    401: 4 * 3600,    # احراز هویت نامعتبر (هشدار پنل اطلاع می‌دهد؛ قفل کوتاه‌تر)
    403: 4 * 3600,    # دسترسی ممنوع
    404: 4 * 3600,   # مدل وجود ندارد/حذف شده
    429: 10 * 60,     # محدودیت نرخ — موقت
    400: 30 * 60,     # درخواست نامعتبر
}
_AVOID_DEFAULT = 5 * 60   # خطای گذرا (قطعی/تایم‌اوت/۴۹۹)
_MODEL_CHAIN_LIMIT = 20   # سقف تعداد مدل در هر اجرا تا خطا و زمان محدود بماند


def _build_model_chain():
    """زنجیرهٔ مدل‌ها بر اساس همهٔ providerهای فعال.

    ترتیب:
      ۱) مدل‌های خواسته‌شدهٔ مدیر (مثلاً دیپ‌سیک) — ولی اگر همان‌ها اخیراً خطا
         داده باشند کنار گذاشته می‌شوند تا هر اجرا اول به یک مدل مرده نخورد.
      ۲) مدل‌هایی که در اجراهای قبلی واقعاً جواب داده‌اند (چرخش خودکار)
      ۳) بقیهٔ مدل‌های همهٔ providerهای کاتالوگ
    طول زنجیره به [_MODEL_CHAIN_LIMIT] محدود می‌شود.
    """
    import time as _time
    now_ts = _time.time()
    avoid = set(_avoiding(now_ts))

    def _prov(model):
        return (model or "").split("/", 1)[0]

    # ۱) مدل‌های خواسته‌شدهٔ مدیر (در صورت معتبر بودن) با حذف providerهای ممنوع
    primary_raw = list(OMNIROUTE_MODELS) if OMNIROUTE_MODELS else [OMNIROUTE_MODEL]
    primary = [m for m in primary_raw
               if m not in avoid and _prov(m) not in OMNIROUTE_EXCLUDE_PROVIDERS]

    # ۲) مدل‌های سالمِ اخیر
    healthy = [m for m in _learned_models()
               if _prov(m) not in OMNIROUTE_EXCLUDE_PROVIDERS]

    # ۳) بقیهٔ مدل‌های همهٔ providerهای فعال (به‌جز providerهای ممنوع)
    skipped = set(healthy) | set(primary_raw)
    rest = [m for m in _provider_models()
            if m not in skipped and m not in avoid
            and _prov(m) not in OMNIROUTE_EXCLUDE_PROVIDERS]

    chain = []
    seen = set()
    for m in primary + healthy + rest:
        if m not in seen:
            seen.add(m)
            chain.append(m)
    return chain[:_MODEL_CHAIN_LIMIT]


def _mark_model_result(model, ok, http_code=None, error_text=None):
    state = _load_fallback_state()
    healthy = [m for m in state.get("healthy") or [] if m != model]
    avoid = dict(state.get("avoid_until") or {})
    last_error = dict(state.get("last_error") or {})
    import time as _time
    now_ts = _time.time()
    if ok:
        # مدل سالم: بالای فهرست سالم‌ها، از کنارگذاشته‌ها و خطاها پاک شود
        avoid.pop(model, None)
        last_error.pop(model, None)
        state["healthy"] = [model] + healthy[:9]
    else:
        # مدت کنار گذاشتن بر پایهٔ نوع خطا (۴۰۲ ⇒ ساعت‌ها، تایم‌اوت ⇒ دقیقه‌ها)
        dur = _AVOID_FOR_HTTP.get(http_code, _AVOID_DEFAULT)
        avoid[model] = now_ts + dur
        # جزئیات آخرین خطا برای نمایش هشدار در پنل (مثلاً مرگِ مدل اصلی/کیرو)
        last_error[model] = {
            "code": http_code,
            "error": (str(error_text) if error_text else "")[:200],
            "at": now_ts,
        }
        state["healthy"] = healthy
    state["avoid_until"] = {k: v for k, v in avoid.items() if v > now_ts}
    state["last_error"] = last_error
    _save_fallback_state(state)


def call_omniroute(prompt):
    if not OMNIROUTE_ENABLED:
        return None
    url = f"{OMNIROUTE_API_BASE}/v1/chat/completions"
    models = _build_model_chain()
    attempts = [
        {"max_tokens": 16384},
        {},
    ]
    last_error = None
    for model in models:
        for extra in attempts:
            body = json.dumps({
                "model": model,
                "messages": [
                    {"role": "system", "content": "تو یک تحلیلگر حرفه‌ای بازارهای مالی ایران و جهان هستی. فقط JSON برگردان."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.5,
                **extra,
            }).encode("utf-8")
            try:
                req = urllib.request.Request(url, data=body, headers=_default_chat_headers(OMNIROUTE_API_KEY))
                with urllib.request.urlopen(req, timeout=180) as r:
                    resp = json.loads(r.read().decode("utf-8"))
                _msg = (resp.get("choices") or [{}])[0].get("message") or {}
                text = (_msg.get("content") or _msg.get("reasoning") or "").strip()
                if text:
                    _mark_model_result(model, True)
                    return _parse_json_response(text)
            except Exception as e:
                code = getattr(e, "code", None)
                last_error = e
                logging.warning("OmniRoute model=%s attempt=%s failed: %s", model, extra, e)
                _mark_model_result(model, False, code, str(e))
                # فقط خطای ۴۰۰ (درخواست نامعتبر) ممکن است با تنظیم دیگر درست
                # شود؛ برای سهمیه/احراز هویت/تایم‌اوت، دوباره‌زدن بی‌فایده است.
                if code != 400:
                    break
    logging.error("OmniRoute gave up after models=%s: %s", models, last_error)
    return None


def save_to_db(overview, analysis_items, now_str):
    def write(conn):
        c = conn.cursor()
        c.execute("DELETE FROM smart_analysis")

        if overview:
            c.execute("""
                INSERT INTO smart_analysis (type, asset, title, reasonsJson, prediction, confidence, updatedAt, sentimentScore, sentimentLabel, positionJson)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (
                "OVERVIEW",
                "چشم‌انداز کلان بازار",
                "چشم‌انداز کلان",
                json.dumps([], ensure_ascii=False),
                _normalize_persian_text(overview),
                100,
                now_str,
                0.0,
                "",
                "{}",
            ))

        for sig in analysis_items:
            reasons = sig.get("reasons", [])
            if isinstance(reasons, list):
                reasons = [strip_signal_leaks(r) for r in reasons]
                reasons = [_normalize_persian_text(r) for r in reasons if r]
            else:
                reasons = strip_signal_leaks(str(reasons))
            c.execute("""
                INSERT INTO smart_analysis (type, asset, title, reasonsJson, prediction, confidence, updatedAt, sentimentScore, sentimentLabel, positionJson)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (
                sig.get("type", "NEUTRAL"),
                sig.get("asset", ""),
                strip_signal_leaks(sig.get("title", "")),
                json.dumps(reasons, ensure_ascii=False),
                strip_signal_leaks(sig.get("prediction", "")),
                sig.get("confidence", 50),
                now_str,
                sig.get("sentiment_score", 0.0),
                sig.get("sentiment_label", "neutral"),
                json.dumps(sig.get("position", {}), ensure_ascii=False),
            ))

    update_section("smart_analysis", write)


# ─────────── تضمین پوشش دارایی‌های اصلی ───────────

# نام استاندارد ۱۰ دارایی اصلی. مدل گاهی نام را کمی جابه‌جا می‌نویسد
# («نفت خام (WTI)» یا «بیتکوین»)، پس نام هر آیتم به این فهرست نگاشت می‌شود.
CANONICAL_ASSETS = [
    "طلای ۱۸ عیار",
    "سکه بهار آزادی",
    "دلار به تومان",
    "تتر به تومان",
    "نفت خام (WTI)",
    "نفت برنت (Brent)",
    "انس طلا",
    "بیت‌کوین",
    "اتریوم",
    "بورس تهران",
]

_ASSET_NORMALIZE = str.maketrans({
    "\u200c": "", "(": "", ")": "", "‌": "", "\u200e": "", "\u200f": "",
    # ارقام فارسی و عربی ⇒ ASCII تا «طلای ۱٨ عیار» با «طلای ۱۸ عیار» یکی شود
    "\u06f0": "0", "\u06f1": "1", "\u06f2": "2", "\u06f3": "3", "\u06f4": "4",
    "\u06f5": "5", "\u06f6": "6", "\u06f7": "7", "\u06f8": "8", "\u06f9": "9",
    "\u0660": "0", "\u0661": "1", "\u0662": "2", "\u0663": "3", "\u0664": "4",
    "\u0665": "5", "\u0666": "6", "\u0667": "7", "\u0668": "8", "\u0669": "9",
    "ي": "ی", "ك": "ک",
})


def _asset_key(name):
    """کلید مقایسهٔ نام دارایی: حذف نیم‌فاصله/پرانتز، یکسان‌سازی ارقام و ي/ک."""
    text = str(name or "").translate(_ASSET_NORMALIZE)
    text = text.replace(" ", "").replace("-", "").replace("_", "")
    return text.lower()


_CANONICAL_BY_KEY = {}
for _canon in CANONICAL_ASSETS:
    _CANONICAL_BY_KEY[_asset_key(_canon)] = _canon
# نام‌های رایج جایگزین
_CANONICAL_BY_KEY[_asset_key("بیتکوین")] = "بیت‌کوین"
_CANONICAL_BY_KEY[_asset_key("نفت خام WTI")] = "نفت خام (WTI)"
_CANONICAL_BY_KEY[_asset_key("نفت خام")] = "نفت خام (WTI)"
_CANONICAL_BY_KEY[_asset_key("برنت")] = "نفت برنت (Brent)"
_CANONICAL_BY_KEY[_asset_key("نفت برنت")] = "نفت برنت (Brent)"
_CANONICAL_BY_KEY[_asset_key("بورس")] = "بورس تهران"
_CANONICAL_BY_KEY[_asset_key("شاخص بورس تهران")] = "بورس تهران"

# مترادف‌های رایج مدل → نام استاندارد (تا داراییِ اصلی تکراری نشود؛ مثلاً
# «یو اس دی کوین (ایران)» که همان «تتر به تومان» است)
for _alias, _canon in (
    ("تتر", "تتر به تومان"),
    ("usdt", "تتر به تومان"),
    ("یواس‌دیکوین", "تتر به تومان"),
    ("یو اس دی کوین", "تتر به تومان"),
    ("یواسدیکوین", "تتر به تومان"),
    ("استیبل‌کوین", "تتر به تومان"),
    ("دلار", "دلار به تومان"),
    ("دلار آمریکا", "دلار به تومان"),
    ("بیت‌کوین", "بیت‌کوین"),
    ("بیت کوین", "بیت‌کوین"),
    ("اتر", "اتریوم"),
    ("اتریوم", "اتریوم"),
    ("ویتی سی", "نفت خام (WTI)"),
    ("wti", "نفت خام (WTI)"),
    ("برنت", "نفت برنت (Brent)"),
    ("سکه", "سکه بهار آزادی"),
    ("طلا", "طلای ۱۸ عیار"),
    ("شاخص", "بورس تهران"),
):
    _CANONICAL_BY_KEY[_asset_key(_alias)] = _canon


def _canonical_asset(name):
    """نام استاندارد دارایی، یا None اگر داراییِ اضافه (سولانا و ...) باشد."""
    key = _asset_key(name)
    if key in _CANONICAL_BY_KEY:
        return _CANONICAL_BY_KEY[key]
    # تطبیق تقریبی: کلیدِ نرمال‌شدهٔ دارایی در کلیدِ نرمال‌شدهٔ نام استاندارد
    # جا شود (مثل «یواسدیکوینایران» که همان «تتر به تومان» است).
    for norm_key, canon in _CANONICAL_BY_KEY.items():
        if norm_key and abs(len(norm_key) - len(key)) <= 6 and (norm_key in key or key in norm_key):
            return canon
    return None


def _ensure_main_assets(analysis, market_data):
    """تضمین اینکه هر ۱۰ دارایی اصلی همیشه یک آیتم تحلیل داشته باشد.

    خواستهٔ صریح کاربر: دارایی‌های اصلی **همیشه** تحلیل شوند؛ دارایی‌های اضافه
    مثل سولانا یا نیر اگر مدل اضافه کند می‌مانند ولی جای اصلی‌ها را نمی‌گیرند.
    """
    present = {}
    for item in analysis:
        canon = _canonical_asset(item.get("asset", ""))
        if canon:
            item["asset"] = canon
            present[canon] = True

    prices = market_data or {}
    added = []
    for canon in CANONICAL_ASSETS:
        if canon in present:
            continue
        md = None
        for val in prices.values():
            if isinstance(val, dict) and _canonical_asset(val.get("name", "")) == canon:
                md = val
                break
        if md is None:
            md = {}
            # no price data (e.g. Bourse Tehran) -> still emit an item
        has_data = bool(md)
        try:
            change = float(md.get("change", 0) or 0)
            price = md.get("price", 0)
            unit = md.get("unit", "")
        except Exception:
            change, price, unit = 0.0, 0, ""
        if has_data:
            sign = "افزایش" if change > 0 else ("کاهش" if change < 0 else "ثبات")
            title = f"{sign} {'+' if change > 0 else ''}{change:.2f}٪ در قیمت فعلی"
            reasons = [
                f"تغییر قیمت {change:+.2f}٪{((' در ' + str(unit)) if unit else '')}",
                f"قیمت فعلی {price:,.2f}",
            ]
            prediction = ("روند کوتاه‌مدت بر پایهٔ رفتار فعلی قیمت، خنثی تا "
                          + ("صعودی" if change >= 0 else "نزولی") + " ارزیابی می‌شود.")
        else:
            # بدون دادهٔ قیمتی: متن عمومی و مخصوصِ همان دارایی (نه مخصوص بورس)
            title = f"وضعیت {canon} نیازمند دادهٔ لحظه‌ای بازار"
            reasons = [
                f"دادهٔ قیمت لحظه‌ای برای {canon} در این چرخه در دسترس نبود",
                "تحلیل بر پایهٔ روند کلی بازار و شرایط منطقه‌ای ارائه می‌شود",
            ]
            prediction = (f"بدون قیمت لحظه‌ای نمی‌توان جهت {canon} را با اطمینان "
                          "سنجید؛ روند بازار باید تا دریافت دادهٔ معتبر دنبال شود.")
        analysis.append({
            "type": (("BULLISH" if change > 0.3 else ("BEARISH" if change < -0.3 else "NEUTRAL"))
                     if has_data else "NEUTRAL"),
            "asset": canon,
            "title": title,
            "reasons": reasons,
            "prediction": prediction,
            "confidence": 55,
            "sentiment_score": 0.0,
            "sentiment_label": "neutral",
            "position": {},
        })
        added.append(canon)

    # دارایی‌های اصلی همیشه اول بیایند، اضافه‌ها بعد از آن
    def _rank(item):
        canon = _canonical_asset(item.get("asset", ""))
        try:
            return (0, CANONICAL_ASSETS.index(canon)) if canon else (1, 0)
        except ValueError:
            return (1, 0)

    analysis.sort(key=_rank)
    return added


SIGNAL_LOCK_FILE = "/tmp/bazarban_signal.lock"
SMART_LOCK_FILE = "/tmp/bazarban_smart.lock"
SIGNAL_PRIORITY_FILE = "/tmp/bazarban_signal.priority"


def _signal_busy(stale=600):
    """True اگر تحلیل سیگنال در حال اجراست یا در انتظار اجراست (اولویت دارد)."""
    if os.path.exists(SIGNAL_PRIORITY_FILE):
        return True
    if os.path.exists(SIGNAL_LOCK_FILE):
        try:
            if time.time() - os.path.getmtime(SIGNAL_LOCK_FILE) > stale:
                return False
        except OSError:
            return False
        return True
    return False


def _wait_for_signal_lock(max_wait=180, poll=5):
    """منتظر آزاد شدن تحلیل سیگنال می‌ماند تا OmniRoute هم‌زمان با آن اجرا نشود."""
    started = time.time()
    while time.time() - started < max_wait:
        if not _signal_busy():
            return True
        logging.info("signal analysis pending/running, waiting %ds before OmniRoute", poll)
        time.sleep(poll)
    logging.warning("signal still busy after %ds, proceeding anyway", max_wait)
    return False


def main():
    price_names = ["طلای ۱۸ عیار", "سکه بهار آزادی", "دلار به تومان", "تتر به تومان", "نفت خام WTI", "نفت برنت Brent", "انس طلا", "بیت‌کوین", "اتریوم", "بورس تهران"]

    try:
        market_data = collect_market_data()
        if not market_data:
            logging.warning("no market data available")
            return

        snapshots = load_snapshots()
        digest_text = daily_digest(snapshots, hours=24)

        news_list = fetch_daily_news()
        news_text = "\n".join(f"- {t}" for t in news_list)
        logging.info("daily news fetched: %d titles", len(news_list))

        # ── هشدار رویدادی: فقط با تغییر معنادار، خبر مهم، یا گذشت ۶۰ دقیقه ──
        state = load_json(STATE_FILE)
        age_min = _snapshot_age_min(snapshots)
        material, change_note = _material_change(snapshots, market_data)
        hot, hot_titles = _news_trigger(news_list, state)
        force = "--force" in sys.argv
        if not force and not material and not hot and age_min < SMART_MAX_SILENCE_MIN:
            logging.info("skip smart update: no material change (%s), age=%.0f min",
                         change_note, age_min)
            prev = snapshots[-1] if snapshots else None
            if prev and prev.get("analysis"):
                # محتوا همان تحلیل قبلی است، فقط زمان بررسی تازه می‌شود تا
                # هشدار «به‌روز نیست» بی‌دلیل روی بازار آرام ظاهر نشود.
                save_to_db(prev.get("overview", ""), prev["analysis"],
                           datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
            save_json(STATE_FILE, {"news": news_list[-200:]})
            return
        if hot:
            logging.info("smart update triggered by news: %s", hot_titles[:3])
        elif material:
            logging.info("smart update triggered by price change: %s", change_note)

        sentiment_data = score_sentiment(news_list)
        position_data = {}
        for asset_name in price_names:
            position_data[asset_name] = calc_position_suggestion(
                asset_name, market_data,
                sentiment_data.get("assets", {}).get(asset_name, {}).get("score", 0.0)
            )
        logging.info("sentiment computed: %s overall for %d assets",
                     sentiment_data.get("overall_label", "neutral"), len(position_data))

        prompt = build_prompt(market_data, "", news_text, sentiment_data,
                              position_data, digest_text=digest_text)
        _wait_for_signal_lock()
        try:
            with open(SMART_LOCK_FILE, "w") as _slf:
                _slf.write(str(int(time.time())))
        except Exception:
            pass
        try:
            result = call_omniroute(prompt)
        finally:
            try:
                os.remove(SMART_LOCK_FILE)
            except Exception:
                pass

        if not result:
            logging.error("OmniRoute returned no response")
            return

        overview = _enforce_overview_template(result.get("overview", ""))
        analysis = result.get("analysis", [])

        if not analysis:
            logging.error("OmniRoute returned no analysis items")
            return

        main_count = sum(1 for a in analysis
                         if _canonical_asset(a.get("asset", "")) in CANONICAL_ASSETS)
        if main_count != len(CANONICAL_ASSETS):
            logging.warning("only %d/%d main assets returned, retrying once",
                            main_count, len(CANONICAL_ASSETS))
            _wait_for_signal_lock()
            try:
                with open(SMART_LOCK_FILE, "w") as _slf:
                    _slf.write(str(int(time.time())))
            except Exception:
                pass
            try:
                retry = call_omniroute(prompt)
            finally:
                try:
                    os.remove(SMART_LOCK_FILE)
                except Exception:
                    pass
            if retry and retry.get("analysis"):
                retry_main = sum(1 for a in retry["analysis"]
                                 if _canonical_asset(a.get("asset", "")) in CANONICAL_ASSETS)
                if retry_main > main_count:
                    logging.info("retry improved coverage: %d -> %d", main_count, retry_main)
                    overview = _enforce_overview_template(retry.get("overview", ""))
                    analysis = retry["analysis"]
                else:
                    logging.info("retry not better (%d), keeping original", retry_main)
            else:
                logging.warning("retry returned nothing usable")

        added_assets = _ensure_main_assets(analysis, market_data)
        if added_assets:
            logging.info("main assets backfilled by updater: %s", added_assets)

        for item in analysis:
            asset_name = item.get("asset", "")
            if "sentiment_score" not in item:
                item["sentiment_score"] = sentiment_data.get("assets", {}).get(asset_name, {}).get("score", 0.0)
                item["sentiment_label"] = sentiment_data.get("assets", {}).get(asset_name, {}).get("label", "neutral")
            # پیشنهاد سیگنال حذف شد ⇒ position همیشه خالی
            item["position"] = {}

        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        save_to_db(overview, analysis, now_str)
        save_snapshot(overview, analysis, market_data, now_str, sentiment_data, position_data)
        save_json(STATE_FILE, {"news": news_list[-200:]})
        logging.info("smart analysis updated (%d items + overview, %d snapshots)", len(analysis), len(snapshots) + 1)

    except Exception as e:
        logging.exception("smart update failed: %s", e)


if __name__ == "__main__":
    main()
