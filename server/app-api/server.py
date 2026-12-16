#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
بازاربان — سرور یکپارچه
========================
پورت 9000 — سرور واحد برای همه سرویس‌ها.

اندپوینت‌ها:
    GET  /prices              → قیمت‌های بازار ایران (tgju)
    GET  /crypto              → ارزهای دیجیتال (Binance/CoinGecko)
    GET  /forex               → فارکس
    GET  /prices/crypto       → قیمت تومانی کریپتو (صرافیهای ایرانی)
    GET  /signals             → سیگنال‌های ذخیره‌شده
    GET  /signals/crypto      → سیگنال‌های لحظه‌ای کریپتو (VIP)
    GET  /signals/forex       → سیگنال‌های لحظه‌ای فارکس (VIP)
    GET  /signals/tehran      → سیگنال‌های بازار تهران (VIP)
    GET  /signals/smart       → تحلیل هوشمند (OmniRoute)
    GET  /signals/history     → تاریخچه سیگنال‌ها
    GET  /vip_status          → وضعیت VIP + توکن امضا شده
    GET  /vip_verify          → بازبینی توکن VIP (ضد مود)
    POST /activate            → فعال‌سازی کد VIP
    GET  /download/db         → دانلود فایل SQLite
    GET  /health              → سلامت سرور
    GET  /version             → نسخه سرور
"""
# محدودسازی نخ‌های کتابخانه‌های برداری: سرور تک‌هسته‌ای است و xray اولویت دارد
import os as _os
_os.environ.setdefault("OMP_NUM_THREADS", "1")
_os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
_os.environ.setdefault("MKL_NUM_THREADS", "1")
import json
import os
import sys
import gzip
import time
import hmac
import hashlib
import threading
import sqlite3
import socket
import urllib.request
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from urllib.error import HTTPError

PORT = 9000
DATA_DIR = os.path.dirname(os.path.abspath(__file__))
VIP_DATA_DIR = os.environ.get("VIP_DATA_DIR", "/opt/bazarbanai/vip-api")
DB_DIR = "/opt/bazarbanai/data"
# مسیر DB قابل جایگزینی با BAZARBAN_DB (هماهنگ با learning و panel) تا تست و
# بکاپ روی کپی دیتابیس ممکن باشد؛ نبود متغیر = رفتار تولیدی دست‌نخورده
DB_PATH = os.environ.get("BAZARBAN_DB") or os.path.join(DB_DIR, "bazarban.db")
CLIENT_DB_PATH = os.path.join(DB_DIR, "bazarban_client.db")
# جدول سنگین بورس جداست: با هر سینک اپ دانلود نمی‌شود و فقط هنگام باز کردن
# صفحهٔ بورس (یا اگر داده کهنه بود) از این فایل سبک گرفته می‌شود.
STOCK_DB_PATH = os.path.join(DB_DIR, "bazarban_stock.db")
VIP_SECRET = os.environ.get("VIP_SECRET", "bazarban-vip-secret-2026-k6x9m2p")

FILE = "/opt/bazarbanai/app-api/market.json"
CRYPTO_FILE = "/opt/bazarbanai/app-api/crypto.json"
FOREX_FILE = "/opt/bazarbanai/app-api/forex.json"
CRYPTO_MARKET_FILE = "/opt/bazarbanai/app-api/crypto_market.json"
SIGNAL_FILE = "/opt/bazarbanai/app-api/signals.json"
HISTORY_FILE = "/opt/bazarbanai/app-api/signals_history.json"

VIP_CODES_FILE = os.path.join(VIP_DATA_DIR, "vip_codes.json")
VIP_USED_FILE = os.path.join(VIP_DATA_DIR, "used_vip_codes.json")
VIP_PLANS_FILE = os.path.join(VIP_DATA_DIR, "plans.json")
VIP_PENDING_FILE = os.path.join(VIP_DATA_DIR, "pending_codes.json")

# راز مشترک ربات برای تأیید/رد (هدر Authorization: Bearer <BOT_API_SECRET>)
BOT_API_SECRET = os.environ.get("BOT_API_SECRET", "bazarban-bot-secret-2026")

# اعلان تلگرام به ادمین — از سرور مستقیم ارسال می‌شود
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "8645951671:AAE4SW_Q2RNJgLNsA_ZR1ZLR_WK9DRBUATY")
VIP_ADMIN_IDS = [int(x) for x in os.environ.get("VIP_ADMIN_IDS", "229896561").split(",") if x.strip().isdigit()]

DEFAULT_DAYS = 30
DAY_SECONDS = 86400
VIP_LOCK = threading.RLock()

from model_chain import DEFAULT_MODEL_CHAIN
import learning
import auth_otp
import lbank_source

OMNIROUTE_API_BASE = os.environ.get("OMNIROUTE_API_BASE", "http://127.0.0.1:20128").strip().rstrip("/")
OMNIROUTE_MODEL = os.environ.get("OMNIROUTE_MODEL", "kiro/deepseek-3.2").strip()
OMNIROUTE_API_KEY = os.environ.get("OMNIROUTE_API_KEY", "").strip()
OMNIROUTE_ENABLED = os.environ.get("OMNIROUTE_ENABLED", "1").strip() not in ("", "0", "false", "False", "no")
OMNIROUTE_MODELS = [m.strip() for m in os.environ.get("OMNIROUTE_MODELS", DEFAULT_MODEL_CHAIN).split(",") if m.strip()]
SMART_CACHE_SECONDS = 1800
_smart_cache = {"ts": 0, "data": None}

CACHE_SECONDS = 900
SIGNAL_CACHE_SECONDS = 30
DATA_CACHE_SECONDS = 900
KLINE_CACHE_SECONDS = 300                     # کش نمودار فارکس: هر ۵ دقیقه
_forex_kline_cache = {}                       # (symbol, interval) → {"ts": t, "rows": [...]}
USER_AGENT = "Mozilla/5.0 (Linux; Android 10) BazarBan/1.0"
HTTP_TIMEOUT = 20

BINANCE_BASES = [
    "https://data-api.binance.vision",
    "https://api.binance.com",
    "https://api.binance.us",
]
COINGECKO_API_KEY = os.environ.get("COINGECKO_API_KEY", "CG-SKgJ8BJzkjsVLPU8s7brvCNd")
COINGECKO_IDS = {
    "BTCUSDT": "bitcoin", "ETHUSDT": "ethereum", "SOLUSDT": "solana", "BNBUSDT": "binancecoin",
    "XRPUSDT": "ripple", "ADAUSDT": "cardano", "AVAXUSDT": "avalanche-2", "LINKUSDT": "chainlink",
    "DOTUSDT": "polkadot", "NEARUSDT": "near", "SUIUSDT": "sui", "APTUSDT": "aptos",
    "ARBUSDT": "arbitrum", "OPUSDT": "optimism", "POLUSDT": "polygon-ecosystem-token",
    "UNIUSDT": "uniswap", "AAVEUSDT": "aave", "LTCUSDT": "litecoin", "BCHUSDT": "bitcoin-cash",
    "ATOMUSDT": "cosmos", "FILUSDT": "filecoin", "INJUSDT": "injective",
    "RENDERUSDT": "render-token", "FETUSDT": "fetch-ai", "TIAUSDT": "celestia",
    "SEIUSDT": "sei-network", "SUSDT": "sonic-3", "DOGEUSDT": "dogecoin",
    "TONUSDT": "ton", "PAXGUSDT": "pax-gold",
}

COINS = [
    ("BTCUSDT", "بیتکوین"), ("ETHUSDT", "اتریوم"), ("SOLUSDT", "سولانا"),
    ("BNBUSDT", "بایننس کوین"), ("XRPUSDT", "ریپل"), ("ADAUSDT", "کاردانو"),
    ("AVAXUSDT", "آوالانچ"), ("LINKUSDT", "چینلینک"), ("DOTUSDT", "پولکادات"),
    ("NEARUSDT", "نیر پروتکل"), ("SUIUSDT", "سویی"), ("APTUSDT", "اپتوس"),
    ("ARBUSDT", "آربیتروم"), ("OPUSDT", "آپتیمیزم"), ("POLUSDT", "پالیگان"),
    ("UNIUSDT", "یونیسواپ"), ("AAVEUSDT", "آوی"), ("LTCUSDT", "لایتکوین"),
    ("BCHUSDT", "بیتکوین کش"), ("ATOMUSDT", "کازماس"), ("FILUSDT", "فایلکوین"),
    ("INJUSDT", "اینجکتیو"), ("RENDERUSDT", "رندر"), ("FETUSDT", "فچ"),
    ("TIAUSDT", "سلستیا"), ("SEIUSDT", "سی"), ("SUSDT", "اس"),
    ("DOGEUSDT", "دوجکوین"), ("TONUSDT", "تون"), ("PAXGUSDT", "پکس گلد"),
]
FOREX_BASE = "EUR"
FOREX_TO = "USD,GBP,JPY,CHF,CAD,AUD,NZD,TRY,CNY,INR,BRL,KRW,SGD,HKD,PLN"
FOREX_DAYS = 260
TWELVEDATA_API_KEY = os.environ.get("TWELVEDATA_API_KEY", "ba6af4151b5443909ae5e752da09fa3d")

FOREX_PAIRS = [
    ("EUR/USD", "یورو/دلار"), ("GBP/USD", "پوند/دلار"),
    ("USD/JPY", "دلار/ین"), ("USD/CHF", "دلار/فرانک"),
    ("USD/CAD", "دلار/دلار کانادا"), ("AUD/USD", "دلار استرالیا/دلار"),
    ("NZD/USD", "دلار نیوزیلند/دلار"), ("EUR/GBP", "یورو/پوند"),
    ("EUR/JPY", "یورو/ین"), ("GBP/JPY", "پوند/ین"),
    ("EUR/CHF", "یورو/فرانک"), ("USD/TRY", "دلار/لیر ترکیه"),
    ("USD/CNY", "دلار/یوان چین"), ("USD/INR", "دلار/روپیه هند"),
    ("USD/BRL", "دلار/رئال برزیل"), ("USD/KRW", "دلار/وون کره"),
    ("GC=F", "طلا/دلار"), ("XAG/USD", "نقره/دلار"),
]

DATA_LOCK = threading.Lock()
_crypto_candles = {"ts": 0, "data": {}}
_forex_data = {"ts": 0, "data": {}}
_signals_cache = {"crypto": {"ts": 0, "analysis_ts": 0, "signals": []}, "forex": {"ts": 0, "analysis_ts": 0, "signals": []}, "tehran": {"ts": 0, "analysis_ts": 0, "signals": []}}
_crypto_source = {"value": "none", "failures": {}}
_forex_source = {"value": None, "failures": {}}
_forex_last_error = None
# ─────────────────────── بازارهای مستقل سیگنال ───────────────────────
# کریپتو به دو بازار کاملاً مستقل شکسته شده است: «اسپات» و «فیوچرز».
# هر کدام سبد سرمایهٔ ۱۰۰٪ خودش، آستانهٔ امتیاز، وضعیت‌ها و سوابق مستقل دارند؛
# تحلیل اندیکاتورها مشترک است (یک بار محاسبه و برای هر دو بازار استفاده می‌شود).
# بازار «crypto» فقط نمای ادغامی هر دو برای سازگاری با اپ/پنل است.
MARKET_BUCKETS = ["crypto_spot", "crypto_futures", "forex", "tehran"]
MARKET_PARENT = {
    "crypto_spot": "crypto", "crypto_futures": "crypto",
    "forex": "forex", "tehran": "tehran",
}
MARKET_LABEL_FA = {
    "crypto": "ارز دیجیتال", "crypto_spot": "اسپات", "crypto_futures": "فیوچرز",
    "forex": "فارکس", "tehran": "بازار تهران",
}
CRYPTO_BUCKETS = ["crypto_spot", "crypto_futures"]

# سطل‌های فعال: فیوچرز کریپتو + فارکس + بازار تهران.
# (اسپات کریپتو همچنان غیرفعال است.)
SIGNAL_ALLOWED_BUCKETS = {"crypto_futures", "forex", "tehran"}
SIGNAL_ALLOWED_SYMBOLS = {
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
    "ADAUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT", "NEARUSDT",
    "SUIUSDT", "APTUSDT", "ARBUSDT", "OPUSDT", "POLUSDT",
    "UNIUSDT", "AAVEUSDT", "LTCUSDT", "BCHUSDT", "ATOMUSDT",
    "FILUSDT", "INJUSDT", "RENDERUSDT", "FETUSDT", "TIAUSDT",
    "SEIUSDT", "SUSDT", "DOGEUSDT", "TONUSDT", "PAXGUSDT",
}

def _parent_market(market):
    """بازار والد یک سطل: crypto_spot/crypto_futures → crypto."""
    return MARKET_PARENT.get(market, market)


def _is_crypto_market(market):
    return _parent_market(market) == "crypto"


def _bucket_for_market_type(market_type):
    """نگاشت سطرهای قدیمی DB (market='crypto') به سطل درست."""
    return "crypto_spot" if (market_type or "") == "spot" else "crypto_futures"


_emitted = {m: {} for m in MARKET_BUCKETS}
_active_signals = {m: {} for m in MARKET_BUCKETS}
_completed_signals = {m: [] for m in MARKET_BUCKETS}
_last_signal_by_symbol = {m: {} for m in MARKET_BUCKETS}
_last_side_emit = {m: {} for m in MARKET_BUCKETS}
# صف انتظار «پشت درب»: سیگنال‌هایی که سبدشان پر است و هنوز جا نگرفته‌اند.
# هر سطل (crypto_spot / crypto_futures / forex / tehran) صف مستقل دارد و
# سقف مجموع سبد هر سطل ۱۰۰٪ است. ترتیب انتخاب: بیشترین اطمینان.
_signal_queue = {m: {} for m in MARKET_BUCKETS}
_watchlist = {m: {} for m in MARKET_BUCKETS}
_promote_busy = threading.Event()
_queue_freeze = False        # هنگام ارتقا از صف، نامزدِ ناسازگار دوباره صف نشود
_restore_done = False          # تا قبل از پایان restore نباید ردیفی از DB پاک شود
_last_audit_ts = 0.0
_signal_id_counter = {m: 0 for m in MARKET_BUCKETS}
_signals_cache["crypto"] = {"ts": 0, "analysis_ts": 0, "signals": []}
for _b in MARKET_BUCKETS:
    _signals_cache[_b] = {"ts": 0, "analysis_ts": 0, "signals": []}

SIGNAL_RULES = {
    "crypto": {"min_price_change_pct": 3.0, "min_hours_between": 2},
    "crypto_spot": {"min_price_change_pct": 3.0, "min_hours_between": 2},
    "crypto_futures": {"min_price_change_pct": 3.0, "min_hours_between": 2},
    "forex": {"min_price_change_pct": 1.0, "min_hours_between": 1},
    "tehran": {"min_price_change_pct": 1.0, "min_hours_between": 2},
}
SIGNAL_WATCH_ENTRY_MAX_PCT = {
    "crypto": 1.5,
    "crypto_spot": 1.5,
    "crypto_futures": 1.5,
    "forex": 0.5,
    "tehran": 1.5,
}
SIGNAL_WATCH_MAX_MS = 2 * 3600 * 1000

SIGNAL_TIMEFRAMES = {
    "crypto": ["15m", "1h", "4h"],
    "crypto_spot": ["15m", "1h", "4h"],
    "crypto_futures": ["15m", "1h", "4h"],
    "forex": ["15m", "1h", "4h"],
    # تهران با تاریخچهٔ واقعی TGJU، هم ۱ساعته و هم ۴ساعته و روزانه معتبر است
    "tehran": ["1h", "4h", "1d"],
}
_crypto_tf_candles = {tf: {"ts": 0, "data": {}} for tf in SIGNAL_TIMEFRAMES["crypto"]}
_forex_tf_candles = {tf: {"ts": 0, "data": {}} for tf in SIGNAL_TIMEFRAMES["forex"]}
_tehran_tf_candles = {tf: {"ts": 0, "data": {}} for tf in SIGNAL_TIMEFRAMES["tehran"]}

# سه موتور استراتژی روی هر سه تایم‌فریم. wait_bars = سقف انتظار ورود،
# hold_bars = سقف نگه‌داری معامله و lookback = پنجرهٔ سقف/کف/فشردگی.
ENGINE_TF_PARAMS = {
    "15m": {"wait_bars": 8, "hold_bars": 32, "lookback": 28},
    "1h": {"wait_bars": 6, "hold_bars": 48, "lookback": 24},
    "4h": {"wait_bars": 4, "hold_bars": 24, "lookback": 18},
}
_TF_MS = {"1m": 60 * 1000, "5m": 5 * 60 * 1000,
          "15m": 15 * 60 * 1000, "30m": 30 * 60 * 1000,
          "1h": 60 * 60 * 1000, "4h": 4 * 60 * 60 * 1000,
          "1d": 24 * 60 * 60 * 1000}

# فارکس: پنجرهٔ انتظار ورود طولانی‌تر (۶ تا ۱۲ کندل) تا سفارش لیمیت ریتست
# پیش از رسیدن به انقضا فرصت پر شدن داشته باشد.
FOREX_WAIT_BARS = {"15m": 16, "1h": 12, "4h": 6}
# کف کیفیت موتورها برای عبور به دروازهٔ مدل (OmniRoute)
SIGNAL_MIN_ENGINE_QUALITY = 0.55
# ضریب نزدیک‌کردن نقطهٔ ورود لیمیت فارکس به قیمت لحظه‌ای
# (۰ = ریتست دقیق، ۱ = قیمت بازار)
SIGNAL_FOREX_ENTRY_FRAC = 0.35
# تلورانس تأیید کندل ۵ دقیقه‌ای کریپتو (سبک‌تر شدن ورود)
SIGNAL_CRYPTO_5M_TOL_PCT = 0.001
ENGINE_LABELS_FA = {
    "breakout_retest": "شکست-ریتست",
    "volume_absorption": "جذب حجم",
    "squeeze_order_block": "فشردگی-اردربلاک",
}

# تنظیمات جدید منطق سیگنال (از صدور تا مرحله تسویه):
SIGNAL_ENTRY_WINDOW_MS = 2 * 3600 * 1000         # پنجرهٔ اول ورود: ۲ ساعت از صدور
SIGNAL_REARM_WINDOW_MS = 2 * 3600 * 1000         # تمدیدهای بعدی: هر بار ۲ ساعت
SIGNAL_RETEST_COOLDOWN_MS = 15 * 60 * 1000       # کول‌داون ۱۵ دقیقه‌ای پس از صدور پیش از ورود
SIGNAL_CLUSTER_LOCK_MS = 30 * 60 * 1000          # قفل خوشه: حداکثر یک سیگنال هم‌جهت در ۳۰ دقیقه
SIGNAL_KILL_ZONE_START_MIN = 0                    # ۰۰:۰۰ UTC
SIGNAL_KILL_ZONE_END_MIN = 4 * 60 + 30            # ۰۴:۳۰ UTC
SIGNAL_PENDING_MAX_MS = 24 * 3600 * 1000         # سقف نهایی انتظار: ۲۴ ساعت از صدور ⇒ انقضای قطعی
SIGNAL_QUEUE_MAX_MS = 24 * 3600 * 1000           # اعتبار یک سیگنال در صف انتظار
SIGNAL_HARD_EXPIRY_MS = SIGNAL_PENDING_MAX_MS     # نگاشت به سقف ۲۴ ساعته (سازگاری ارجاع‌های قدیمی)
SIGNAL_DAY_MS = 24 * 3600 * 1000
# قانون زمان‌بندی جدید (۲۰۲۶-۱۰-۰۸، خواستهٔ صریح کاربر)
#  - تایمرِ «حد سود اول نزده» (اضطراری) از لحظهٔ ورود:
#      فیوچرز ارز دیجیتال و فارکس = ۱۰ روز | اسپات ارز دیجیتال و بازار تهران = ۱۵ روز
#  - تایمرِ «حد سود اول زده ولی حد سود دوم نزده» از لحظهٔ خوردن حد سود ۱:
#      فیوچرز ارز دیجیتال و فارکس = ۲۰ روز | اسپات ارز دیجیتال و بازار تهران = ۲۵ روز
SIGNAL_EMERGENCY_MS = 10 * SIGNAL_DAY_MS          # اضطراری: ۱۰ روز (فیوچرز/فارکس)
SIGNAL_EMERGENCY_MS_LONG = 15 * SIGNAL_DAY_MS     # اضطراری: ۱۵ روز (اسپات/تهران)
SIGNAL_AFTER_TP1_MS = 20 * SIGNAL_DAY_MS          # پس از حد سود ۱: ۲۰ روز (فیوچرز/فارکس)
SIGNAL_AFTER_TP1_MS_LONG = 25 * SIGNAL_DAY_MS     # پس از حد سود ۱: ۲۵ روز (اسپات/تهران)
SIGNAL_ACTIVE_PERIOD_MS = 30 * 24 * 3600 * 1000  # مهلت کامل: ۳۰ روز از لحظه فعال شدن (سازگاری ارجاع‌های قدیمی)
SIGNAL_CONFIDENCE_FLOOR = 60                     # ضریب اطمینان پایین‌تر از ۶۰ = شرایط صادر از دست رفته
SIGNAL_HISTORY_CLEANUP_MS = 24 * 3600 * 1000     # حذف سوابق PENDING بی‌ورود بعد از ۲۴ ساعت
SIGNAL_AUDIT_INTERVAL = 300                      # بازرسی یکپارچگی lifecycle هر ۵ دقیقه
SIGNAL_EMIT_INTERVAL = 300                      # تحلیل و صدور سیگنال هر ۵ دقیقه برای همهٔ سطل‌ها
SIGNAL_MAX_PER_CYCLE = 3                        # سقف سیگنال تازه در هر چرخه و هر بازار
MAX_SAME_SIDE_PER_BUCKET = 2                   # سقف موقعیت باز هم‌جهت در هر سطل (ریسک همبستگی)
SIGNAL_HISTORY_KEEP_MS = 90 * 86400 * 1000        # نگهداری ۹۰ روزه فقط برای سیگنالِ واردنشده؛ واردشده‌ها حذف نمی‌شوند
# کف امتیاز هنگام اجرای analyze؛ _analyze_multitf موقتاً ۲ می‌گذارد تا امتیاز
# خام هر تایم‌فریم را ببیند و بعد خودش آستانهٔ وابسته به روند را اعمال کند.
S_MIN_SCORE_OVERRIDE = [None]
# زمان روشن شدن سرور: آرشیو یکبارهٔ سیگنالهای سیستم قبلی فقط ردیفهای قدیمیتر
# از این لحظه را میبندد تا سیگنال تازه یا ردیف تستی بهاشتباه آرشیو نشود.
_SERVER_START_MS = int(time.time() * 1000)
_LIFECYCLE_LOG = os.environ.get("SIGNAL_LIFECYCLE_LOG", "1") not in ("0", "false", "no")

cache_data = None
cache_time = 0
crypto_cache = None
crypto_time = 0
forex_cache = None
forex_time = 0
crypto_market_cache = None
crypto_market_time = 0
signal_cache = None
signal_time = 0


# ─────────────────────── VIP ───────────────────────
# لایه ذخیره‌سازی: دیتابیس (bazarban.db) به‌جای فایل‌های JSON
# برای حفظ سازگاری با بقیه کد VIP، توابع زیر همان ساختار قبلی را
# (dict برای کدها، list برای used/pending) برمی‌گردانند.

def _vip_db():
    import sqlite3 as _sqlite3
    os.makedirs(DB_DIR, exist_ok=True)
    conn = _db_connect()
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.row_factory = _sqlite3.Row
    return conn


def _vip_load_used():
    try:
        conn = _vip_db()
        try:
            rows = conn.execute("SELECT * FROM vip_used").fetchall()
        finally:
            conn.close()
        return [dict(r) for r in rows]
    except Exception:
        return []


def _vip_save_used(used):
    """نوشتن کل لیست used در دیتابیس (جایگزینی کامل — اتمیک با تراکنش)."""
    conn = _vip_db()
    try:
        c = conn.cursor()
        c.execute("DELETE FROM vip_used")
        c.executemany(
            """INSERT OR REPLACE INTO vip_used
               (code, device_id, days, used_at, expires_at, source, ref,
                name, phone, deposit_card, tracking, reference)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            [
                (e.get("code", ""), e.get("device_id", ""), e.get("days", DEFAULT_DAYS),
                 e.get("used_at", ""), e.get("expires_at"),
                 e.get("source", "manual"), e.get("ref", ""),
                 e.get("name", ""), e.get("phone", ""),
                 e.get("deposit_card", ""), e.get("tracking", ""),
                 e.get("reference", ""))
                for e in used
            ],
        )
        conn.commit()
    finally:
        conn.close()


def _vip_load_pending():
    try:
        conn = _vip_db()
        try:
            rows = conn.execute("SELECT * FROM vip_pending").fetchall()
        finally:
            conn.close()
        return [dict(r) for r in rows]
    except Exception:
        return []


def _vip_save_pending(pending):
    conn = _vip_db()
    try:
        c = conn.cursor()
        c.execute("DELETE FROM vip_pending")
        c.executemany(
            """INSERT OR REPLACE INTO vip_pending
               (ref, code, device_id, plan, days, amount, status, deposit_id,
                name, phone, deposit_card, tracking, reference, created_at, confirmed_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [
                (e.get("ref", ""), e.get("code", ""), e.get("device_id", ""),
                 e.get("plan", ""), e.get("days", DEFAULT_DAYS), e.get("amount", 0),
                 e.get("status", "pending"), e.get("deposit_id", ""),
                 e.get("name", ""), e.get("phone", ""),
                 e.get("deposit_card", ""), e.get("tracking", ""),
                 e.get("reference", ""), e.get("created_at", ""),
                 e.get("confirmed_at"))
                for e in pending
            ],
        )
        conn.commit()
    finally:
        conn.close()


def _vip_load_codes():
    try:
        conn = _vip_db()
        try:
            rows = conn.execute("SELECT code, days FROM vip_codes").fetchall()
        finally:
            conn.close()
        return {str(r["code"]): {"days": int(r["days"] or DEFAULT_DAYS)} for r in rows}
    except Exception:
        return {}


def _vip_save_codes(codes):
    conn = _vip_db()
    try:
        c = conn.cursor()
        c.execute("DELETE FROM vip_codes")
        c.executemany(
            "INSERT OR REPLACE INTO vip_codes (code, days) VALUES (?, ?)",
            [(str(code), meta.get("days", DEFAULT_DAYS)) for code, meta in codes.items()],
        )
        conn.commit()
    finally:
        conn.close()


# مهاجرت یک‌باره از فایل‌های JSON قدیمی به دیتابیس (فقط اگر دیتابیس خالی باشد)
def _vip_migrate_from_json():
    try:
        conn = _vip_db()
        try:
            used_count = conn.execute("SELECT COUNT(*) AS n FROM vip_used").fetchone()["n"]
        finally:
            conn.close()
        if used_count > 0:
            return  # قبلاً مهاجرت شده
        # used
        used = []
        try:
            with open(VIP_USED_FILE, "r", encoding="utf-8") as f:
                used = json.load(f).get("used_codes", [])
        except (FileNotFoundError, json.JSONDecodeError, OSError, TypeError):
            used = []
        # pending
        pending = []
        try:
            with open(VIP_PENDING_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                pending = data if isinstance(data, list) else data.get("pending", [])
        except (FileNotFoundError, json.JSONDecodeError, OSError, TypeError):
            pending = []
        # codes
        codes = {}
        try:
            with open(VIP_CODES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f).get("codes", {})
            if isinstance(data, dict):
                codes = data
            elif isinstance(data, list):
                codes = {str(c): {"days": DEFAULT_DAYS} for c in data}
        except (FileNotFoundError, json.JSONDecodeError, OSError, TypeError):
            codes = {}
        with VIP_LOCK:
            if used:
                _vip_save_used([{
                    "code": e.get("code", ""), "device_id": e.get("device_id", ""),
                    "days": e.get("days", DEFAULT_DAYS), "used_at": e.get("used_at", ""),
                    "expires_at": e.get("expires_at"),
                    "source": e.get("source", "manual"), "ref": e.get("ref", ""),
                    "name": e.get("name", ""), "phone": e.get("phone", ""),
                    "deposit_card": e.get("deposit_card", ""),
                    "tracking": e.get("tracking", ""), "reference": e.get("reference", ""),
                } for e in used])
            if pending:
                _vip_save_pending(_migrate_pending_entries(pending))
            if codes:
                _vip_save_codes(codes)
        print("[VIP] مهاجرت از JSON به دیتابیس انجام شد")
    except Exception as e:
        print(f"[VIP] خطا در مهاجرت: {e}")


def _migrate_pending_entries(pending):
    out = []
    for e in pending:
        out.append({
            "ref": e.get("ref", ""), "code": e.get("code", ""),
            "device_id": e.get("device_id", ""), "plan": e.get("plan", ""),
            "days": e.get("days", DEFAULT_DAYS), "amount": e.get("amount", 0),
            "status": e.get("status", "pending"), "deposit_id": e.get("deposit_id", ""),
            "name": e.get("name", ""), "phone": e.get("phone", ""),
            "deposit_card": e.get("deposit_card", ""), "tracking": e.get("tracking", ""),
            "reference": e.get("reference", ""), "created_at": e.get("created_at", ""),
            "confirmed_at": e.get("confirmed_at"),
        })
    return out


def _vip_device_max_expiry(used, device_id):
    now = int(time.time())
    best = None
    for entry in used:
        if entry.get("device_id") != device_id:
            continue
        exp = entry.get("expires_at")
        if exp is None:
            return None
        try:
            exp = int(exp)
        except (TypeError, ValueError):
            return None
        if exp > now:
            best = max(best or 0, exp)
    return best


def _vip_find_entry(used, code):
    for entry in used:
        if entry.get("code") == code:
            return entry
    return None


def vip_activate(code, device_id):
    code = (code or "").strip()
    device_id = (device_id or "").strip()
    if not code.isdigit() or len(code) != 16:
        return {"success": False, "message": "کد نامعتبر است"}
    if not device_id:
        return {"success": False, "message": "شناسه دستگاه معتبر نیست"}
    with VIP_LOCK:
        codes = _vip_load_codes()
        used = _vip_load_used()
        now = int(time.time())
        if code in codes:
            days = codes[code].get("days", DEFAULT_DAYS)
            codes.pop(code)
            _vip_save_codes(codes)
            base = _vip_device_max_expiry(used, device_id) or now
            expires_at = base + days * DAY_SECONDS
            used.append({
                "code": code, "device_id": device_id, "days": days,
                "used_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "expires_at": expires_at,
            })
            _vip_save_used(used)
            return {"success": True, "message": "فعال‌سازی با موفقیت انجام شد", "expires_at": expires_at}
        entry = _vip_find_entry(used, code)
        if entry is not None:
            if entry.get("device_id") != device_id:
                return {"success": False, "message": "این کد قبلا توسط دستگاه دیگری استفاده شده است؛ جهت ورود مجدد با پشتیبانی در ارتباط باشید"}
            return {"success": True, "message": "فعال‌سازی با موفقیت انجام شد", "expires_at": entry.get("expires_at")}
        return {"success": False, "message": "کد معتبر نیست یا قبلاً استفاده شده است"}


def vip_get_status(device_id):
    device_id = (device_id or "").strip()
    if not device_id:
        return False, None
    used = _vip_load_used()
    now = int(time.time())
    best = None
    for entry in used:
        if entry.get("device_id") != device_id:
            continue
        exp = entry.get("expires_at")
        if exp is None:
            return True, None
        try:
            exp = int(exp)
        except (TypeError, ValueError):
            return True, None
        if exp > now:
            best = max(best or 0, exp)
    return best is not None, best


def vip_active_details(device_id):
    """آخرین رکورد فعال اشتراک دستگاه (با کد بازیابی/نام/تلفن) یا None"""
    device_id = (device_id or "").strip()
    if not device_id:
        return None
    used = _vip_load_used()
    now = int(time.time())
    best = None
    for entry in used:
        if entry.get("device_id") != device_id:
            continue
        exp = entry.get("expires_at")
        if exp is None:
            return entry
        try:
            exp = int(exp)
        except (TypeError, ValueError):
            return entry
        if exp > now and (best is None or exp > best.get("expires_at", 0)):
            best = entry
    return best


def is_vip_device(device_id):
    if not device_id:
        return False
    vip, _ = vip_get_status(device_id)
    return vip


# ─────────────────────── VIP Plans (دیتابیس) ───────────────────────

DEFAULT_PLANS = {
    "1m": {"days": 30, "amount": 490000, "label": "۱ ماهه"},
    "3m": {"days": 90, "amount": 990000, "label": "۳ ماهه"},
    "6m": {"days": 180, "amount": 1490000, "label": "۶ ماهه"},
    "12m": {"days": 360, "amount": 2490000, "label": "۱۲ ماهه"},
}


def _vip_load_plans_from_file():
    """خواندن پلن‌ها + کارت از plans.json قدیمی (فقط برای migrate اولیه)."""
    try:
        with open(VIP_PLANS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        card = data.get("card_number", "")
        holder = data.get("card_holder", "")
        plans = {}
        for key, meta in (data.get("plans") or {}).items():
            if isinstance(meta, dict):
                plans[str(key)] = {
                    "days": int(meta.get("days", DEFAULT_DAYS)),
                    "amount": int(meta.get("amount", 0)),
                    "label": meta.get("label", key),
                }
        return card, holder, plans
    except (FileNotFoundError, json.JSONDecodeError, OSError, TypeError, ValueError):
        return "", "", {}


def _vip_ensure_plans():
    """اگر vip_plans خالی است، از plans.json (و در نبود آن پیش‌فرض) دیتابیس را seed کن."""
    try:
        conn = _vip_db()
        try:
            count = conn.execute("SELECT COUNT(*) AS n FROM vip_plans").fetchone()["n"]
        finally:
            conn.close()
        if count > 0:
            return
        card, holder, plans = _vip_load_plans_from_file()
        if not plans:
            plans = DEFAULT_PLANS
        conn = _vip_db()
        try:
            conn.execute("DELETE FROM vip_plans")
            conn.executemany(
                "INSERT OR REPLACE INTO vip_plans (plan, label, days, amount, sort) VALUES (?,?,?,?,?)",
                [(str(k), meta.get("label", str(k)), int(meta.get("days", DEFAULT_DAYS)),
                  int(meta.get("amount", 0)), i)
                 for i, (k, meta) in enumerate(plans.items())]
            )
            conn.execute(
                "INSERT OR REPLACE INTO vip_config (key, value) VALUES ('card_number', ?)", (card,)
            )
            conn.execute(
                "INSERT OR REPLACE INTO vip_config (key, value) VALUES ('card_holder', ?)", (holder,)
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def _vip_load_plans():
    """پلن‌ها + کارت از دیتابیس (vip_plans + vip_config) — به‌روزرسانی لحظه‌ای از پنل."""
    _vip_ensure_plans()
    try:
        conn = _vip_db()
        try:
            plan_rows = conn.execute(
                "SELECT plan, label, days, amount FROM vip_plans ORDER BY sort, plan"
            ).fetchall()
            cfg = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM vip_config").fetchall()}
        finally:
            conn.close()
        plans = {}
        for r in plan_rows:
            plans[str(r["plan"])] = {
                "days": int(r["days"] or DEFAULT_DAYS),
                "amount": int(r["amount"] or 0),
                "label": r["label"] or str(r["plan"]),
            }
        return cfg.get("card_number", ""), cfg.get("card_holder", ""), plans
    except Exception:
        return "", "", {}


def _vip_gen_code():
    import random as _random
    return "".join(str(_random.randint(0, 9)) for _ in range(8))


def _vip_gen_ref():
    import random as _random
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "BAZ-" + "".join(_random.choice(chars) for _ in range(8))


def _tg_notify_admin(payload):
    """ارسال اعلان پرداخت + دکمه تأیید/رد به ادمین‌ها."""
    if not TELEGRAM_BOT_TOKEN or not VIP_ADMIN_IDS:
        return
    ref = payload.get("ref", "")
    label = payload.get("label", "")
    amount = payload.get("amount", 0)
    device = payload.get("device_id", "")
    name = payload.get("name", "")
    phone = payload.get("phone", "")
    deposit_card = payload.get("deposit_card", "")
    tracking = payload.get("tracking", "")
    reference = payload.get("reference", "")
    recovery = payload.get("recovery_code", "")
    text = (
        "درخواست فعال‌سازی VIP\n"
        f"نام کاربر: {name}\n"
        f"شماره همراه: {phone}\n"
        f"پلن: {label}\n"
        f"مبلغ: {amount:,} تومان\n"
        f"کارت واریز: {deposit_card}\n"
        f"شماره پیگیری: {tracking}\n"
        f"شماره ارجاع: {reference}\n"
        f"کد بازیابی: {recovery}\n"
        f"شناسه درخواست: {ref}\n"
        f"دستگاه: {device}"
    )
    kb = (
        '{"inline_keyboard":[['
        '{"text":"تأیید","callback_data":"app:' + ref + '"},'
        '{"text":"رد","callback_data":"rej:' + ref + '"}'
        ']]}'
    )
    for aid in VIP_ADMIN_IDS:
        try:
            data = ("chat_id=%s&text=%s&reply_markup=%s" % (
                str(aid),
                urllib.request.quote(text),
                urllib.request.quote(kb),
            )).encode("utf-8")
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            urllib.request.urlopen(req, timeout=10).read()
        except Exception as e:
            print(f"[TG] خطا در ارسال به ادمین {aid}: {e}")


def _tg_notify_transfer(payload):
    """ارسال درخواست انتقال اشتراک به ادمین‌ها با دکمه تأیید/رد (مثل خرید)."""
    if not TELEGRAM_BOT_TOKEN or not VIP_ADMIN_IDS:
        return
    name = payload.get("name", "")
    phone = payload.get("phone", "")
    recovery = payload.get("recovery_code", "")
    old_device = payload.get("old_device_id", "")
    new_device = payload.get("new_device_id", "")
    ref = payload.get("ref", "")
    text = (
        "درخواست انتقال اشتراک VIP\n"
        f"نام کاربر: {name}\n"
        f"شماره همراه: {phone}\n"
        f"کد بازیابی: {recovery}\n"
        f"دستگاه قبلی (فعلی): {old_device}\n"
        f"دستگاه جدید (مقصد): {new_device}\n"
        f"شناسه درخواست: {ref}"
    )
    kb = (
        '{"inline_keyboard":[['
        '{"text":"تأیید انتقال","callback_data":"tra:' + ref + '"},'
        '{"text":"رد","callback_data":"trr:' + ref + '"}'
        ']]}'
    )
    for aid in VIP_ADMIN_IDS:
        try:
            data = ("chat_id=%s&text=%s&reply_markup=%s" % (
                str(aid),
                urllib.request.quote(text),
                urllib.request.quote(kb),
            )).encode("utf-8")
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            urllib.request.urlopen(req, timeout=10).read()
        except Exception as e:
            print(f"[TG] خطا در ارسال انتقال به ادمین {aid}: {e}")


def vip_transfer_request(name, phone, recovery_code, new_device_id, old_device_id=""):
    """ثبت درخواست انتقال اشتراک به دستگاه جدید و اطلاع‌رسانی به ادمین."""
    name = (name or "").strip()
    phone = (phone or "").strip()
    recovery_code = (recovery_code or "").strip()
    new_device_id = (new_device_id or "").strip()
    old_device_id = (old_device_id or "").strip()
    if not name or not phone or not recovery_code or not new_device_id:
        return {"success": False, "message": "مقادیر ارسالی ناقص است"}
    ref = _vip_gen_ref()
    _vip_msg_insert(
        "transfer", ref,
        name=name, phone=phone, recovery=recovery_code,
        old_device=old_device_id or "", new_device=new_device_id,
    )
    _tg_notify_transfer({
        "name": name,
        "phone": phone,
        "recovery_code": recovery_code,
        "old_device_id": old_device_id or "نامشخص (ادمین از روی کد بازیابی پیدا کند)",
        "new_device_id": new_device_id,
        "ref": ref,
    })
    return {
        "success": True,
        "message": "درخواست انتقال شما ثبت و برای ادمین ارسال شد (تا ۴ ساعت کاری)",
    }


def _vip_device_history(device_id):
    """آخرین سابقه اشتراک یک دستگاه از جدول vip_used (برای تمدید و جلوگیری از ثبت دوباره با مشخصات دیگر)."""
    used = _vip_load_used()
    entries = [e for e in used if e.get("device_id") == device_id]
    if not entries:
        return None
    entries.sort(key=lambda e: e.get("expires_at") or 0, reverse=True)
    top = entries[0]
    return {
        "name": (top.get("name") or "").strip(),
        "phone": (top.get("phone") or "").strip(),
        "expires_at": top.get("expires_at"),
    }


def vip_purchase_request(device_id, plan):
    device_id = (device_id or "").strip()
    plan = (plan or "").strip().lower()
    if not device_id:
        return {"success": False, "message": "شناسه دستگاه معتبر نیست"}
    card, holder, plans = _vip_load_plans()
    meta = plans.get(plan)
    if meta is None:
        return {"success": False, "message": "پلن نامعتبر است"}
    profile = auth_otp.get_user_by_device(device_id)
    if not profile.get("registered") and not profile.get("subscribed"):
        return {"success": False, "message": "برای خرید اشتراک ابتدا ثبت نام کنید"}
    history = _vip_device_history(device_id)
    history_info = {}
    if history and (history["name"] or history["phone"]):
        history_info = {
            "renew": True,
            "prev_name": history["name"],
            "prev_phone": history["phone"],
        }
    with VIP_LOCK:
        pending = _vip_load_pending()
        # اگر دستگاه یک درخواست باز (pending یا awaiting_confirm) دارد، همان را برگردان
        for entry in pending:
            if entry.get("device_id") == device_id and entry.get("status") == "awaiting_confirm":
                return {
                    "success": True,
                    "card_number": card,
                    "card_holder": holder,
                    "amount": entry.get("amount", 0),
                    "days": entry.get("days", 0),
                    "plan": entry.get("plan", plan),
                    "label": plans.get(entry.get("plan", ""), {}).get("label", ""),
                    "ref": entry.get("ref", ""),
                    "recovery_code": entry.get("code", ""),
                    "message": "برای این دستگاه درخواست پرداختِ در انتظار تأیید وجود دارد",
                    **history_info,
                }
        code = _vip_gen_code()
        ref = _vip_gen_ref()
        pending.append({
            "code": code,
            "device_id": device_id,
            "plan": plan,
            "days": meta["days"],
            "amount": meta["amount"],
            "ref": ref,
            "status": "pending",
            "deposit_id": None,
            "name": "",
            "phone": "",
            "deposit_card": "",
            "tracking": "",
            "reference": "",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "confirmed_at": None,
        })
        _vip_save_pending(pending)
        return {
            "success": True,
            "card_number": card,
            "card_holder": holder,
            "amount": meta["amount"],
            "days": meta["days"],
            "plan": plan,
            "label": meta["label"],
            "ref": ref,
            "recovery_code": code,
            **history_info,
        }


def vip_purchase_register(ref, device_id, deposit_id, name="", phone="", deposit_card="", tracking="", reference=""):
    ref = (ref or "").strip().upper()
    device_id = (device_id or "").strip()
    deposit_id = (deposit_id or "").strip()
    if not ref or not device_id or not deposit_id:
        return {"success": False, "message": "مقادیر ارسالی ناقص است"}
    notify_payload = None
    profile = auth_otp.get_user_by_device(device_id)
    name = profile.get("full_name", "")
    phone = profile.get("phone", "")
    with VIP_LOCK:
        pending = _vip_load_pending()
        for entry in pending:
            if entry.get("ref", "").upper() == ref and entry.get("device_id") == device_id:
                if entry.get("status") != "pending":
                    return {"success": False, "message": "این درخواست قبلاً ثبت شده است"}
                entry["status"] = "awaiting_confirm"
                entry["deposit_id"] = deposit_id
                entry["name"] = name
                entry["phone"] = phone
                entry["deposit_card"] = (deposit_card or "").strip()
                entry["tracking"] = (tracking or "").strip()
                entry["reference"] = (reference or "").strip()
                _vip_save_pending(pending)
                _, _, plans = _vip_load_plans()
                meta = plans.get(entry.get("plan"), {})
                notify_payload = {
                    "ref": ref, "device_id": device_id,
                    "label": meta.get("label", entry.get("plan", "")),
                    "amount": entry.get("amount", 0),
                    "deposit_id": deposit_id,
                    "name": entry["name"], "phone": entry["phone"],
                    "deposit_card": entry["deposit_card"],
                    "tracking": entry["tracking"], "reference": entry["reference"],
                    "recovery_code": entry.get("code", ""),
                }
                _vip_msg_insert(
                    "purchase", ref,
                    name=entry["name"], phone=entry["phone"],
                    recovery=entry.get("code", ""),
                    deposit_card=entry["deposit_card"],
                    tracking=entry["tracking"], reference=entry["reference"],
                    plan=entry.get("plan", ""), amount=entry.get("amount", 0),
                    device=entry.get("device_id", ""),
                )
                break
        else:
            return {"success": False, "message": "درخواست پرداخت یافت نشد؛ دوباره درخواست دهید"}
    _tg_notify_admin(notify_payload)
    return {
        "success": True,
        "message": "واریز شما ثبت شد؛ در انتظار تأیید ادمین (تا ۴ ساعت کاری)",
    }


def vip_pending_status(device_id):
    pending = _vip_load_pending()
    for entry in pending:
        if entry.get("device_id") == device_id and entry.get("status") == "awaiting_confirm":
            return True
    return False


# ─────────────────────── پیام‌های VIP (برای پنل مدیریت) ───────────────────────

def _vip_msg_insert(type_, ref, name="", phone="", recovery="", deposit_card="",
                    tracking="", reference="", plan="", amount=0,
                    old_device="", new_device="", device=""):
    conn = _vip_db()
    try:
        conn.execute(
            """INSERT INTO vip_messages
               (ref, type, name, phone, recovery_code, deposit_card, tracking,
                reference, plan, amount, old_device_id, new_device_id, device_id,
                status, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (ref, type_, name, phone, recovery, deposit_card, tracking,
             reference, plan, amount, old_device, new_device, device,
             "pending", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
    finally:
        conn.close()


def _vip_msg_get(ref):
    try:
        conn = _vip_db()
        try:
            row = conn.execute(
                "SELECT * FROM vip_messages WHERE ref=? ORDER BY id DESC LIMIT 1",
                (ref,),
            ).fetchone()
        finally:
            conn.close()
        return dict(row) if row else None
    except Exception:
        return None


def _vip_msg_resolve(ref, status):
    conn = _vip_db()
    try:
        conn.execute(
            "UPDATE vip_messages SET status=?, resolved_at=? WHERE ref=?",
            (status, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ref),
        )
        conn.commit()
    except Exception:
        pass
    finally:
        conn.close()


def _vip_transfer_apply(msg):
    """انتقال واقعی اشتراک: device_id را بر اساس کد بازیابی به دستگاه جدید می‌برد."""
    recovery = (msg.get("recovery_code") or "").strip()
    new_device = (msg.get("new_device_id") or "").strip()
    if not recovery or not new_device:
        return {"success": False, "message": "کد بازیابی یا دستگاه مقصد نامعتبر است"}
    used = _vip_load_used()
    entry = next((e for e in used if str(e.get("code", "") or "").strip() == recovery), None)
    if entry is None:
        return {"success": False, "message": "کد بازیابی در کاربران VIP یافت نشد"}
    old_device = entry.get("device_id", "")
    entry["device_id"] = new_device
    _vip_save_used(used)
    return {
        "success": True,
        "message": "انتقال اشتراک انجام شد",
        "name": msg.get("name", ""),
        "phone": msg.get("phone", ""),
        "old_device_id": old_device,
        "new_device_id": new_device,
    }


def vip_bot_approve(ref):
    ref = (ref or "").strip().upper()
    with VIP_LOCK:
        msg = _vip_msg_get(ref)
        if msg and msg.get("type") == "transfer":
            if msg.get("status") == "approved":
                return {"success": False, "message": "این درخواست قبلاً تأیید شده"}
            if msg.get("status") == "rejected":
                return {"success": False, "message": "این درخواست قبلاً رد شده است"}
            result = _vip_transfer_apply(msg)
            if result.get("success"):
                _vip_msg_resolve(ref, "approved")
            return result
        if msg and msg.get("status") == "approved":
            return {"success": False, "message": "این درخواست قبلاً تأیید شده"}
        pending = _vip_load_pending()
        entry = next((e for e in pending if e.get("ref", "").upper() == ref), None)
        if entry is None:
            return {"success": False, "message": "درخواست یافت نشد"}
        if entry.get("status") != "awaiting_confirm":
            return {"success": False, "message": "درخواست در وضعیت قابل تأیید نیست"}
        code = entry["code"]
        device_id = entry["device_id"]
        days = entry["days"]
        used = _vip_load_used()
        now = int(time.time())
        base = _vip_device_max_expiry(used, device_id) or now
        expires_at = base + days * DAY_SECONDS
        used.append({
            "code": code, "device_id": device_id, "days": days,
            "used_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "expires_at": expires_at,
            "source": "purchase",
            "ref": ref,
            "name": entry.get("name", ""),
            "phone": entry.get("phone", ""),
            "deposit_card": entry.get("deposit_card", ""),
            "tracking": entry.get("tracking", ""),
            "reference": entry.get("reference", ""),
        })
        _vip_save_used(used)
        pending.remove(entry)
        _vip_save_pending(pending)
        _vip_msg_resolve(ref, "approved")
        return {"success": True, "message": "کد فعال شد", "expires_at": expires_at, "days": days}


def vip_bot_reject(ref):
    ref = (ref or "").strip().upper()
    with VIP_LOCK:
        msg = _vip_msg_get(ref)
        if msg and msg.get("type") == "transfer":
            if msg.get("status") in ("approved", "rejected"):
                return {"success": False, "message": "این درخواست قبلاً پردازش شده است"}
            _vip_msg_resolve(ref, "rejected")
            return {"success": True, "message": "درخواست انتقال رد شد"}
        if msg and msg.get("status") == "rejected":
            return {"success": False, "message": "این درخواست قبلاً رد شده است"}
        pending = _vip_load_pending()
        entry = next((e for e in pending if e.get("ref", "").upper() == ref), None)
        if entry is None:
            return {"success": False, "message": "درخواست یافت نشد"}
        pending.remove(entry)
        _vip_save_pending(pending)
        _vip_msg_resolve(ref, "rejected")
        return {"success": True, "message": "درخواست رد شد"}


# ─────────────────────── VIP Token (HMAC) ───────────────────────

def _vip_make_token(device_id, expires_at):
    """تولید توکن امضا شده برای جلوگیری از مود"""
    payload = f"{device_id}|{expires_at}"
    sig = hmac.new(VIP_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}|{sig}"


def _vip_verify_token(token):
    """بازبینی توکن — اگر معتبر باشد (device_id, expires_at) برمیگرداند، وگرنه None"""
    try:
        parts = token.split("|")
        if len(parts) != 3:
            return None
        device_id, expires_at_str, sig = parts
        payload = f"{device_id}|{expires_at_str}"
        expected = hmac.new(VIP_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        return device_id, int(expires_at_str)
    except (ValueError, TypeError):
        return None


# ─────────────────────── Market File Cache ───────────────────────

def load_prices():
    global cache_data, cache_time
    mtime = os.path.getmtime(FILE)
    if cache_data is None or mtime != cache_time:
        with open(FILE, "r", encoding="utf-8") as f:
            cache_data = json.load(f)
        cache_time = mtime
    return cache_data


def load_crypto():
    global crypto_cache, crypto_time
    mtime = os.path.getmtime(CRYPTO_FILE)
    if crypto_cache is None or mtime != crypto_time:
        with open(CRYPTO_FILE, "r", encoding="utf-8") as f:
            crypto_cache = json.load(f)
        crypto_time = mtime
    return crypto_cache


def load_forex():
    global forex_cache, forex_time
    mtime = os.path.getmtime(FOREX_FILE)
    if forex_cache is None or mtime != forex_time:
        with open(FOREX_FILE, "r", encoding="utf-8") as f:
            forex_cache = json.load(f)
        forex_time = mtime
    return forex_cache


def load_crypto_market():
    global crypto_market_cache, crypto_market_time
    mtime = os.path.getmtime(CRYPTO_MARKET_FILE)
    if crypto_market_cache is None or mtime != crypto_market_time:
        with open(CRYPTO_MARKET_FILE, "r", encoding="utf-8") as f:
            crypto_market_cache = json.load(f)
        crypto_market_time = mtime
    return crypto_market_cache


def load_stock():
    try:
        conn = _db_connect()
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM stock").fetchall()
        conn.close()
        return {"success": True, "count": len(rows), "data": [dict(r) for r in rows]}
    except Exception as e:
        return {"success": False, "error": str(e), "data": []}


def load_currency():
    try:
        conn = _db_connect()
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM currency").fetchall()
        conn.close()
        return {"success": True, "count": len(rows), "data": [dict(r) for r in rows]}
    except Exception as e:
        return {"success": False, "error": str(e), "data": []}


def load_signals():
    global signal_cache, signal_time
    try:
        mtime = os.path.getmtime(SIGNAL_FILE)
    except OSError:
        return {"success": False, "error": "no signals yet"}
    if signal_cache is None or mtime != signal_time:
        with open(SIGNAL_FILE, "r", encoding="utf-8") as f:
            signal_cache = json.load(f)
        signal_time = mtime
    return signal_cache


# ─────────────────────── Signal Engine Helpers ───────────────────────

def http_get(url, timeout=HTTP_TIMEOUT, headers=None):
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def _settle_price(signal, current_price, kind):
    """قیمت ثبت‌شده در سوابق = **سطح مدیریت‌شده**، نه قیمت نوسانی کندل.

    چرا: وقتی حد ضرر خورده، ممکن است کف/سقف کندل ۱ دقیقه‌ای تا چند صدم
    فراتر از سطح حد ضرر «پرش» کرده باشد. ثبت آن قیمت یعنی ثبت ضرری که
    هرگز اتفاق نیفتاده و اعتماد کاربر به سوابق را از بین می‌برد (نمونهٔ
    AVAX: حد ضرر ۱۱.۱۵ ولی خروج ۱۱.۰۹۸). کاربر باید دقیقاً همان چیزی را
    ببیند که مدیریت شده است.
    """
    entry = signal.get("entry_price", 0) or 0
    if kind == "SL":
        sl = signal.get("stop_loss", 0) or 0
        return sl if sl > 0 else current_price
    if kind == "TP1":
        t1 = signal.get("target1", 0) or 0
        return t1 if t1 > 0 else current_price
    if kind == "TP2":
        t2 = signal.get("target2", 0) or 0
        return t2 if t2 > 0 else current_price
    return current_price


def _tick_price(current_price, hl, high_side):
    """قیمت مؤثر برای بررسی لمس: در حضور hl (high, low) کندل ۱ دقیقه‌ای،
    بررسی «رسیدن قیمت به بالا» با high و «رسیدن به پایین» با low انجام می‌شود."""
    if not hl:
        return current_price
    return hl[0] if high_side else hl[1]


def _price_inside_signal_range(signal, price):
    try:
        px = float(price or 0)
        sl = float(signal.get("stop_loss") or 0)
        tp1 = float(signal.get("target1") or 0)
    except (TypeError, ValueError):
        return False
    if px <= 0 or sl <= 0 or tp1 <= 0:
        return False
    if signal.get("type") == "BUY":
        return sl < px < tp1
    if signal.get("type") == "SELL":
        return tp1 < px < sl
    return False


def _check_entry_hit(signal, current_price, hl=None):
    is_buy = signal["type"] == "BUY"
    if signal.get("entry_mode") == "pullback":
        # سفارش لیمیت: برای BUY باید قیمت پایین بیاید (low) و برای SELL بالا برود (high)
        px = _tick_price(current_price, hl, not is_buy)
        return px <= signal["entry_price"] if is_buy else px >= signal["entry_price"]
    px = _tick_price(current_price, hl, is_buy)
    return px >= signal["entry_price"] if is_buy else px <= signal["entry_price"]


def _in_kill_zone(now_ms=None):
    """ساعت مردهٔ بازار: ۰۰:۰۰ تا ۰۴:۳۰ UTC سیگنال تازه صادر نمی‌شود."""
    t = time.gmtime((now_ms if now_ms is not None else int(time.time() * 1000)) / 1000.0)
    minute = t.tm_hour * 60 + t.tm_min
    return SIGNAL_KILL_ZONE_START_MIN <= minute < SIGNAL_KILL_ZONE_END_MIN


def _tf_ms(tf):
    return _TF_MS.get(tf or "1h", 60 * 60 * 1000)


def _closed_bars(candles, tf, now_ms=None):
    """فقط کندل‌های بسته‌شده؛ آخرین کندل نیمه‌کاره حذف می‌شود."""
    if not candles:
        return []
    now_ms = int(now_ms or (time.time() * 1000))
    bars = list(candles)
    try:
        last_open = int(bars[-1][0] or 0)
        if 0 < last_open < 100000000000:
            last_open *= 1000
        if last_open > 0 and last_open + _tf_ms(tf) > now_ms + 5000:
            bars = bars[:-1]
    except Exception:
        pass
    return bars


def _engine_meta_from_filters(filters):
    """خواندن پارامترهای موتور از مارکر داخل filtersJson بعد از ری‌استارت."""
    import re as _re
    text = " ".join(str(x) for x in (filters or []))
    m = _re.search(r"engine=([a-z_]+).*?wait_bars=(\d+).*?hold_bars=(\d+).*?lookback=(\d+)", text)
    if not m:
        return {}
    return {
        "engine": m.group(1),
        "wait_bars": int(m.group(2)),
        "hold_bars": int(m.group(3)),
        "lookback": int(m.group(4)),
    }


def _is_v2_signal(sig):
    """آیا سیگنال از موتورهای سه‌گانه است؟

    مارکر «engine=...» ممکن است در اثر کوتاه‌شدن فیلترها (فیلتر ریسک مدل)
    حذف شود؛ بنابراین علاوه بر مارکر، نشانه‌های پایدار خود موتورها را هم
    بررسی می‌کنیم تا سیگنال زندهٔ v2 در ری‌استارت با سیگنال قدیمی golden_mix
    اشتباه گرفته و سطوحش بازنویسی نشود.
    """
    filters = (sig or {}).get("filters") or []
    if _engine_meta_from_filters(filters).get("engine"):
        return True
    text = " ".join(str(x) for x in filters)
    markers = (
        "کندل بسته‌شده", "حجم شکست", "جذب حجم:", "سایه بالایی", "سایه پایینی",
        "فشردگی", "اردربلاک", "volume_absorption", "squeeze_order_block",
    )
    return any(m in text for m in markers)


def _volume_proxy(bars, market):
    """حجم واقعی؛ برای فارکس که Yahoo حجم صفر می‌دهد، دامنهٔ کندل جایگزین می‌شود."""
    vols = []
    prev_close = None
    for k in bars or []:
        v = float(k[5]) if len(k) > 5 and k[5] is not None else 0.0
        if market == "forex" and v <= 0:
            hi, lo = float(k[2]), float(k[3])
            rng = hi - lo
            if prev_close is not None:
                rng = max(rng, abs(hi - prev_close), abs(lo - prev_close))
            v = rng
        vols.append(max(0.0, v))
        prev_close = float(k[4])
    return vols


def _btc_alignment_ok(symbol, stype, btc_candles=None):
    """آلت‌کوین فقط هم‌جهت با روند بیت‌کوین: خرید بالای EMA200/EMA20 و فروش زیر هر دو."""
    base = (symbol or "").upper().replace("/", "")
    if base in ("BTCUSDT", "BTCUSD", "BTC"):
        return True
    c = btc_candles
    if not c:
        try:
            c = (ensure_crypto_candles() or {}).get("BTCUSDT")
        except Exception:
            c = None
    if not c or len(c) < 200:
        return False
    closes = [k[4] for k in c]
    e200 = last_valid(ema(closes, 200))
    e20 = last_valid(ema(closes, 20))
    last = closes[-1] if closes else None
    if e200 is None or e20 is None or last is None:
        return False
    if stype == "BUY":
        return last > e200 and last > e20
    return last < e200 and last < e20


_ENTRY_CONFIRM_CACHE = {}


def _five_min_confirms(market, symbol, stype, entry_price):
    """تأیید کندل ۵ دقیقه‌ای بسته‌شده در جهت سیگنال پس از ریتست.

    برای کریپتو از Binance و برای فارکس از Yahoo استفاده می‌شود؛ اگر دریافت
    شکست بخورد fail-closed است تا ورود بدون تأیید ثبت نشود.
    """
    try:
        key = (market, symbol)
        now = time.time()
        ent = _ENTRY_CONFIRM_CACHE.get(key)
        if not ent or now - ent.get("ts", 0) >= 30:
            if _is_crypto_market(market):
                bars = _fetch_crypto_klines(symbol, "5m", 3)
            elif market == "forex":
                bars = fetch_forex_klines_cached(symbol, "5m", 3)
            else:
                return True
            ent = {"ts": now, "bars": bars or []}
            _ENTRY_CONFIRM_CACHE[key] = ent
        bars = _closed_bars(ent.get("bars") or [], "5m")
        if not bars:
            return False
        close = float(bars[-1][4])
        if _is_crypto_market(market):
            # تأیید سبک‌تر: تلورانس ۰.۱٪ تا ورودِ دیرهنگام پس از بسته‌شدن
            # کندل ۵ دقیقه‌ای رخ ندهد (کندل در جهت شکست کافی است).
            tol = float(entry_price or 0) * SIGNAL_CRYPTO_5M_TOL_PCT
            return (close >= entry_price - tol if stype == "BUY"
                    else close <= entry_price + tol)
        return close >= entry_price if stype == "BUY" else close <= entry_price
    except Exception as e:
        print(f"[signal] 5m confirm error {market} {symbol}: {e}", flush=True)
        return False


def _check_tp_sl_hit(signal, current_price, hl=None, m1_bars=None):
    if m1_bars is not None:
        start = int(signal.get("activated_at") or signal.get("timestamp") or 0)
        for bar in m1_bars:
            try:
                ts = int(bar[0])
                high = float(bar[2])
                low = float(bar[3])
            except (TypeError, ValueError, IndexError):
                continue
            if ts < start:
                continue
            hit = _check_tp_sl_hit(signal, current_price, (high, low))
            if hit:
                return hit
        return None
    if signal["type"] == "BUY":
        if _tick_price(current_price, hl, False) <= signal["stop_loss"]:
            return "SL_HIT"
        if _tick_price(current_price, hl, True) >= signal["target1"]:
            return "TP1_HIT"
    else:
        if _tick_price(current_price, hl, True) >= signal["stop_loss"]:
            return "SL_HIT"
        if _tick_price(current_price, hl, False) <= signal["target1"]:
            return "TP1_HIT"
    return None


def _check_price_change(old_price, new_price, min_pct):
    if old_price == 0:
        return False
    return abs((new_price - old_price) / old_price * 100) >= min_pct


def _check_time_elapsed(timestamp_ms, min_hours):
    now_ms = int(time.time() * 1000)
    return (now_ms - timestamp_ms) / (3600 * 1000) >= min_hours


def _fx_market_open(now_dt=None):
    """باز بودن بازار فارکس بر اساس ساعت تهران.

    بازار فارکس جهانی از دوشنبه ~۰۱:۳۰ تهران (یکشنبه ۲۲:۰۰ UTC) تا جمعه
    ~۲۳:۳۰ تهران باز است؛ شنبه و یکشنبه (آخر هفتهٔ جهانی) تعطیل و دادهٔ
    قیمت کهنه است. در بازار تعطیل نه سیگنال جدید صادر می‌کنیم نه TP/SL را
    علیه کندل‌های کهنه enforce می‌کنیم تا ضرر فانتوم رخ ندهد.
    """
    if now_dt is None:
        now_dt = datetime.now(timezone(timedelta(hours=3, minutes=30)))
    wd = now_dt.weekday()  # دوشنبه=0 ... یکشنبه=6
    if wd in (5, 6):  # شنبه، یکشنبه — تعطیل
        return False
    # جمعه (۴): فقط تا ۲۳:۳۰ تهران باز است
    if wd == 4 and now_dt.hour >= 23:
        return now_dt.hour < 24
    return True


def _generate_signal_id(market):
    _signal_id_counter[market] += 1
    return f"{market}_{_signal_id_counter[market]}_{int(time.time())}"


def _active_count(market):
    # `analyze()` بازارِ والد را می‌گیرد ("crypto")، ولی حافظه فقط سطل‌ها را
    # نگه می‌دارد؛ پس برای کریپتو باید هر دو سطل شمرده شوند وگرنه KeyError.
    if market in _active_signals:
        return len(_active_signals[market])
    parent = MARKET_PARENT.get(market)
    if parent and parent in _active_signals:
        return sum(len(_active_signals[b]) for b in CRYPTO_BUCKETS
                   if b in _active_signals)
    return 0


def _total_allocation_pct(market):
    total = 0.0
    for sig in _active_signals[market].values():
        total += sig.get("size_pct", 5.0)
    return total


def _signal_size_pct(confidence):
    """سهم سبد بر اساس اطمینان نهایی (۲ تا ۱۰ درصد؛ پله‌ای).

    اطمینان نهایی = ۴۰ + ۱۰×امتیاز مدل. سقف مجموع تخصیص هر سطل ۱۰۰٪ است
    (PORTFOLIO_FULL)، پس مجموع سیگنال‌های باز از سبد کاربر بیشتر نمی‌شود.
    """
    try:
        c = float(confidence or 0)
    except (TypeError, ValueError):
        c = 0.0
    if c >= 80:
        return 10.0
    if c >= 70:
        return 8.0
    if c >= 60:
        return 6.0
    if c >= 50:
        return 4.0
    return 2.0


def _dynamic_min_score(market):
    """آستانهٔ امتیاز (از ۸ برای کریپتو/تهران و ۷ برای فارکس).

    قبلاً کف ۴ بود که با فعال‌شدن حلقهٔ پس‌زمینه یعنی روزی ده‌ها سیگنالِ
    کم‌کیفیت که ۸۲٪شان هرگز به نقطهٔ ورود نمی‌رسیدند. حالا کف ۵ است تا فقط
    نامزدهای واقعاً قوی (اطمینان ≥ ۶۲٪) صادر شوند و هرچه سبد پرتر باشد
    آستانه بالاتر برود.
    """
    count = _active_count(market)
    if count >= 7:
        return 6
    if count >= 3:
        return 5
    return 4


def _queue_put(market, s, now_ms):
    """سیگنالِ بدون جا در سبد ⇒ صف انتظار. یک ورودی برای هر نماد؛
    `queued_at` با به‌روزرسانی‌های بعدی همان نماد ریست نمی‌شود تا سیگنال
    نتواند بی‌نهایت در صف بماند (سقف ۲۴ ساعت از اولین ورود)."""
    sym = s.get("symbol")
    if not sym or sym in _active_signals[market]:
        return None
    prev = _signal_queue[market].get(sym)
    q = dict(s)
    q["queued_at"] = int(prev.get("queued_at", now_ms)) if prev else int(now_ms)
    _signal_queue[market][sym] = q
    return q


def _queue_prune(market, now_ms):
    """حذف سیگنال‌هایی که ۲۴ ساعت از ورودشان به صف گذشته است."""
    dropped = 0
    for sym in list(_signal_queue[market].keys()):
        q = _signal_queue[market][sym]
        if now_ms - int(q.get("queued_at", now_ms)) >= SIGNAL_QUEUE_MAX_MS:
            _signal_queue[market].pop(sym, None)
            dropped += 1
            _log_lifecycle("QUEUE_DROP", market, q,
                           "reason=queue_24h symbol=%s" % sym)
    return dropped


def _queue_candidates(market, now_ms, exclude=()):
    """سیگنال‌های معتبر صف، مرتب‌شده: بیشترین اطمینان (تساوی ⇒ قدیمی‌ترین در صف)."""
    out = []
    for sym, q in _signal_queue[market].items():
        if sym in exclude or sym in _active_signals[market]:
            continue
        if now_ms - int(q.get("queued_at", now_ms)) >= SIGNAL_QUEUE_MAX_MS:
            continue
        out.append(q)
    out.sort(key=lambda q: (-float(q.get("confidence", 0) or 0),
                            int(q.get("queued_at", 0) or 0)))
    return out


def _watch_entry_limit_pct(market):
    v = SIGNAL_WATCH_ENTRY_MAX_PCT.get(market)
    if v is None:
        v = SIGNAL_WATCH_ENTRY_MAX_PCT.get(_parent_market(market))
    return float(v or 1.5)


def _entry_distance_pct(entry, current):
    try:
        e = float(entry or 0)
        p = float(current or 0)
    except (TypeError, ValueError):
        return None
    if e <= 0 or p <= 0:
        return None
    return abs(p - e) / e * 100.0


def _watchlist_put(market, s, now_ms):
    sym = s.get("symbol")
    if not sym or sym in _active_signals[market]:
        return None
    prev = _watchlist[market].get(sym)
    w = dict(s)
    w["watched_at"] = int(prev.get("watched_at", now_ms)) if prev else int(now_ms)
    _watchlist[market][sym] = w
    return w


def _watchlist_prune(market, now_ms):
    dropped = 0
    for sym in list(_watchlist[market].keys()):
        w = _watchlist[market][sym]
        if now_ms - int(w.get("watched_at", now_ms)) >= SIGNAL_WATCH_MAX_MS:
            _watchlist[market].pop(sym, None)
            dropped += 1
            print(f"[signal] watchlist drop {sym} ({market}): timeout", flush=True)
    return dropped


def _watch_technical_ok(market, w, price, hl=None):
    try:
        stype = w.get("type")
        entry = float(w.get("entry_price") or 0)
        sl = float(w.get("stop_loss") or 0)
        tp1 = float(w.get("target1") or 0)
        px = float(price or 0)
        if entry <= 0 or px <= 0:
            return False
        hi, lo = (float(hl[0]), float(hl[1])) if hl else (px, px)
        limit = _watch_entry_limit_pct(market) / 100.0
        if stype == "BUY":
            if sl > 0 and lo <= sl:
                return False
            if tp1 > 0 and hi >= tp1:
                return False
            if w.get("entry_mode") == "pullback":
                return entry * (1.0 - limit) <= px <= entry
            return entry <= px <= entry * (1.0 + limit)
        if stype == "SELL":
            if sl > 0 and hi >= sl:
                return False
            if tp1 > 0 and lo <= tp1:
                return False
            if w.get("entry_mode") == "pullback":
                return entry <= px <= entry * (1.0 + limit)
            return entry * (1.0 - limit) <= px <= entry
        return False
    except (TypeError, ValueError):
        return False


def _watch_fresh_analysis_ok(market, w):
    sym = w.get("symbol")
    if not sym:
        return False
    try:
        if _is_crypto_market(market):
            tf_map = {"1h": ensure_crypto_candles()}
            for tf in SIGNAL_TIMEFRAMES["crypto"]:
                tf_map[tf] = ensure_crypto_candles_tf(tf)
            name_fa = w.get("name_fa") or sym
        elif market == "forex":
            tf_map = {"1h": ensure_forex_candles()}
            for tf in SIGNAL_TIMEFRAMES["forex"]:
                tf_map[tf] = ensure_forex_candles_tf(tf)
            name_fa = w.get("name_fa") or sym
        else:
            tf_map = {"1h": ensure_tehran_candles()}
            for tf in SIGNAL_TIMEFRAMES["tehran"]:
                tf_map[tf] = ensure_tehran_candles_tf(tf)
            name_fa = _tehran_name_fa(sym)
        fresh = _analyze_multitf(_parent_market(market), sym, name_fa, tf_map)
        if not fresh or fresh.get("type") != w.get("type"):
            return False
        quality = float(fresh.get("_quality") or 0)
        confidence = float(fresh.get("confidence") or 0)
        return confidence >= SIGNAL_CONFIDENCE_FLOOR or quality >= SIGNAL_MIN_ENGINE_QUALITY
    except Exception as e:
        print(f"[signal] watchlist recheck failed {market} {sym}: {e!r}", flush=True)
        return False


def _promote_watchlist_with_price(market, sym, price, hl=None, now_ms=None):
    now_ms = int(now_ms or (time.time() * 1000))
    w0 = _watchlist[market].get(sym)
    if not w0:
        return False
    gap_pct = _entry_distance_pct(w0.get("entry_price"), price)
    limit_pct = _watch_entry_limit_pct(market)
    if gap_pct is None or gap_pct > limit_pct:
        return False
    if not _watch_technical_ok(market, w0, price, hl):
        _watchlist[market].pop(sym, None)
        print(f"[signal] watchlist drop {sym} ({market}): technical_invalid "
              f"price={_round_price(price)}", flush=True)
        return False
    if not _watch_fresh_analysis_ok(market, w0):
        _watchlist[market].pop(sym, None)
        print(f"[signal] watchlist drop {sym} ({market}): recheck_failed", flush=True)
        return False
    w = _watchlist[market].pop(sym, None)
    if not w:
        return False
    s = dict(w)
    s["timestamp"] = now_ms
    s["expires_at"] = 0
    s["rearms"] = 0
    s["watch_queued_at"] = int(w.get("watched_at") or now_ms)
    s["watch_promoted_at"] = now_ms
    print(f"[signal] watchlist promote {sym} ({market}): gap={gap_pct:.2f}% "
          f"price={_round_price(price)}", flush=True)
    return bool(_stamp_signal(market, s, now_ms, price))


def _get_expired_pending(market):
    """لیست سیگنال‌های PENDING که بیش از ۲ ساعت در انتظار ورود بودند، مرتب‌شده بر اساس اطمینان صعودی (ضعیف‌ترین اول)."""
    now_ms = int(time.time() * 1000)
    expired = []
    for sym, sig in _active_signals[market].items():
        if sig.get("status") != "PENDING":
            continue
        age_ms = now_ms - sig.get("timestamp", now_ms)
        if age_ms >= SIGNAL_ENTRY_WINDOW_MS:
            expired.append((sig.get("confidence", 0), sym, sig))
    expired.sort(key=lambda x: x[0])
    return expired


def _can_emit_new_signal(market, symbol, new_entry_price, current_price, size_pct=5.0,
                         new_confidence=0, new_type=None):
    rules = SIGNAL_RULES[market]
    active = _active_signals[market].get(symbol)
    if active:
        if active.get("status") == "PENDING":
            return False, "PENDING_AWAIT_ENTRY"
        return False, "PREVIOUS_STILL_ACTIVE"
    alloc = _total_allocation_pct(market)
    if alloc + size_pct > 100.0:
        # سبد این سطل پر است. جایگزینی مستقیم ممنوع: تصمیم جایگزینی فقط
        # در «پایان پنجرهٔ ورود» گرفته میشود (چرخه ۲ساعته → ۲ساعته → …)
        return False, "PORTFOLIO_FULL"
    # قفل خوشه: حداکثر یک سیگنال همجهت در هر ۳۰ دقیقه (جلوگیری از تکرار در یک موج).
    if new_type:
        last_side = _last_side_emit[market].get(new_type, 0)
        if last_side and int(time.time() * 1000) - last_side < SIGNAL_CLUSTER_LOCK_MS:
            return False, "CLUSTER_LOCK_30M"
    # سقف همبستگی: چند سیگنال همجهت در یک سطل یعنی یک شرط واحد؛ حداکثر دو.
    if new_type:
        same_side = sum(
            1 for a in _active_signals[market].values()
            if (a.get("status") or "") in ("PENDING", "ACTIVE", "TP1_HIT", "EMERGENCY")
            and (a.get("type") or "") == new_type
        )
        if same_side >= MAX_SAME_SIDE_PER_BUCKET:
            return False, "CORRELATION_CAP"

    last = _last_signal_by_symbol[market].get(symbol)
    if last is None:
        return True, "FIRST_SIGNAL"
    price_ok = _check_price_change(last["entry_price"], new_entry_price, rules["min_price_change_pct"])
    time_ok = _check_time_elapsed(last["timestamp"], rules["min_hours_between"])
    if price_ok or time_ok:
        return True, "PRICE_OR_TIME_OK"
    return False, "DUPLICATE_SUPPRESSED"


def _forex_pip_size(symbol, price=0.0):
    s = (symbol or "").upper()
    if "XAU" in s or "GOLD" in s:
        return 0.1
    if "JPY" in s:
        return 0.01
    return 0.0001


def _pnl_pips(signal, close_price, kind):
    """سود/زیان فارکس بر حسب پیپ (روش استاندارد صنعت).

    پیپ واحد طبیعی نوسان فارکس است و برخلاف درصدِ اهرمی، عددی است که
    معنی واقعی دارد. برای بازارهای غیرفارکس `None` برمی‌گرداند.
    """
    if kind == "BREAK_EVEN":
        return 0.0
    entry = signal.get("entry_price", 0) or 0
    if not entry:
        return None
    base = None
    if kind == "TP1":
        base = signal.get("target1", 0)
    elif kind == "TP2":
        base = signal.get("target2", 0)
    elif kind == "SL":
        base = signal.get("stop_loss", 0)
    elif kind == "MARKET":
        base = close_price
    if not base:
        return None
    direction = 1 if signal.get("type") == "BUY" else -1
    pip = _forex_pip_size(signal.get("symbol", ""), entry)
    return round(direction * (base - entry) / pip, 1)


def _row_get(row, key, default=None):
    """خواندن امن ستون از sqlite3.Row (ستون ممکن است در جدول قدیمی نباشد)."""
    try:
        value = row[key]
    except Exception:
        return default
    return default if value is None else value


def _timer_profile(sig):
    """پروفایل تایمر سیگنال بر اساس بازار ⇒ (اضطراری، پس از حد سود ۱).

    فیوچرز ارز دیجیتال و فارکس کوتاه‌تر (۱۰/۲۰ روز) و اسپات ارز دیجیتال و
    بازار تهران بلندتر (۱۵/۲۵ روز).
    """
    market = (sig.get("market") or "").strip().lower()
    mtype = (sig.get("market_type") or "").strip().lower()
    longer = market == "tehran" or mtype == "spot"
    hold_ms = int(sig.get("hold_ms") or 0)
    emer = hold_ms if hold_ms > 0 else (
        SIGNAL_EMERGENCY_MS_LONG if longer else SIGNAL_EMERGENCY_MS)
    return (
        emer,
        SIGNAL_AFTER_TP1_MS_LONG if longer else SIGNAL_AFTER_TP1_MS,
    )


def _pnl_pct_partial_tp1(signal, exit_price):
    """نتیجهٔ نهایی سیگنالی که حد سود ۱ را خورده است.

    **قانون کاربر (۲۰۲۶-۱۰-۰۸):** در حد سود ۱ **۵۰٪ حجم معامله** بسته و حد ضرر
    به نقطهٔ ورود منتقل می‌شود، سپس با ۵۰٪ باقی‌مانده ادامه می‌یابد. پس اگر با
    حجم `N` در قیمت `E` وارد شویم، در `T1` نصف حجم فروخته می‌شود و `N/2` واحد
    در قیمت `X` بسته می‌شود:

        نتیجه = (T1·N/2 + X·N/2) / (E·N) − 1 = ((T1 + X) / (۲·E)) − 1

    چون ۵۰٪ در T1 و ۵۰٪ در X بسته می‌شود، نتیجه دقیقاً **میانگین دو قیمت خروج
    تقسیم بر قیمت ورود** منهای یک است:
      X = T1 ⇒ سود کامل حد سود ۱ | X = T2 ⇒ میانگین دو هدف | X = E ⇒ نصف سود حد سود ۱
    مثال: E=100، T1=110، T2=120 ⇒ حد سود ۲ = +۱۵٪ (میانگین ۱۰٪ و ۲۰٪)،
    حد ضرر = +۵٪ (نصف ۱۰٪)، بستن کامل در حد سود ۱ = +۱۰٪.

    سیگنال‌هایی که حد سود ۱ را **ندیده‌اند** از `_pnl_pct()` معمولی استفاده
    می‌کنند چون کل موقعیت باز است.
    """
    entry = signal.get("entry_price", 0) or 0
    tp1 = signal.get("target1", 0) or 0
    if not entry or not tp1 or not exit_price:
        return None
    direction = 1 if signal.get("type") == "BUY" else -1
    # برای SELL، هر دو قیمت باید نسبت به ورود سنجیده شوند
    t1_rel = direction * (tp1 - entry) / entry
    x_rel = direction * (exit_price - entry) / entry
    total_frac = (t1_rel + x_rel) / 2.0
    lev = signal.get("leverage", 1) or 1
    if (signal.get("market") or "") != "forex":
        total_frac *= lev
    return round(total_frac * 100.0, 2)


def _pnl_pct(signal, close_price, kind):
    """درصد سود/ضرر نهایی برای نتیجهٔ بسته‌شده.

    برای **فارکس** دیگر در اهرم ضرب نمی‌شود: عدد اهرمی («−۳۰٪») گمراه‌کننده
    بود چون در واقع قیمت فقط ~۰.۳٪ خلاف جهت رفته و حجم معاملات را خودِ کاربر
    با مدیریت سرمایه تعیین می‌کند (همان کاری که متاتریدر و ارائه‌دهنده‌های
    سیگنال انجام می‌دهند). برای کریپتو/تهران رفتار قبلی با اهرم حفظ شد.
    kinds: TP1 / TP2 / SL / MARKET / BREAK_EVEN
    """
    """درصد سود/ضرر نهایی (با اعمال لوریج) برای نتیجه بسته‌شده.

    kinds: TP1 / TP2 / SL / MARKET / BREAK_EVEN
    """
    if kind == "BREAK_EVEN":
        return 0.0
    entry = signal.get("entry_price", 0) or 0
    if not entry:
        return 0.0
    lev = signal.get("leverage", 1) or 1
    direction = 1 if signal.get("type") == "BUY" else -1
    base = None
    if kind == "TP1":
        base = signal.get("target1", 0)
    elif kind == "TP2":
        base = signal.get("target2", 0)
    elif kind == "SL":
        base = signal.get("stop_loss", 0)
    elif kind == "MARKET":
        base = close_price
    if not base:
        return 0.0
    raw = direction * (base - entry) / entry * 100.0
    if (signal.get("market") or "") == "forex":
        return round(raw, 2)
    return round(raw * lev, 2)


def _canonical_signal_id(market, symbol, sig_type, timestamp_ms):
    """کلید یکتای سیگنال = دقیقاً همان کلید ردیف جدول signal.

    ریشهٔ یک دسته باگ: record_activation/record_close ژورنال را با «کلید موتور»
    (مثل crypto_3_1790525695) به‌روز می‌کردند ولی sync_from_signal_table کلید
    ردیف جدول (crypto_futures:SUI/USDT-BUY-1790525695854) را می‌ساخت؛ نتیجه
    UPDATE بی‌صدا روی صفر ردیف و کهنه‌شدن ژورنال نسبت به جدول signal بود.
    """
    db_sym = tehran_display_symbol(symbol) if market == "tehran" else symbol
    return f"{market}:{db_sym}-{sig_type}-{int(timestamp_ms or 0)}"


def _max_signal_life_ms(sig):
    """طویل‌ترین عمر ممکن یک سیگنال ⇒ سقف مجاز بستن.

    اضطراری + (در صورت خوردن حد سود ۱) تایمرِ پس از آن. چون اگر حد سود ۱ در
    آخرین روزِ اضطراری بخورد، تایمرِ دوم هم از همان‌جا شروع می‌شود.
    """
    act = int(sig.get("activated_at") or 0)
    emer, after_tp1 = _timer_profile(sig)
    if act <= 0:
        return SIGNAL_ACTIVE_PERIOD_MS
    return emer + after_tp1


def _enforce_lifecycle_invariants(sig, log=False):
    """یک منبع حقیقت برای تایمرهای چرخهٔ حیات (خودترمیمی).

    تضمین: معاملهٔ واردشده (activated_at>0) دقیقاً ۳۰ روز مهلت و ۱۴ روز اضطراری
    دارد؛ سیگنالِ واردنشده فقط پنجرهٔ ۲ ساعتهٔ ورود را دارد. هر مقدار کهنه یا
    ناسازگار (مثل expires_at دوساعتهٔ یک ردیف ACTIVE که پیش‌تر باعث
    MARKET_CLOSE زودهنگام و سود ساختگی شده بود) همین‌جا اصلاح می‌شود.
    """
    fixed = []
    act = int(sig.get("activated_at") or 0)
    ts = int(sig.get("timestamp") or 0)
    exp = int(sig.get("expires_at") or 0)
    if act > 0:
        want_emer, after_tp1 = _timer_profile(sig)
        # تایمرِ پس از حد سود ۱ فقط وقتی حد سود ۱ خورده باشد معنا دارد
        tp1_at = int(sig.get("tp1_hit_at") or 0)
        want_exp = (tp1_at + after_tp1) if tp1_at > 0 else 0
        if exp != want_exp:
            sig["expires_at"] = want_exp
            fixed.append("expires_at")
        want_emer_at = act + want_emer
        if int(sig.get("emergency_at") or 0) != want_emer_at:
            sig["emergency_at"] = want_emer_at
            fixed.append("emergency_at")
    elif ts > 0:
        wait_ms = int(sig.get("wait_ms") or 0)
        if wait_ms > 0:
            # سیگنال موتور (مثلاً فارکس): پنجرهٔ انتظار = wait_bars×tf از صدور،
            # نه پنجرهٔ ۲ساعتهٔ تحلیلِ قبلی. اگر صف/ارتقا مقدار کهنه گذاشته
            # باشد همین‌جا به مقدار درست اصلاح می‌شود.
            want_exp = ts + min(wait_ms, SIGNAL_PENDING_MAX_MS)
            if exp != want_exp:
                sig["expires_at"] = want_exp
                fixed.append("expires_at")
        else:
            # سیگنال تحلیل: پنجرهٔ اول و تمدیدها هر بار ۲ ساعته است.
            max_exp = ts + SIGNAL_PENDING_MAX_MS
            if exp <= 0 or exp < ts or exp > max_exp:
                sig["expires_at"] = ts + SIGNAL_ENTRY_WINDOW_MS
                fixed.append("expires_at")
    if fixed and log:
        _log_lifecycle("REPAIR", sig.get("market") or "", sig,
                       f"fixed={','.join(fixed)} status={sig.get('status')}")
    return fixed


def _log_lifecycle(event, market, sig, extra=""):
    """هر گذار چرخهٔ حیات باید در لاگ دیده شود.

    نبودِ لاگ یعنی هر خرابی lifecycle (مثلاً MARKET_CLOSE زودهنگام) فقط از روی
    ردیف‌های DB قابل کشف بود و علتش نه. این لاگ مرجع عیب‌یابی آینده است.
    """
    if not _LIFECYCLE_LOG:
        return
    ts = time.strftime("%m-%d %H:%M:%S", time.gmtime())
    print(f"[signal] lifecycle {event} {ts}Z {market or sig.get('market') or '-'} "
          f"{sig.get('symbol')} id={sig.get('signal_id')} {extra}", flush=True)


def _journal_confidence(market, sig, current_price=0.0):
    """ثبت سیگنال در ژورنال یادگیری + کاهش اطمینان اگر سابقهٔ اخیر این نماد پر از استاپ باشد."""
    try:
        _conf, note = learning.adjust_confidence(market, sig.get("symbol", ""), sig.get("confidence", 0))
        if note:
            sig["confidence"] = _conf
            sig["filters"] = (list(sig.get("filters") or []) + [note])[:5]
        learning.record_open_signal(market, sig)
    except Exception as e:
        print(f"[learning] journal write failed: {e}")


def _close_active(market, symbol, status, current_price, now_ms, result_pnl=None):
    """بستن یک سیگنال باز: ثبت زمان و قیمت بستن + انتقال به تاریخچه."""
    active = _active_signals[market].get(symbol)
    if not active:
        return
    # تور ایمنی نهایی: یک معاملهٔ واردشده هرگز پیش از پایان پنجرهٔ ۳۰ روزه با
    # MARKET_CLOSE/EXPIRED تسویه نمی‌شود؛ تایمر کهنه (expiresAt چهارساعتهٔ ردیف
    # ACTIVE) اول خودترمیمی می‌شود تا معاملهٔ واقعی از دست نرود.
    act = int(active.get("activated_at") or 0)
    hold_ms = int(active.get("hold_ms") or 0)
    hold_close = (hold_ms > 0 and status == "MARKET_CLOSE"
                  and now_ms >= act + hold_ms)
    if act > 0 and status in ("MARKET_CLOSE", "EXPIRED") \
            and now_ms < act + _max_signal_life_ms(active) and not hold_close:
        _enforce_lifecycle_invariants(active, log=True)
        _log_lifecycle("REFUSE_CLOSE", market, active,
                       f"tried={status} age_days={(now_ms - act) // 86400000}")
        return
    active["status"] = status
    active["closed_at"] = now_ms
    if status == "EXPIRED":
        # سیگنالی که وارد نشده، معامله محسوب نمی‌شود: نه قیمت خروج دارد، نه سود/زیان.
        active["closed_price"] = 0
        active["result_pnl"] = 0.0
        active["result_pips"] = 0.0
    else:
        active["closed_price"] = current_price
        if result_pnl is not None:
            active["result_pnl"] = result_pnl
        # فارکس بر حسب پیپ هم نگه داشته می‌شود (روش استاندارد گزارش سیگنال)
        if market == "forex":
            kind = {"TP1_HIT": "TP1", "TP2_HIT": "TP2", "SL_HIT": "SL",
                    "BREAK_EVEN": "BREAK_EVEN", "MARKET_CLOSE": "MARKET"}.get(status)
            if kind:
                active["result_pips"] = _pnl_pips(active, current_price, kind)
    try:
        learning.record_close(active.get("signal_id"), status, active.get("closed_price"),
                              active.get("result_pnl"), active.get("closed_at"))
    except Exception as e:
        print(f"[learning] journal close failed: {e}")
    _log_lifecycle("CLOSE", market, active,
                   f"status={status} price={_round_price(current_price)} pnl={result_pnl}")
    _completed_signals[market].append(active.copy())
    if len(_completed_signals[market]) > 200:
        _completed_signals[market] = _completed_signals[market][-200:]
    del _active_signals[market][symbol]
    try:
        _collect_and_save_signals(market, invalidate=True)
    except Exception as e:
        print(f"[signal] immediate persist after close failed {market} {symbol}: {e!r}", flush=True)
    # جای خالی‌شده در سبد این سطل ⇒ بهترین سیگنال صف (بیشترین اطمینان) وارد
    # چرخهٔ ۲ساعتهٔ خودش میشود. فقط یک نقطهٔ فراخوانی، تا هر مسیر بستن
    # (TP/SL/سر به سر/۳۰ روز/۲۴ ساعته) رفتار یکسان داشته باشد.
    _promote_from_queue(market, current_price, now_ms)


def _promote_from_queue(market, current_price, now_ms):
    """جای خالی‌شده در سبد را به بهترین سیگنال صف می‌دهد (بیشترین اطمینان).
    فقط سیگنالی که واقعاً در سبد جا می‌شود وارد چرخهٔ ۲ساعته می‌شود."""
    if _promote_busy.is_set():
        return 0
    _promote_busy.set()
    promoted = 0
    try:
        _queue_prune(market, now_ms)
        for _ in range(10):
            alloc = _total_allocation_pct(market)
            cands = _queue_candidates(market, now_ms)
            if not cands:
                break
            picked = None
            for q in cands:
                if alloc + float(q.get("size_pct", 5.0) or 0) <= 100.0 + 1e-9:
                    picked = q
                    break
            if picked is None:
                break
            sym = picked.get("symbol")
            cand = dict(picked)
            # ساعت ۲۴ ساعته از لحظهٔ ورود به صف شمرده می‌شود، نه از ارتقا
            cand["timestamp"] = int(picked.get("queued_at", now_ms))
            cand["expires_at"] = cand["timestamp"] + (
                int(picked.get("wait_ms") or 0) or SIGNAL_ENTRY_WINDOW_MS)
            cand["rearms"] = 0
            global _queue_freeze
            _queue_freeze = True
            try:
                ok = _stamp_signal(market, cand, now_ms, current_price)
            finally:
                _queue_freeze = False
            if not ok:
                if sym in _watchlist[market]:
                    _signal_queue[market].pop(sym, None)
                continue
            _signal_queue[market].pop(sym, None)
            promoted += 1
            _log_lifecycle("QUEUE_PROMOTE", market, _active_signals[market].get(sym, cand),
                           "symbol=%s conf=%s size=%s waiting=%d" % (
                               sym, cand.get("confidence", 0),
                               _round_price(cand.get("size_pct", 0)),
                               len(_signal_queue[market])))
    finally:
        _promote_busy.clear()
    return promoted


def _pending_window_end(market, symbol, active, current_price, now_ms):
    """پایان پنجرهٔ انتظارِ ورود — چرخهٔ ۲ساعته تا سقف ۲۴ ساعت.
    قاعده: اگر سیگنالِ پشتِ درب با اطمینان ≥ این سیگنال باشد، جایگزینش می‌شود؛
    وگرنه همین سیگنال با پنجرهٔ ۲ ساعته تمدید می‌شود. در ۲۴ ساعت انقضای قطعی."""
    ts = int(active.get("timestamp") or now_ms)
    age_ms = now_ms - ts
    if age_ms >= SIGNAL_PENDING_MAX_MS:
        _log_lifecycle("PENDING_MAX_AGE", market, active,
                       "age_h=%d rearms=%s" % (age_ms // 3600000, active.get("rearms", 0)))
        _close_active(market, symbol, "EXPIRED", current_price, now_ms, 0.0)
        return "EXPIRED_24H"

    if int(active.get("wait_ms") or 0) > 0:
        _log_lifecycle("WAIT_BARS_EXPIRED", market, active,
                       "wait_bars=%s tf=%s" % (active.get("wait_bars"),
                                               active.get("timeframe") or "-"))
        _close_active(market, symbol, "EXPIRED", current_price, now_ms, 0.0)
        return "WAIT_BARS_EXPIRED"

    freed = float(active.get("size_pct", 5.0) or 0)
    alloc = _total_allocation_pct(market)
    best = None
    for q in _queue_candidates(market, now_ms, exclude=(symbol,)):
        need = float(q.get("size_pct", 5.0) or 0)
        if alloc - freed + need > 100.0 + 1e-9:
            continue
        if float(q.get("confidence", 0) or 0) >= float(active.get("confidence", 0) or 0):
            best = q
        break
    if best is not None:
        _log_lifecycle("REPLACED", market, active,
                       "by=%s conf=%s>=%s age_h=%d" % (
                           best.get("symbol"), best.get("confidence", 0),
                           active.get("confidence", 0), age_ms // 3600000))
        _close_active(market, symbol, "EXPIRED", current_price, now_ms, 0.0)
        return "REPLACED"

    active["expires_at"] = now_ms + SIGNAL_REARM_WINDOW_MS
    active["rearms"] = int(active.get("rearms") or 0) + 1
    _enforce_lifecycle_invariants(active, log=True)
    _log_lifecycle("REARM", market, active,
                   "rearms=%d age_h=%d next_in=2h waiting=%d" % (
                       active["rearms"], age_ms // 3600000, len(_signal_queue[market])))
    return "REARM"


def _update_signal_status(market, symbol, current_price, current_signal=None, hl=None, m1_bars=None):
    """پیشبرد چرخه حیات سیگنال بر اساس قیمت فعلی.

    current_signal: خروجی تازه analyze() برای همان نماد (می‌تواند None باشد).
    hl: (high, low) کندل تازه برای تشخیص لمس سایه‌ها (wick)؛ در پایش خودکار استفاده می‌شود.
    m1_bars: کندل‌های ۱ دقیقه‌ای بسته‌شده برای بررسی محافظه‌کارانه TP/SL.
    """
    active = _active_signals[market].get(symbol)
    if not active:
        return
    now_ms = int(time.time() * 1000)
    status = active.get("status")
    active["market_price"] = current_price
    # خودترمیمی در هر تیک: تایمرهای lifecycle همیشه با وضعیت واقعی هم‌خوان می‌مانند
    if status in _OPEN_STATES:
        _enforce_lifecycle_invariants(active, log=True)

    if status == "PENDING":
        # ۱) انقضای قطعی ۲۴ ساعته از صدور (چرخهٔ تمدید تمام شده)
        age_ms = now_ms - active.get("timestamp", now_ms)
        if age_ms >= SIGNAL_HARD_EXPIRY_MS:
            _close_active(market, symbol, "EXPIRED", current_price, now_ms, 0.0)
            return
        # ۱-الف) ابطال فرار قیمت: اگر قیمت پیش از لمس نقطهٔ ورود به هدف ۱ برسد،
        # برگشتِ بعدی دیگر پولبک نیست بلکه خطر اصلاح سنگین است ⇒ منقضی شود.
        st = active.get("type")
        if st == "BUY" and active.get("target1", 0) > 0:
            if _tick_price(current_price, hl, True) >= active["target1"]:
                _log_lifecycle("RUNAWAY_EXPIRED", market, active,
                               f"hit_tp1_before_entry price={current_price}")
                _close_active(market, symbol, "EXPIRED", current_price, now_ms)
                return
        if st == "SELL" and active.get("target1", 0) > 0:
            if _tick_price(current_price, hl, False) <= active["target1"]:
                _log_lifecycle("RUNAWAY_EXPIRED", market, active,
                               f"hit_tp1_before_entry price={current_price}")
                _close_active(market, symbol, "EXPIRED", current_price, now_ms)
                return
        # ۲) سقوط آزاد پیش از ورود: شکست حد ضرر در همان مرحلهٔ انتظار ریتست
        #    ⇒ منقضی می‌شود (مستقل از تحلیل تازه؛ پایش خودکار هم اجرا می‌کند).
        if st == "BUY" and active.get("stop_loss", 0) > 0 and _tick_price(current_price, hl, False) <= active["stop_loss"]:
            _log_lifecycle("FREEFALL_EXPIRED", market, active,
                           f"sl={_round_price(active.get('stop_loss'))} price={current_price}")
            _close_active(market, symbol, "EXPIRED", current_price, now_ms)
            return
        if st == "SELL" and active.get("stop_loss", 0) > 0 and _tick_price(current_price, hl, True) >= active["stop_loss"]:
            _log_lifecycle("FREEFALL_EXPIRED", market, active,
                           f"sl={_round_price(active.get('stop_loss'))} price={current_price}")
            _close_active(market, symbol, "EXPIRED", current_price, now_ms)
            return
        # ۳) قیمت به نقطه ورود رسید → فعال (شروع تایمر ۳۰ روزه)
        if _check_entry_hit(active, current_price, hl):
            # کول‌داون ۱۵ دقیقه‌ای: ورود بلافاصله پس از صدور ممنوع است.
            if now_ms - active.get("timestamp", now_ms) < SIGNAL_RETEST_COOLDOWN_MS:
                active["retest_wait"] = True
                return
            # تأیید کندل ۵ دقیقه‌ای: فقط پس از بسته شدن کندل در جهت شکست.
            if not _five_min_confirms(market, symbol, active.get("type"), active.get("entry_price", 0)):
                active["retest_wait"] = True
                return
            active["status"] = "ACTIVE"
            active["activated_at"] = now_ms
            active["entered_at"] = now_ms
            _emer_ms, _after_tp1_ms = _timer_profile(active)
            active["emergency_at"] = now_ms + _emer_ms
            # تایمرِ «پس از حد سود ۱» در لحظهٔ خوردن حد سود ۱ ساخته می‌شود
            active["expires_at"] = 0
            try:
                learning.record_activation(active.get("signal_id"), now_ms)
            except Exception as e:
                print(f"[learning] journal activation failed {market} {symbol}: {e!r}", flush=True)
            # مدرک لمس ورود در لاگ: کاربر باید بتواند بفهمد چرا سیگنال فعال شد
            _log_lifecycle("ENTRY", market, active,
                           f"entry={_round_price(active.get('entry_price'))} "
                           f"price={_round_price(current_price)} hl={hl} "
                           f"kind={active.get('type')}")
            _notify_signal_event("entry_touched", market, symbol, active)
            return
        # ۲-الف) پایان پنجرهٔ انتظارِ ورود: ۲ ساعته، بعد هر بار ۲ ساعته، تا ۲۴ ساعت.
        # این چک بعد از «رسیدن به ورود» است تا ورود در همان لحظهٔ پایان پنجره هم بپذیرد.
        if active.get("expires_at", 0) > 0 and active["expires_at"] < now_ms:
            _pending_window_end(market, symbol, active, current_price, now_ms)
            return
        # ۲ب) نزدیک شدن به نقطه ورود (یک بار برای هر سیگنال)
        if not active.get("near_fired"):
            _entry = active.get("entry_price", 0)
            _thr = 0.01 if _is_crypto_market(market) else 0.005
            if _entry > 0 and current_price > 0 and abs(current_price - _entry) / _entry <= _thr:
                active["near_fired"] = True
                _notify_signal_event("near_entry", market, symbol, active)
        # ۴) از دست رفتن شرایط صادر قبل از ورود → منقضی (فقط بعد از پایان مهلت ورود)
        age_ms = now_ms - active.get("timestamp", now_ms)
        if current_signal is None:
            if age_ms >= (int(active.get("wait_ms") or 0) or SIGNAL_ENTRY_WINDOW_MS):
                _close_active(market, symbol, "EXPIRED", current_price, now_ms)
            return
        cur_type = current_signal.get("type")
        if cur_type and cur_type != st and current_signal.get("confidence", 0) < SIGNAL_CONFIDENCE_FLOOR:
            _close_active(market, symbol, "EXPIRED", current_price, now_ms)
        return

    # وضعیت‌های باز پس از ورود: ACTIVE / EMERGENCY / TP1_HIT
    # ۰) پایان تایمرِ «حد سود ۱ خورده ولی حد سود ۲ نخورده» ⇒ تسویهٔ ۵۰٪ باقی‌مانده
    # با قیمت مارکت همان لحظه (نه هدف۱، چون سودی که رخ نداده نباید ثبت شود).
    if (active.get("expires_at", 0) > 0 and active["expires_at"] < now_ms
            and active.get("tp1_hit_at", 0) > 0):
        _close_active(market, symbol, "TP1_HIT", current_price, now_ms,
                      _pnl_pct_partial_tp1(active, current_price))
        return
    if status == "ACTIVE":
        if int(active.get("hold_ms") or 0) > 0 and \
                now_ms >= int(active.get("activated_at") or 0) + int(active["hold_ms"]):
            _log_lifecycle("HOLD_BARS_CLOSE", market, active,
                           "hold_bars=%s tf=%s" % (active.get("hold_bars"),
                                                   active.get("timeframe") or "-"))
            _close_active(market, symbol, "MARKET_CLOSE",
                          _settle_price(active, current_price, "MARKET"), now_ms,
                          _pnl_pct(active, _settle_price(active, current_price, "MARKET"), "MARKET"))
            return
        # ۱) در ۱۴ روزگی بدون حد سود/ضرر → اضطراری
        if active.get("emergency_at", 0) and now_ms >= active["emergency_at"]:
            active["status"] = "EMERGENCY"
        # ۲) حد سود و حد ضرر
        ht = _check_tp_sl_hit(active, current_price, hl, m1_bars)
        if ht == "TP1_HIT":
            active["status"] = "TP1_HIT"
            active["tp1_hit_at"] = now_ms
            active["stop_loss"] = active["entry_price"]
            _emer_ms, _after_tp1_ms = _timer_profile(active)
            active["expires_at"] = now_ms + _after_tp1_ms
            _log_lifecycle("TP1", market, active, f"price={_round_price(current_price)} hl={hl}")
            _notify_signal_event("tp_sl", market, symbol, active, "TP1_HIT")
            return
        if ht == "TP2_HIT":
            _tp2_price = _settle_price(active, current_price, "TP2")
            _pnl2 = (_pnl_pct_partial_tp1(active, _tp2_price)
                     if status == "TP1_HIT" else _pnl_pct(active, _tp2_price, "TP2"))
            _close_active(market, symbol, "TP2_HIT", _tp2_price, now_ms, _pnl2)
            _notify_signal_event("tp_sl", market, symbol, active, "TP2_HIT")
            return
        if ht == "SL_HIT":
            _close_active(market, symbol, "SL_HIT", _settle_price(active, current_price, "SL"), now_ms, _pnl_pct(active, _settle_price(active, current_price, "SL"), "SL"))
            _notify_signal_event("tp_sl", market, symbol, active, "SL_HIT")
        return

    if status == "EMERGENCY":
        # ۱) حد سود اول همچنان می‌تواند ببندد → TP1 (باز و قفل)
        if (active["type"] == "BUY" and _tick_price(current_price, hl, True) >= active.get("target1", 0)) or \
           (active["type"] == "SELL" and _tick_price(current_price, hl, False) <= active.get("target1", 0)):
            active["status"] = "TP1_HIT"
            active["tp1_hit_at"] = now_ms
            active["stop_loss"] = active["entry_price"]
            _emer_ms, _after_tp1_ms = _timer_profile(active)
            active["expires_at"] = now_ms + _after_tp1_ms
            return
        # ۲) بازگشت به نقطه ورود → سر به سر (برای BUY باید low به entry رسیده باشد)
        if active["type"] == "BUY" and _tick_price(current_price, hl, False) <= active.get("entry_price", 0):
            _close_active(market, symbol, "BREAK_EVEN", current_price, now_ms, 0.0)
            return
        if active["type"] == "SELL" and _tick_price(current_price, hl, True) >= active.get("entry_price", 0):
            _close_active(market, symbol, "BREAK_EVEN", current_price, now_ms, 0.0)
            return
        # ۳) حد ضرر
        if active["type"] == "BUY" and active.get("stop_loss", 0) > 0 and _tick_price(current_price, hl, False) <= active["stop_loss"]:
            _close_active(market, symbol, "SL_HIT", _settle_price(active, current_price, "SL"), now_ms, _pnl_pct(active, _settle_price(active, current_price, "SL"), "SL"))
        elif active["type"] == "SELL" and active.get("stop_loss", 0) > 0 and _tick_price(current_price, hl, True) >= active["stop_loss"]:
            _close_active(market, symbol, "SL_HIT", _settle_price(active, current_price, "SL"), now_ms, _pnl_pct(active, _settle_price(active, current_price, "SL"), "SL"))
        return

    if status == "TP1_HIT":
        # ۱) فرصت برای حد سود دوم (سود بیشتر)
        # چون اصل سرمایه در حد سود ۱ خارج شده، از ورود تا هدف۲ فقط **باقی‌ماندهٔ
        # سود** رشد می‌کند ⇒ نتیجه = سود حد سود ۱ × (هدف۲ ÷ حد سود ۱)، نه
        # درصدِ کلِ حرکت قیمت (که فرضِ «کاربر هیچ‌چیز خارج نکرده» می‌کرد).
        if (active["type"] == "BUY" and _tick_price(current_price, hl, True) >= active.get("target2", 0)) or \
           (active["type"] == "SELL" and _tick_price(current_price, hl, False) <= active.get("target2", 0)):
            _tp2_price = _settle_price(active, current_price, "TP2")
            _close_active(market, symbol, "TP2_HIT", _tp2_price, now_ms,
                          _pnl_pct_partial_tp1(active, _tp2_price))
            return
        if int(active.get("hold_ms") or 0) > 0 and \
                now_ms >= int(active.get("activated_at") or 0) + int(active["hold_ms"]):
            _log_lifecycle("HOLD_BARS_CLOSE_AFTER_TP1", market, active,
                           "hold_bars=%s tf=%s" % (active.get("hold_bars"),
                                                   active.get("timeframe") or "-"))
            _close_active(market, symbol, "TP1_HIT",
                          _settle_price(active, current_price, "MARKET"), now_ms,
                          _pnl_pct_partial_tp1(active, current_price))
            return
        # ۲) رسیدن به حد ضرر (بعد از TP1 برابر نقطهٔ ورود است) ⇒ بسته می‌شود
        # با قیمت سطح حد ضرر و چون TP1 خورده، نتیجه سود حد سود اول است نه ضرر.
        # با قیمت سطح حد ضرر؛ چون TP1 خورده، نتیجه سود حد سود اول است نه ضرر.
        if active["type"] == "BUY" and _tick_price(current_price, hl, False) <= active.get("entry_price", 0):
            sl_price = active.get("entry_price", 0) or current_price
            _close_active(market, symbol, "TP1_HIT", sl_price, now_ms, _pnl_pct_partial_tp1(active, sl_price))
            return
        if active["type"] == "SELL" and _tick_price(current_price, hl, True) >= active.get("entry_price", 0):
            sl_price = active.get("entry_price", 0) or current_price
            _close_active(market, symbol, "TP1_HIT", sl_price, now_ms, _pnl_pct_partial_tp1(active, sl_price))


def _notify_signal_event(event, market, symbol, active, status=None):
    """ارسال اعلان FCM برای رویداد چرخه حیات سیگنال (خطاها نادیده گرفته می‌شوند)."""
    if market not in SIGNAL_ALLOWED_BUCKETS:
        return
    try:
        import fcm_push
        name_fa = active.get("name_fa", "") or symbol
        # اعلان باید مثل رابط کاربری نام نمایشی داشته باشد، نه کلید داخلی
        # (مثلاً EUR/IRT به‌جای TEHRAN_price_eur و برای کریپتو نام فارسی/نماد نمایشی)
        disp = tehran_display_symbol(symbol) if market == "tehran" else symbol
        if event == "entry_touched":
            fcm_push.send_entry_touched(market, disp, name_fa)
        elif event == "near_entry":
            fcm_push.send_near_entry(market, disp, name_fa, active.get("entry_price", 0), active.get("market_price", 0))
        elif event == "tp_sl":
            pnl = active.get("result_pnl")
            pips = _fresh_forex_pips(active) if market == "forex" else None
            fcm_push.send_tp_sl(market, disp, name_fa, status or "", pnl, pips)
    except Exception as e:
        print(f"[fcm] {event} push failed: {e}")


# ─────────────────────── Indicators ───────────────────────

def last_valid(arr):
    for x in reversed(arr):
        if x is not None:
            return x
    return None


def sma(values, period):
    out = [None] * len(values)
    if len(values) < period:
        return out
    s = sum(values[:period])
    out[period - 1] = s / period
    for i in range(period, len(values)):
        s += values[i] - values[i - period]
        out[i] = s / period
    return out


def ema(values, period):
    n = len(values)
    out = [None] * n
    if n < period:
        return out
    k = 2.0 / (period + 1)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, n):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def rsi(closes, period=14):
    n = len(closes)
    out = [None] * n
    if n < period + 1:
        return out
    gains, losses = [], []
    for i in range(1, n):
        chg = closes[i] - closes[i - 1]
        gains.append(max(chg, 0.0))
        losses.append(max(-chg, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    if avg_loss > 0:
        out[period] = 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    else:
        out[period] = 100.0
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        out[i + 1] = 100.0 if avg_loss <= 0 else (
            100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
        )
    return out


def macd(closes, fast=12, slow=26, signal_period=9):
    n = len(closes)
    e_fast = ema(closes, fast)
    e_slow = ema(closes, slow)
    macd_line = [
        (a - b) if (a is not None and b is not None) else None
        for a, b in zip(e_fast, e_slow)
    ]
    valid = [m for m in macd_line if m is not None]
    if not valid:
        return [None] * n, [None] * n, [None] * n
    start = n - len(valid)
    sig_valid = ema(valid, signal_period)
    signal = [None] * (start + (len(valid) - len(sig_valid))) + sig_valid
    hist = [
        (m - s) if (m is not None and s is not None) else None
        for m, s in zip(macd_line, signal)
    ]
    return macd_line, signal, hist


def bollinger(closes, period=20, deviation=2.0):
    n = len(closes)
    mid = sma(closes, period)
    upper = [None] * n
    lower = [None] * n
    for i in range(period - 1, n):
        window = closes[i - period + 1:i + 1]
        mean = sum(window) / period
        variance = sum((x - mean) ** 2 for x in window) / period
        sd = variance ** 0.5
        upper[i] = mean + deviation * sd
        lower[i] = mean - deviation * sd
    return mid, upper, lower


def atr(candles, period=14):
    n = len(candles)
    out = [None] * n
    if n < period + 1:
        return out
    trs = []
    for i in range(1, n):
        h, l, pc = candles[i][2], candles[i][3], candles[i - 1][4]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    seed = sum(trs[:period]) / period
    out[period] = seed
    prev = seed
    for i in range(period, len(trs)):
        prev = (prev * (period - 1) + trs[i]) / period
        out[i + 1] = prev
    return out


_ANALYSIS_FA_MONTHS = [
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
]


def _analysis_gregorian_to_jalali(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy if gm > 2 else gy - 1
    days = 355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + \
        ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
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


def _analysis_price(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    if f == int(f) and abs(f) < 1e15:
        return int(f)
    return float(f"{f:.9g}")


def _analysis_round(v, nd=2):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return round(f, nd)


def _analysis_last(series):
    for i in range(len(series) - 1, -1, -1):
        if series[i] is not None:
            return series[i]
    return None


def _analysis_market_candles(symbol):
    """(market, key, name, candles) را برای نماد برمی‌گرداند یا None."""
    raw = (symbol or "").strip()
    if not raw:
        return None
    key = None
    try:
        key = _resolve_tehran_candle_key(raw)
    except Exception:
        key = None
    if key:
        name = raw
        try:
            conn = _db_connect(timeout=8)
            try:
                bare = key[7:] if key.upper().startswith("TEHRAN_") else key
                row = conn.execute(
                    "SELECT name FROM iran_market WHERE UPPER(id)=UPPER(?) LIMIT 1",
                    (bare,)).fetchone()
                if row and row[0]:
                    name = str(row[0])
            finally:
                conn.close()
        except Exception:
            pass
        best = []
        for tf in ("1d", "4h", "1h"):
            try:
                rows = _tehran_klines(key, tf, 400)
            except Exception:
                rows = None
            if rows and len(rows) > len(best):
                best = rows
                if len(rows) >= 200:
                    break
        return ("tehran", key, name, list(best or []))
    try:
        is_fx = is_forex_symbol(raw)
    except Exception:
        is_fx = False
    if is_fx:
        pair = raw.strip().upper().replace("-", "/")
        if pair in ("GCF", "GC=F"):
            pair = "GC=F"
        name = dict(FOREX_PAIRS).get(pair, pair)
        rows = []
        try:
            from market_archive import load_candles
            rows = load_candles("forex", pair, "1d", 400) or []
        except Exception:
            rows = []
        if len(rows) < 60:
            try:
                live = fetch_forex_klines_cached(pair, "1d", 400)
                if live and len(live) > len(rows):
                    rows = live
            except Exception:
                pass
        if len(rows) < 60:
            try:
                hourly = fetch_forex_klines_cached(pair, "1h", 1000)
                agg = _aggregate_klines(hourly, 24, 3600000)
                if agg and len(agg) > len(rows):
                    rows = agg
            except Exception:
                pass
        return ("forex", pair, name, list(rows or []))
    try:
        is_crypto = is_binance_symbol(raw)
    except Exception:
        is_crypto = False
    if is_crypto:
        bsym = to_binance_symbol(raw)
        name = dict(COINS).get(bsym, raw.upper())
        rows = []
        try:
            from market_archive import load_candles
            rows = load_candles("crypto", bsym, "1d", 400) or []
        except Exception:
            rows = []
        if len(rows) < 60:
            try:
                live = _fetch_crypto_klines(bsym, "1d", 400)
                if live:
                    live = lbank_source.merge_live(bsym, "1d", live)
                if live and len(live) > len(rows):
                    rows = live
            except Exception:
                pass
        return ("crypto", bsym, name, list(rows or []))
    return None


def _analysis_pivots(candles, lookback=180, wing=2):
    seq = candles[-lookback:]
    highs, lows = [], []
    n = len(seq)
    for i in range(wing, n - wing):
        h = seq[i][2]
        l = seq[i][3]
        if all(seq[j][2] <= h for j in range(i - wing, i + wing + 1)):
            highs.append(h)
        if all(seq[j][3] >= l for j in range(i - wing, i + wing + 1)):
            lows.append(l)
    return highs, lows


def _analysis_unique(values, pct=0.005):
    out = []
    for v in values:
        if v <= 0:
            continue
        if all(abs(v - u) / max(u, 1e-12) > pct for u in out):
            out.append(v)
    return out


def build_symbol_analysis(symbol):
    """تحلیل تکنیکال اختصاصی یک نماد (کریپتو/فارکس/تهران)."""
    base = {
        "success": True,
        "available": False,
        "symbol": (symbol or "").strip(),
        "name": (symbol or "").strip(),
        "market": "",
        "message": "تحلیل این نماد فعلاً در دسترس نیست",
        "generated_at": datetime.now(timezone.utc).astimezone(
            timezone(timedelta(hours=3, minutes=30))).strftime("%Y-%m-%d %H:%M:%S"),
    }
    try:
        resolved = _analysis_market_candles(symbol)
    except Exception as e:
        print(f"[analysis] resolve failed {symbol}: {e!r}", flush=True)
        resolved = None
    if not resolved:
        return base
    market, key, name, raw_candles = resolved
    base["symbol"] = key or base["symbol"]
    base["name"] = name or base["symbol"]
    base["market"] = market

    candles = []
    for k in raw_candles or []:
        try:
            ts = int(k[0])
            o, h, l, c, v = (float(k[1]), float(k[2]), float(k[3]),
                             float(k[4]), float(k[5] or 0))
        except (TypeError, ValueError, IndexError):
            continue
        if ts <= 0 or min(o, h, l, c) <= 0:
            continue
        candles.append((ts, o, h, l, c, v))
    candles.sort(key=lambda x: x[0])
    dedup = {}
    for k in candles:
        dedup[int(k[0])] = k
    candles = [dedup[t] for t in sorted(dedup)]

    if len(candles) < 30:
        return base

    closes = [k[4] for k in candles]
    price = closes[-1]

    s20 = sma(closes, 20)
    s50 = sma(closes, 50)
    s125 = sma(closes, 125)
    s200 = sma(closes, 200)
    sma20 = _analysis_last(s20)
    sma50 = _analysis_last(s50)
    sma125 = _analysis_last(s125)
    sma200 = _analysis_last(s200)

    def _trend(ma):
        if not ma or ma <= 0:
            return "خنثی"
        diff = (price - ma) / ma * 100.0
        if diff > 1.0:
            return "صعودی"
        if diff < -1.0:
            return "نزولی"
        return "خنثی"

    trend = {
        "short": _trend(sma20),
        "mid": _trend(sma50),
        "long": _trend(sma200),
        "price": _analysis_price(price),
        "sma20": _analysis_price(sma20),
        "sma50": _analysis_price(sma50),
        "sma125": _analysis_price(sma125),
        "sma200": _analysis_price(sma200),
    }

    cross = None
    cross_bars = None
    for i in range(1, len(closes)):
        a0, b0 = s50[i - 1], s200[i - 1]
        a1, b1 = s50[i], s200[i]
        if None in (a0, b0, a1, b1):
            continue
        if a0 <= b0 and a1 > b1:
            cross, cross_bars = "golden", len(closes) - 1 - i
        elif a0 >= b0 and a1 < b1:
            cross, cross_bars = "death", len(closes) - 1 - i
    if cross is None and sma50 and sma200:
        cross = "golden" if sma50 > sma200 else "death"
    trend["cross"] = cross
    trend["cross_ago"] = cross_bars
    trend["cross_recent"] = bool(cross_bars is not None and cross_bars <= 10)

    rsi_val = _analysis_last(rsi(closes, 14))
    macd_line, macd_signal, macd_hist = macd(closes, 12, 26, 9)
    macd_v = _analysis_last(macd_line)
    macd_s = _analysis_last(macd_signal)
    macd_h = _analysis_last(macd_hist)
    bb_mid, bb_up, bb_low = bollinger(closes, 20, 2.0)
    bb_m = _analysis_last(bb_mid)
    bb_u = _analysis_last(bb_up)
    bb_l = _analysis_last(bb_low)
    bb_pos = None
    if bb_u is not None and bb_l is not None and bb_u > bb_l:
        bb_pos = (price - bb_l) / (bb_u - bb_l) * 100.0
    momentum = {
        "rsi": _analysis_round(rsi_val, 1),
        "rsi_state": (
            "اشباع خرید" if rsi_val is not None and rsi_val >= 70
            else "اشباع فروش" if rsi_val is not None and rsi_val <= 30
            else "خنثی" if rsi_val is not None else "نامشخص"),
        "macd": _analysis_price(macd_v),
        "macd_signal": _analysis_price(macd_s),
        "macd_hist": _analysis_price(macd_h),
        "macd_state": (
            "بالای خط سیگنال" if (macd_v is not None and macd_s is not None and macd_v > macd_s)
            else "پایین خط سیگنال" if macd_v is not None and macd_s is not None
            else "نامشخص"),
        "bollinger_mid": _analysis_price(bb_m),
        "bollinger_upper": _analysis_price(bb_u),
        "bollinger_lower": _analysis_price(bb_l),
        "bollinger_position": _analysis_round(bb_pos, 1),
        "bollinger_state": (
            "نزدیک سقف" if bb_pos is not None and bb_pos >= 80
            else "نزدیک کف" if bb_pos is not None and bb_pos <= 20
            else "میانه" if bb_pos is not None else "نامشخص"),
    }

    window = candles[-180:]
    period_high = max(k[2] for k in window)
    period_low = min(k[3] for k in window)
    highs, lows = _analysis_pivots(candles)
    resist = _analysis_unique(sorted([x for x in highs if x > price * 1.0005]))[:2]
    support = _analysis_unique(sorted([x for x in lows if x < price * 0.9995], reverse=True))[:2]
    if not resist and period_high > price:
        resist = [period_high]
    if not support and period_low < price:
        support = [period_low]

    def _level(v):
        return {
            "price": _analysis_price(v),
            "distance_pct": _analysis_round((v - price) / price * 100.0, 2),
        }

    levels = {
        "resistance": [_level(v) for v in resist],
        "support": [_level(v) for v in support],
        "period_high": _analysis_price(period_high),
        "period_low": _analysis_price(period_low),
    }

    atr_val = _analysis_last(atr(candles, 14))
    atr_pct = (atr_val / price * 100.0) if atr_val else None
    changes = []
    for i in range(1, len(closes)):
        if closes[i - 1] > 0:
            changes.append((closes[i] - closes[i - 1]) / closes[i - 1] * 100.0)
    max_gain = max(changes) if changes else None
    max_loss = min(changes) if changes else None
    volatility = {
        "atr": _analysis_price(atr_val),
        "atr_pct": _analysis_round(atr_pct, 2),
        "max_gain_pct": _analysis_round(max_gain, 2),
        "max_loss_pct": _analysis_round(max_loss, 2),
        "suggested_sl_pct": _analysis_round((atr_pct or 0) * 1.5, 2),
    }

    # شاخص ترس و طمع اختصاصی نماد (۰ تا ۱۰۰)
    rsi_score = rsi_val if rsi_val is not None else 50.0
    vol_score = 50.0 if atr_pct is None else max(0.0, min(100.0, 100.0 - atr_pct * 20.0))
    if sma125 and sma125 > 0:
        dist_pct = (price - sma125) / sma125 * 100.0
        dist_score = max(0.0, min(100.0, 50.0 + dist_pct * 2.5))
    else:
        dist_pct = 0.0
        dist_score = 50.0
    if period_high > period_low:
        pos_score = max(0.0, min(100.0, (price - period_low) / (period_high - period_low) * 100.0))
    else:
        pos_score = 50.0
    fg_value = rsi_score * 0.35 + vol_score * 0.25 + dist_score * 0.25 + pos_score * 0.15
    fg_value = max(0.0, min(100.0, fg_value))
    if fg_value < 25:
        fg_label = "ترس شدید"
    elif fg_value < 45:
        fg_label = "ترس"
    elif fg_value <= 55:
        fg_label = "خنثی"
    elif fg_value <= 75:
        fg_label = "طمع"
    else:
        fg_label = "طمع شدید"
    fear_greed = {
        "value": _analysis_round(fg_value, 1),
        "label": fg_label,
        "components": {
            "rsi": _analysis_round(rsi_score, 1),
            "volatility": _analysis_round(vol_score, 1),
            "distance_sma125": _analysis_round(dist_score, 1),
            "period_position": _analysis_round(pos_score, 1),
        },
    }

    def _return_days(days):
        target = int(candles[-1][0]) - days * 86400000
        base_close = None
        for k in reversed(candles[:-1]):
            if int(k[0]) <= target:
                base_close = float(k[4])
                break
        if base_close is None:
            if len(closes) > days:
                base_close = closes[-1 - days]
            else:
                return None
        if base_close <= 0:
            return None
        return _analysis_round((price - base_close) / base_close * 100.0, 2)

    returns = {
        "d7": _return_days(7),
        "d30": _return_days(30),
        "d90": _return_days(90),
    }

    monthly_buckets = {}
    for k in candles:
        d = datetime.fromtimestamp(int(k[0]) / 1000.0, timezone.utc)
        mk = (d.year, d.month)
        entry = monthly_buckets.get(mk)
        if entry is None:
            monthly_buckets[mk] = [float(k[1]), float(k[4])]
        else:
            entry[1] = float(k[4])
    monthly = []
    for (y, m) in sorted(monthly_buckets.keys()):
        first_open, last_close = monthly_buckets[(y, m)]
        if first_open <= 0:
            continue
        jy, jm, _jd = _analysis_gregorian_to_jalali(y, m, 1)
        monthly.append({
            "label": f"{_ANALYSIS_FA_MONTHS[jm - 1]} {jy}",
            "pct": _analysis_round((last_close - first_open) / first_open * 100.0, 2),
        })
    monthly = monthly[-12:]

    base.update({
        "available": True,
        "message": "ok",
        "candle_count": len(candles),
        "last_candle_at": int(candles[-1][0]),
        "trend": trend,
        "momentum": momentum,
        "levels": levels,
        "volatility": volatility,
        "fear_greed": fear_greed,
        "returns": returns,
        "monthly_returns": monthly,
    })
    base.pop("message", None)
    return base


def adx(candles, period=14):
    n = len(candles)
    out = [None] * n
    if n < period + 1:
        return out
    trs, plus, minus = [], [], []
    for i in range(1, n):
        h, l = candles[i][2], candles[i][3]
        pc, ph, pl = candles[i - 1][4], candles[i - 1][2], candles[i - 1][3]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        up = h - ph
        dn = pl - l
        plus.append(up if (up > dn and up > 0) else 0.0)
        minus.append(dn if (dn > up and dn > 0) else 0.0)
    m = len(trs)
    if m < period:
        return out

    def dx_value(atr_v, ap, am):
        if atr_v <= 0:
            return 0.0
        pdi = 100.0 * ap / atr_v
        mdi = 100.0 * am / atr_v
        s = pdi + mdi
        return 100.0 * abs(pdi - mdi) / s if s > 0 else 0.0

    atr_v = sum(trs[:period]) / period
    a_plus = sum(plus[:period]) / period
    a_minus = sum(minus[:period]) / period
    out[period] = dx_value(atr_v, a_plus, a_minus)
    for i in range(period, m):
        atr_v = (atr_v * (period - 1) + trs[i]) / period
        a_plus = (a_plus * (period - 1) + plus[i]) / period
        a_minus = (a_minus * (period - 1) + minus[i]) / period
        out[i + 1] = dx_value(atr_v, a_plus, a_minus)

    vals = [d for d in out if d is not None]
    if len(vals) >= period:
        seed = sum(vals[:period]) / period
        out[period + period - 1] = seed
        for k in range(1, len(vals) - period + 1):
            seed = (seed * (period - 1) + vals[period + k - 1]) / period
            out[period + period - 1 + k] = seed
    return out


# ─────────────────────── Signal Strategy ───────────────────────

def _round_price(v):
    """گرد کردن هوشمند قیمت: برای اعداد کوچک (شیبا و ...) دقت بیشتری نگه دارد."""
    try:
        if v is None or v == 0:
            return 0.0
        v = float(v)
        if abs(v) < 0.001:
            return round(v, 12)
        if abs(v) < 1:
            return round(v, 8)
        return round(v, 6)
    except (TypeError, ValueError):
        return 0.0


def _crypto_profile(market, atr_v, last_close, entry_price, target1, target2, now_ms, stop_loss=0.0):
    """پروفایل سیگنال برای هر سطل کریپتو.

    اسپات: بدون اهرم (leverage=1) — برای نوسان بالا که اهرم خطرناک است.
    فیوچرز: اهرم پویا از فاصلهٔ حدضرر: leverage = min(5, max(1, int(4.5 / sl_pct))).
    هر دو سبد، آستانهٔ امتیاز و وضعیت مستقل دارند؛ فقط محاسبهٔ اندیکاتورها مشترک است.
    """
    p1 = abs((target1 - entry_price) / entry_price * 100.0)
    p2 = abs((target2 - entry_price) / entry_price * 100.0)
    if market == "crypto_futures":
        sl_pct = (abs(entry_price - stop_loss) / entry_price * 100.0
                  if (entry_price and stop_loss) else 0.0)
        if sl_pct > 0:
            leverage = min(GOLDEN_LEVERAGE_MAX,
                           max(1, int((GOLDEN_LEVERAGE_BASE / sl_pct) + 1e-9)))
        else:
            vol_pct = (atr_v / last_close * 100.0) if (atr_v and atr_v > 0) else 1.0
            if vol_pct >= 1.5:
                leverage = 2
            elif vol_pct >= 0.9:
                leverage = 3
            else:
                leverage = 5
        market_type = "futures"
    else:
        market_type, leverage = "spot", 1
    return {
        "market_type": market_type, "leverage": leverage,
        "profit_target1": round(p1, 2), "profit_target2": round(p2, 2),
        "profit_target1_lev": round(p1 * leverage, 2),
        "profit_target2_lev": round(p2 * leverage, 2),
        "expires_at": now_ms + SIGNAL_ENTRY_WINDOW_MS,
        "_atr_pct": round((atr_v / last_close * 100.0) if (atr_v and atr_v > 0) else 0.0, 3),
    }




def _apply_bucket_profile(signal, market, atr_v, last_close, now_ms):
    """اعمال پروفایل سطل. سطوح ورود/حدضرر/هدف از پرایس‌اکشن می آیند و دست نمی خورند."""
    out = dict(signal)
    out.update(_crypto_profile(market, atr_v, last_close, out.get("entry_price", 0),
                               out.get("target1", 0), out.get("target2", 0), now_ms,
                               out.get("stop_loss", 0)))
    if market == "crypto_futures":
        entry = float(out.get("entry_price") or 0)
        sl = float(out.get("stop_loss") or 0)
        if entry > 0 and sl > 0 and abs(entry - sl) / entry * 100.0 > _max_sl_pct_for_tf(out.get("timeframe")):
            return None
    wait_ms = int(out.get("_wait_ms") or 0)
    if wait_ms > 0:
        out["expires_at"] = now_ms + wait_ms
    return out


GOLDEN_TP1_R = 1.5
GOLDEN_TP2_R = 3.0
GOLDEN_VOLUME_MULT = 1.2
GOLDEN_EMA_TREND = 200
GOLDEN_MAX_SL_PCT = 2.2
GOLDEN_LEVERAGE_BASE = 4.5
GOLDEN_LEVERAGE_MAX = 5
SL_MAX_PCT_BY_TF = {"15m": 1.5, "1h": 2.5, "4h": 4.5}


def _max_sl_pct_for_tf(tf):
    return SL_MAX_PCT_BY_TF.get(str(tf or "").strip(), GOLDEN_MAX_SL_PCT)


def _enforce_sl_floor(entry, stop, tp1, tp2, atr_v, stype):
    try:
        entry = float(entry or 0)
        stop = float(stop or 0)
        tp1 = float(tp1 or 0)
        tp2 = float(tp2 or 0)
        atr_v = float(atr_v or 0)
    except (TypeError, ValueError):
        return entry, stop, tp1, tp2
    if entry <= 0 or stop <= 0 or atr_v <= 0:
        return entry, stop, tp1, tp2
    floor = _MIN_SL_ATR * atr_v
    risk = abs(entry - stop)
    if risk >= floor:
        return entry, stop, tp1, tp2
    risk = floor
    if stype == "BUY":
        stop = entry - risk
        tp1 = entry + GOLDEN_TP1_R * risk
        tp2 = entry + GOLDEN_TP2_R * risk
    else:
        stop = entry + risk
        tp1 = entry - GOLDEN_TP1_R * risk
        tp2 = entry - GOLDEN_TP2_R * risk
    return entry, stop, tp1, tp2


def analyze(closes, market, symbol, name_fa, candles=None, timeframe="1h"):
    """پرایساکشن خالص: شکست سقف/کف ۲۴ ساعته با استاپ در نقطه میانی رنج و تایید حجم و روند، ورود ریتست دقیق، TP1=1.5R و TP2=3R."""
    # تهران با تاریخچهٔ محدود (≈۲۱۶ کندل ۱ساعته) هم باید کار کند؛ نیاز به ۲۵۰
    # کندل یا حجم واقعی ندارد. برای تهران EMA50 و حداقل ۵۰ کندل کافی است.
    min_bars = 50 if market == "tehran" else 25
    if not candles or len(candles) < min_bars:
        return None
    highs = [k[2] for k in candles]
    lows = [k[3] for k in candles]
    prev_24_high = max(highs[-25:-1])
    prev_24_low = min(lows[-25:-1])
    range_span = prev_24_high - prev_24_low
    if range_span <= 0:
        return None
    last_close = candles[-1][4]
    if not last_close or last_close <= 0:
        return None
    if last_close > prev_24_high:
        stype = "BUY"
    elif last_close < prev_24_low:
        stype = "SELL"
    else:
        return None

    ema_period = 50 if market == "tehran" else GOLDEN_EMA_TREND
    ema200_v = last_valid(ema(closes, ema_period))
    if ema200_v is None:
        return None
    if stype == "BUY" and last_close <= ema200_v:
        return None
    if stype == "SELL" and last_close >= ema200_v:
        return None

    volumes = [float(k[5]) if len(k) > 5 and k[5] is not None else 0.0 for k in candles]
    vol_sma20 = last_valid(sma(volumes, 20))
    last_volume = volumes[-1] if volumes else 0.0
    vol_ratio = (last_volume / vol_sma20) if (vol_sma20 and vol_sma20 > 0) else None
    # تهران حجم معتبری از tgju/snapshots ندارد (volume=0)؛ فیلتر حجم نباید
    # تمام سیگنال‌های آن را رد کند.
    if market != "tehran" and vol_ratio is not None and vol_ratio < GOLDEN_VOLUME_MULT:
        return None

    if stype == "BUY":
        entry_price = prev_24_high
        mid_point = prev_24_low + (0.5 * range_span)
        risk = abs(entry_price - mid_point)
        stop_loss = mid_point
        target1 = entry_price + (GOLDEN_TP1_R * risk)
        target2 = entry_price + (GOLDEN_TP2_R * risk)
        penetration = (last_close - prev_24_high) / range_span * 100.0
        filters = [
            "شکست سقف ۲۴ ساعته با تایید حجم و روند",
            "ورود با لیمیت ریتست دقیق سقف",
            f"ابطال در صورت لمس {_round_price(target1)} قبل از ورود",
        ]
    else:
        entry_price = prev_24_low
        mid_point = prev_24_high - (0.5 * range_span)
        risk = abs(mid_point - entry_price)
        stop_loss = mid_point
        target1 = entry_price - (GOLDEN_TP1_R * risk)
        target2 = entry_price - (GOLDEN_TP2_R * risk)
        penetration = (prev_24_low - last_close) / range_span * 100.0
        filters = [
            "شکست کف ۲۴ ساعته با تایید حجم و روند",
            "ورود با لیمیت ریتست دقیق کف",
            f"ابطال در صورت لمس {_round_price(target1)} قبل از ورود",
        ]
    sl_pct = abs(entry_price - stop_loss) / entry_price * 100.0
    max_sl_pct = _max_sl_pct_for_tf(timeframe)
    if _is_crypto_market(market) and sl_pct > max_sl_pct:
        print(f"[signal] reject {symbol}: SL {sl_pct:.2f}% > {max_sl_pct}%", flush=True)
        return None
    range_pct = range_span / entry_price * 100.0
    atr_v = last_valid(atr(candles, 14))
    now_ms = int(time.time() * 1000)
    score = 6
    confidence = 40 + 10 * score
    snap = {
        "close": round(float(last_close), 8),
        "range_high": round(float(prev_24_high), 8),
        "range_low": round(float(prev_24_low), 8),
        "range_span": round(float(range_span), 8),
        "range_pct": round(float(range_pct), 3),
        "penetration_pct": round(float(penetration), 3),
        "risk": round(float(risk), 8),
        "atr": round(float(atr_v), 8) if atr_v is not None else None,
        "ema200": round(float(ema200_v), 8),
        "ema_period": ema_period,
        "vol_ratio": round(float(vol_ratio), 3) if vol_ratio is not None else None,
        "score": score,
        "timeframe": timeframe,
        "strategy": "golden_mix_1",
        "ts": int(time.time()),
    }
    signal = {
        "symbol": (("BTC" if symbol == "BTCUSDT" else symbol.replace("USDT", "")) + "/USDT")
        if _is_crypto_market(market) else symbol,
        "name_fa": name_fa,
        "type": stype,
        "entry_price": _round_price(entry_price),
        "stop_loss": _round_price(stop_loss),
        "target1": _round_price(target1),
        "target2": _round_price(target2),
        "score": score,
        "confidence": confidence,
        "size_pct": _signal_size_pct(confidence),
        "filters": filters,
        "timestamp": now_ms,
        "timeframe": timeframe,
        "strategy": "golden_mix_1",
        "entry_mode": "pullback",
        "_snap": snap,
        "_atr": atr_v,
        "_last_close": last_close,
        "_h24": prev_24_high,
        "_l24": prev_24_low,
        "_range_span": range_span,
        "_range_pct": range_pct,
        "_penetration_pct": penetration,
        "_risk": risk,
        "_sl_pct": sl_pct,
        "_ema200": ema200_v,
        "_vol_ratio": vol_ratio,
    }
    if _is_crypto_market(market):
        signal.update(_crypto_profile(market, atr_v, last_close, entry_price,
                                      target1, target2, now_ms, stop_loss))
    else:
        p1 = abs((target1 - entry_price) / entry_price * 100.0)
        p2 = abs((target2 - entry_price) / entry_price * 100.0)
        if market == "tehran":
            market_type, leverage = "tehran", 1
        else:
            market_type, leverage = "forex", 1
        signal.update({
            "market_type": market_type, "leverage": leverage,
            "profit_target1": round(p1, 2), "profit_target2": round(p2, 2),
            "profit_target1_lev": round(p1 * leverage, 2),
            "profit_target2_lev": round(p2 * leverage, 2),
            "expires_at": now_ms + SIGNAL_ENTRY_WINDOW_MS,
        })
    return signal


def _build_engine_signal(market, symbol, name_fa, tf, engine, stype, entry, stop,
                         tp1, tp2, atr_v, last_close, level_high, level_low,
                         penetration, filters, quality, extra_snap=None):
    try:
        entry = float(entry or 0)
        stop = float(stop or 0)
        tp1 = float(tp1 or 0)
        tp2 = float(tp2 or 0)
        last_close = float(last_close or 0)
    except (TypeError, ValueError):
        return None
    if entry <= 0 or stop <= 0 or tp1 <= 0 or tp2 <= 0 or last_close <= 0:
        return None
    entry, stop, tp1, tp2 = _enforce_sl_floor(entry, stop, tp1, tp2, atr_v, stype)
    sl_pct = abs(entry - stop) / entry * 100.0
    max_sl_pct = _max_sl_pct_for_tf(tf)
    if sl_pct > max_sl_pct or sl_pct <= 0:
        print(f"[signal] reject {symbol} {tf} {engine}: SL {sl_pct:.2f}% > {max_sl_pct}%", flush=True)
        return None
    params = dict(ENGINE_TF_PARAMS[tf])
    # فارکس به پنجرهٔ ورود طولانیتری نیاز دارد تا لیمیت نزدیک به بازار فرصت پر شدن
    # داشته باشد؛ همان wait_bars در signal/DB ذخیره و توسط lifecycle هم رعایت میشود.
    if market == "forex":
        params["wait_bars"] = FOREX_WAIT_BARS.get(tf, params["wait_bars"])
    now_ms = int(time.time() * 1000)
    wait_ms = min(params["wait_bars"] * _tf_ms(tf), SIGNAL_PENDING_MAX_MS)
    hold_ms = params["hold_bars"] * _tf_ms(tf)
    span = max(float(level_high or 0) - float(level_low or 0), 0.0)
    range_pct = (span / entry * 100.0) if entry else 0.0
    score = 6
    confidence = 40 + 10 * score
    marker = "engine=%s wait_bars=%d hold_bars=%d lookback=%d" % (
        engine, params["wait_bars"], params["hold_bars"], params["lookback"])
    # مارکر باید اول باشد: دروازهٔ مدل فیلترها را به ۵ مورد کوتاه می‌کند و
    # اگر مارکر آخر باشد حذف می‌شود؛ نتیجه، ری‌کالیبراسیون اشتباه سیگنال v2
    # در ری‌استارت و بازنویسی entry/SL است (باگ واقعی AVAX).
    fl = [marker] + list(filters or [])
    snap = {
        "close": round(last_close, 8),
        "range_high": round(float(level_high or 0), 8),
        "range_low": round(float(level_low or 0), 8),
        "range_span": round(span, 8),
        "range_pct": round(range_pct, 3),
        "penetration_pct": round(float(penetration or 0), 3),
        "risk": round(abs(entry - stop), 8),
        "atr": round(float(atr_v), 8) if atr_v is not None else None,
        "sl_pct": round(sl_pct, 3),
        "score": score,
        "timeframe": tf,
        "engine": engine,
        "strategy": "multi_engine_v1",
        "params": dict(params),
        "ts": int(time.time()),
    }
    if extra_snap:
        snap.update(extra_snap)
    disp_symbol = ((("BTC" if symbol == "BTCUSDT" else symbol.replace("USDT", "")) + "/USDT")
                   if _is_crypto_market(market) else symbol)
    signal = {
        "symbol": disp_symbol, "name_fa": name_fa, "type": stype,
        "entry_price": _round_price(entry), "stop_loss": _round_price(stop),
        "target1": _round_price(tp1), "target2": _round_price(tp2),
        "score": score, "confidence": confidence,
        "size_pct": _signal_size_pct(confidence), "filters": fl,
        "timestamp": now_ms, "timeframe": tf, "strategy": "multi_engine_v1",
        "engine": engine, "_engine": engine, "entry_mode": "pullback",
        "_snap": snap, "_atr": atr_v, "_last_close": last_close,
        "_h24": float(level_high or 0), "_l24": float(level_low or 0),
        "_range_span": span, "_range_pct": range_pct,
        "_penetration_pct": float(penetration or 0), "_risk": abs(entry - stop),
        "_sl_pct": sl_pct, "_quality": round(float(quality or 0), 4),
        "_wait_ms": wait_ms, "wait_ms": wait_ms,
        "_hold_ms": hold_ms, "hold_ms": hold_ms,
        "_tf_ms": _tf_ms(tf), "_params": dict(params),
    }
    if _is_crypto_market(market):
        signal.update(_crypto_profile("crypto_futures", atr_v, last_close, entry,
                                      tp1, tp2, now_ms, stop))
    else:
        p1 = abs((tp1 - entry) / entry * 100.0)
        p2 = abs((tp2 - entry) / entry * 100.0)
        lev = min(GOLDEN_LEVERAGE_MAX,
                  max(1, int((GOLDEN_LEVERAGE_BASE / sl_pct) + 1e-9)))
        signal.update({
            "market_type": "forex", "leverage": lev,
            "profit_target1": round(p1, 2), "profit_target2": round(p2, 2),
            "profit_target1_lev": round(p1 * lev, 2),
            "profit_target2_lev": round(p2 * lev, 2),
        })
    signal["expires_at"] = now_ms + wait_ms
    return signal


def _engine_breakout_retest(candles, market, tf, symbol, name_fa):
    p = ENGINE_TF_PARAMS[tf]
    lb = p["lookback"]
    bars = _closed_bars(candles, tf)
    if len(bars) < max(205, lb + 2):
        return None
    highs = [float(k[2]) for k in bars]
    lows = [float(k[3]) for k in bars]
    closes = [float(k[4]) for k in bars]
    last_close = closes[-1]
    level_high = max(highs[-lb - 1:-1])
    level_low = min(lows[-lb - 1:-1])
    span = level_high - level_low
    if span <= 0:
        return None
    if last_close > level_high:
        stype = "BUY"
    elif last_close < level_low:
        stype = "SELL"
    else:
        return None
    ema200_v = last_valid(ema(closes, 200))
    if ema200_v is None:
        return None
    if (stype == "BUY" and last_close <= ema200_v) or \
            (stype == "SELL" and last_close >= ema200_v):
        return None
    vols = _volume_proxy(bars, market)
    vol_sma20 = last_valid(sma(vols, 20))
    vol_ratio = None
    if vol_sma20 and vol_sma20 > 0:
        vol_ratio = vols[-1] / vol_sma20
        if vol_ratio < GOLDEN_VOLUME_MULT:
            return None
    atr_v = last_valid(atr(bars, 14))
    if atr_v is None or atr_v <= 0:
        return None
    # فارکس: ریتست دقیق (روی سطح شکست) معمولاً تا قبل از انقضا لمس نمی‌شود؛
    # نقطهٔ ورود را به اندازهٔ ۳۵٪ از فاصلهٔ شکست به قیمت لحظه‌ای نزدیکتر میکنیم
    # ولی حد ضرر همچنان بازوی ۰.۵×ATR از همان سطح شکست میماند.
    entry_label = ("ورود لیمیت ریتست نزدیک به 가격 لحظه‌ای"
                   if market == "forex" else "ورود لیمیت ریتست دقیق")
    if stype == "BUY":
        entry = level_high
        if market == "forex" and last_close > level_high:
            entry = level_high + SIGNAL_FOREX_ENTRY_FRAC * (last_close - level_high)
        stop = level_high - 0.5 * atr_v
        risk = entry - stop
        tp1 = entry + GOLDEN_TP1_R * risk
        tp2 = entry + GOLDEN_TP2_R * risk
        penetration = (last_close - level_high) / span * 100.0
        fl = ["شکست سقف %d کندل با کندل بسته‌شده" % lb,
              "روند صعودی EMA200",
              entry_label + " سقف شکسته‌شده",
              "کول‌داون ۱۵ دقیقه + تایید کندل ۵ دقیقه"]
    else:
        entry = level_low
        if market == "forex" and last_close < level_low:
            entry = level_low - SIGNAL_FOREX_ENTRY_FRAC * (level_low - last_close)
        stop = level_low + 0.5 * atr_v
        risk = stop - entry
        tp1 = entry - GOLDEN_TP1_R * risk
        tp2 = entry - GOLDEN_TP2_R * risk
        penetration = (level_low - last_close) / span * 100.0
        fl = ["شکست کف %d کندل با کندل بسته‌شده" % lb,
              "روند نزولی EMA200",
              entry_label + " کف شکسته‌شده",
              "کول‌داون ۱۵ دقیقه + تایید کندل ۵ دقیقه"]
    if vol_ratio is not None:
        fl.insert(1, "حجم شکست %.2f× میانگین ۲۰ کندل (حداقل ۱.۲)" % vol_ratio)
    quality = 0.2 + 0.5 * min(1.0, (vol_ratio or 1.2) / 2.0) + \
        0.3 * min(1.0, abs(penetration) / 1.0)
    return _build_engine_signal(
        market, symbol, name_fa, tf, "breakout_retest", stype,
        entry, stop, tp1, tp2, atr_v, last_close, level_high, level_low,
        penetration, fl, quality, {"ema200": ema200_v, "vol_ratio": vol_ratio})


def _engine_volume_absorption(candles, market, tf, symbol, name_fa):
    bars = _closed_bars(candles, tf)
    if len(bars) < 25:
        return None
    vols = _volume_proxy(bars, market)
    if len(vols) < 21:
        return None
    vol_base = sum(vols[-21:-1]) / 20.0
    if vol_base <= 0 or vols[-1] <= 2.0 * vol_base:
        return None
    k = bars[-1]
    o, h, l, c = float(k[1]), float(k[2]), float(k[3]), float(k[4])
    rng = h - l
    body = abs(c - o)
    if rng <= 0:
        return None
    upper = h - max(o, c)
    lower = min(o, c) - l
    highs = [float(x[2]) for x in bars]
    lows = [float(x[3]) for x in bars]
    at_top = h >= max(highs[-16:-1]) and upper / rng >= 0.5 and upper >= 0.5 * body
    at_bottom = l <= min(lows[-16:-1]) and lower / rng >= 0.5 and lower >= 0.5 * body
    if at_top and at_bottom:
        if upper >= lower:
            at_bottom = False
        else:
            at_top = False
    atr_v = last_valid(atr(bars, 14))
    if atr_v is None or atr_v <= 0:
        return None
    recent_high = max(highs[-16:])
    recent_low = min(lows[-16:])
    if at_top:
        stype = "SELL"
        entry = h - 0.3 * upper
        stop = h + 0.02 * rng
        risk = stop - entry
        tp1 = entry - GOLDEN_TP1_R * risk
        tp2 = entry - GOLDEN_TP2_R * risk
        penetration = (h - c) / rng * 100.0
        fl = ["جذب حجم: حجم %.2f× میانگین ۲۰ کندل" % (vols[-1] / vol_base),
              "سایه بالایی %.0f٪ کندل در سقف ۱۵ کندل" % (upper / rng * 100.0),
              "ورود لیمیت با اصلاح ۳۰٪ داخل سایه",
              "حد ضرر پشت سایه/شدو"]
    elif at_bottom:
        stype = "BUY"
        entry = l + 0.3 * lower
        stop = l - 0.02 * rng
        risk = entry - stop
        tp1 = entry + GOLDEN_TP1_R * risk
        tp2 = entry + GOLDEN_TP2_R * risk
        penetration = (c - l) / rng * 100.0
        fl = ["جذب حجم: حجم %.2f× میانگین ۲۰ کندل" % (vols[-1] / vol_base),
              "سایه پایینی %.0f٪ کندل در کف ۱۵ کندل" % (lower / rng * 100.0),
              "ورود لیمیت با اصلاح ۳۰٪ داخل سایه",
              "حد ضرر پشت سایه/شدو"]
    else:
        return None
    wick_ratio = (upper if stype == "SELL" else lower) / rng
    quality = 0.5 * wick_ratio + 0.5 * min(1.0, (vols[-1] / vol_base) / 4.0)
    return _build_engine_signal(
        market, symbol, name_fa, tf, "volume_absorption", stype,
        entry, stop, tp1, tp2, atr_v, c, recent_high, recent_low,
        penetration, fl, quality,
        {"vol_ratio": vols[-1] / vol_base, "wick_ratio": round(wick_ratio, 3)})


def _engine_squeeze_order_block(candles, market, tf, symbol, name_fa):
    p = ENGINE_TF_PARAMS[tf]
    bars = _closed_bars(candles, tf)
    if len(bars) < 205:
        return None
    closes = [float(k[4]) for k in bars]
    ema200_v = last_valid(ema(closes, 200))
    if ema200_v is None:
        return None
    disp = bars[-1]
    pre = bars[:-1]
    o, h, l, c = float(disp[1]), float(disp[2]), float(disp[3]), float(disp[4])
    body = abs(c - o)
    atr_pre = last_valid(atr(pre, 14))
    if atr_pre is None or atr_pre <= 0 or body <= 1.2 * atr_pre:
        return None
    if c > o and c > ema200_v:
        stype = "BUY"
    elif c < o and c < ema200_v:
        stype = "SELL"
    else:
        return None
    pre_closes = [float(k[4]) for k in pre]
    mid, up, low = bollinger(pre_closes, 20, 2.0)
    bbw = []
    for i in range(len(pre_closes)):
        if mid[i] and mid[i] > 0 and up[i] is not None and low[i] is not None:
            bbw.append((up[i] - low[i]) / mid[i])
    if len(bbw) < 30:
        return None
    last30 = bbw[-30:]
    if last30[-1] > min(last30[:-1]):
        return None
    ob = pre[-1]
    ob_high, ob_low = float(ob[2]), float(ob[3])
    ob_span = ob_high - ob_low
    if ob_span <= 0:
        return None
    atr_v = last_valid(atr(bars, 14))
    if atr_v is None or atr_v <= 0:
        return None
    if stype == "BUY":
        entry = ob_high
        stop = ob_low - 0.02 * ob_span
        risk = entry - stop
        tp1 = entry + GOLDEN_TP1_R * risk
        tp2 = entry + GOLDEN_TP2_R * risk
        fl = ["فشردگی بولینگر: BBW در کف ۳۰ کندل",
              "کندل انفجاری %.2f× ATR هم‌جهت EMA200" % (body / atr_pre),
              "ورود لیمیت به لبه بالایی اردربلاک منشأ",
              "حد ضرر پشت اردربلاک"]
    else:
        entry = ob_low
        stop = ob_high + 0.02 * ob_span
        risk = stop - entry
        tp1 = entry - GOLDEN_TP1_R * risk
        tp2 = entry - GOLDEN_TP2_R * risk
        fl = ["فشردگی بولینگر: BBW در کف ۳۰ کندل",
              "کندل انفجاری %.2f× ATR هم‌جهت EMA200" % (body / atr_pre),
              "ورود لیمیت به لبه پایینی اردربلاک منشأ",
              "حد ضرر پشت اردربلاک"]
    highs = [float(k[2]) for k in bars]
    lows = [float(k[3]) for k in bars]
    level_high = max(highs[-p["lookback"]:])
    level_low = min(lows[-p["lookback"]:])
    span = level_high - level_low
    penetration = 0.0
    tight = 1.0 - (last30[-1] / max(last30)) if max(last30) > 0 else 0.0
    quality = 0.6 * min(1.0, (body / atr_pre) / 2.0) + 0.4 * max(0.0, tight)
    return _build_engine_signal(
        market, symbol, name_fa, tf, "squeeze_order_block", stype,
        entry, stop, tp1, tp2, atr_v, c, level_high, level_low,
        penetration, fl, quality,
        {"ema200": ema200_v, "bbw": round(last30[-1], 6),
         "displacement_atr": round(body / atr_pre, 2), "order_block_span": ob_span})


def _analyze_multi_engines(market, symbol, name_fa, tf_map):
    """اجرای سه موتور روی ۱۵m/۱h/۴h و انتخاب بهترین نامزد هر نماد."""
    tfs = SIGNAL_TIMEFRAMES.get(market) or ["1h"]
    best = None
    best_key = None
    for tf in tfs:
        c = (tf_map.get(tf) or {}).get(symbol)
        if not c or len(c) < 60:
            continue
        candidates = [
            _engine_breakout_retest(c, market, tf, symbol, name_fa),
            _engine_volume_absorption(c, market, tf, symbol, name_fa),
        ]
        rank = {"15m": 1, "1h": 2, "4h": 3}.get(tf, 0)
        for sig in candidates:
            if not sig:
                continue
            key = (float(sig.get("_quality") or 0), rank)
            if best is None or key > best_key:
                best, best_key = sig, key
    return best


# ─────────────────────── Data Fetching ───────────────────────

def to_binance_symbol(symbol):
    """تبدیل نماد نمایشی «BTC/USDT» به فرمت بایننس «BTCUSDT»."""
    s = symbol.strip().upper().replace("/", "").replace("-", "")
    if s.count("USDT") == 1 and s.startswith("USDT"):
        s = s.replace("USDT", "", 1) + "USDT"
    return s


def _slim_kline_value(v):
    """عدد کندل را بدون کاهش دقتِ مفید کوتاه می‌کند.

    JSON پیش‌فرض اعدادی مثل `0.9386000037193298` و `26689100.0` می‌نوشت که
    پاسخ نمودار را چند برابر بزرگ می‌کرد؛ روی شبکهٔ موبایل همین حجم اضافه
    باعث کندی و timeout می‌شد. اینجا اعداد صحیح integer و بقیه با ۹ رقم
    معنادار می‌شوند (کاهش حجم ~۵۰٪ بدون تغییر محسوس قیمت).
    """
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v
    if f != f or f in (float("inf"), float("-inf")):
        return 0
    if f == int(f) and abs(f) < 1e15:
        return int(f)
    return float(f"{f:.9g}")


def _filter_klines_before(klines, before):
    if not before:
        return klines
    return [k for k in klines if int(k[0]) < before]


KLINE_INTERVAL_MS = {"1m": 60000, "5m": 300000, "15m": 900000,
                     "1h": 3600000, "4h": 14400000, "1d": 86400000, "1w": 604800000}


def _merge_klines(rows):
    grouped = {}
    for k in rows:
        try:
            t = int(k[0])
            o, h, l, c, v = (float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]))
        except (TypeError, ValueError, IndexError):
            continue
        row = grouped.get(t)
        if row is None:
            grouped[t] = [t, o, h, l, c, v]
        else:
            row[2] = max(row[2], h)
            row[3] = min(row[3], l)
            row[4] = c
            row[5] += v
    return [tuple(grouped[k]) for k in sorted(grouped)]


def _resolve_tehran_candle_key(upper_symbol):
    if not upper_symbol:
        return None
    raw = upper_symbol.strip().upper()
    candidate = raw[7:] if raw.startswith("TEHRAN_") else raw
    try:
        conn = _db_connect(timeout=10)
        try:
            row = conn.execute("SELECT id FROM iran_market WHERE UPPER(id)=UPPER(?) LIMIT 1", (candidate,)).fetchone()
            if row:
                return "TEHRAN_" + str(row[0])
        finally:
            conn.close()
    except Exception as e:
        print(f"[klines] tehran symbol lookup failed: {e}", flush=True)
    if raw in TEHRAN_KEY_BY_DISPLAY:
        return TEHRAN_KEY_BY_DISPLAY[raw]
    if raw in TEHRAN_LEGACY_KEY:
        return TEHRAN_LEGACY_KEY[raw]
    if raw.startswith("TEHRAN_"):
        return raw
    return None


def _tehran_has_candle_data(key):
    try:
        conn = _db_connect(timeout=10)
        try:
            if conn.execute("SELECT 1 FROM tehran_candle WHERE UPPER(symbol)=UPPER(?) LIMIT 1", (key,)).fetchone():
                return True
            return bool(conn.execute("SELECT 1 FROM price_snapshot WHERE UPPER(symbol)=UPPER(?) LIMIT 1", (key,)).fetchone())
        finally:
            conn.close()
    except Exception as e:
        print(f"[klines] tehran data lookup failed: {e}", flush=True)
        return False


def _normalize_tehran_scale(rows):
    """اختلاف مقیاس ریال/تومان در کندل‌های تاریخی تهران را یکدست می‌کند.

    بخشی از تاریخچهٔ بازار تهران (و اسنپ‌شات‌های قدیمی‌تر) با واحد ریال ذخیره
    شده و ۱۰ برابر تومان است؛ در نقطهٔ اصلاح، یک پرش ~۱۰ برابری در سری دیده
    می‌شود. از جدید به قدیم حرکت می‌کنیم و هر بخش قدیمی‌تر را نسبت به نزدیک‌ترین
    کندلِ جدیدتر هم‌مقیاس می‌کنیم تا EMA/سقف و کف دوره خراب نشود.
    """
    if not rows or len(rows) < 2:
        return rows
    ordered = sorted(rows, key=lambda k: int(k[0]))
    norm = [list(ordered[-1])]
    for i in range(len(ordered) - 2, -1, -1):
        cur = list(ordered[i])
        try:
            c = float(cur[4])
            nc = float(norm[-1][4])
        except (TypeError, ValueError, IndexError):
            norm.append(cur)
            continue
        if c > 0 and nc > 0:
            ratio = nc / c
            if ratio > 3.0 or ratio < (1.0 / 3.0):
                for j in (1, 2, 3, 4):
                    try:
                        cur[j] = float(cur[j]) * ratio
                    except (TypeError, ValueError):
                        pass
        norm.append(cur)
    norm.reverse()
    return norm


def _tehran_klines(upper_symbol, interval, limit, before=None):
    """نمودار بازار تهران — ساختهشده از snapshotهای ۵ دقیقهای داخلی (بدون مرجع خارجی).

    برمیگرداند: None = نماد ناشناخته، [] = بدون داده، لیست = کندلها.
    """
    if interval == "1m":
        interval = "5m"
    try:
        from updater_market import TF_INTERVALS, tehran_bucket
        interval_sec = TF_INTERVALS.get(interval)
    except Exception:
        interval_sec = None
    if not interval_sec:
        return None
    actual = _resolve_tehran_candle_key(upper_symbol)
    if actual is None:
        return None
    if not _tehran_has_candle_data(actual):
        return []
    try:
        from updater_market import build_candles_merged
        rows = build_candles_merged(actual, interval, interval_sec=interval_sec,
                                    min_candles=max(1, min(limit, 1000)), before_ms=before)
        current_bucket_ms = tehran_bucket(int(time.time()), interval_sec) * 1000
        rows = [k for k in rows if int(k[0]) < current_bucket_ms]
        return _normalize_tehran_scale(rows)
    except Exception:
        return []


def is_binance_symbol(symbol):
    """فقط نمادهای USDT بازار ارز دیجیتال نمودار دارند."""
    s = symbol.strip().upper().replace("/", "").replace("-", "")
    if not s.endswith("USDT"):
        return False
    quote = s[: -4]
    if len(quote) < 2 or len(s) > 14:
        return False
    for ch in quote:
        if not ("A" <= ch <= "Z" or ch.isdigit()):
            return False
    return True


def is_forex_symbol(symbol):
    s = symbol.strip().upper().replace("/", "").replace("-", "")
    if s in ("GCF", "GC=F"):
        return True
    return len(s) == 6 and f"{s[:3]}/{s[3:]}" in FOREX_PAIRS_KLINE


def _aggregate_klines(klines, factor, base_ms=None):
    """ادغام چند کندل کوچکتر به کندل بزرگتر روی مرز باکت واقعی."""
    if factor <= 1 or len(klines) < 1:
        return klines
    rows = sorted(klines, key=lambda k: int(k[0]))
    if base_ms is None:
        diffs = [int(rows[i][0]) - int(rows[i - 1][0]) for i in range(1, len(rows))
                 if int(rows[i][0]) > int(rows[i - 1][0])]
        base_ms = min(diffs) if diffs else 0
    if not base_ms:
        out = []
        for i in range(0, len(rows), factor):
            chunk = rows[i:i + factor]
            out.append((chunk[0][0], chunk[0][1], max(k[2] for k in chunk),
                        min(k[3] for k in chunk), chunk[-1][4], sum(k[5] for k in chunk)))
        return out
    span = int(factor) * int(base_ms)
    grouped = {}
    for k in rows:
        try:
            t = int(k[0]) // span * span
            o, h, l, c, v = (float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]))
        except (TypeError, ValueError, IndexError):
            continue
        row = grouped.get(t)
        if row is None:
            grouped[t] = [t, o, h, l, c, v]
        else:
            row[2] = max(row[2], h)
            row[3] = min(row[3], l)
            row[4] = c
            row[5] += v
    return [tuple(grouped[k]) for k in sorted(grouped)]


def _repair_daily_open(rows, hourly=None):
    by_day = {}
    if hourly:
        for k in _aggregate_klines(hourly, 24, 3600000):
            by_day[int(k[0]) // 86400000 * 86400000] = k
    out = []
    prev_close = None
    for k in rows:
        try:
            t = int(k[0])
            o, h, l, c, v = (float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]))
        except (TypeError, ValueError, IndexError):
            continue
        if o == c and h > l:
            day = t // 86400000 * 86400000
            rep = by_day.get(day)
            if rep and float(rep[4]) > 0:
                o = float(rep[1])
                h = max(h, float(rep[2]))
                l = min(l, float(rep[3]))
            elif prev_close and prev_close > 0:
                o = prev_close
            else:
                o = (h + l) / 2
        out.append((t, o, h, l, c, v))
        prev_close = c
    return out


def _fetch_binance_tail(symbol, interval, last_ts):
    rows_all = []
    end = None
    for _ in range(6):
        rows = fetch_binance_klines(symbol, interval, 1000, end_time=end)
        if not rows:
            break
        rows_all.extend(rows)
        earliest = min(int(k[0]) for k in rows)
        if earliest <= last_ts:
            break
        end = earliest
    return rows_all


def _fresh_klines_tail(market, symbol, interval, rows, before=None):
    if before:
        return []
    duration = KLINE_INTERVAL_MS.get(interval)
    if not rows or not duration:
        return []
    try:
        last_ts = max(int(k[0]) for k in rows)
    except (TypeError, ValueError):
        return []
    if last_ts + duration > int(time.time() * 1000):
        return []
    try:
        if market == "crypto":
            return _fetch_crypto_tail(symbol, interval, last_ts)
        if market == "forex":
            if interval == "4h":
                hourly = fetch_forex_klines(symbol, "1h", 1000)
                return _aggregate_klines(hourly, 4, 3600000)
            if interval == "1w":
                daily = fetch_forex_klines(symbol, "1d", 1000)
                return _repair_daily_open(_aggregate_klines(daily, 7, 86400000))
            live = fetch_forex_klines(symbol, interval, 1000)
            if interval == "1d":
                try:
                    hourly = fetch_forex_klines(symbol, "1h", 1000)
                except Exception:
                    hourly = None
                live = _repair_daily_open(live, hourly)
            return live
    except Exception as e:
        print(f"[klines] live tail failed {market} {symbol} {interval}: {e}", flush=True)
    return []


def _crypto_klines_fresh(rows, interval, ref_ms=None):
    if not rows:
        return False
    try:
        ref = int(ref_ms) if ref_ms else int(time.time() * 1000)
        tf_ms = KLINE_INTERVAL_MS.get(interval) or _TF_MS.get(interval, 3_600_000)
        return ref - int(rows[-1][0]) <= max(2 * tf_ms, 15 * 60 * 1000)
    except (TypeError, ValueError):
        return False


def _fetch_crypto_klines(symbol, interval="1h", limit=250, end_time=None):
    try:
        rows = lbank_source.fetch_klines(symbol, interval, limit, end_time=end_time)
        if _crypto_klines_fresh(rows, interval, end_time):
            return rows
    except Exception:
        pass
    rows = fetch_binance_klines(to_binance_symbol(symbol), interval, limit, end_time=end_time)
    if not _crypto_klines_fresh(rows, interval, end_time):
        raise RuntimeError(f"crypto klines stale: {symbol} {interval}")
    return rows


def _fetch_crypto_tail(symbol, interval, last_ts):
    try:
        rows = lbank_source.fetch_tail(symbol, interval, last_ts)
        if rows and _crypto_klines_fresh(rows, interval):
            return rows
    except Exception:
        pass
    rows = _fetch_binance_tail(to_binance_symbol(symbol), interval, last_ts)
    if rows and not _crypto_klines_fresh(rows, interval):
        raise RuntimeError(f"crypto tail stale: {symbol} {interval}")
    return rows


def fetch_binance_klines(symbol, interval="1h", limit=250, end_time=None):
    last_err = None
    for base in BINANCE_BASES:
        url = f"{base}/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
        if end_time:
            url += f"&endTime={int(end_time)}"
        try:
            raw = http_get(url)
            data = json.loads(raw)
            if not isinstance(data, list):
                raise RuntimeError(f"پاسخ غیرمنتظره از {base}")
            rows = [
                (int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]))
                for k in data
            ]
            return _filter_klines_before(rows, end_time)
        except Exception as e:
            last_err = e
    raise last_err


YAHOO_FX_INTERVAL = {
    "1m": ("1m", "1d"),
    "5m": ("5m", "5d"),
    "15m": ("15m", "1mo"),
    "1h": ("60m", "6mo"),
    "4h": ("60m", "1y"),
    "1d": ("1d", "2y"),
    "1w": ("1wk", "5y"),
}

FOREX_PAIRS_KLINE = {
    pair for pair, _ in [
        ("EUR/USD", ""), ("EUR/GBP", ""), ("EUR/JPY", ""), ("EUR/CHF", ""),
        ("USD/JPY", ""), ("GBP/USD", ""), ("USD/CHF", ""), ("GBP/JPY", ""),
        ("USD/CAD", ""), ("AUD/USD", ""), ("USD/AUD", ""), ("EUR/CAD", ""),
        ("USD/TRY", ""), ("USD/CNY", ""), ("USD/INR", ""), ("USD/BRL", ""),
        ("USD/KRW", ""), ("NZD/USD", ""),
        ("XAU/USD", ""), ("GC=F", ""), ("XAG/USD", ""),
    ]
}


def to_yahoo_symbol(symbol):
    """تبدیل «EUR/USD» به «EURUSD=X» برای Yahoo Finance."""
    s = symbol.strip().upper().replace("/", "").replace("-", "")
    if s in ("GCF", "GC=F"):
        return "GC=F"
    return s + "=X"


def fetch_forex_klines_cached(symbol, interval="1h", limit=250, before=None):
    """همان `fetch_forex_klines` ولی با کش چنددقیقهای.

    شاخهٔ فارکس `/klines` برخلاف کریپتو (Binance) و تهران (دیتابیس خودمان)
    هر بار مستقیم به Yahoo Finance میرفت؛ هم کند بود و هم با
    rate-limit یاهو خطای «دریافت نمودار ناموفق» روی اپ میداد.
    """
    key = (symbol, interval, limit, before)
    ent = _forex_kline_cache.get(key)
    now = time.time()
    if ent and now - ent["ts"] < KLINE_CACHE_SECONDS and ent["rows"]:
        rows = ent["rows"]
    else:
        rows = fetch_forex_klines(symbol, interval, limit)
        if rows:
            _forex_kline_cache[key] = {"ts": now, "rows": rows}
    if before:
        rows = _filter_klines_before(rows, before)
    if limit and len(rows) > limit:
        return rows[-limit:]
    return rows


def fetch_forex_klines(symbol, interval="1h", limit=250):
    """دریافت کندل فارکس از Yahoo Finance. خروجی: (epoch_ms, o, h, l, c, vol)."""
    yahoo_interval, yahoo_range = YAHOO_FX_INTERVAL.get(interval, ("60m", "6mo"))
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{to_yahoo_symbol(symbol)}"
        f"?interval={yahoo_interval}&range={yahoo_range}"
    )
    raw = http_get(url, timeout=25)
    data = json.loads(raw)
    result = data.get("chart", {}).get("result")
    if not result:
        raise RuntimeError("پاسخ غیرمنتظره از Yahoo Finance")
    res = result[0]
    ts = res.get("timestamp") or []
    quote = res.get("indicators", {}).get("quote", [{}])[0]
    o = quote.get("open") or []
    h = quote.get("high") or []
    lo = quote.get("low") or []
    c = quote.get("close") or []
    v = quote.get("volume") or []

    def f(idx, arr, default):
        try:
            val = arr[idx]
            return default if val is None else float(val)
        except (IndexError, TypeError, ValueError):
            return default

    out = []
    for i, t in enumerate(ts):
        close = f(i, c, 0.0)
        if close <= 0:
            continue
        open_ = f(i, o, close)
        high = f(i, h, max(open_, close))
        low = f(i, lo, min(open_, close))
        if high < low:
            high, low = low, high
        vol = f(i, v, 0.0)
        out.append((int(t) * 1000, open_, high, low, close, vol))
    return out[-limit:]


def fetch_coingecko_ohlc(coin_id):
    url = f"https://api.coingecko.com/api/v3/coins/{coin_id}/ohlc?vs_currency=usd&days=7"
    raw = http_get(url, headers={"x-cg-demo-api-key": COINGECKO_API_KEY})
    data = json.loads(raw)
    if not isinstance(data, list):
        raise RuntimeError("پاسخ غیرمنتظره از CoinGecko")
    return [(int(o[0]), float(o[1]), float(o[2]), float(o[3]), float(o[4]), 0.0) for o in data]


def fetch_forex_series(days=FOREX_DAYS):
    end = datetime.utcnow()
    start = end - timedelta(days=days)
    url = f"https://api.frankfurter.app/{start:%Y-%m-%d}..{end:%Y-%m-%d}?from={FOREX_BASE}&to={FOREX_TO}"
    raw = http_get(url)
    data = json.loads(raw)
    series = data.get("rates", {})
    if not series:
        raise RuntimeError("داده‌ای از frankfurter دریافت نشد")
    return series


def build_pair_closes(series):
    dates = sorted(series.keys())

    def get(ccy):
        return [series[d].get(ccy) for d in dates]

    def div(a, b):
        return [(x / y) if (x is not None and y) else None for x, y in zip(a, b)]

    usd, gbp, jpy, chf = get("USD"), get("GBP"), get("JPY"), get("CHF")
    cad, aud, nzd = get("CAD"), get("AUD"), get("NZD")
    tr, cny, inr, brl, krw = get("TRY"), get("CNY"), get("INR"), get("BRL"), get("KRW")

    pairs = {
        "EUR/USD": usd, "EUR/GBP": gbp, "EUR/JPY": jpy, "EUR/CHF": chf,
        "USD/JPY": div(jpy, usd), "GBP/USD": div(usd, gbp), "USD/CHF": div(chf, usd),
        "GBP/JPY": div(jpy, gbp), "USD/CAD": div(cad, usd), "AUD/USD": div(usd, aud),
        "NZD/USD": div(usd, nzd), "USD/TRY": div(tr, usd), "USD/CNY": div(cny, usd),
        "USD/INR": div(inr, usd), "USD/BRL": div(brl, usd), "USD/KRW": div(krw, usd),
    }
    return {pair: [x for x in closes if x is not None] for pair, closes in pairs.items()}


def ensure_crypto_candles():
    global _crypto_source
    if time.time() - _crypto_candles["ts"] < DATA_CACHE_SECONDS and _crypto_candles["data"]:
        return _crypto_candles["data"]
    out = {}
    failures = {}

    def collect(futures):
        for fut in as_completed(futures):
            sym = futures[fut]
            try:
                c = fut.result()
                if c and len(c) >= 60:
                    out[sym] = c
                    failures.pop(sym, None)
                else:
                    failures.setdefault(sym, "داده کافی نبود")
            except Exception as e:
                failures[sym] = str(e)[:150]

    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(_fetch_crypto_klines, sym, "1h", 250): sym for sym, _ in COINS}
        collect(futs)

    for sym in list(out):
        out[sym] = lbank_source.merge_live(sym, "1h", out[sym])
    source = "lbank"
    missing = [sym for sym, _ in COINS if sym not in out]
    if missing:
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(fetch_coingecko_ohlc, COINGECKO_IDS.get(sym, sym.lower())): sym for sym in missing}
            collect(futs)
        source = "binance+coingecko" if out else "coingecko"

    if out:
        _crypto_candles["data"] = out
        _crypto_candles["ts"] = time.time()
        _crypto_source = {"value": source, "failures": failures}
    else:
        _crypto_source = {"value": "none", "failures": failures or {"همه": "هیچ منبعی در دسترس نبود"}}
    return _crypto_candles["data"]


def ensure_crypto_candles_tf(timeframe):
    ent = _crypto_tf_candles.get(timeframe)
    if not ent:
        return {}
    if time.time() - ent["ts"] < DATA_CACHE_SECONDS and ent["data"]:
        return ent["data"]
    out = {}
    try:
        from market_archive import load_candles
        now_ms = int(time.time() * 1000)
        max_age_ms = max(2 * _tf_ms(timeframe), 15 * 60 * 1000)
        for sym, _ in COINS:
            rows = load_candles("crypto", sym, timeframe, 250)
            if len(rows) >= 205 and now_ms - int(rows[-1][0] or 0) <= max_age_ms:
                out[sym] = rows
    except Exception as e:
        print(f"[archive] crypto read failed: {e}", flush=True)
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(_fetch_crypto_klines, sym, timeframe, 250): sym for sym, _ in COINS if sym not in out}
        for fut in as_completed(futs):
            sym = futs[fut]
            try:
                c = fut.result()
                if c and len(c) >= 60:
                    out[sym] = c
            except Exception as e:
                print(f"[archive] crypto fetch failed {sym} {timeframe}: {e}", flush=True)
    for sym in list(out):
        out[sym] = lbank_source.merge_live(sym, timeframe, out[sym])
    if out:
        ent["data"] = out
        ent["ts"] = time.time()
    return ent["data"]


def fetch_yahoo_forex_candles(pair, interval="1h", range_="1mo"):
    symbol = to_yahoo_symbol(pair)
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval={interval}&range={range_}"
    raw = http_get(url)
    data = json.loads(raw)
    try:
        result = data["chart"]["result"][0]
        timestamps = result["timestamp"]
        q = result["indicators"]["quote"][0]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("Yahoo پاسخ نامعتبر داد")
    o, h, l, c, v = q.get("open"), q.get("high"), q.get("low"), q.get("close"), q.get("volume")
    candles = []
    for i, t in enumerate(timestamps):
        if i >= len(c) or c[i] is None:
            continue
        candles.append((
            int(t), float(o[i] or c[i]), float(h[i] or c[i]),
            float(l[i] or c[i]), float(c[i]), float(v[i] or 0.0),
        ))
    if len(candles) < 60:
        raise RuntimeError(f"Yahoo داده کافی نداد ({len(candles)} کندل)")
    return candles


def fetch_twelvedata_forex_candles(pair, interval="1h", outputsize=300):
    url = (
        f"https://api.twelvedata.com/time_series?symbol={pair}&interval={interval}"
        f"&outputsize={outputsize}&apikey={TWELVEDATA_API_KEY}"
    )
    raw = http_get(url)
    data = json.loads(raw)
    values = data.get("values")
    if not isinstance(values, list) or not values:
        raise RuntimeError("Twelve Data پاسخی نداد")
    candles = []
    for item in reversed(values):
        dt = datetime.strptime(item["datetime"], "%Y-%m-%d %H:%M:%S")
        ts = int(dt.replace(tzinfo=timezone.utc).timestamp())
        candles.append((
            ts, float(item["open"]), float(item["high"]),
            float(item["low"]), float(item["close"]), float(item.get("volume") or 0.0),
        ))
    if len(candles) < 60:
        raise RuntimeError("Twelve Data داده کافی نداد")
    return candles


def ensure_forex_candles():
    global _forex_last_error, _forex_source
    if time.time() - _forex_data["ts"] < DATA_CACHE_SECONDS and _forex_data["data"]:
        return _forex_data["data"]
    out = {}
    failures = {}

    def collect(futures):
        for fut in as_completed(futures):
            pair = futures[fut]
            try:
                c = fut.result()
                if c and len(c) >= 60:
                    out[pair] = c
                    failures.pop(pair, None)
                else:
                    failures.setdefault(pair, "داده کافی نبود")
            except Exception as e:
                failures[pair] = str(e)[:150]

    pairs = [pair for pair, _ in FOREX_PAIRS]
    with ThreadPoolExecutor(max_workers=8) as ex:
        collect({ex.submit(fetch_yahoo_forex_candles, p): p for p in pairs})

    source = "yahoo"
    missing = [p for p in pairs if p not in out]
    if missing and TWELVEDATA_API_KEY:
        with ThreadPoolExecutor(max_workers=8) as ex:
            collect({ex.submit(fetch_twelvedata_forex_candles, p): p for p in missing})
        if any(p in out for p in missing):
            source = "yahoo+twelvedata"

    missing = [p for p in pairs if p not in out]
    if missing:
        try:
            series = fetch_forex_series()
            pair_closes = build_pair_closes(series)
            base_ts = int(time.time()) - (FOREX_DAYS - 1) * 86400
            for p in missing:
                closes = pair_closes.get(p)
                if closes and len(closes) >= 60:
                    out[p] = [(base_ts + i * 86400, c, c, c, c, 0.0) for i, c in enumerate(closes)]
                    failures.pop(p, None)
                else:
                    failures.setdefault(p, "داده روزانه کافی نبود")
            if any(p in out for p in missing):
                source = f"{source}+ecb"
        except Exception as e:
            _forex_last_error = str(e)[:200]

    if out:
        _forex_data["data"] = out
        _forex_data["ts"] = time.time()
        _forex_source = {"value": source, "failures": failures}
        _forex_last_error = None
    else:
        _forex_source = {"value": "none", "failures": failures or {"همه": "هیچ منبعی در دسترس نبود"}}
    return _forex_data["data"]


def ensure_forex_candles_tf(timeframe):
    ent = _forex_tf_candles.get(timeframe)
    if not ent:
        return {}
    if time.time() - ent["ts"] < DATA_CACHE_SECONDS and ent["data"]:
        return ent["data"]
    out = {}
    try:
        from market_archive import load_candles
        out = {pair: rows for pair, _ in FOREX_PAIRS if (rows := load_candles("forex", pair, timeframe, 250)) and len(rows) >= 205}
    except Exception as e:
        print(f"[archive] forex read failed: {e}", flush=True)
    pairs = [pair for pair, _ in FOREX_PAIRS if pair not in out]
    with ThreadPoolExecutor(max_workers=8) as ex:
        if timeframe == "4h":
            if TWELVEDATA_API_KEY:
                futs = {ex.submit(fetch_twelvedata_forex_candles, p, "4h", 300): p for p in pairs}
            else:
                futs = {}
        else:
            futs = {ex.submit(fetch_yahoo_forex_candles, p, timeframe, "1mo"): p for p in pairs}
        for fut in as_completed(futs):
            pair = futs[fut]
            try:
                c = fut.result()
                if c and len(c) >= 60:
                    out[pair] = c
            except Exception:
                pass
    if out:
        ent["data"] = out
        ent["ts"] = time.time()
    return ent["data"]


def _tehran_name_fa(symbol):
    """تبدیل نماد تهران (مثلا TEHRAN_geram18) به نام فارسی."""
    try:
        from updater_market import SYMBOLS_TEHRAN
        tgju = symbol.replace("TEHRAN_", "", 1) if symbol.startswith("TEHRAN_") else symbol
        for tgju_name, name_fa in SYMBOLS_TEHRAN:
            if tgju_name == tgju:
                return name_fa
    except Exception:
        pass
    return symbol


def ensure_tehran_candles():
    """کندل‌های ۱ ساعته بازار تهران از snapshot‌های price_snapshot."""
    ent = _tehran_tf_candles.get("1h")
    if not ent:
        return {}
    if time.time() - ent["ts"] < DATA_CACHE_SECONDS and ent["data"]:
        return ent["data"]
    out = {}
    try:
        from updater_market import build_candles_merged, SYMBOLS_TEHRAN
        for tgju_name, name_fa in SYMBOLS_TEHRAN:
            symbol = f"TEHRAN_{tgju_name}"
            c = build_candles_merged(symbol, "1h", interval_sec=3600, min_candles=50)
            if c and len(c) >= 50:
                out[symbol] = c
    except Exception:
        pass
    if out:
        ent["data"] = out
        ent["ts"] = time.time()
    return ent["data"]


def ensure_tehran_candles_tf(timeframe):
    ent = _tehran_tf_candles.get(timeframe)
    if not ent:
        return {}
    if time.time() - ent["ts"] < DATA_CACHE_SECONDS and ent["data"]:
        return ent["data"]
    out = {}
    try:
        from updater_market import build_candles_merged, TF_INTERVALS, SYMBOLS_TEHRAN
        interval_sec = TF_INTERVALS.get(timeframe, 3600)
        for tgju_name, name_fa in SYMBOLS_TEHRAN:
            symbol = f"TEHRAN_{tgju_name}"
            c = build_candles_merged(symbol, timeframe, interval_sec=interval_sec, min_candles=50)
            if c and len(c) >= 50:
                out[symbol] = c
    except Exception:
        pass
    if out:
        ent["data"] = out
        ent["ts"] = time.time()
    return ent["data"]


_HTF_MAP = {"15m": "1h", "30m": "4h", "1h": "4h", "4h": "1d", "1d": "1d"}


def _htf_trend(tf_map, symbol, tf):
    """روند تایم‌فریم بالاتر از EMA20/EMA50: 30m→4h، 1h→4h، 4h→1d."""
    try:
        htf = _HTF_MAP.get(tf or "1h")
        if not htf or not tf_map:
            return "نامشخص"
        c = (tf_map.get(htf) or {}).get(symbol)
        if not c or len(c) < 50:
            return "نامشخص"
        hc = [k[4] for k in c]
        e20 = last_valid(ema(hc, 20))
        e50 = last_valid(ema(hc, 50))
        if e20 is None or e50 is None:
            return "نامشخص"
        if e20 > e50:
            return "صعودی"
        if e20 < e50:
            return "نزولی"
        return "خنثی"
    except Exception:
        return "نامشخص"


def _signal_context(market, symbol, candles, closes, tf_map):
    """زمینهٔ ساختاری برای دروازهٔ مدل (بدون تماس بیرونی).

    فاصله تا سقف/کف ۲۰ کندل، رژیم نوسان (صدک ATR)، وضعیت بیت‌کوین و
    همبستگی آن با آلت‌کوین، و سشن فارکس. این‌ها به مدل کمک می‌کنند بفهمد
    ورود در چه ساختاری قرار می‌گیرد، نه فقط مقدار اندیکاتورها.
    """
    ctx = {}
    try:
        n = len(candles or [])
        if n >= 20:
            highs = [c[2] for c in candles]
            lows = [c[3] for c in candles]
            px = float(closes[-1] or 0)
            if px > 0:
                ctx["resistance_pct"] = round((max(highs[-20:]) - px) / px * 100.0, 2)
                ctx["support_pct"] = round((px - min(lows[-20:])) / px * 100.0, 2)
        if n >= 60:
            atrs = []
            start = max(14, n - 100)
            for i in range(start, n):
                trs = []
                for j in range(max(1, i - 13), i + 1):
                    try:
                        pc = closes[j - 1]
                        trs.append(max(highs[j] - lows[j],
                                       abs(highs[j] - pc), abs(lows[j] - pc)))
                    except Exception:
                        pass
                if trs:
                    atrs.append(sum(trs) / len(trs))
            if atrs:
                cur = atrs[-1]
                px = float(closes[-1] or 0)
                if px > 0:
                    ctx["atr_pct"] = round(cur / px * 100.0, 2)
                ctx["atr_rank"] = int(round(100.0 * sum(1 for a in atrs if a <= cur) / len(atrs)))
        if _is_crypto_market(market) and symbol != "BTCUSDT":
            hourly = (tf_map or {}).get("1h")
            btc = hourly.get("BTCUSDT") if isinstance(hourly, dict) else None
            if btc and len(btc) >= 50:
                bc = [k[4] for k in btc]
                if len(bc) >= 25:
                    ctx["btc_24h_pct"] = round((bc[-1] / bc[-25] - 1) * 100.0, 2)
                m = min(50, len(bc) - 1, len(closes) - 1)
                if m >= 20:
                    rb = [bc[-i] / bc[-i - 1] - 1 for i in range(1, m + 1)]
                    rs = [closes[-i] / closes[-i - 1] - 1 for i in range(1, m + 1)]
                    mb = sum(rb) / len(rb)
                    ms = sum(rs) / len(rs)
                    cov = sum((a - mb) * (b - ms) for a, b in zip(rb, rs))
                    vb = sum((a - mb) ** 2 for a in rb) ** 0.5
                    vs = sum((b - ms) ** 2 for b in rs) ** 0.5
                    if vb > 0 and vs > 0:
                        ctx["btc_corr"] = round(cov / (vb * vs), 2)
        if market == "forex":
            h = datetime.now(timezone.utc).hour
            ctx["session"] = ("آسیا" if 0 <= h < 7 else
                              "لندن" if h < 12 else
                              "لندن/آمریکا" if h < 16 else
                              "آمریکا" if h < 21 else "آسیا")
    except Exception:
        pass
    return ctx


def _journal_closed(market, symbol=None, limit=20):
    """نتایج بستهٔ ژورنال از DB (به‌جای حافظهٔ موقت که با ری‌استارت پاک می‌شد)."""
    try:
        conn = _sq.connect(DB_PATH, timeout=5)
        conn.row_factory = _sq.Row
        q = ("SELECT symbol, status, closed_at, created_at FROM analysis_journal "
             "WHERE market=? AND status IN ('TP1_HIT','TP2_HIT','SL_HIT','BREAK_EVEN','MARKET_CLOSE')")
        args = [market]
        if symbol:
            q += " AND symbol=?"
            args.append(symbol)
        q += " ORDER BY COALESCE(closed_at, created_at) DESC LIMIT ?"
        args.append(int(limit))
        rows = [dict(r) for r in conn.execute(q, args)]
        conn.close()
        return rows
    except Exception:
        return []


# کف مجاز فاصلهٔ حدضرر از ورود بر حسب ATR. موتور فعلی ۲.۰ تا ۳.۵×ATR
# می‌سازد، پس آستانهٔ قبلی ۱.۵ عملاً هیچ‌وقت فعال نمی‌شد. این کف تور ایمنی
# است تا اگر پروفایل/کف فارکس در آینده حدضرر را غیرعادی تنگ کرد، رد شود.
_MIN_SL_ATR = 1.0


def _gate_flags(market, symbol, s, current_price, rsi, adx_v, atr_v, htf_trend, completed):
    """دروازه ریسک پرایساکشن: فقط رنج مرده/هیجانی، دو استاپ پیاپی و نوسان بی معنا."""
    flags = {}
    range_pct = s.get("_range_pct")
    try:
        rp = float(range_pct) if range_pct is not None else None
    except (TypeError, ValueError):
        rp = None
    dead_thr = 0.10 if market == "forex" else 0.3
    if rp is not None:
        if rp < dead_thr and s.get("_engine") != "squeeze_order_block":
            flags[1] = "رنج ۲۴ ساعته %.2f٪ کمتر از %.2f٪ (بازار مرده)" % (rp, dead_thr)
        elif rp > 12.0:
            flags[2] = "رنج ۲۴ ساعته %.2f٪ بیش از ۱۲٪ (نوسان هیجانی)" % rp
    sym_closed = _journal_closed(market, s.get("symbol"), 2)
    if not sym_closed:
        closed = [x for x in (completed or []) if (x.get("status") or "") in
                  ("TP1_HIT", "TP2_HIT", "SL_HIT", "BREAK_EVEN", "MARKET_CLOSE")]
        sym_closed = sorted(
            [x for x in closed if (x.get("symbol") or "") == (s.get("symbol") or "")],
            key=lambda x: x.get("closed_at") or x.get("timestamp") or 0, reverse=True)[:2]
    if len(sym_closed) == 2 and all((x.get("status") or "") == "SL_HIT" for x in sym_closed):
        flags[6] = "دو حدضرر پشت سر هم برای همین نماد"
    judged = [x for x in _journal_closed(market, None, 200)
              if (x.get("status") or "") in ("TP1_HIT", "TP2_HIT", "SL_HIT")]
    if len(judged) >= 10:
        wins = sum(1 for x in judged if x.get("status") in ("TP1_HIT", "TP2_HIT"))
        if wins * 100.0 / len(judged) < 30:
            flags[6] = flags.get(6) or "نرخ برد بازار زیر ۳۰٪ (حداقل ۱۰ معامله)"
    disp = (s.get("symbol") or symbol or "").upper()
    base = disp.split("/")[0]
    if not base:
        base = (symbol or "").upper()
        for q in ("USDT", "USDC", "FDUSD", "TUSD", "BUSD", "USD"):
            if base.endswith(q):
                base = base[:-len(q)]
                break
    atr_pct = (atr_v / current_price * 100.0) if (atr_v and current_price) else 0
    if _is_crypto_market(market):
        if base in ("USDC", "USDT", "DAI", "FDUSD", "TUSD", "BUSD", "USDD", "USDP", "USDE") \
                or (atr_pct and atr_pct < 0.1):
            flags[8] = "نماد استیبل کوین یا نوسان بی معنا"
    elif market == "forex":
        # «استیبل کوین» مخصوص کریپتو است؛ فارکس فقط با آستانهٔ نوسان خودش
        # رد میشود تا جفتهای کمنوسان دائمی رد نشوند.
        if atr_pct and atr_pct < 0.03:
            flags[8] = "نوسان فارکس %.3f٪ کمتر از ۰.۰۳٪ (بازار بیحرکت)" % atr_pct
    return flags


def _pre_ai_gate(market, symbol, s, current_price, emit_blocked=False):
    """فیلترهای ریاضی پیش از فراخوانی signal_ai.decide.

    فقط بعد از عبور Kill-Zone (کریپتو)، کف کیفیت موتور، قفل تکرار، سقف
    همجهت و سقف سبد اجازه ورود به دروازه مدل داده میشود.
    """
    if emit_blocked:
        return False, "KILL_ZONE"
    if s.get("strategy") == "multi_engine_v1":
        q = float(s.get("_quality") or 0)
        if q < SIGNAL_MIN_ENGINE_QUALITY:
            return False, "LOW_QUALITY_%.2f" % q
    if not _price_inside_signal_range(s, current_price):
        return False, "PRICE_OUT_OF_RANGE"
    size_pct = _signal_size_pct(s.get("confidence", 0))
    return _can_emit_new_signal(market, symbol, s.get("entry_price", 0),
                                current_price, size_pct,
                                s.get("confidence", 0), s.get("type"))


def _maybe_ai_signal(market, symbol, name_fa, current_price, s, closes, candles, tf_map=None):
    """فیلتر ریسک مدل: فقط با تأیید صریح مدل، سیگنال منتشر می‌شود.

    اگر مدل در دسترس نباشد یا خطا دهد، None برمی‌گردد (fail-closed) تا سیگنال
    بدون فیلتر ریسک منتشر نشود.
    """
    try:
        import signal_ai
        # اندیکاتورها باید از همان تایم‌فریمی باشند که سیگنال بر آن ساخته شده؛
        # قبلاً همیشه کندل ۱ساعته داده می‌شد و برای سیگنال ۱۵دقیقه‌ای/۴ساعته
        # نسبت حدضرر به ATR غلط محاسبه می‌شد (مثلاً ۸.۱۶ به‌جای ۳.۵).
        _tf = s.get("timeframe") or "1h"
        _tf_c = (tf_map or {}).get(_tf)
        if isinstance(_tf_c, dict):
            _tf_c = _tf_c.get(symbol)
        if _tf_c and len(_tf_c) >= 60:
            candles = _tf_c
            closes = [k[4] for k in candles]
        ema_s = last_valid(ema(closes, 20))
        ema_l = last_valid(ema(closes, 50))
        r = last_valid(rsi(closes, 14))
        macd_line, macd_sig, _ = macd(closes)
        m_line = last_valid(macd_line)
        m_sig = last_valid(macd_sig)
        macd_dir = None
        if m_line is not None and m_sig is not None:
            macd_dir = (m_line > m_sig) == (ema_s > ema_l)
        adx_v = last_valid(adx(candles, 14)) if candles else None
        atr_v = last_valid(atr(candles, 14)) if candles else None
        vols = [c[5] for c in candles] if candles else []
        vma = last_valid(sma(vols, 20)) if vols else None
        rvol = (vols[-1] / vma) if (vols and vma) else None
        htf_trend = _htf_trend(tf_map, symbol, s.get("timeframe"))
        ctx = _signal_context(market, symbol, candles, closes, tf_map)
        flags = _gate_flags(market, symbol, s, current_price, r, adx_v, atr_v,
                            htf_trend, _completed_signals[market])
        if flags:
            rule = sorted(flags)[0]
            reason = flags[rule]
            try:
                signal_ai.log_rule_hold(market, symbol, s, rule, reason,
                                        htf_trend, atr_v, ctx=ctx)
            except Exception:
                pass
            print(f"[signal_ai] HOLD {market} {s.get('symbol')} rule={rule} "
                  f"reason={reason[:80]} (قواعد کد)", flush=True)
            return None
        return signal_ai.decide(
            market, symbol, name_fa, current_price, s,
            r, macd_dir, adx_v, atr_v, ema_s, ema_l, rvol,
            _active_signals[market], _completed_signals[market], htf_trend,
            ctx=ctx,
        )
    except Exception as e:
        print(f"[signal_ai] gate error {market} {symbol}: {e}", flush=True)
        return None


# ─────────────────────── Signal Generation ───────────────────────

def _stamp_signal(market, s, now_ms, current_price):
    symbol = s["symbol"]
    if _is_crypto_market(market) and _in_kill_zone(now_ms):
        print(f"[signal] skip {symbol} ({market}): KILL_ZONE_00_0430_UTC", flush=True)
        return False
    entry = float(s.get("entry_price") or 0)
    sl = float(s.get("stop_loss") or 0)
    if s.get("strategy") == "multi_engine_v1":
        max_sl_pct = _max_sl_pct_for_tf(s.get("timeframe"))
        if entry <= 0 or sl <= 0 or abs(entry - sl) / entry * 100.0 > max_sl_pct:
            print(f"[signal] skip {symbol} ({market}): SL_MAX_{max_sl_pct}", flush=True)
            return False
    atr_v = float(s.get("_atr") or 0)
    if entry > 0 and sl > 0 and atr_v > 0 and abs(entry - sl) < _MIN_SL_ATR * atr_v:
        print(f"[signal] skip {symbol} ({market}): MIN_SL_ATR", flush=True)
        return False
    if not _price_inside_signal_range(s, current_price):
        print(f"[signal] skip {symbol} ({market}): PRICE_OUT_OF_RANGE "
              f"px={current_price} sl={s.get('stop_loss')} tp1={s.get('target1')}", flush=True)
        return False
    _update_signal_status(market, symbol, current_price)
    # اندازهٔ پوزیشن از اطمینان نهایی (پس از دروازهٔ مدل) محاسبه می‌شود، نه از
    # اطمینان موتور خام؛ وگرنه سهم ۲-۱۰ درصدی با کیفیت واقعی سیگنال هم‌خوان نمی‌شد.
    new_confidence = s.get("confidence", 0)
    size_pct = _signal_size_pct(new_confidence)
    s["size_pct"] = size_pct
    can_emit, reason = _can_emit_new_signal(market, symbol, s["entry_price"], current_price,
                                            size_pct, new_confidence, s.get("type"))
    if not can_emit:
        if reason == "PORTFOLIO_FULL" and not _queue_freeze:
            q = _queue_put(market, s, now_ms)
            if q:
                print(f"[signal] queue {symbol} ({market}): conf={new_confidence} "
                      f"size={size_pct:.1f}% alloc={_total_allocation_pct(market):.0f}% "
                      f"waiting={len(_signal_queue[market])}")
            return False
        print(f"[signal] skip {symbol} ({market}): {reason} (alloc={_total_allocation_pct(market):.0f}%)")
        return False
    _watchlist_prune(market, now_ms)
    gap_pct = _entry_distance_pct(s.get("entry_price"), current_price)
    limit_pct = _watch_entry_limit_pct(market)
    if gap_pct is None:
        print(f"[signal] skip {symbol} ({market}): INVALID_ENTRY_DISTANCE", flush=True)
        return False
    if gap_pct > limit_pct:
        w = _watchlist_put(market, s, now_ms)
        if w:
            print(f"[signal] watchlist {symbol} ({market}): gap={gap_pct:.2f}% "
                  f"limit={limit_pct:.2f}% conf={new_confidence} "
                  f"waiting={len(_watchlist[market])}", flush=True)
        return False
    engine_id = _generate_signal_id(market)
    # کلید یکتا = کلید ردیف جدول signal تا record_open/activation/close ژورنال
    # دقیقاً همان ردیفی را به‌روز کند که sync_from_signal_table می‌سازد
    signal_id = _canonical_signal_id(market, s["symbol"], s.get("type", ""),
                                     s.get("timestamp") or now_ms)
    s["signal_id"] = signal_id
    s["engine_id"] = engine_id
    s["market"] = market
    s["issued_count"] = 1
    s["status"] = "PENDING"
    s["activated_at"] = 0
    s["entered_at"] = 0
    s["emergency_at"] = 0
    s["tp1_hit_at"] = 0
    s["closed_at"] = 0
    s["closed_price"] = 0
    s["result_pnl"] = None
    s["result_pips"] = None
    _active_signals[market][symbol] = {
        "signal_id": signal_id, "symbol": s["symbol"], "name_fa": s.get("name_fa", ""),
        "entry_price": s["entry_price"], "type": s["type"], "timestamp": s["timestamp"],
        "target1": s["target1"], "target2": s.get("target2", 0), "stop_loss": s["stop_loss"],
        "confidence": s.get("confidence", 0), "size_pct": size_pct,
        "rearms": int(s.get("rearms") or 0),
        "filters": s.get("filters", []),
        "entry_mode": s.get("entry_mode") or "breakout",
        "expires_at": s.get("expires_at", 0), "market_type": s.get("market_type"),
        "leverage": s.get("leverage", 1), "profit_target1": s.get("profit_target1", 0),
        "profit_target2": s.get("profit_target2", 0), "profit_target1_lev": s.get("profit_target1_lev", 0),
        "profit_target2_lev": s.get("profit_target2_lev", 0), "status": "PENDING",
        "activated_at": 0, "entered_at": 0, "emergency_at": 0, "tp1_hit_at": 0,
        "closed_at": 0, "closed_price": 0, "result_pnl": None, "result_pips": None,
        "timeframe": s.get("timeframe") or "",
        "market_price": _round_price(current_price),
        "market": market, "engine_id": engine_id,
        "strategy": s.get("strategy") or "",
        "engine": s.get("engine") or s.get("_engine") or "",
        "wait_ms": int(s.get("_wait_ms") or s.get("wait_ms") or 0),
        "hold_ms": int(s.get("_hold_ms") or s.get("hold_ms") or 0),
        "wait_bars": int(s.get("_params", {}).get("wait_bars") or 0),
        "hold_bars": int(s.get("_params", {}).get("hold_bars") or 0),
        "lookback": int(s.get("_params", {}).get("lookback") or 0),
    }
    _enforce_lifecycle_invariants(_active_signals[market][symbol], log=True)
    _log_lifecycle("OPEN", market, _active_signals[market][symbol],
                   f"type={s.get('type')} entry={_round_price(s.get('entry_price'))} "
                   f"tp1={_round_price(s.get('target1'))} sl={_round_price(s.get('stop_loss'))} "
                   f"lev={s.get('leverage', 1)} conf={s.get('confidence', 0)} tf={s.get('timeframe') or '-'}")
    _journal_confidence(market, _active_signals[market][symbol], current_price)
    _emitted[market][signal_id] = {"symbol": symbol, "signal": s.copy(), "reason": reason}
    _last_signal_by_symbol[market][symbol] = {
        "entry_price": s["entry_price"], "timestamp": s["timestamp"],
    }
    _last_side_emit[market][s.get("type")] = now_ms
    try:
        _, saved_ok = _collect_and_save_signals(market, invalidate=True)
    except Exception as e:
        saved_ok = False
        print(f"[signal] immediate persist before push failed {market} {symbol}: {e!r}", flush=True)
    # اعلان آنی FCM به دستگاههای VIP
    # نام نمایشی لازم است، نه کلید داخلی: بدون این تبدیل، برای تهران اعلان صدور
    # «TEHRAN_price_dollar_rl» و اعلانهای بعدی چرخهٔ حیات «USD/IRT» میفرستادند
    # ⇒ کاربر برای یک سیگنال دو اعلان با دو نام متفاوت میگرفت.
    if not saved_ok:
        print(f"[fcm] new_signal push suppressed: DB not persisted {market} {symbol}", flush=True)
        return True
    try:
        import fcm_push
        disp_symbol = tehran_display_symbol(symbol) if market == "tehran" else symbol
        disp_name = s.get("name_fa") or disp_symbol
        fcm_push.send_new_signal(market, disp_symbol, disp_name, s["type"])
    except Exception as e:
        print(f"[fcm] new_signal push failed: {e}")
    return True


# ─────────────── Tehran display symbols (internal engine keys stay unchanged) ───────────────
# کلید داخلی دقیقاً با همان حروف بزرگ/کوچک ذخیره می‌شود (TEHRAN_price_aed)؛
# بنابراین نگاشت اصلی با حروف اصلی نگه داشته می‌شود و فقط برای جست‌وجو upper می‌شود.
_TEHRAN_DISPLAY_PAIRS = {
    "TEHRAN_price_dollar_rl": "USD/IRT",
    "TEHRAN_price_tether": "USDT/IRT",
    "TEHRAN_price_aed": "AED/IRT",
    "TEHRAN_price_eur": "EUR/IRT",
    "TEHRAN_price_try": "TRY/IRT",
    "TEHRAN_geram18": "K18/IRT",
    "TEHRAN_sekee": "SEK/IRT",
    "TEHRAN_nimsekee": "NIMSEK/IRT",
    "TEHRAN_robsekee": "ROBSEK/IRT",
}
# نام‌های نمایشی اشتباه/قدیمی که در سوابق گذشته ذخیره شده‌اند
TEHRAN_LEGACY_KEY = {
    "UAE/IRT": "TEHRAN_price_aed",
    "UAE/IRR": "TEHRAN_price_aed",
    "AED/IRR": "TEHRAN_price_aed",
    "IRR/IRT": "TEHRAN_price_dollar_rl",
    "TOMAN/IRT": "TEHRAN_price_dollar_rl",
}
TEHRAN_DISPLAY_SYMBOL = {k.upper(): v for k, v in _TEHRAN_DISPLAY_PAIRS.items()}
TEHRAN_KEY_BY_DISPLAY = {v.upper(): k for k, v in _TEHRAN_DISPLAY_PAIRS.items()}


def tehran_internal_key(symbol):
    """برعکس نگاشت نمایش: EUR/IRT → TEHRAN_price_eur.

    سیگنال‌های تهران در DB ممکن است با کلید داخلی یا با نام نمایشی ذخیره شده باشند
    (بعد از restore). حافظهٔ موتور همیشه باید کلید داخلی داشته باشد، وگرنه یک سیگنال
    دو بار (یکی با کلید داخلی، یکی با نام نمایشی) در لیست‌ها و build_candles ظاهر می‌شود.
    """
    if not symbol:
        return symbol
    sym = symbol.strip()
    if sym.upper().startswith("TEHRAN_"):
        return sym
    if sym.upper() in TEHRAN_LEGACY_KEY:
        return TEHRAN_LEGACY_KEY[sym.upper()]
    return TEHRAN_KEY_BY_DISPLAY.get(sym.upper(), sym)


import threading as _threading
_DB_WRITE_LOCK = _threading.RLock()


def _with_db_retry(fn, *args, attempts=5, **kwargs):
    """اجرای نوشتن با قفل داخلی و تلاش مجدد در صورت قفل بودن DB.

    حلقهٔ پایش ۶۰ ثانیه‌ای، get_signals، تایمر یادگیری و پنل هم‌زمان روی یک
    فایل SQLite می‌نویسند. یک «database is locked» یعنی وضعیت سیگنال
    (مثلاً ACTIVE شدن) در DB ذخیره نمی‌شود و بعد از ری‌استارت به حالت قبل برمی‌گردد.
    تعداد تلاش و تأخیر آن بالا رفته چون هر از دست رفتن یک نوشتن = lifecycle کهنه.
    """
    last = None
    for i in range(attempts):
        try:
            with _DB_WRITE_LOCK:
                return fn(*args, **kwargs)
        except Exception as e:
            if "locked" not in str(e).lower() and "busy" not in str(e).lower():
                raise
            last = e
            time.sleep(0.7 * (i + 1))
    print(f"[db] write failed after {attempts} attempts: {last}", flush=True)
    return None


_TEHRAN_FA_NAMES = {
    "TEHRAN_price_dollar_rl": "دلار آزاد",
    "TEHRAN_price_tether": "تتر",
    "TEHRAN_price_aed": "درهم امارات",
    "TEHRAN_price_eur": "یورو",
    "TEHRAN_price_try": "لیر ترکیه",
    "TEHRAN_geram18": "طلای ۱۸ عیار",
    "TEHRAN_sekee": "تمام سکه",
    "TEHRAN_nimsekee": "نیم سکه",
    "TEHRAN_robsekee": "ربع سکه",
}


def _tehran_name_for_display(raw_name, symbol_display):
    """nameFa نباید کلید داخلی (TEHRAN_price_eur) باشد؛ نام فارسی یا نماد نمایشی.

    برخی ردیف‌های قدیمی به‌جای نام فارسی، همان کلید داخلی موتور ذخیره شده‌اند و در
    پنل/سوابق به‌جای «دلار آزاد» متن فنی نشان داده می‌شدند. نگاشت داخلی مبنا است تا
    وابستگی به import اختیاری updater_market نباشد.
    """
    if not raw_name:
        return symbol_display
    up = raw_name.upper()
    if not (up.startswith("TEHRAN") or "UAE" in up):
        return raw_name
    internal = tehran_internal_key(raw_name)
    fa = _TEHRAN_FA_NAMES.get(internal)
    if fa:
        return fa
    try:
        got = _tehran_name_fa(internal)
        if got and not got.upper().startswith("TEHRAN") and "UAE" not in got.upper():
            return got
    except Exception:
        pass
    return symbol_display


def _db_connect(path=None, timeout=30):
    """اتصال با انتظار قفل.

    چند نوشتنندهٔ هم‌زمان (حلقهٔ پایش ۶۰ ثانیه‌ای، get_signals، تایمر یادگیری و پنل)
    روی یک فایل SQLite می‌نویسند؛ بدون busy_timeout کافی، ذخیرهٔ سیگنال با
    «database is locked» رد می‌شود و وضعیت lifecycle از دست می‌رود.
    """
    import sqlite3 as _sq
    conn = _sq.connect(path or DB_PATH, timeout=timeout)
    try:
        conn.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
    except Exception:
        pass
    return conn


def tehran_display_symbol(symbol):
    """نماد قابل نمایش بازار تهران (مثل AED/IRT). برای بقیهٔ بازارها بدون تغییر."""
    if not symbol:
        return symbol
    key = symbol if symbol.startswith("TEHRAN_") else "TEHRAN_" + symbol
    return TEHRAN_DISPLAY_SYMBOL.get(key.upper(), symbol)


def resolve_tehran_symbol(symbol):
    """نماد نمایشی یا کلید داخلی را به کلید داخلی موتور (TEHRAN_*) تبدیل می‌کند."""
    if not symbol:
        return symbol
    up = symbol.strip().upper()
    if up in TEHRAN_KEY_BY_DISPLAY:
        return TEHRAN_KEY_BY_DISPLAY[up]
    if up.startswith("TEHRAN_"):
        return up
    return "TEHRAN_" + up


def _fresh_forex_pips(sig):
    kind = {
        "TP1_HIT": "TP1", "TP2_HIT": "TP2", "SL_HIT": "SL",
        "BREAK_EVEN": "BREAK_EVEN", "MARKET_CLOSE": "MARKET",
    }.get(sig.get("status"))
    if not kind:
        return sig.get("result_pips")
    pips = _pnl_pips(sig, sig.get("closed_price", 0), kind)
    return sig.get("result_pips") if pips is None else pips


def _sig_info(sig):
    return {
        "signal_id": sig.get("signal_id", ""), "id": sig.get("signal_id", ""),
        "symbol": tehran_display_symbol(sig.get("symbol", "")),
        "market": sig.get("market", ""),
        "name_fa": sig.get("name_fa", ""), "type": sig.get("type", ""),
        "entry_price": sig.get("entry_price", 0), "stop_loss": sig.get("stop_loss", 0),
        "target1": sig.get("target1", 0), "target2": sig.get("target2", 0),
        "confidence": sig.get("confidence", 0), "size_pct": sig.get("size_pct", 5.0),
        "filters": sig.get("filters", []),
        "timestamp": sig.get("timestamp", 0), "expires_at": sig.get("expires_at", 0),
        "market_type": sig.get("market_type"), "leverage": sig.get("leverage", 1),
        "profit_target1": sig.get("profit_target1", 0), "profit_target2": sig.get("profit_target2", 0),
        "profit_target1_lev": sig.get("profit_target1_lev", 0),
        "profit_target2_lev": sig.get("profit_target2_lev", 0),
        "issued_count": sig.get("issued_count", 1), "status": sig.get("status", "ACTIVE"),
        "activated_at": sig.get("activated_at", 0),
        "entered_at": int(sig.get("entered_at") or 0) or int(sig.get("activated_at") or 0),
        "emergency_at": sig.get("emergency_at", 0),
        "tp1_hit_at": sig.get("tp1_hit_at", 0), "closed_at": sig.get("closed_at", 0),
        "closed_price": sig.get("closed_price", 0), "result_pnl": sig.get("result_pnl"),
        "result_pips": (_fresh_forex_pips(sig)
                        if sig.get("market") == "forex" and int(sig.get("closed_at") or 0) > 0
                        else sig.get("result_pips")),
        "timeframe": sig.get("timeframe") or "",
        "market_price": sig.get("market_price", 0),
        # چرخهٔ انتظارِ ورود: شمار تمدیدهای ۲ساعته و انقضای قطعی ۲۴ساعته.
        # `rearms` اگر در حافظه نبود (مثلاً بعد از ری‌استارت) از روی خودِ
        # پنجره استنباط می‌شود: expiresAt جلوتر از صدور+۲ساعت یعنی تمدید.
        "rearms": int(sig.get("rearms") or 0) or (
            1 if (int(sig.get("expires_at") or 0) > int(sig.get("timestamp") or 0)
                  + SIGNAL_ENTRY_WINDOW_MS + 60_000) else 0),
        "hard_expires_at": (int(sig.get("timestamp") or 0) + SIGNAL_PENDING_MAX_MS
                            if sig.get("status") == "PENDING" else 0),
    }


def _trend_quality(candles):
    """کیفیت روند از ۰ تا ۱ بر پایهٔ ADX و هم‌جهتی EMA20/50.

    ADX قدرت روند را می‌گوید (بدون جهت) و فاصلهٔ نسبی EMA20 از EMA50 می‌گوید
    روند چقدر «Established» است. این عدد به‌جای آستانهٔ ثابت، تصمیم می‌گیرد
    سیگنال صادر شود یا نه.
    """
    try:
        if not candles or len(candles) < 60:
            return 0.0, 0.0
        closes = [k[4] for k in candles]
        adx_v = last_valid(adx(candles, 14))
        adx_v = float(adx_v) if adx_v is not None else 0.0
        ema_s = last_valid(ema(closes, 20))
        ema_l = last_valid(ema(closes, 50))
        if not ema_s or not ema_l or ema_l == 0:
            return 0.0, adx_v
        # ADX: زیر ۱۵ بی‌روند، بالای ۳۵ روند قوی
        adx_part = max(0.0, min(1.0, (adx_v - 12.0) / 23.0))
        # فاصلهٔ EMA: نسبت اختلاف به قیمت (معمولاً ۰.۲٪ تا ۲٪)
        sep = abs(ema_s - ema_l) / float(closes[-1]) * 100.0
        ema_part = max(0.0, min(1.0, sep / 1.5))
        return round(0.6 * adx_part + 0.4 * ema_part, 3), round(adx_v, 1)
    except Exception:
        return 0.0, 0.0


def _adaptive_min_score(market, trend_q, base_score):
    """آستانهٔ امتیاز بر پایهٔ کیفیت روند.

    روند قوی ⇒ آستانهٔ پایین‌تر (سیگنال‌های بیشتر، چون روند هست)
    روند ضعیف/رنج ⇒ آستانهٔ بالاتر (فقط نامزدهای واقعاً قوی)
    سقف و کف هر دو از `base_score` (که خودش با پر بودن سبد بالا می‌رود).
    """
    if trend_q >= 0.55:
        # روند قوی: پیوستن به روند احتمال موفقیت را بالا می‌برد ⇒ آستانه ۲ واحد پایین
        return max(2, base_score - 2)
    if trend_q <= 0.20:
        # بازار رنج: جهت قابل اتکا نیست ⇒ فقط نامزدهای واقعاً قوی
        return min(7, base_score + 2)
    return base_score


def _analyze_multitf(market, symbol, name_fa, tf_map):
    """کریپتو/فارکس: سه موتور روی ۱۵m/۱h/۴h؛ تهران: موتور قبلی."""
    if _is_crypto_market(market) or market == "forex":
        return _analyze_multi_engines(market, symbol, name_fa, tf_map)
    tfs = SIGNAL_TIMEFRAMES.get(market) or ["1h"]
    if market == "tehran":
        candidates = []
        for tf in tfs:
            c = (tf_map.get(tf) or {}).get(symbol)
            if c and len(c) >= 50:
                s = analyze([k[4] for k in c], market, symbol, name_fa, candles=c, timeframe=tf)
                if s:
                    candidates.append((tf, s))
        if not candidates:
            return None
        candidates.sort(key=lambda x: (
            -(x[1].get("confidence") or 0),
            -abs(float(x[1].get("_penetration_pct") or 0)),
            tfs.index(x[0]),
        ))
        return candidates[0][1]
    for tf in tfs:
        c = (tf_map.get(tf) or {}).get(symbol)
        if c and len(c) >= 25:
            return analyze([k[4] for k in c], market, symbol, name_fa, candles=c, timeframe=tf)
    return None


def get_signals(market):
    """نقطهٔ ورود سیگنال‌ها.

    market='crypto' نمای ادغامی «اسپات + فیوچرز» است (سازگاری با اپ و پنل)؛
    برای دریافت جداگانه می‌توان 'crypto_spot' یا 'crypto_futures' را صدا زد.
    """
    if market == "crypto":
        merged = []
        for bucket in CRYPTO_BUCKETS:
            if bucket in SIGNAL_ALLOWED_BUCKETS:
                merged.extend(get_signals(bucket))
            else:
                merged.extend(_signals_from_db(bucket))
        merged.sort(key=lambda x: x.get("confidence", 0), reverse=True)
        return merged
    if market not in SIGNAL_ALLOWED_BUCKETS:
        # این سطل دیگر سیگنال زنده صادر نمی‌کند، اما سوابق بسته (از جمله بک‌تست
        # تاریخی) باید در بخش سوابق اپ دیده شوند. تحلیل/صدور اجرا نمی‌شود.
        rows = _signals_from_db(market)
        cache = _signals_cache.setdefault(
            market, {"signals": [], "ts": 0, "analysis_ts": 0})
        cache["signals"] = rows
        cache["ts"] = time.time()
        return rows
    with DATA_LOCK:
        cache = _signals_cache[market]
        # ملاکِ «تازه‌بودن»، فقط زمان آخرین *تحلیل* است؛ نه زمان تازه‌سازی کش.
        # حلقهٔ پایش هر ۶۰ ثانیه cache["ts"] را برای نمایش وضعیت لحظه‌ای اپ
        # به‌روز می‌کرد و اگر همین ts ملاکِ میان‌برِ تحلیل بود، ‌get_signals هرگز
        # تحلیل تازه اجرا نمی‌کرد و سیگنال جدید صادر نمی‌شد (بازار قفل می‌شد).
        if cache["signals"] and time.time() - cache.get("analysis_ts", 0) < SIGNAL_CACHE_SECONDS:
            return cache["signals"]
        try:
            now_ms = int(time.time() * 1000)
            prices = {}
            # سقف سیگنال تازه در هر چرخه: بازار ضعیف نباید یک‌جا ده‌ها سیگنال
            # بیرون بریزد؛ نامزدهای باقی‌مانده در چرخه‌های بعدی بررسی می‌شوند.
            emitted_here = 0
            emit_blocked = _in_kill_zone(now_ms) if _is_crypto_market(market) else False
            if _is_crypto_market(market):
                candles = ensure_crypto_candles()
                tf_map = {"1h": candles}
                for tf in SIGNAL_TIMEFRAMES[_parent_market(market)]:
                    tf_map[tf] = ensure_crypto_candles_tf(tf)
                name_map = dict(COINS)
                btc_candles = candles.get("BTCUSDT")
                enabled_buckets = [b for b in CRYPTO_BUCKETS if b in SIGNAL_ALLOWED_BUCKETS]
                for sym, c in candles.items():
                    if not c or len(c) < 60:
                        continue
                    closes = [k[4] for k in c]
                    current_price = closes[-1]
                    prices[sym] = current_price
                    if sym not in SIGNAL_ALLOWED_SYMBOLS:
                        continue
                    # یک تحلیل مشترک، سپس یک سیگنال مستقل برای هر سطل فعال
                    base = _analyze_multitf(_parent_market(market), sym, name_map.get(sym, sym), tf_map)
                    if base and not _btc_alignment_ok(sym, base.get("type"), btc_candles):
                        base["_btc_penalty"] = 0.35
                        base["_quality"] = round(max(0.0, (base.get("_quality") or 0.0) - base["_btc_penalty"]), 3)
                        conf = max(40, min(95, int(base.get("confidence") or 40) - 6))
                        base["confidence"] = conf
                        base["confidence_level"] = "بالا" if conf >= 80 else "متوسط" if conf >= 60 else "پایین"
                        filters = base.get("filters") or []
                        if not any("هم‌راستایی BTC" in str(f) for f in filters):
                            filters.append("جریمه هم‌راستایی BTC: خلاف روند بیت‌کوین (-6 امتیاز)")
                        base["filters"] = filters
                        print(f"[signal] penalty {sym} ({market}): BTC_ALIGN type={base.get('type')} engine={base.get('_engine')} tf={base.get('timeframe')} quality={base.get('_quality')} conf={conf}", flush=True)

                    for bucket in enabled_buckets:
                        _update_signal_status(bucket, sym, current_price, base)
                        if not base:
                            continue
                        if emitted_here >= SIGNAL_MAX_PER_CYCLE:
                            continue
                        s = _apply_bucket_profile(
                            base, bucket, base.get("_atr"), base.get("_last_close"), now_ms
                        )
                        if not s:
                            continue
                        ok, why = _pre_ai_gate(bucket, sym, s, current_price, emit_blocked)
                        if not ok:
                            print(f"[signal] pre-gate {sym} ({bucket}): {why}", flush=True)
                            continue
                        s = _maybe_ai_signal(bucket, sym, name_map.get(sym, sym), current_price, s, closes, c, tf_map)
                        if s:
                            s = _apply_bucket_profile(s, bucket, base.get("_atr"), base.get("_last_close"), now_ms)
                            if not s:
                                continue
                            _stamp_signal(bucket, s, now_ms, current_price)
                            emitted_here += 1
                    time.sleep(0.05)
            elif market == "forex":
                candles_map = ensure_forex_candles()
                tf_map = {"1h": candles_map}
                for tf in SIGNAL_TIMEFRAMES[market]:
                    tf_map[tf] = ensure_forex_candles_tf(tf)
                fx_open = _fx_market_open()
                for pair, name_fa in FOREX_PAIRS:
                    c = candles_map.get(pair)
                    if not c or len(c) < 60:
                        continue
                    closes = [k[4] for k in c]
                    current_price = closes[-1]
                    prices[pair] = current_price
                    s = _analyze_multitf(market, pair, name_fa, tf_map)
                    _update_signal_status(market, pair, current_price, s)
                    if s and fx_open and emitted_here < SIGNAL_MAX_PER_CYCLE:
                        ok, why = _pre_ai_gate(market, pair, s, current_price, emit_blocked)
                        if not ok:
                            print(f"[signal] pre-gate {pair} ({market}): {why}", flush=True)
                            continue
                        s = _maybe_ai_signal(market, pair, name_fa, current_price, s, closes, c, tf_map)
                        if s:
                            _stamp_signal(market, s, now_ms, current_price)
                            emitted_here += 1
                    time.sleep(0.05)
            elif market == "tehran":
                candles_map = ensure_tehran_candles()
                tf_map = {"1h": candles_map}
                for tf in SIGNAL_TIMEFRAMES[market]:
                    tf_map[tf] = ensure_tehran_candles_tf(tf)
                for sym, c in candles_map.items():
                    if not c or len(c) < 50:
                        continue
                    closes = [k[4] for k in c]
                    current_price = closes[-1]
                    prices[sym] = current_price
                    t_name = _tehran_name_fa(sym)
                    s = _analyze_multitf(market, sym, t_name, tf_map)
                    _update_signal_status(market, sym, current_price, s)
                    if s and emitted_here < SIGNAL_MAX_PER_CYCLE:
                        ok, why = _pre_ai_gate(market, sym, s, current_price, emit_blocked)
                        if not ok:
                            print(f"[signal] pre-gate {sym} ({market}): {why}", flush=True)
                            continue
                        s = _maybe_ai_signal(market, sym, t_name, current_price, s, closes, c, tf_map)
                        if s:
                            _stamp_signal(market, s, now_ms, current_price)
                            emitted_here += 1
                    time.sleep(0.05)
            target_buckets = ([b for b in CRYPTO_BUCKETS if b in SIGNAL_ALLOWED_BUCKETS]
                              if _is_crypto_market(market) else [market])
            for bucket in target_buckets:
                _queue_prune(bucket, now_ms)
                for sym in list(_active_signals[bucket].keys()):
                    if sym in prices:
                        _update_signal_status(bucket, sym, prices[sym])

            signals = []
            for sym, act in _active_signals[market].items():
                signals.append(_sig_info(act))

            cutoff_ms = now_ms - SIGNAL_HISTORY_CLEANUP_MS
            _completed_signals[market] = [
                cs for cs in _completed_signals[market]
                if not (cs.get("status") == "EXPIRED" and cs.get("activated_at", 0) == 0
                        and cs.get("closed_at", 0) > 0 and cs.get("closed_at", 0) < cutoff_ms)
            ]

            for cs in _completed_signals[market]:
                signals.append(_sig_info(cs))

            # ادغام با سوابق دیتابیس (مثل _collect_and_save_signals): سوابق بسته،
            # از جمله بک‌تست تاریخی، حتی وقتی هیچ سیگنال بازی نیست باید در اپ دیده شوند.
            by_id = {}
            for item in _signals_from_db(market):
                key = item.get("signal_id") or item.get("id")
                if key:
                    by_id[key] = item
            for item in signals:
                key = item.get("signal_id") or item.get("id")
                if key:
                    by_id[key] = item
            signals = list(by_id.values())

            signals.sort(key=lambda s: s.get("confidence", 0), reverse=True)
            cache["signals"] = signals
            cache["ts"] = time.time()
            cache["analysis_ts"] = time.time()
            _save_signals_to_db(market, signals)
            if _is_crypto_market(market):
                merged = sorted(
                    [s for b in CRYPTO_BUCKETS if b in SIGNAL_ALLOWED_BUCKETS
                     for s in _signals_cache[b]["signals"]],
                    key=lambda x: x.get("confidence", 0), reverse=True,
                )
                _signals_cache["crypto"]["signals"] = merged
                _signals_cache["crypto"]["ts"] = time.time()
                _signals_cache["crypto"]["analysis_ts"] = time.time()
            return signals
        except Exception:
            if cache["signals"]:
                return cache["signals"]
            raise


def _signals_from_db(market, limit=250):
    """سوابق سیگنال از دیتابیس (منبع حقیقت سوابق).

    لیست قبلی فقط از حافظه ساخته می‌شد و `_completed_signals` با هر ری‌استارت
    و با سقف ۲۰۰تایی بخشی از سوابق را از دست می‌داد ⇒ کاربر می‌دید سیگنالی
    «پریده». حالا هر چیزی که در جدول `signal` هست به اپ نشان داده می‌شود.
    """
    out = []
    try:
        import sqlite3 as _sqlite3
        conn = _db_connect()
        conn.row_factory = _sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT * FROM signal WHERE market=? ORDER BY timestamp DESC LIMIT ?",
                (market, limit)).fetchall()
        finally:
            conn.close()
        for r in rows:
            d = dict(r)
            if _is_hidden_archived_row(d):
                continue
            if d.get("market") == "tehran":
                d["symbol"] = tehran_display_symbol(d.get("symbol", ""))
            out.append(_db_row_to_sig_info(d, market))
    except Exception as e:
        print(f"[signal] history from DB failed for {market}: {e!r}", flush=True)
    return out


def _db_row_to_sig_info(d, market):
    """تبدیل ردیف جدول signal به همان شکلی که `_sig_info` برمیگرداند."""
    try:
        size_pct = float(d.get("sizePct") or 0) or 5.0
    except (TypeError, ValueError):
        size_pct = 5.0
    return {

        "signal_id": d.get("id"),
        "symbol": d.get("symbol"),
        "name_fa": d.get("nameFa") or "",
        "type": d.get("type"),
        "entry_price": d.get("entryPrice") or 0,
        "stop_loss": d.get("stopLoss") or 0,
        "target1": d.get("target1") or 0,
        "target2": d.get("target2") or 0,
        "filters": _safe_filters(d.get("filtersJson")),
        "confidence": d.get("confidence") or 0,
        "timestamp": d.get("timestamp") or 0,
        "expires_at": d.get("expiresAt") or 0,
        "market_type": d.get("marketType"),
        "leverage": d.get("leverage") or 1,
        "profit_target1": d.get("profitTarget1") or 0,
        "profit_target2": d.get("profitTarget2") or 0,
        "profit_target1_lev": d.get("profitTarget1Lev") or 0,
        "profit_target2_lev": d.get("profitTarget2Lev") or 0,
        "issued_count": d.get("issuedCount") or 1,
        "status": d.get("status"),
        "market": d.get("market") or market,
        "id": d.get("id"),
        "activated_at": d.get("activatedAt") or 0,
        "entered_at": d.get("enteredAt") or d.get("activatedAt") or 0,
        "emergency_at": d.get("emergencyAt") or 0,
        "tp1_hit_at": d.get("tp1HitAt") or 0,
        "closed_at": d.get("closedAt") or 0,
        "closed_price": d.get("closedPrice") or 0,
        "result_pnl": d.get("resultPnl"),
        "result_pips": d.get("resultPips"),
        "timeframe": d.get("timeframe") or "",
        "market_price": d.get("marketPrice") or 0,
        "size_pct": size_pct,
        "rearms": 0,
        "hard_expires_at": d.get("expiresAt") or 0,
    }


def _signal_from_db_row(d, market):
    filters = _safe_filters(d.get("filtersJson"))
    row_market = d.get("market") or market
    if row_market not in SIGNAL_ALLOWED_BUCKETS:
        row_market = market
    symbol = d.get("symbol", "")
    if row_market == "tehran":
        symbol = tehran_internal_key(symbol)
    sig = {
        "signal_id": d.get("id") or _canonical_signal_id(
            row_market, symbol, d.get("type", ""), d.get("timestamp", 0)),
        "id": d.get("id") or "",
        "symbol": symbol,
        "name_fa": d.get("nameFa") or "",
        "type": d.get("type", "BUY"),
        "entry_price": d.get("entryPrice", 0),
        "stop_loss": d.get("stopLoss", 0),
        "target1": d.get("target1", 0),
        "target2": d.get("target2", 0),
        "confidence": d.get("confidence", 0),
        "size_pct": float(d.get("sizePct") or 0) or 5.0,
        "rearms": 0,
        "filters": filters,
        "entry_mode": ("pullback" if any(
            ("پولبک" in str(f) or "ریتست" in str(f)) for f in filters)
            else "breakout"),
        "timestamp": d.get("timestamp", 0),
        "expires_at": d.get("expiresAt", 0),
        "market_type": d.get("marketType"),
        "leverage": d.get("leverage", 1),
        "profit_target1": d.get("profitTarget1", 0),
        "profit_target2": d.get("profitTarget2", 0),
        "profit_target1_lev": d.get("profitTarget1Lev", 0),
        "profit_target2_lev": d.get("profitTarget2Lev", 0),
        "issued_count": d.get("issuedCount", 1),
        "status": d.get("status") or "PENDING",
        "activated_at": d.get("activatedAt") or 0,
        "entered_at": d.get("enteredAt") or d.get("activatedAt") or 0,
        "emergency_at": d.get("emergencyAt") or 0,
        "tp1_hit_at": d.get("tp1HitAt") or 0,
        "closed_at": d.get("closedAt") or 0,
        "closed_price": d.get("closedPrice") or 0,
        "result_pnl": d.get("resultPnl"),
        "result_pips": d.get("resultPips"),
        "timeframe": d.get("timeframe") or "",
        "market_price": d.get("marketPrice") or 0,
        "market": row_market,
    }
    meta = _engine_meta_from_filters(filters)
    if meta:
        tf = d.get("timeframe") or "1h"
        sig["strategy"] = "multi_engine_v1"
        sig["engine"] = meta["engine"]
        sig["entry_mode"] = "pullback"
        sig["wait_bars"] = meta["wait_bars"]
        sig["hold_bars"] = meta["hold_bars"]
        sig["lookback"] = meta["lookback"]
        sig["wait_ms"] = meta["wait_bars"] * _tf_ms(tf)
        sig["hold_ms"] = meta["hold_bars"] * _tf_ms(tf)
    return sig


def _collect_and_save_signals(market, invalidate=False):
    """ساخت لیست کامل (باز + بسته)، ثبت در دیتابیس و تازه‌سازی کش — مشترک بین get_signals و پایش خودکار.

    تازه‌سازی کش اینجا حیاتی است: ترد پایش هر ۶۰ ثانیه وضعیت سیگنال‌های باز را
    (TP1/TP2/SL/ورود) به‌روز می‌کند؛ اگر کش /signals باطل نشود، اپ تا ۱۵ دقیقه
    وضعیت قدیمی را نشان می‌دهد در حالی که پنل (که مستقیم از DB می‌خواند) تازه است.
    """
    signals = []
    for sym, act in _active_signals[market].items():
        signals.append(_sig_info(act))
    for cs in _completed_signals[market]:
        signals.append(_sig_info(cs))
    signals.sort(key=lambda s: s.get("confidence", 0), reverse=True)
    saved_ok = _save_signals_to_db(market, signals) is not False
    if not saved_ok:
        print(f"[signal] WARNING: {market} lifecycle not persisted this cycle "
              f"({len(signals)} signals) — DB may lag memory", flush=True)
    # ادغام با سوابق دیتابیس: هر چیزی که در جدول هست به اپ نشان داده می‌شود
    # تا هیچ سیگنالی به‌خاطر پاک شدن از حافظه «پریده» به نظر نرسد. ردیف‌های
    # حافظه برنده‌اند چون تازه‌ترند.
    by_id = {}
    for item in _signals_from_db(market):
        key = item.get("signal_id") or item.get("id")
        if key:
            by_id[key] = item
    for item in signals:
        key = item.get("signal_id") or item.get("id")
        if key:
            by_id[key] = item
    signals = list(by_id.values())
    cache = _signals_cache[market]
    cache["signals"] = signals
    cache["ts"] = time.time()
    if invalidate:
        cache["analysis_ts"] = 0
    if market in CRYPTO_BUCKETS:
        merged = sorted(
            [s for b in CRYPTO_BUCKETS if b in SIGNAL_ALLOWED_BUCKETS
             for s in _signals_cache[b]["signals"]],
            key=lambda x: x.get("confidence", 0), reverse=True,
        )
        _signals_cache["crypto"]["signals"] = merged
        _signals_cache["crypto"]["ts"] = time.time()
        if invalidate:
            _signals_cache["crypto"]["analysis_ts"] = 0
    return signals, saved_ok


MONITOR_INTERVAL = 60  # ثانیه: فاصله پایش خودکار سیگنال‌های باز
_MONITOR_WICK_BARS = 3  # تعداد آخرین کندل‌ها برای محاسبه high/low (فارکس همهٔ روز را می‌گیرد → فقط همین چندتای آخر معتبرند)

def _fetch_monitor_m1(market, symbols):
    """کندل‌های ۱ دقیقه‌ای فقط برای نمادهای دارای سیگنال باز (بدون کش سرور).

    نمادهای باز ممکن است با اسلش (SOL/USDT) از دیتابیس restore شده باشند؛
    برای بایننس اسلش حذف می‌شود ولی کلید خروجی همان نماد اصلی می‌ماند.
    فقط _MONITOR_WICK_BARS کندل آخر نگه داشته می‌شود: Yahoo دادهٔ ۱ دقیقه‌ای را
    برای کل یک روز برمی‌گرداند و استفاده از high/low کل آن روز باعث لمس فانتوم
    TP/SL توسط سایه‌های کهنه می‌شد (مثل سیگنال‌های فارکس چند دقیقهٔ قبل).
    """
    out = {}
    if not symbols:
        return out
    workers = min(8, len(symbols))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        if _is_crypto_market(market):
            futs = {ex.submit(_fetch_crypto_klines, s, "1m", 4): s for s in symbols}
        else:
            futs = {ex.submit(fetch_yahoo_forex_candles, p, "1m", "1d"): p for p in symbols}
        for fut in as_completed(futs):
            key = futs[fut]
            try:
                c = fut.result()
                if c:
                    closed = _closed_bars(c, "1m")
                    if closed:
                        out[key] = closed[-_MONITOR_WICK_BARS:]
            except Exception as e:
                print(f"[signal] monitor candle failed {market} {key}: {e!r}", flush=True)
    return out


def _signal_wick(bars):
    """high/low همه کندل‌های اخیر به‌علاوه close آخرین کندل."""
    high = max(k[2] for k in bars)
    low = min(k[3] for k in bars)
    close = bars[-1][4]
    return close, (high, low)


def _monitor_market_once(market):
    """یک پاس پایش: سیگنال‌های باز با قیمت زنده WS یا کندل‌ها پیشبرد می‌شوند."""
    with DATA_LOCK:
        _watchlist_prune(market, int(time.time() * 1000))
        active_syms = list(_active_signals[market].keys())
        watch_syms = list(_watchlist[market].keys())
    syms = list(dict.fromkeys(active_syms + watch_syms))
    if not syms:
        return
    if market == "tehran":
        _monitor_tehran_once(active_syms, watch_syms)
        return
    if market == "forex" and not _fx_market_open():
        return
    is_crypto = _is_crypto_market(market)
    m1 = _fetch_monitor_m1(market, syms) if not is_crypto else {}
    with DATA_LOCK:
        for sym in active_syms:
            px = lbank_source.live_price(sym) if is_crypto else 0.0
            if px > 0:
                _update_signal_status(market, sym, px, None, hl=(px, px), m1_bars=None)
            else:
                bars = m1.get(sym)
                if bars:
                    close, hl = _signal_wick(bars)
                    _update_signal_status(market, sym, close, None, hl, bars)
        for sym in watch_syms:
            px = lbank_source.live_price(sym) if is_crypto else 0.0
            if px > 0:
                _promote_watchlist_with_price(market, sym, px, hl=(px, px))
            else:
                bars = m1.get(sym)
                if bars:
                    close, hl = _signal_wick(bars)
                    _promote_watchlist_with_price(market, sym, close, hl)
        _collect_and_save_signals(market)


def _monitor_tehran_once(syms, watch_syms=()):
    """پایش سیگنال‌های باز بازار تهران — قیمت از آخرین snapshot."""
    try:
        from db_schema import get_db
        conn = get_db()
        for sym in syms:
            row = conn.execute(
                "SELECT price FROM price_snapshot WHERE symbol = ? ORDER BY ts DESC LIMIT 1",
                (sym,)
            ).fetchone()
            if row:
                _update_signal_status("tehran", sym, float(row[0]))
        for sym in watch_syms:
            row = conn.execute(
                "SELECT price FROM price_snapshot WHERE symbol = ? ORDER BY ts DESC LIMIT 1",
                (sym,)
            ).fetchone()
            if row:
                _promote_watchlist_with_price("tehran", sym, float(row[0]))
        conn.close()
        _collect_and_save_signals("tehran")
    except Exception as e:
        print(f"[signal] tehran monitor failed: {e!r}", flush=True)


_vip_warned = {}


def _check_vip_expiry():
    """ارسال یادآوری پایان اشتراک — یک بار برای هر سطح (۳/۲/۱ روز، مثل چک محلی قبلی)."""
    try:
        import db_helper
        import fcm_push
        rows = db_helper.read_query("SELECT device_id, expires_at FROM vip_used")
        now_s = time.time()
        for r in rows:
            dev = r.get("device_id")
            exp = r.get("expires_at") or 0
            if not dev or exp <= 0 or exp == -1:
                continue
            days = int((exp - now_s + 86_400 - 1) // 86_400)
            if not 1 <= days <= 3:
                continue
            state = _vip_warned.get(dev)
            if state is None or state[0] != exp:
                state = (exp, set())
                _vip_warned[dev] = state
            if days in state[1]:
                continue
            state[1].add(days)
            fcm_push.send_vip_expiry(dev, days)
    except Exception as e:
        print(f"[fcm] vip expiry check failed: {e}")


_emit_lock = threading.Lock()


def _signal_emission_loop():
    """تحلیل و صدور سیگنال بدون وابستگی به باز شدن اپ.

    پیش از این، `get_signals()` تنها جایی بود که `_analyze_multitf()` را صدا می‌زد،
    پس هر بازار فقط وقتی تحلیل می‌شد که کسی همان بازار را از اپ می‌خواست. نتیجه:
    اگر کاربر چند روز تب «کریپتو» را باز نمی‌کرد، برای آن سطل اصلاً سیگنال صادر
    نمی‌شد (حالی که نامزدهای فراوانی وجود داشتند). این حلقه هر بازار را
    «بی‌مخاطب» تحلیل می‌کند تا صدور مستقل از استفادهٔ اپ باشد.
    """
    _smart_lock_path = "/tmp/bazarban_smart.lock"
    _signal_priority_path = "/tmp/bazarban_signal.priority"
    while True:
        time.sleep(SIGNAL_EMIT_INTERVAL)
        # اولویت با سیگنال است: تیک سیگنال هرگز رد نمی‌شود. اگر مدل تحلیل هوشمند
        # در حال اجراست، پرچم اولویت می‌گذاریم، منتظر پایان همان call می‌مانیم و
        # سپس تیک سیگنال اجرا می‌شود. smart هم این پرچم را می‌بیند و شروع نمی‌کند.
        try:
            waited = 0
            while os.path.exists(_smart_lock_path):
                age = time.time() - os.path.getmtime(_smart_lock_path)
                if age > 900:
                    try:
                        os.remove(_smart_lock_path)
                    except Exception:
                        pass
                    break
                try:
                    with open(_signal_priority_path, "w") as _pf:
                        _pf.write(str(int(time.time())))
                except Exception:
                    pass
                if waited >= 240:
                    print("[signal] smart call exceeded wait window; running anyway", flush=True)
                    break
                print("[signal] smart model call in progress; signal has priority, waiting (%ds)" % waited, flush=True)
                time.sleep(2)
                waited += 2
        except Exception:
            pass
        try:
            # نبض تشخیصی: اگر تعداد کندل‌ها صفر باشد، تحلیل هیچ نامزدی نمی‌سازد
            print(
                "[signal] emit tick: crypto_candles=%d src=%s forex_pairs=%d active=%s" % (
                    len(_crypto_candles["data"]), _crypto_source.get("value"),
                    len(_forex_data["data"]),
                    {m: len(_active_signals[m]) for m in MARKET_BUCKETS},
                ), flush=True)
        except Exception:
            pass
        # قفل فایل برای جلوگیری از همپوشانی با OmniRoute
        _lock_path = "/tmp/bazarban_signal.lock"
        try:
            with open(_lock_path, "w") as _lf:
                _lf.write(str(int(time.time())))
        except Exception:
            pass
        # حالا که قفل سیگنال گرفته شد، پرچم اولویت برداشته می‌شود
        try:
            os.remove(_signal_priority_path)
        except Exception:
            pass
        for market in MARKET_BUCKETS:
            try:
                if not _emit_lock.acquire(blocking=False):
                    # قبلاً «return» بود که کل ترد صدور را برای همیشه می‌کشت
                    print("[signal] emit: cycle still running, skip tick", flush=True)
                    continue
                try:
                    get_signals(market)
                finally:
                    _emit_lock.release()
            except Exception as e:
                # مسیر خاموشی هرگز نباید حلقه را بکشد
                print(f"[signal] emit error ({market}): {e}")
        # آزادسازی قفل
        try:
            os.remove(_lock_path)
        except Exception:
            pass


def _monitor_active_signals_loop():
    """ترد پایش خودکار: هر MONITOR_INTERVAL ثانیه چرخه حیات سیگنال‌های باز پیشبرد می‌شود."""
    print(f"[signal] monitor loop started (every {MONITOR_INTERVAL}s)")
    while True:
        t0 = time.time()
        for bucket in CRYPTO_BUCKETS:
            if bucket not in SIGNAL_ALLOWED_BUCKETS:
                continue
            try:
                _monitor_market_once(bucket)
            except Exception as e:
                print(f"[signal] monitor {bucket} error: {e}")
        try:
            _monitor_market_once("forex")
        except Exception as e:
            print(f"[signal] monitor forex error: {e}")
        try:
            _monitor_market_once("tehran")
        except Exception as e:
            print(f"[signal] monitor tehran error: {e}")
        _check_vip_expiry()
        _lifecycle_audit()
        time.sleep(max(1.0, MONITOR_INTERVAL - (time.time() - t0)))


def _save_signals_to_db(market, signals):
    return _with_db_retry(_save_signals_to_db_inner, market, signals)


def _save_signals_to_db_inner(market, signals):
    try:
        from db_helper import update_section

        def write(conn):
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("""
                CREATE TABLE IF NOT EXISTS signal (
                    id TEXT PRIMARY KEY,
                    signalId TEXT, symbol TEXT, nameFa TEXT, type TEXT,
                    entryPrice REAL, stopLoss REAL, target1 REAL, target2 REAL,
                    filtersJson TEXT, confidence INTEGER, timestamp INTEGER,
                    expiresAt INTEGER, marketType TEXT, leverage INTEGER,
                    profitTarget1 REAL, profitTarget2 REAL,
                    profitTarget1Lev REAL, profitTarget2Lev REAL,
                    isVip INTEGER, issuedCount INTEGER, status TEXT,
                    market TEXT,
                    activatedAt INTEGER DEFAULT 0,
                    enteredAt INTEGER DEFAULT 0,
                    emergencyAt INTEGER DEFAULT 0,
                    tp1HitAt INTEGER DEFAULT 0,
                    closedAt INTEGER DEFAULT 0,
                    closedPrice REAL DEFAULT 0,
                    resultPnl REAL,
                    resultPips REAL,
                    timeframe TEXT DEFAULT '',
                    marketPrice REAL DEFAULT 0
                )
            """)
            new_cols = {
                "activatedAt": "INTEGER DEFAULT 0",
                "enteredAt": "INTEGER DEFAULT 0",
                "emergencyAt": "INTEGER DEFAULT 0",
                "tp1HitAt": "INTEGER DEFAULT 0",
                "closedAt": "INTEGER DEFAULT 0",
                "closedPrice": "REAL DEFAULT 0",
                "resultPnl": "REAL",
                "timeframe": "TEXT DEFAULT ''",
                "marketPrice": "REAL DEFAULT 0",
            }
            existing = {r[1] for r in c.execute("PRAGMA table_info(signal)").fetchall()}
            for col, decl in new_cols.items():
                if col not in existing:
                    c.execute(f"ALTER TABLE signal ADD COLUMN {col} {decl}")
            c.execute("UPDATE signal SET enteredAt=activatedAt WHERE enteredAt=0 AND activatedAt>0")

            now_ms = int(time.time() * 1000)
            # ترمیم تایمرهای lifecycle در خود DB پیش از نوشتن: هر ردیفِ واردشده
            # باید ۳۰ روزه باشد. بدون این، یک expiresAt کهنه روی ردیف ACTIVE
            # بعد از ری‌استارت به بسته‌شدن زودهنگام (MARKET_CLOSE) می‌انجامد.
            # ترمیم تایمرها بر اساس بازار: اضطراری از لحظهٔ ورود و «پس از حد سود ۱»
            # فقط وقتی حد سود ۱ خورده (صفر در غیر این صورت).
            for _r in c.execute(
                "SELECT rowid, marketType, tp1HitAt FROM signal "
                "WHERE market=? AND activatedAt>0 AND closedAt=0 "
                "AND status IN ('ACTIVE','EMERGENCY','TP1_HIT') "
                "AND COALESCE(filtersJson,'') NOT LIKE '%wait_bars=%'", (market,)
            ).fetchall():
                _emer, _after = _timer_profile({"market": market,
                                                "market_type": _row_get(_r, "marketType", "")})
                _tp1 = int(_row_get(_r, "tp1HitAt", 0) or 0)
                _want_exp = (_tp1 + _after) if _tp1 > 0 else 0
                c.execute(
                    "UPDATE signal SET emergencyAt=activatedAt+?, expiresAt=? WHERE rowid=?",
                    (_emer, _want_exp, _row_get(_r, "rowid", 0)),
                )
            current_ids = set()
            for s in signals:
                # نماد بازار تهران در DB همیشه نام نمایشی (EUR/IRT) ذخیره می‌شود؛
                # کلید داخلی (TEHRAN_price_eur) فقط داخل موتور و در حافظه می‌ماند.
                db_sym = (tehran_display_symbol(s.get("symbol", ""))
                          if market == "tehran" else s.get("symbol", ""))
                sig_id = _canonical_signal_id(market, s.get("symbol", ""),
                                              s.get("type", ""), s.get("timestamp", 0))
                current_ids.add(sig_id)
                status = s.get("status", "ACTIVE") or "ACTIVE"
                c.execute("""
                    INSERT OR REPLACE INTO signal
                    (id, signalId, symbol, nameFa, type, entryPrice, stopLoss,
                     target1, target2, filtersJson, confidence, timestamp, expiresAt,
                     marketType, leverage, profitTarget1, profitTarget2,
                     profitTarget1Lev, profitTarget2Lev, isVip, issuedCount,
                     status, market, activatedAt, enteredAt, emergencyAt, tp1HitAt,
                     closedAt, closedPrice, resultPnl, resultPips, timeframe, marketPrice,
                     sizePct)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    sig_id, s.get("signal_id", ""), db_sym, s.get("name_fa", ""),
                    s.get("type", ""), s.get("entry_price", 0), s.get("stop_loss", 0),
                    s.get("target1", 0), s.get("target2", 0),
                    json.dumps(s.get("filters", []), ensure_ascii=False),
                    s.get("confidence", 0), s.get("timestamp", 0), s.get("expires_at", 0),
                    s.get("market_type", ""), s.get("leverage", 1),
                    s.get("profit_target1", 0), s.get("profit_target2", 0),
                    s.get("profit_target1_lev", 0), s.get("profit_target2_lev", 0),
                    1 if s.get("is_vip") else 0, s.get("issued_count", 1),
                    status, market,
                    s.get("activated_at", 0),
                    int(s.get("entered_at") or 0) or int(s.get("activated_at") or 0),
                    s.get("emergency_at", 0), s.get("tp1_hit_at", 0),
                    s.get("closed_at", 0), s.get("closed_price", 0), s.get("result_pnl"),
                    s.get("result_pips"),
                    s.get("timeframe") or "",
                    s.get("market_price", 0),
                    float(s.get("size_pct", 5.0) or 0),
                ))
            # پاکسازی ردیف‌های از دست رفته فقط برای سیگنال‌های «واردنشده»:
            # ردیفِ واردشده (activatedAt>0) هرگز نباید با یک expiresAt کهنه
            # یا صرفِ غیب‌بودن از حافظه بسته شود؛ بستن معامله فقط از مسیر
            # _close_active (TP/SL/۳۰ روز/شکست شرایط) انجام می‌شود.
            c.execute(
                "UPDATE signal SET status='EXPIRED', closedAt=? WHERE market=? AND status='PENDING' "
                "AND activatedAt=0 AND expiresAt>0 AND expiresAt<?",
                (now_ms, market, now_ms),
            )
            # سیگنالِ PENDING که در حافظه نیست «منقضی» می‌شود، ولی فقط وقتی
            # واقعاً پنجره‌اش تمام شده باشد. شرط expiresAt لازم است: بدون آن،
            # هر سیگنالی که موقتاً از حافظه جا افتاده بود (مثلاً حین ری‌استارت)
            # بی‌دلیل بسته می‌شد — همان چیزی که ADA را منقضی کرد (ADA ۱۷:۱۳).
            if current_ids and _restore_done:
                marks = ",".join("?" for _ in current_ids)
                c.execute(
                    f"UPDATE signal SET status='EXPIRED', closedAt=? WHERE market=? AND status='PENDING' "
                    f"AND activatedAt=0 AND expiresAt>0 AND expiresAt<? AND id NOT IN ({marks})",
                    [now_ms, market, now_ms] + sorted(current_ids),
                )
            # ── سیاست حفظ سوابق (خواستهٔ صریح کاربر) ──
            # حذف سیگنال‌های «واردنشده و منقضی» از نمایش کاربر، حس دستکاری
            # می‌دهد ⇒ دیگر هیچ سیگنالی حذف نمی‌شود. فقط سطرهای بیش از ۹۰ روز
            # که اصلاً معامله نشدند پاک می‌شوند تا دیتابیس بی‌نهایت بزرگ نشود؛
            # سیگنال‌های واردشده/بسته‌شده **برای همیشه** می‌مان��د.
            cleanup_cutoff = now_ms - SIGNAL_HISTORY_KEEP_MS
            c.execute(
                "DELETE FROM signal WHERE market=? AND activatedAt=0 AND closedAt>0 "
                "AND closedAt<? AND status IN ('EXPIRED','CANCELLED') "
                "AND COALESCE(filtersJson,'') NOT LIKE '%تست تاریخی%'",
                (market, cleanup_cutoff),
            )

        update_section(f"signals_{market}", write)
        return True
    except Exception as e:
        # ناتمام ماندن ذخیره یعنی lifecycle از DB عقب می‌ماند؛ باید دیده شود
        print(f"[signal] DB save FAILED for {market}: {e!r}", flush=True)
        return False


def _signal_health():
    now = time.time()
    def age(ts):
        return int(now - ts) if ts else None
    return {
        "status": "ok",
        "service": "bazarban-signals",
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "crypto": {
            "symbols": len(_crypto_candles["data"]),
            "source": _crypto_source.get("value"),
            "last_fetch_seconds_ago": age(_crypto_candles["ts"]),
            "failures": _crypto_source.get("failures") or None,
        },
        "forex": {
            "pairs": len(_forex_data["data"]),
            "source": _forex_source.get("value"),
            "last_fetch_seconds_ago": age(_forex_data["ts"]),
            "failures": _forex_source.get("failures") or None,
            "last_error": _forex_last_error,
        },
        "emitted": {m: len(items) for m, items in _emitted.items()},
        "active": {m: len(items) for m, items in _active_signals.items()},
        "allocation_pct": {m: round(_total_allocation_pct(m), 1) for m in MARKET_BUCKETS},
        "queue_waiting": {m: len(_signal_queue[m]) for m in MARKET_BUCKETS},
        "watchlist_waiting": {m: len(_watchlist[m]) for m in MARKET_BUCKETS},
    }


# ─────────────────────── Smart Signal (OmniRoute) ───────────────────────

def _load_json_file(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def collect_market_data():
    data = {}
    market = _load_json_file(os.path.join(DATA_DIR, "market.json"))
    for key, val in market.get("data", {}).items():
        price_raw = val.get("price", 0)
        if key in ("ons", "oil", "oil_brent"):
            data[f"tgju_{key}"] = {"name": val.get("title", key), "price_usd": price_raw, "price_toman": 0, "change": val.get("change_percent", 0)}
        else:
            data[f"tgju_{key}"] = {"name": val.get("title", key), "price_usd": 0, "price_toman": price_raw if price_raw > 0 else 0, "change": val.get("change_percent", 0)}

    crypto = _load_json_file(os.path.join(DATA_DIR, "crypto.json"))
    for sym, val in list(crypto.get("data", {}).items())[:15]:
        data[f"crypto_{sym}"] = {"name": val.get("name", sym), "price_usd": val.get("price", 0), "change_24h": val.get("change_percent_24h", 0), "volume_24h": val.get("volume_24h", 0)}

    cm = _load_json_file(os.path.join(DATA_DIR, "crypto_market.json"))
    for sym, val in cm.get("data", {}).items():
        data[f"iran_{sym}"] = {"name": val.get("name", sym), "price_toman": val.get("price_toman", 0), "price_usd": val.get("price_usd", 0), "change_toman": val.get("change_toman", 0)}

    forex = _load_json_file(os.path.join(DATA_DIR, "forex.json"))
    for pair, val in forex.get("data", {}).items():
        data[f"forex_{pair}"] = {"name": val.get("name_fa", pair), "rate": val.get("rate", 0), "change_24h": val.get("change_percent_24h", 0)}

    try:
        conn = _db_connect()
        conn.row_factory = sqlite3.Row
        for row in conn.execute("SELECT symbol, name, lastPrice, lastPriceChangePercent, closePrice, closePriceChangePercent FROM stock WHERE closePrice > 0 ORDER BY tradeValue DESC LIMIT 30"):
            data[f"stock_{row['symbol']}"] = {"name": row["name"], "lastPrice": row["lastPrice"], "lastPriceChange": row["lastPriceChangePercent"], "closePrice": row["closePrice"], "closePriceChange": row["closePriceChangePercent"]}
        for row in conn.execute("SELECT code, nameFa, rate FROM currency WHERE code IN ('EUR','GBP','JPY','CHF','CAD','AUD','CNY','TRY','AED','SAR','KWD')"):
            data[f"currency_{row['code']}"] = {"name": row["nameFa"], "rate": row["rate"]}
        conn.close()
    except Exception:
        pass

    return data


def build_smart_prompt(market_data):
    from updater_smart import build_prompt, load_snapshots, format_history, score_sentiment, calc_position_suggestion, fetch_daily_news
    snapshots = load_snapshots()
    history_text = format_history(snapshots)
    news_list = fetch_daily_news()
    news_text = "\n".join(f"- {t}" for t in news_list)
    sentiment_data = score_sentiment(news_list)
    position_data = {}
    for asset_name in ["طلای ۱۸ عیار", "سکه بهار آزادی", "دلار به تومان", "تتر به تومان", "نفت خام WTI", "نفت برنت Brent", "انس طلا", "بیت‌کوین", "اتریوم", "بورس تهران"]:
        position_data[asset_name] = calc_position_suggestion(
            asset_name, market_data,
            sentiment_data.get("assets", {}).get(asset_name, {}).get("score", 0.0)
        )
    return build_prompt(market_data, history_text, news_text, sentiment_data, position_data)


def _parse_json_response(text):
    for key, val in market_data.items():
        if "tgju_" in key:
            if val['price_usd'] > 0:
                lines.append(f"- {val['name']}: ${val['price_usd']:,.2f} (دلار), تغییر {val['change']}%")
            else:
                lines.append(f"- {val['name']}: {val['price_toman']:,.0f} تومان, تغییر {val['change']}%")
        elif "crypto_" in key:
            lines.append(f"- {val['name']} (جهانی): ${val['price_usd']:,.2f}, تغییر {val['change_24h']:.2f}%, حجم ${val['volume_24h']:,.0f}")
        elif "iran_" in key:
            lines.append(f"- {val['name']} (ایران): {val['price_toman']:,.0f} تومان, تغییر {val.get('change_toman', 0):.2f}%")
        elif "forex_" in key:
            lines.append(f"- {val['name']}: {val['rate']:.4f}, تغییر {val.get('change_24h', 0):.2f}%")
        elif "stock_" in key:
            cp = val.get("lastPriceChange", 0) or val.get("closePriceChange", 0)
            lines.append(f"- {val['name']} (بورس): {val.get('closePrice', 0):,.0f} ریال, تغییر {cp:.2f}%")
        elif "currency_" in key:
            lines.append(f"- {val['name']}: {val['rate']:.4f} (نسبت به دلار)")
    summary = "\n".join(lines)

    snapshots_file = os.path.join(DATA_DIR, "smart_snapshots.json")
    history_lines = []
    try:
        with open(snapshots_file, "r", encoding="utf-8") as f:
            snapshots = json.load(f)
        if isinstance(snapshots, list):
            for snap in snapshots[-5:]:
                ts = snap.get("timestamp", "?")
                ov = snap.get("overview", "")
                history_lines.append(f"══════ تحلیل قبلی | {ts} ══════")
                if ov:
                    history_lines.append(f"چشم‌انداز: {ov}")

                prices = snap.get("prices", {})
                if prices:
                    history_lines.append("قیمت‌ها در آن زمان:")
                    for pkey, pval in prices.items():
                        name = pkey.replace("tgju_", "").replace("crypto_", "").replace("iran_", "").replace("forex_", "")
                        history_lines.append(f"  - {name}: {pval['price']:,.2f} ({pval.get('unit', '')}), تغییر {pval.get('change', 0):.2f}%")

                for item in snap.get("analysis", []):
                    atype = item.get("type", "")
                    asset = item.get("asset", "")
                    title = item.get("title", "")
                    conf = item.get("confidence", 0)
                    pred = item.get("prediction", "")
                    history_lines.append(f"  [{atype}] {asset}: {title} (اطمینان {conf}%) → {pred}")
                history_lines.append("")
    except Exception:
        history_lines = ["هیچ سابقه تحلیل قبلی موجود نیست."]

    history_text = "\n".join(history_lines) if history_lines else "هیچ سابقه تحلیل قبلی موجود نیست."

    TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))
    now_teheran = datetime.now(TEHRAN_TZ)
    days_fa = {0: "دوشنبه", 1: "سه‌شنبه", 2: "چهارشنبه", 3: "پنجشنبه", 4: "جمعه", 5: "شنبه", 6: "یکشنبه"}
    current_day = days_fa[now_teheran.weekday()]
    current_time = now_teheran.strftime("%H:%M")
    current_date = now_teheran.strftime("%Y-%m-%d")
    is_friday = now_teheran.weekday() == 4
    is_after_14 = now_teheran.hour >= 14

    time_context = f"""
زمان فعلی تهران: {current_day}، ساعت {current_time}، تاریخ {current_date}
وضعیت بازار: {"تعطیل رسمی (جمعه)" if is_friday else "روز عادی"}
ساعت کاری بورس تهران: شنبه تا چهارشنبه ۰۹:۰۰ تا ۱۲:۳۰، پنجشنبه تعطیل
{"⚠️ ساعت ۱۴ گذشته - بازار بورس بسته شده" if is_after_14 and not is_friday else ""}
"""

    return f"""شما یک «مشاور همه فن حریف و حرفه‌ای بازارهای مالی» هستید که به صورت تخصصی برای کاربران ایرانی طراحی شده‌اید. این دستیار هر ۳۰ دقیقه یک‌بار به‌روزرسانی می‌شود. شما به تحلیل‌های قبلی خودتان دسترسی دارید تا استمرار تحلیلی حفظ شود.

### ۰. زمان و وضعیت بازار:
{time_context}

### ۱. تحلیل‌های قبلی شما (برای حفظ استمرار):
{history_text}

### ۲. داده‌های لحظه‌ای بازار:
{summary}

### ۳. قوانین و منطق خاص بازار ایران:
1. همبستگی دلار و تتر: نرخ دلار آزاد و تتر به تومان عموماً هم‌راستا حرکت می‌کنند.
2. مدیریت تعطیلات و ساعت کاری:
   - بورس تهران: شنبه تا چهارشنبه ۰۹:۰۰ تا ۱۲:۳۰ (ساعت ۱۴ تسویه نهایی)
   - پنجشنبه و جمعه: تعطیل رسمی
   - تعطیلات رسمی ایران: نوروز (۱-۱۳ فروردین)، شهادت امام علی (۱۱ رمضان)، عید فطر، تاسوعا/عاشورا، ۲۸ صفر (شهادت امام رضا/پیامبر)، ۲۹ اسفند (ملی شدن نفت)، ۱۲ فروردین (روز جمهوری اسلامی)، ۱۵ خرداد، ۱۴ و ۱۵ شوال (عید قربان/غدیر)، ۱۷ ربیع (میلاد پیامبر/امام صادق)
   - اگر درصد تغییرات صفر یا خیلی کم است، احتمالاً بازار بسته/تعطیل است.
   - آخرین قیمت معتبر را مبنا قرار بده و تحلیل را بر اساس اخبار و عوامل جهانی ادامه بده.
3. تأثیر ترامپ: توئیت‌ها و مواضع دونالد ترامپ در تروث سوشال دارای وزن بسیار بالایی بر بازارهای جهانی، طلا، رمزارزها و بازار ایران هستند.
4. عوامل کلیدی: نرخ طلا به تومان، دلار، تتر، درهم، لیر و مهم‌تر از همه اخبار سیاسی و اقتصادی ایران و تحولات منطقه.

### ۴. وظیفه:
بر اساس داده‌های لحظه‌ای و تحلیل‌های قبلی:
- **چشم‌انداز کلان:** خلاصه وضعیت عمومی بازارها در ساعات پیش‌رو
- **تحلیل ۱۰ دارایی اصلی:** طلای ۱۸ عیار، سکه بهار آزادی، دلار به تومان، تتر به تومان، نفت خام (WTI)، نفت برنت (Brent)، انس طلا، بیت‌کوین، اتریوم، بورس تهران
- برای هر دو نفت (خام WTI و برنت Brent) حتماً تحلیل جداگانه بده.
- اگر نسبت به تحلیل قبل تغییر موضع دادی، حتماً دلیل آن را بنویس تا کاربر گیج نشود.
- قیمت‌هایی که در تعطیلی هستند (تغییرات صفر یا خیلی کم) را نسبت به آخرین قیمت واقعی بازار ارزیابی کن.
- اگر قیمتی نسبت به سابقه قبلی تغییر نکرده ولی قیمت جهانی‌اش تغییر کرده، حتماً به این مغایرت اشاره کن.
- اگر جمعه یا تعطیلات رسمی است، تحلیل بورس تهران روی رویدادهای جهانی و اخبار تمرکز کند.
- **همبستگی‌ها (بازار ایران + طلا + نفت):** در چشم‌انداز کلان، همبستگی دلار/تتر با طلای ۱۸ عیار و سکه را بررسی کن؛ و همبستگی قیمت نفت (خام و برنت) با دلار و طلا را در نتیجه‌گیری کلی لحاظ کن (افزایش نفت معمولاً فشار تورمی و تقاضای دلار/طلا را بالا می‌برد).

### ۵. قوانین تحلیل:
- لحن حرفه‌ای، تحلیلی، واقع‌بینانه و بدون تعارف
- از دادن سیگنال قطعی خرید/فروش بدون ریسک‌سنجی پرهیز کن
- حتماً داده‌های واقعی را در دلایل ذکر کن
- برای بازار ایران و جهانی جداگانه تحلیل بده

### ۶. فرمت خروجی JSON:
حتماً پاسخ را فقط و فقط به صورت JSON زیر برگردان (بدون متن اضافی):
{{
  "overview": "چشم‌انداز کلان بازار در ۲-۳ جمله",
  "analysis": [
    {{
      "type": "BULLISH",
      "asset": "طلای ۱۸ عیار",
      "title": "عنوان کوتاه و جذاب تحلیل",
      "reasons": ["دلیل ۱ با ذکر داده واقعی", "دلیل ۲"],
      "prediction": "پیش‌بینی ۲۴ ساعت آینده",
      "confidence": 75
    }},
    {{
      "type": "BEARISH",
      "asset": "نفت برنت",
      "title": "عنوان تحلیل",
      "reasons": ["دلیل ۱", "دلیل ۲"],
      "prediction": "پیش‌بینی",
      "confidence": 60
    }}
  ]
}}

نکات مهم JSON:
- type فقط یکی از: BULLISH, BEARISH, NEUTRAL
- confidence از ۰ تا ۱۰۰
- حتماً برای هر ۹ دارایی یک آیتم تحلیل جداگانه بده
- reasons حتماً حاوی داده‌های عددی واقعی باشد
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


def _default_chat_headers(api_key):
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "BazarBan/1.0",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def call_omniroute(prompt):
    if not OMNIROUTE_ENABLED:
        return None
    url = f"{OMNIROUTE_API_BASE}/v1/chat/completions"
    try:
        from updater_smart import _build_model_chain, _mark_model_result
        models = _build_model_chain()
    except Exception:
        models = list(OMNIROUTE_MODELS) if OMNIROUTE_MODELS else [OMNIROUTE_MODEL]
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
                last_error = e
                code = getattr(e, "code", None)
                try:
                    _mark_model_result(model, False, code, str(e))
                except Exception:
                    pass
                if code != 400:
                    break
    return None


def _save_smart_from_omniroute(analysis, now_str, overview="", market_data=None):
    try:
        from updater_smart import save_to_db, save_snapshot, score_sentiment, calc_position_suggestion, fetch_daily_news
        news_list = fetch_daily_news()
        sentiment_data = score_sentiment(news_list)
        position_data = {}
        for asset_name in ["طلای ۱۸ عیار", "سکه بهار آزادی", "دلار به تومان", "تتر به تومان", "نفت خام WTI", "نفت برنت Brent", "انس طلا", "بیت‌کوین", "اتریوم", "بورس تهران"]:
            position_data[asset_name] = calc_position_suggestion(
                asset_name, market_data or {},
                sentiment_data.get("assets", {}).get(asset_name, {}).get("score", 0.0)
            )
        save_to_db(overview, analysis, now_str)
        save_snapshot(overview, analysis, market_data, now_str, sentiment_data, position_data)
    except Exception:
        pass


def _read_smart_from_db():
    try:
        conn = _db_connect()
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT type, asset, title, reasonsJson, prediction, confidence, updatedAt, sentimentScore, sentimentLabel, positionJson FROM smart_analysis ORDER BY updatedAt DESC LIMIT 30"
        ).fetchall()
        conn.close()
        if not rows:
            return None
        overview = ""
        analysis = []
        for r in rows:
            reasons = []
            try:
                reasons = json.loads(r["reasonsJson"] or "[]")
            except Exception:
                reasons = []
            if r["type"] == "OVERVIEW":
                overview = r["prediction"]
            else:
                try:
                    position = json.loads(r["positionJson"] or "{}")
                except Exception:
                    position = {}
                analysis.append({
                    "type": r["type"],
                    "asset": r["asset"],
                    "title": r["title"],
                    "reasons": reasons,
                    "prediction": r["prediction"],
                    "confidence": r["confidence"],
                    "sentiment_score": r["sentimentScore"] or 0.0,
                    "sentiment_label": r["sentimentLabel"] or "neutral",
                    "position": position,
                })
        return {
            "success": True,
            "updated_at": rows[0]["updatedAt"] if rows else "",
            "count": len(analysis),
            "signals": analysis,
            "overview": overview,
            "sentiment": {
                "score": overall_sentiment(analysis),
                "label": sentiment_label(analysis),
            },
        }
    except Exception:
        return None


def overall_sentiment(analysis):
    items = [a.get("sentiment_score") for a in analysis if isinstance(a.get("sentiment_score"), (int, float))]
    if not items:
        return 0.0
    return round(sum(items) / len(items), 3)


def sentiment_label(analysis):
    score = overall_sentiment(analysis)
    if score > 0.15:
        return "bullish"
    if score < -0.15:
        return "bearish"
    return "neutral"


def get_smart_signals():
    now = time.time()
    if _smart_cache["data"] and (now - _smart_cache["ts"]) < SMART_CACHE_SECONDS:
        return _smart_cache["data"]
    db_result = _read_smart_from_db()
    if db_result:
        _smart_cache["data"] = db_result
        _smart_cache["ts"] = now
        return db_result
    try:
        market_data = collect_market_data()
        if not market_data:
            return {"success": False, "error": "داده‌ای در دسترس نیست"}
        prompt = build_smart_prompt(market_data)
        result = call_omniroute(prompt)
        if not result or "analysis" not in result:
            return {"success": False, "error": "پاسخ AI نامعتبر"}
        from updater_smart import score_sentiment, calc_position_suggestion, fetch_daily_news
        news_list = fetch_daily_news()
        sentiment_data = score_sentiment(news_list)
        position_data = {}
        for asset_name in ["طلای ۱۸ عیار", "سکه بهار آزادی", "دلار به تومان", "تتر به تومان", "نفت خام WTI", "نفت برنت Brent", "انس طلا", "بیت‌کوین", "اتریوم", "بورس تهران"]:
            position_data[asset_name] = calc_position_suggestion(
                asset_name, market_data,
                sentiment_data.get("assets", {}).get(asset_name, {}).get("score", 0.0)
            )
        for item in result["analysis"]:
            asset_name = item.get("asset", "")
            if "sentiment_score" not in item:
                item["sentiment_score"] = sentiment_data.get("assets", {}).get(asset_name, {}).get("score", 0.0)
                item["sentiment_label"] = sentiment_data.get("assets", {}).get(asset_name, {}).get("label", "neutral")
            if "position" not in item or not item.get("position"):
                item["position"] = position_data.get(asset_name, {}) or {}
        output = {
            "success": True,
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "count": len(result["analysis"]),
            "signals": result["analysis"],
        }
        _smart_cache["data"] = output
        _smart_cache["ts"] = now

        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        try:
            fd, tmp = tempfile.mkstemp(dir=DATA_DIR)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(output, f, ensure_ascii=False, indent=2)
            os.replace(tmp, SIGNAL_FILE)
        except Exception:
            pass
        try:
            history = []
            if os.path.exists(HISTORY_FILE):
                with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                    history = json.load(f)
        except Exception:
            history = []
        for sig in result["analysis"]:
            sig["generated_at"] = now_str
        history.extend(result["analysis"])
        history = history[-200:]
        try:
            fd2, tmp2 = tempfile.mkstemp(dir=DATA_DIR)
            with os.fdopen(fd2, "w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False, indent=2)
            os.replace(tmp2, HISTORY_FILE)
        except Exception:
            pass
        _save_smart_from_omniroute(result["analysis"], now_str, result.get("overview", ""), market_data)
        return output
    except Exception as e:
        return {"success": False, "error": str(e)}


def get_smart_history():
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            history = json.load(f)
        return {"success": True, "count": len(history), "signals": history[-50:]}
    except Exception:
        return {"success": True, "count": 0, "signals": []}


# ─────────────────────── HTTP Handler ───────────────────────

_client_db_lock = threading.Lock()
_fs_cache_lock = threading.Lock()
_fs_cache = {}  # path -> (etag_key, gz_bytes)


def _file_etag_key(path):
    st = os.stat(path)
    return "%d-%d" % (st.st_mtime_ns, st.st_size)


def _copy_tables_fast(src_path, dst_path, tables, blank_json=()):
    """کپی فقط جدول‌های لازم از DB اصلی، بدون backup() کل فایل (که ۴۳MB بود).

    منبع read-only باز می‌شود تا SELECTهای ما با نوشتن updaterها قفل نکنند؛
    اگر نسخهٔ read-only به دلیل نبود -shm در حالت WAL باز نشد، یک اتصال
    معمولی (فقط SELECT) استفاده می‌شود. هر جدول با شِمای خودش و فقط
    ردیف‌های همان جدول ساخته می‌شود.
    """
    if os.path.exists(dst_path):
        try:
            os.unlink(dst_path)
        except OSError:
            pass
    try:
        src = sqlite3.connect("file:%s?mode=ro" % src_path, uri=True, timeout=30)
        src.execute("SELECT 1")
    except sqlite3.Error:
        src = sqlite3.connect(src_path, timeout=30)
    dst = sqlite3.connect(dst_path)
    try:
        src.execute("PRAGMA busy_timeout=30000")
        for t in tables:
            row = src.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)
            ).fetchone()
            if not row or not row[0]:
                continue
            cols = [r[1] for r in src.execute('PRAGMA table_info("%s")' % t)]
            if not cols:
                continue
            select_cols = ", ".join(
                ("'[]' AS \"%s\"" % c) if c in blank_json else ('"%s"' % c)
                for c in cols
            )
            rows = src.execute('SELECT %s FROM "%s"' % (select_cols, t)).fetchall()
            dst.execute(row[0])
            ph = ",".join("?" * len(cols))
            dst.executemany('INSERT INTO "%s" VALUES (%s)' % (t, ph), rows)
        dst.commit()
        dst.execute("VACUUM")
    finally:
        src.close()
        dst.close()


def _build_light_db(src_path, dst_path, tables, blank_json=()):
    """ساخت DB سبک؛ در صورت خطای کپی سریع، fallback به backup() کامل."""
    try:
        _copy_tables_fast(src_path, dst_path, tables, blank_json)
        return
    except Exception as e:
        print("[light-db] fast copy failed (%s); falling back to backup()" % e, flush=True)
    keep = set(tables) | {"sqlite_sequence"}
    src = sqlite3.connect(src_path, timeout=30)
    dst = sqlite3.connect(dst_path)
    try:
        with dst:
            src.backup(dst)
        for (t,) in dst.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall():
            if t not in keep:
                dst.execute('DROP TABLE IF EXISTS "%s"' % t)
        if blank_json and tables:
            for c in blank_json:
                try:
                    dst.execute('UPDATE "%s" SET "%s"=\'[]\'' % (tables[0], c))
                except sqlite3.OperationalError:
                    pass
        dst.commit()
        dst.execute("VACUUM")
    finally:
        src.close()
        dst.close()


def _build_client_db():
    """ساخت/به‌روزرسانی دیتابیس سبک برای دانلود کلاینت.

    این فایل فقط دادهٔ «سبک و پرمصرف» اپ را دارد تا دانلود هر سینک کوچک
    بماند. جدول سنگین `stock` دیگر داخل این فایل نیست (به `STOCK_DB_PATH`
    منتقل شده و endpoint جداگانه `/download/stock` آن را می‌دهد): این جدول
    به‌تنهایی ~۹۲٪ حجم gzip را می‌ساخت و چون `updater_market` هر دقیقه
    دیتابیس اصلی را تغییر می‌دهد، ETag این فایل هر دقیقه عوض می‌شد و اپ
    مجبور بود هر بار کل بورس را دوباره دانلود کند. نتیجهٔ جداسازی: هر سینک
    معمولی از ~۲۰۰KB به ~۱۹KB می‌رسد. فقط وقتی ساخته/نوسازی می‌شود که فایل
    اصلی جدیدتر باشد.

    جدول‌های `tehran_candle` و `price_snapshot` فقط برای موتور تحلیل و
    endpoint نمودار لازم‌اند و اپ هرگز آن‌ها را نمی‌خواند؛ نگه‌داشتنشان
    دیتابیس کلاینت را از ۶۰۰KB به ۴۰MB می‌برد و زمان همگام‌سازی اپ را
    چند ده برابر می‌کرد. پس کاملاً حذف می‌شوند.
    """
    if os.path.exists(CLIENT_DB_PATH):
        try:
            if os.path.getmtime(CLIENT_DB_PATH) >= os.path.getmtime(DB_PATH):
                return CLIENT_DB_PATH
        except OSError:
            pass
    with _client_db_lock:
        try:
            if os.path.exists(CLIENT_DB_PATH):
                if os.path.getmtime(CLIENT_DB_PATH) >= os.path.getmtime(DB_PATH):
                    return CLIENT_DB_PATH
        except OSError:
            pass
        tmp = CLIENT_DB_PATH + ".tmp"
        try:
            # فقط شش جدول Room اپ کپی می‌شوند؛ فهرست دقیقاً برابرِ جدول‌های
            # Entity اپ است تا با افزودن جدول جدید، این فهرست به‌روزرسانی شود.
            _build_light_db(
                DB_PATH, tmp,
                ("crypto", "crypto_market", "forex", "iran_market",
                 "currency", "smart_analysis"),
            )
            os.replace(tmp, CLIENT_DB_PATH)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return CLIENT_DB_PATH


def _stock_signature():
    """امضای محتوای جدول stock (نه mtime کل DB بالا). اگر فقط قیمت جدول‌های
    دیگر عوض شود، این امضا ثابت می‌ماند و فایل بورس بی‌دلیل بازسازی/دانلود
    نمی‌شود."""
    try:
        conn = sqlite3.connect(DB_PATH)
        try:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(MAX(time),''), "
                "COALESCE(SUM(CAST(tradeValue AS INTEGER)),0), "
                "COALESCE(SUM(CAST(closePrice*1000 AS INTEGER)),0) FROM stock"
            ).fetchone()
            return "|".join(str(x) for x in row)
        finally:
            conn.close()
    except Exception:
        return ""


def _build_stock_db():
    """ساخت/به‌روزرسانی فایل سبک فقط-بورس برای دانلود هنگام باز کردن صفحهٔ بورس.

    فقط جدول `stock` را دارد (با سفارش‌بوک خالی‌شده تا حجم کم بماند). فقط وقتی
    بازسازی می‌شود که خودِ محتوای stock تغییر کرده باشد (امضا)، نه با هر تغییر
    دیتابیس اصلی؛ پس ETag پایدار می‌ماند و اپ در بیشتر بازکردن‌ها ۳۰۴ می‌گیرد.
    """
    sig_path = STOCK_DB_PATH + ".sig"
    sig = _stock_signature()
    if os.path.exists(STOCK_DB_PATH) and sig:
        try:
            with open(sig_path, "r") as f:
                if f.read().strip() == sig:
                    return STOCK_DB_PATH
        except OSError:
            pass
    with _client_db_lock:
        if os.path.exists(STOCK_DB_PATH) and sig:
            try:
                with open(sig_path, "r") as f:
                    if f.read().strip() == sig:
                        return STOCK_DB_PATH
            except OSError:
                pass
        if not os.path.exists(DB_PATH):
            return STOCK_DB_PATH
        tmp = STOCK_DB_PATH + ".tmp"
        try:
            _build_light_db(
                DB_PATH, tmp, ("stock",),
                blank_json=("buyRowsJson", "sellRowsJson"),
            )
            os.replace(tmp, STOCK_DB_PATH)
            # ثبت امضا تا تا وقتی stock تغییر نکرده، بازسازی/دانلود نشود
            try:
                with open(sig_path, "w") as f:
                    f.write(sig or _stock_signature())
            except OSError:
                pass
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return STOCK_DB_PATH


def _messages_for_device(device_id):
    """پیام‌های صندوق یک دستگاه: عمومی + خصوصی همان دستگاه (همراه پاسخ‌ها)."""
    import db_helper
    public_msgs = db_helper.read_query(
        "SELECT id, title, body, created_at FROM app_messages WHERE scope = 'public' ORDER BY id DESC LIMIT 100"
    )
    private_msgs = []
    if device_id:
        private_msgs = db_helper.read_query(
            "SELECT id, title, body, created_at FROM app_messages WHERE scope = 'private' AND device_id = ? ORDER BY id DESC LIMIT 100",
            (device_id,),
        )
        for msg in private_msgs:
            msg["replies"] = db_helper.read_query(
                "SELECT id, body, created_at FROM message_replies WHERE message_id = ? ORDER BY id ASC",
                (msg["id"],),
            )
    return {"success": True, "public": public_msgs, "private": private_msgs}


class UnifiedHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send_json(self, obj, status=200):
        if getattr(self, "_replied", False):
            return
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        accept = self.headers.get("Accept-Encoding", "")
        encoding = None
        if "gzip" in accept:
            body = gzip.compress(body)
            encoding = "gzip"
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "public, max-age=30")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Connection", "close")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        if encoding:
            self.send_header("Content-Encoding", encoding)
        self.end_headers()
        self._replied = True
        self.wfile.write(body)

    def _send_file(self, path, content_type, filename):
        if getattr(self, "_replied", False):
            return
        try:
            if not os.path.exists(path):
                self._send_json({"success": False, "error": "not ready"}, 404)
                return
            etag_key = _file_etag_key(path)
            etag = '"%s"' % etag_key
            inm = self.headers.get("If-None-Match", "")
            if inm and inm.strip('"') == etag_key:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Vary", "Accept-Encoding")
                self.send_header("Connection", "close")
                self.send_header("Content-Length", "0")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self._replied = True
                return
            with _fs_cache_lock:
                hit = _fs_cache.get(path)
                if hit and hit[0] == etag_key:
                    gz_body, raw_size = hit[1], hit[2]
                else:
                    gz_body, raw_size = None, None
            if gz_body is None:
                raw = open(path, "rb").read()
                raw_size = len(raw)
                gz_body = gzip.compress(raw, 6)
                with _fs_cache_lock:
                    _fs_cache[path] = (etag_key, gz_body, raw_size)
            accept = self.headers.get("Accept-Encoding", "")
            if "gzip" in accept:
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(gz_body)))
                self.send_header("Content-Disposition", f"attachment; filename={filename}")
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Vary", "Accept-Encoding")
                self.send_header("Connection", "close")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self._replied = True
                self.wfile.write(gz_body)
            else:
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(raw_size))
                self.send_header("Content-Disposition", f"attachment; filename={filename}")
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Vary", "Accept-Encoding")
                self.send_header("Connection", "close")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self._replied = True
                self.wfile.write(open(path, "rb").read())
        except Exception as e:
            self._send_json({"success": False, "error": str(e)}, 500)

    def do_GET(self):
        self._replied = False
        url = urlparse(self.path)
        path = url.path
        qs = parse_qs(url.query)

        try:
            if path.startswith("/api/analysis/"):
                from urllib.parse import unquote
                sym = unquote(path[len("/api/analysis/"):]).strip()
                if not sym:
                    self._send_json({"success": False, "available": False,
                                     "message": "نماد معتبر نیست"}, 400)
                else:
                    self._send_json(build_symbol_analysis(sym))
            elif path == "/prices":
                self._send_json(load_prices())
            elif path == "/crypto":
                self._send_json(load_crypto())
            elif path == "/forex":
                self._send_json(load_forex())
            elif path == "/prices/crypto":
                self._send_json(load_crypto_market())
            elif path == "/stock":
                self._send_json(load_stock())
            elif path == "/currency":
                self._send_json(load_currency())
            elif path == "/signals":
                self._send_json(load_signals())
            elif path in ("/signals/crypto", "/signals/crypto_spot", "/signals/crypto_futures",
                          "/signals/forex", "/signals/tehran"):
                device_id = (qs.get("device_id") or [""])[0]
                if not is_vip_device(device_id):
                    return self._send_json({"success": False, "message": "برای دریافت سیگنال، اشتراک VIP فعال لازم است"}, 403)
                market = path.rsplit("/", 1)[-1]
                try:
                    signals = get_signals(market)
                except Exception as e:
                    return self._send_json({"success": False, "message": f"خطا در محاسبه سیگنال: {e}"}, 500)
                self._send_json({
                    "success": True, "market": market,
                    "timeframes": SIGNAL_TIMEFRAMES.get(market, ["1h"]),
                    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "signals": signals,
                })
            elif path == "/signals/smart":
                self._send_json(get_smart_signals())
            elif path == "/signals/history":
                self._send_json(get_smart_history())
            elif path == "/klines":
                symbol = (qs.get("symbol") or [""])[0].strip().upper()
                interval = (qs.get("interval") or ["1h"])[0].strip().lower()
                try:
                    limit = int((qs.get("limit") or ["250"])[0])
                    if limit <= 0:
                        raise ValueError
                except (TypeError, ValueError):
                    return self._send_json({"success": False, "message": "مقدار limit نامعتبر است"}, 400)
                limit = min(limit, 1000)
                before_raw = (qs.get("before") or [None])[0]
                before = None
                if before_raw is not None and str(before_raw).strip():
                    try:
                        before = int(str(before_raw).strip())
                        if before <= 0:
                            raise ValueError
                    except (TypeError, ValueError):
                        return self._send_json({"success": False, "message": "مقدار before نامعتبر است"}, 400)
                if not symbol:
                    return self._send_json({"success": False, "message": "نماد معتبر نیست"}, 400)
                if interval not in ("1m", "5m", "15m", "1h", "4h", "1d", "1w"):
                    return self._send_json({"success": False, "message": "تایمفریم نامعتبر"}, 400)
                market = None
                try:
                    if is_forex_symbol(symbol):
                        market = "forex"
                        try:
                            from market_archive import load_candles
                            rows = load_candles("forex", symbol, interval, limit, before=before)
                        except Exception:
                            rows = []
                        if len(rows) >= min(limit, 20):
                            klines = rows
                        elif interval == "4h":
                            klines = fetch_forex_klines_cached(symbol, "1h", min(limit * 4, 1000), before=before)
                            klines = _aggregate_klines(klines, 4)
                        else:
                            klines = fetch_forex_klines_cached(symbol, interval, limit, before=before)
                    elif is_binance_symbol(symbol):
                        market = "crypto"
                        try:
                            from market_archive import load_candles
                            rows = load_candles("crypto", to_binance_symbol(symbol), interval, limit, before=before)
                        except Exception:
                            rows = []
                        if len(rows) >= min(limit, 20):
                            klines = rows
                        else:
                            klines = fetch_binance_klines(to_binance_symbol(symbol), interval,
                                                          max(2, min(limit, 1000)), end_time=before)
                    elif _resolve_tehran_candle_key(symbol):
                        market = "tehran"
                        klines = _tehran_klines(symbol, interval, limit, before)
                        if klines is None:
                            return self._send_json({"success": False, "message": "نماد پشتیبانی نمیشود"}, 400)
                        if not klines:
                            return self._send_json({"success": False, "message": "دادهای برای این نماد وجود ندارد"}, 404)
                    else:
                        return self._send_json({"success": False, "message": "نماد پشتیبانی نمیشود"}, 400)
                    if market in ("crypto", "forex") and before is None:
                        live = _fresh_klines_tail(market, symbol, interval, klines, before)
                        if live:
                            klines = _merge_klines(list(klines) + live)
                    if market == "crypto" and before is None:
                        klines = lbank_source.merge_live(symbol, interval, klines)
                    if market == "forex" and interval == "1d":
                        klines = _repair_daily_open(klines)
                    klines = _filter_klines_before(klines, before)[-limit:]
                    has_volume = False
                    for k in klines:
                        try:
                            if float(k[5]) > 0:
                                has_volume = True
                                break
                        except (TypeError, ValueError):
                            pass
                    klines = [[t, _slim_kline_value(o), _slim_kline_value(h),
                               _slim_kline_value(l), _slim_kline_value(c),
                               _slim_kline_value(v)] for t, o, h, l, c, v in klines]
                    self._send_json({"success": True, "symbol": symbol, "interval": interval,
                                     "market": market, "has_volume": has_volume, "klines": klines})
                except Exception as e:
                    self._send_json({"success": False, "message": f"دریافت نمودار ناموفق: {e}"}, 502)
            elif path == "/auth/me":
                device_id = (qs.get("device_id") or [""])[0]
                if not device_id:
                    return self._send_json({"success": False, "message": "شناسه دستگاه معتبر نیست"}, 400)
                user = auth_otp.get_user_by_device(device_id)
                user["success"] = True
                user["pending"] = vip_pending_status(device_id) if not user.get("subscribed") else False
                self._send_json(user)
            elif path == "/vip_status":
                device_id = (qs.get("device_id") or [""])[0]
                if not device_id:
                    return self._send_json({"success": False, "message": "شناسه دستگاه معتبر نیست"}, 400)
                vip, expires_at = vip_get_status(device_id)
                now = int(time.time())
                days_left = None
                if expires_at is not None:
                    days_left = max(0, (expires_at - now + DAY_SECONDS - 1) // DAY_SECONDS)
                token = _vip_make_token(device_id, expires_at if expires_at else 0)
                pending = False if vip else vip_pending_status(device_id)
                details = vip_active_details(device_id) if vip else None
                self._send_json({
                    "success": True, "vip": vip,
                    "expires_at": expires_at, "days_left": days_left,
                    "token": token,
                    "pending": pending,
                    "recovery_code": details.get("code") if details else None,
                    "name": details.get("name") if details else None,
                    "phone": details.get("phone") if details else None,
                })
            elif path == "/messages":
                device_id = (qs.get("device_id") or [""])[0]
                self._send_json(_messages_for_device(device_id))
            elif path == "/vip/plans":
                card, holder, plans = _vip_load_plans()
                out = []
                for key, meta in plans.items():
                    out.append({
                        "plan": key, "label": meta["label"],
                        "days": meta["days"], "amount": meta["amount"],
                    })
                self._send_json({
                    "success": True, "card_number": card, "card_holder": holder,
                    "plans": out,
                })
            elif path == "/vip_verify":
                token = (qs.get("token") or [""])[0]
                if not token:
                    return self._send_json({"success": False, "vip": False, "message": "توکن ارسال نشد"}, 400)
                result = _vip_verify_token(token)
                if result is None:
                    return self._send_json({"success": True, "vip": False, "message": "توکن نامعتبر (ممکن است مود شده باشد)"})
                device_id, expires_at = result
                now = int(time.time())
                if expires_at == 0:
                    vip = True
                    days_left = None
                else:
                    vip = expires_at > now
                    days_left = max(0, (expires_at - now + DAY_SECONDS - 1) // DAY_SECONDS) if vip else 0
                new_token = _vip_make_token(device_id, expires_at)
                self._send_json({
                    "success": True, "vip": vip,
                    "expires_at": expires_at, "days_left": days_left,
                    "token": new_token,
                })
            elif path == "/download/db":
                db_for_client = _build_client_db()
                self._send_file(db_for_client, "application/x-sqlite3", "bazarban.db")
            elif path == "/download/stock":
                stock_db = _build_stock_db()
                self._send_file(stock_db, "application/x-sqlite3", "bazarban_stock.db")
            elif path == "/health":
                self._send_json({
                    "status": "ok",
                    "service": "bazarban",
                    "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                })
            elif path == "/signals/health":
                self._send_json(_signal_health())
            elif path == "/version":
                self._send_json({"success": True, "status": "ok", "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
            else:
                self._send_json({"error": "not found"}, 404)
        except Exception as e:
            self._send_json({"success": False, "error": str(e)}, 500)

    def _read_json_body(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            return json.loads(raw)
        except (ValueError, json.JSONDecodeError):
            return None

    def _bot_authorized(self):
        auth = self.headers.get("Authorization", "")
        return hmac.compare_digest(auth.strip(), "Bearer " + BOT_API_SECRET)

    def do_POST(self):
        self._replied = False
        if self.path in (
            "/auth/otp/request", "/auth/otp/verify", "/auth/register",
            "/auth/login", "/auth/logout", "/auth/recovery/request",
            "/auth/recovery/verify", "/auth/device/transfer", "/auth/password/reset",
            "/auth/profile/update",
        ):
            data = self._read_json_body()
            if data is None:
                return self._send_json({"success": False, "message": "درخواست نامعتبر"}, 400)
            if self.path == "/auth/otp/request":
                result = auth_otp.request_otp(data.get("phone", ""), data.get("purpose", "register"))
            elif self.path == "/auth/otp/verify":
                result = auth_otp.verify_otp(data.get("phone", ""), data.get("code", ""))
            elif self.path == "/auth/login":
                result = auth_otp.login_user(
                    data.get("phone", ""), data.get("password", ""), data.get("device_id", "")
                )
            elif self.path == "/auth/logout":
                result = auth_otp.logout_device(data.get("device_id", ""))
            elif self.path == "/auth/recovery/request":
                result = auth_otp.request_recovery(data.get("phone", ""), data.get("purpose", ""))
            elif self.path == "/auth/recovery/verify":
                result = auth_otp.verify_recovery(
                    data.get("phone", ""), data.get("code", ""), data.get("purpose", "")
                )
            elif self.path == "/auth/device/transfer":
                result = auth_otp.transfer_device(
                    data.get("phone", ""), data.get("verify_token", ""), data.get("device_id", "")
                )
            elif self.path == "/auth/password/reset":
                result = auth_otp.reset_password(
                    data.get("phone", ""), data.get("verify_token", ""), data.get("new_password", "")
                )
            elif self.path == "/auth/profile/update":
                result = auth_otp.update_profile(
                    data.get("device_id", ""), data.get("full_name", ""), data.get("email", "")
                )
            else:
                result = auth_otp.register_user(
                    data.get("verify_token", ""),
                    data.get("full_name", ""),
                    data.get("email", ""),
                    data.get("password", ""),
                    data.get("device_id", ""),
                )
            self._send_json(result)
        elif self.path in ("/vip/purchase/request", "/vip/purchase/register"):
            data = self._read_json_body()
            if data is None:
                return self._send_json({"success": False, "message": "درخواست نامعتبر"}, 400)
            if self.path == "/vip/purchase/request":
                device_id = data.get("device_id", "")
                plan = data.get("plan", "")
                self._send_json(vip_purchase_request(device_id, plan))
            else:
                ref = data.get("ref", "")
                device_id = data.get("device_id", "")
                deposit_id = data.get("deposit_id", "")
                deposit_card = data.get("deposit_card", "")
                tracking = data.get("tracking", "")
                reference = data.get("reference", "")
                self._send_json(
                    vip_purchase_register(
                        ref, device_id, deposit_id,
                        deposit_card=deposit_card, tracking=tracking, reference=reference,
                    )
                )
        elif self.path == "/vip/transfer/request":
            data = self._read_json_body()
            if data is None:
                return self._send_json({"success": False, "message": "درخواست نامعتبر"}, 400)
            result = vip_transfer_request(
                data.get("name", ""),
                data.get("phone", ""),
                data.get("recovery_code", ""),
                data.get("new_device_id", ""),
                data.get("old_device_id", ""),
            )
            self._send_json(result)
        elif self.path in ("/vip/bot/approve", "/vip/bot/reject"):
            if not self._bot_authorized():
                return self._send_json({"success": False, "message": "دسترسی غیرمجاز"}, 403)
            data = self._read_json_body()
            if data is None:
                return self._send_json({"success": False, "message": "درخواست نامعتبر"}, 400)
            ref = data.get("ref", "")
            if self.path == "/vip/bot/approve":
                self._send_json(vip_bot_approve(ref))
            else:
                self._send_json(vip_bot_reject(ref))
        elif self.path == "/fcm/register":
            data = self._read_json_body()
            if data is None:
                return self._send_json({"success": False, "message": "درخواست نامعتبر"}, 400)
            import fcm_push
            self._send_json(fcm_push.register_token(
                data.get("device_id", ""),
                data.get("token", ""),
                data.get("platform", "android"),
            ))
        elif self.path == "/fcm/unregister":
            data = self._read_json_body()
            if data is None:
                return self._send_json({"success": False, "message": "درخواست نامعتبر"}, 400)
            import fcm_push
            self._send_json(fcm_push.unregister_token(data.get("token", "")))
        elif self.path == "/messages/reply":
            data = self._read_json_body()
            if data is None:
                return self._send_json({"success": False, "message": "درخواست نامعتبر"}, 400)
            device_id = data.get("device_id", "")
            try:
                message_id = int(data.get("message_id", 0) or 0)
            except (ValueError, TypeError):
                message_id = 0
            body = (data.get("body", "") or "").strip()[:2000]
            if not device_id or not message_id or not body:
                return self._send_json({"success": False, "message": "پارامتر ناقص"}, 400)
            import db_helper
            rows = db_helper.read_query(
                "SELECT id FROM app_messages WHERE id = ? AND scope = 'private' AND device_id = ?",
                (message_id, device_id),
            )
            if not rows:
                return self._send_json({"success": False, "message": "پیام یافت نشد"}, 404)
            new_id = [0]

            def _write_reply(conn):
                cur = conn.execute(
                    "INSERT INTO message_replies (message_id, device_id, body, created_at) VALUES (?, ?, ?, ?)",
                    (message_id, device_id, body, int(time.time())),
                )
                new_id[0] = cur.lastrowid

            db_helper.atomic_update(_write_reply)
            self._send_json({"success": True, "id": new_id[0]})
        elif self.path == "/admin/send_message":
            if not self._bot_authorized():
                return self._send_json({"success": False, "message": "دسترسی غیرمجاز"}, 403)
            data = self._read_json_body()
            if data is None:
                return self._send_json({"success": False, "message": "درخواست نامعتبر"}, 400)
            scope = data.get("scope", "public")
            device_id = data.get("device_id", "")
            title = (data.get("title", "") or "").strip()[:200]
            body = (data.get("body", "") or "").strip()[:4000]
            if scope not in ("public", "private") or not title or not body or (scope == "private" and not device_id):
                return self._send_json({"success": False, "message": "پارامتر ناقص"}, 400)
            import db_helper
            new_id = [0]

            def _write_message(conn):
                cur = conn.execute(
                    "INSERT INTO app_messages (scope, device_id, title, body, created_at, fcm_sent) VALUES (?, ?, ?, ?, ?, 0)",
                    (scope, device_id if scope == "private" else "", title, body, int(time.time())),
                )
                new_id[0] = cur.lastrowid

            db_helper.atomic_update(_write_message)
            fcm_ok = False
            try:
                import fcm_push
                fcm_push.send_app_message(scope, device_id, title, body)
                fcm_ok = True

                def _mark_sent(conn):
                    conn.execute("UPDATE app_messages SET fcm_sent = 1 WHERE id = ?", (new_id[0],))

                db_helper.atomic_update(_mark_sent)
            except Exception as e:
                print(f"[fcm] app message push failed: {e}")
            self._send_json({"success": True, "id": new_id[0], "fcm": fcm_ok})
        elif self.path == "/activate":
            try:
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                data = json.loads(raw)
                code = data.get("code", "")
                device_id = data.get("device_id", "")
            except (ValueError, json.JSONDecodeError):
                return self._send_json({"success": False, "message": "درخواست نامعتبر"}, 400)
            result = vip_activate(code, device_id)
            if result.get("success"):
                expires_at = result.get("expires_at", 0)
                result["token"] = _vip_make_token(device_id, expires_at if expires_at else 0)
            self._send_json(result)
        else:
            self._send_json({"success": False, "message": "پیدا نشد"}, 404)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


_STATE_RANK = {
    "PENDING": 1, "ACTIVE": 2, "TP1_HIT": 3, "EMERGENCY": 4,
    "BREAK_EVEN": 5, "TP1_HIT_DONE": 5, "TP2_HIT": 5, "SL_HIT": 5,
    "MARKET_CLOSE": 5, "EXPIRED": 0,
}
_OPEN_STATES = ("PENDING", "ACTIVE", "TP1_HIT", "EMERGENCY")


def _bucket_of_row(market, market_type, leverage):
    """سطل واقعی یک ردیف قدیمی. marketType معتبرتر از نام market است."""
    mt = (market_type or "").lower()
    if mt == "spot":
        return "crypto_spot"
    if mt in ("futures", "future", "perp"):
        return "crypto_futures"
    if market in CRYPTO_BUCKETS:
        return market
    if market == "crypto":
        return "crypto_futures" if (leverage or 1) > 1 else "crypto_spot"
    return market


def _state_score(row):
    """امتیاز پیشرفت وضعیت: هرچه زنده‌تر و جلوتر، بزرگ‌تر.

    این ترتیب لازم است تا در برخورد ردیف قدیمی و جدید، ردیفِ واقعاً فعال
    (مثلاً ACTIVE با activatedAt) حفظ شود و سیگنالِ واردشده به PENDING برنگردد.
    """
    status = (row["status"] or "PENDING").upper()
    return (
        _STATE_RANK.get(status, 1),
        1 if status in _OPEN_STATES else 0,
        1 if (row["activatedAt"] or 0) > 0 else 0,
        1 if (row["tp1HitAt"] or 0) > 0 else 0,
        row["closedAt"] or 0,
        row["rid"] or 0,
    )


def _normalize_tehran_symbol(sym):
    """هر شکل قدیمی/داخلی/نمایشی تهران → نام نمایشی نهایی (مثلاً AED/IRT)."""
    if not sym:
        return sym
    return tehran_display_symbol(tehran_internal_key(sym))


def _normalize_journal_symbols():
    return _with_db_retry(_normalize_journal_symbols_inner)


def _normalize_journal_symbols_inner():
    """نام نمادها و شناسه‌های ژورنال یادگیری به نام نمایشی تبدیل می‌شود.

    ژورنال یکتایی روی signal_id دارد؛ چون یک سیگنال قدیمی گاهی دو ردیف با
    نام‌های متفاوت (TEHRAN_price_aed و UAE/IRT) دارد، بعد از یکسان‌سازی این دو
    برخورد می‌کنند؛ پس ردیف تکراری (همان سیگنال با همان زمان صدور) حذف و
    اطلاعات نتیجه‌ای آن روی ردیف نگه‌داشته‌شده ادغام می‌شود.
    """
    n = 0
    conn = None
    try:
        import sqlite3 as _sqlite3
        conn = _db_connect()
        conn.row_factory = _sqlite3.Row
        rows = conn.execute(
            "SELECT rowid AS rid, symbol, name_fa, sig_type, status, created_at, activated_at, closed_at, "
            "closed_price, pnl, signal_id FROM analysis_journal WHERE market='tehran'"
        ).fetchall()
        plans = []
        for r in rows:
            disp = _normalize_tehran_symbol(r["symbol"])
            new_sid = r["signal_id"]
            if r["signal_id"] and ("TEHRAN" in r["signal_id"].upper() or "UAE" in r["signal_id"].upper()):
                # قالب قدیمی: «tehran:TEHRAN_price_aed-BUY-<ts>» یا «<symbol>-<type>-<ts>»
                # «tehran:TEHRAN_price_aed-BUY-<ts>» → «tehran:AED/IRT-BUY-<ts>»
                # «TEHRAN_price_eur-BUY-<ts>» → «EUR/IRT-BUY-<ts>»
                prefix, sep, rest = r["signal_id"].partition(":")
                sym_part, dash, tail = rest.partition("-")
                new_sid = (prefix + sep if sep else "") + _normalize_tehran_symbol(sym_part) + dash + tail
            plans.append((r, disp, new_sid))

        # شناسه‌های نرمال‌شدهٔ تکراری: نگه‌داشتن پیشرفته‌ترین ردیف
        best_by_sid = {}
        for r, disp, new_sid in plans:
            if not new_sid:
                continue
            key = new_sid
            cur = best_by_sid.get(key)
            if cur is None:
                best_by_sid[key] = (r, disp, new_sid)
            else:
                prev = cur[0]
                if (_state_rank_of(r["status"], r["activated_at"], r["closed_at"])
                        > _state_rank_of(prev["status"], prev["activated_at"], prev["closed_at"])):
                    best_by_sid[key] = (r, disp, new_sid)

        # ترتیب مهم است: اول ردیف‌های تکراری حذف می‌شوند، چون signal_id یکتاست و
        # UPDATE پیش از DELETE با قید UNIQUE برخورد می‌کند.
        drop = []
        for r, disp, new_sid in plans:
            if new_sid and best_by_sid.get(new_sid) and best_by_sid[new_sid][0]["rid"] != r["rid"]:
                drop.append(r["rid"])
        for rid in drop:
            conn.execute("DELETE FROM analysis_journal WHERE rowid=?", (rid,))
            n += 1
        for r, disp, new_sid in plans:
            if r["rid"] in drop:
                continue
            new_name = _tehran_name_for_display(r["name_fa"], disp)
            if disp != r["symbol"] or (new_sid and new_sid != r["signal_id"]) or new_name != r["name_fa"]:
                fields = []
                if disp != r["symbol"]:
                    fields.append(("symbol", disp))
                if new_sid and new_sid != r["signal_id"]:
                    fields.append(("signal_id", new_sid))
                if new_name != r["name_fa"]:
                    fields.append(("name_fa", new_name))
                sets = ", ".join(f"{k}=?" for k, _ in fields)
                conn.execute(f"UPDATE analysis_journal SET {sets} WHERE rowid=?",
                             [v for _, v in fields] + [r["rid"]])
                n += 1
        conn.commit()
    except Exception as e:
        print(f"[signal] journal normalize failed: {e}")
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return n


def _state_rank_of(status, activated_at, closed_at):
    st = (status or "PENDING").upper()
    return (
        _STATE_RANK.get(st, 1),
        1 if (activated_at or 0) > 0 else 0,
        1 if (closed_at or 0) > 0 else 0,
    )


_LEGACY_ARCHIVE_SECTION = "legacy_archive_24h_breakout"
_LEGACY_HISTORY_SECTION = "legacy_history_archive_24h_breakout"
_ARCHIVE_2ENGINE_SECTION = "archive_2engine_third_strategy_off"
_ARCHIVE_TAG = "Archive: price-action strategy migration"
_APP_HISTORY_START_MS = int(
    datetime(2026, 10, 22, 11, 3, 14,
             tzinfo=timezone(timedelta(hours=3, minutes=30))).timestamp() * 1000
)


def _filters_archived(raw):
    """آیا این ردیف جزو آرشیو استراتژی قبلی است (باید از اپ پنهان بماند)."""
    return bool(raw) and _ARCHIVE_TAG in str(raw)


def _is_hidden_archived_row(row):
    raw = row.get("filtersJson") if isinstance(row, dict) else row["filtersJson"]
    if not _filters_archived(raw):
        return False
    try:
        ts = int((row.get("timestamp") if isinstance(row, dict) else row["timestamp"]) or 0)
    except (TypeError, ValueError):
        ts = 0
    return ts < _APP_HISTORY_START_MS


def _unarchive_recent_signals(conn):
    rows = conn.execute(
        "SELECT rowid AS rid, filtersJson FROM signal "
        "WHERE timestamp>=? AND filtersJson LIKE ?",
        (_APP_HISTORY_START_MS, "%" + _ARCHIVE_TAG + "%"),
    ).fetchall()
    for r in rows:
        filters = [x for x in _safe_filters(r["filtersJson"]) if x != _ARCHIVE_TAG]
        conn.execute(
            "UPDATE signal SET filtersJson=? WHERE rowid=?",
            (json.dumps(filters, ensure_ascii=False), r["rid"]),
        )
    if rows:
        print("[signal] recent signals restored to app history: %d rows" % len(rows), flush=True)
    return len(rows)


def _archive_legacy_open_signals(conn):
    """یکباره: تمام سیگنال های باز سیستم قبلی را می بندد و به سوابق منتقل می کند."""
    try:
        seen = conn.execute(
            "SELECT last_sync FROM sync_meta WHERE section=?", (_LEGACY_ARCHIVE_SECTION,)
        ).fetchone()
    except Exception:
        seen = None
    if seen is not None:
        return 0
    now_ms = int(time.time() * 1000)
    now_s = int(time.time())
    opens = conn.execute(
        "SELECT rowid AS rid, entryPrice, marketPrice, filtersJson, resultPnl "
        "FROM signal WHERE status IN ('PENDING','ACTIVE','TP1_HIT','EMERGENCY') "
        "AND (closedAt IS NULL OR closedAt=0) AND timestamp < ?",
        (_SERVER_START_MS,),
    ).fetchall()
    n = 0
    for r in opens:
        entry = r["entryPrice"] or 0
        price = entry if entry else (r["marketPrice"] or 0)
        filters = _safe_filters(r["filtersJson"])
        tag = _ARCHIVE_TAG
        if tag not in filters:
            filters = filters + [tag]
        pnl = r["resultPnl"] if r["resultPnl"] is not None else 0.0
        conn.execute(
            "UPDATE signal SET status='MARKET_CLOSE', closedAt=?, closedPrice=?, "
            "resultPnl=?, filtersJson=? WHERE rowid=?",
            (now_ms, price, pnl, json.dumps(filters, ensure_ascii=False), r["rid"]),
        )
        n += 1
    try:
        conn.execute(
            "UPDATE analysis_journal SET status='MARKET_CLOSE', closed_at=?, "
            "closed_price=COALESCE(NULLIF(closed_price,0), entry), pnl=COALESCE(pnl,0) "
            "WHERE status IN ('PENDING','ACTIVE','TP1_HIT','EMERGENCY')",
            (now_s,),
        )
    except Exception as e:
        print("[signal] legacy archive journal sync skipped: %s" % e)
    conn.execute(
        "INSERT OR REPLACE INTO sync_meta (section, last_sync) VALUES (?, ?)",
        (_LEGACY_ARCHIVE_SECTION, now_s),
    )
    for m in MARKET_BUCKETS:
        _active_signals[m].clear()
        _signal_queue[m].clear()
        _watchlist[m].clear()
    print("[signal] legacy archive: %d open signals moved to history" % n, flush=True)
    return n


def _archive_legacy_history(conn):
    """یکباره: سوابق استراتژی قبلی را از نمایش اپ پنهان می کند (بدون حذف رکورد).

    فقط ردیف های قدیمی تر از لحظه اجرای مهاجرت علامت می خورند تا سیگنال های
    استراتژی جدید دست نخورده بمانند.
    """
    try:
        seen = conn.execute(
            "SELECT last_sync FROM sync_meta WHERE section=?", (_LEGACY_HISTORY_SECTION,)
        ).fetchone()
    except Exception:
        seen = None
    if seen is not None:
        return 0
    cutoff_ms = _SERVER_START_MS
    try:
        dep = conn.execute(
            "SELECT last_sync FROM sync_meta WHERE section=?", (_LEGACY_ARCHIVE_SECTION,)
        ).fetchone()
        if dep is not None and dep[0]:
            cutoff_ms = int(dep[0]) * 1000
    except Exception:
        pass
    rows = conn.execute(
        "SELECT rowid AS rid, filtersJson FROM signal WHERE timestamp < ?", (cutoff_ms,)
    ).fetchall()
    n = 0
    for r in rows:
        raw = r["filtersJson"]
        if _filters_archived(raw):
            continue
        filters = _safe_filters(raw) + [_ARCHIVE_TAG]
        conn.execute("UPDATE signal SET filtersJson=? WHERE rowid=?",
                     (json.dumps(filters, ensure_ascii=False), r["rid"]))
        n += 1
    conn.execute(
        "INSERT OR REPLACE INTO sync_meta (section, last_sync) VALUES (?, ?)",
        (_LEGACY_HISTORY_SECTION, int(time.time())),
    )
    print("[signal] legacy history hidden from app: %d rows" % n, flush=True)
    return n


def _archive_all_for_2engine(conn):
    """یکباره: سیگنالهای پیش از پاکسازی ۳۰ مهر و خاموششدن موتور سوم را آرشیو میکند.

    ردیفهای قدیمیتر از پاکسازی ۳۰ مهر با تگ آرشیو پنهان میشوند (شامل سوابق بکتست)
    و سیگنالهای باز به MARKET_CLOSE بسته میشوند؛ سوابق بعد از پاکسازی در اپ نمایش داده میشوند.
    """

    try:
        seen = conn.execute(
            "SELECT last_sync FROM sync_meta WHERE section=?",
            (_ARCHIVE_2ENGINE_SECTION,)).fetchone()
    except Exception:
        seen = None
    if seen is not None:
        return 0
    now_ms = int(time.time() * 1000)
    rows = conn.execute(
        "SELECT rowid AS rid, filtersJson, status, closedAt, entryPrice, "
        "marketPrice, resultPnl FROM signal WHERE timestamp<?",
        (_APP_HISTORY_START_MS,)).fetchall()
    open_statuses = ("PENDING", "ACTIVE", "EMERGENCY", "TP1_HIT")
    n = 0
    for r in rows:
        filters = _safe_filters(r["filtersJson"])
        if _ARCHIVE_TAG not in filters:
            filters = filters + [_ARCHIVE_TAG]
        sql = "UPDATE signal SET filtersJson=?"
        params = [json.dumps(filters, ensure_ascii=False)]
        if r["status"] in open_statuses and not (r["closedAt"] or 0):
            entry = r["entryPrice"] or 0
            price = (r["marketPrice"] or 0) or entry
            pnl = r["resultPnl"] if r["resultPnl"] is not None else 0.0
            sql += ", status='MARKET_CLOSE', closedAt=?, closedPrice=?, resultPnl=?"
            params += [now_ms, price, pnl]
        sql += " WHERE rowid=?"
        params.append(r["rid"])
        conn.execute(sql, params)
        n += 1
    conn.execute(
        "INSERT OR REPLACE INTO sync_meta (section, last_sync) VALUES (?, ?)",
        (_ARCHIVE_2ENGINE_SECTION, int(time.time())))
    conn.commit()
    for m in MARKET_BUCKETS:
        _active_signals[m].clear()
        _signal_queue[m].clear()
        _watchlist[m].clear()
        _completed_signals[m].clear()
    print("[signal] archived pre-2engine signals: %d rows" % n, flush=True)
    return n


def _migrate_signal_state():
    return _with_db_retry(_migrate_signal_state_inner)


def _migrate_signal_state_inner():
    """مهاجرت یک‌باره و idempotent جدول signal.

    سه مشکل تاریخی را یک‌جا رفع می‌کند:
    ۱) نام قدیمی تهران (TEHRAN_*/UAE/IRT) در سوابق → نام نمایشی جدید.
    ۲) ردیف‌های قدیمیِ بازار «crypto» که پس از تفکیک اسپات/فیوچرز با سطل
       جدید برخورد کرده‌اند؛ اینجا سطرِ با پیشرفته‌ترین وضعیت نگه داشته
       می‌شود (نه صرفاً قدیمی‌ترین/اولین ردیف) و سطل درست بازنویسی می‌شود.
    ۳) وضعیت‌های بازِ از دست‌رفته (مثل ACTIVE شدن سیگنال) از analysis_journal
       که منبع حقیقت lifecycle است بازیابی می‌شوند.
    """
    rep = {"renamed": 0, "removed": 0, "rebucketed": 0, "recovered": 0}
    try:
        import sqlite3 as _sqlite3
        conn = _db_connect()
        conn.row_factory = _sqlite3.Row
        try:
            try:
                _archive_legacy_open_signals(conn)
            except Exception as e:
                print("[signal] legacy archive failed: %s" % e)
            try:
                _archive_legacy_history(conn)
            except Exception as e:
                print("[signal] legacy history archive failed: %s" % e)
            rows = conn.execute(
                "SELECT rowid AS rid, id, market, marketType, leverage, symbol, nameFa, type, timestamp, "
                "status, activatedAt, tp1HitAt, emergencyAt, closedAt, closedPrice, resultPnl, signalId "
                "FROM signal"
            ).fetchall()

            groups = {}
            for r in rows:
                bucket = _bucket_of_row(r["market"], r["marketType"], r["leverage"])
                sym = _normalize_tehran_symbol(r["symbol"]) if bucket == "tehran" else (r["symbol"] or "")
                key = (bucket, sym, r["type"] or "", r["timestamp"] or 0)
                groups.setdefault(key, []).append(r)

            drop, upd, merge = [], [], []
            for (bucket, sym, stype, ts), grp in groups.items():
                # یک گروه = یک سیگنال واحد (زمان صدور یکسان)؛ برنده پیشرفته‌ترین وضعیت است
                best = max(grp, key=_state_score)
                canonical = f"{bucket}:{sym}-{stype}-{ts}"
                for r in grp:
                    if r["rid"] == best["rid"]:
                        continue
                    drop.append(r["rid"])
                    # داده‌های نتیجه‌ای که برنده ندارد از ردیف حذف‌شونده حفظ می‌شود
                    fields = {}
                    if best["resultPnl"] is None and r["resultPnl"] is not None:
                        fields["resultPnl"] = r["resultPnl"]
                    if not best["closedPrice"] and r["closedPrice"]:
                        fields["closedPrice"] = r["closedPrice"]
                    if not best["activatedAt"] and r["activatedAt"]:
                        fields["activatedAt"] = r["activatedAt"]
                    if not best["tp1HitAt"] and r["tp1HitAt"]:
                        fields["tp1HitAt"] = r["tp1HitAt"]
                    if not best["emergencyAt"] and r["emergencyAt"]:
                        fields["emergencyAt"] = r["emergencyAt"]
                    if fields:
                        merge.append((fields, best["rid"]))
                if (best["symbol"] != sym or best["market"] != bucket or best["id"] != canonical
                        or (bucket == "tehran" and _tehran_name_for_display(best["nameFa"], sym) != best["nameFa"])):
                    upd.append((sym, bucket, canonical, best["marketType"], best["rid"]))
                    rep["renamed"] += 1
                    if best["market"] != bucket:
                        rep["rebucketed"] += 1

            for fields, rid in merge:
                sets = ", ".join(f"{k}=?" for k in fields)
                conn.execute(f"UPDATE signal SET {sets} WHERE rowid=?", list(fields.values()) + [rid])
            for rid in drop:
                conn.execute("DELETE FROM signal WHERE rowid=?", (rid,))
                rep["removed"] += 1
            for sym, bucket, canonical, mt, rid in upd:
                name_fa = None
                if bucket == "tehran":
                    cur = conn.execute("SELECT nameFa FROM signal WHERE rowid=?", (rid,)).fetchone()
                    name_fa = _tehran_name_for_display(cur["nameFa"] if cur else None, sym)
                conn.execute(
                    "UPDATE signal SET symbol=?, market=?, marketType=?, id=?, nameFa=COALESCE(?, nameFa) "
                    "WHERE rowid=?",
                    (sym, bucket, mt or bucket.replace("crypto_", ""), canonical, name_fa, rid),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    except Exception as e:
        print(f"[signal] migrate failed: {e}")
        return rep

    rep["journal_renamed"] = _normalize_journal_symbols()
    rep["recovered"] = _recover_open_states_from_journal()
    if any(rep.values()):
        print(f"[signal] migrate: {rep}")
    return rep


def _recover_open_states_from_journal():
    return _with_db_retry(_recover_open_states_from_journal_inner) or 0


def _recover_open_states_from_journal_inner():
    """بازیابی وضعیت‌های باز از ژورنال (منبع حقیقت) برای ردیف‌های signal.

    journal زمان‌ها را به ثانیه و signal را به میلی‌ثانیه نگه می‌دارد.
    """
    fixed = 0
    conn = None
    try:
        import sqlite3 as _sqlite3
        conn = _db_connect()
        conn.row_factory = _sqlite3.Row
        conn.execute("CREATE TABLE IF NOT EXISTS _migrate_tmp (ts_ms INTEGER)")
        jrows = conn.execute(
            "SELECT market, symbol, sig_type, status, created_at, activated_at, closed_at, closed_price, pnl "
            "FROM analysis_journal WHERE status IN ('ACTIVE','TP1_HIT','EMERGENCY')"
        ).fetchall()
        for market, symbol, sig_type, status, created_at, act, closed, closed_price, pnl in jrows:
            if not act:
                continue
            symbol = _normalize_tehran_symbol(symbol) if market == "tehran" else symbol
            ts_ms = (created_at or 0) * 1000
            act_ms = act * 1000
            closed_ms = (closed or 0) * 1000
            # created_at ژورنال ثانیهٔ گرد‌شده است، پس با تلورانس ±۲ ثانیه تطبیق می‌دهیم
            row = conn.execute(
                "SELECT rowid AS rid, status, activatedAt, tp1HitAt, closedAt, timestamp, "
                "emergencyAt, expiresAt FROM signal "
                "WHERE symbol=? AND type IS ? AND timestamp BETWEEN ? AND ? "
                "AND COALESCE(filtersJson,'') NOT LIKE '%wait_bars=%' "
                "ORDER BY ABS(timestamp - ?) LIMIT 1",
                (symbol, sig_type, ts_ms - 2000, ts_ms + 2000, ts_ms),
            ).fetchone()
            if row is None:
                continue
            if _STATE_RANK.get((row["status"] or "").upper(), 1) >= _STATE_RANK.get(status, 1) \
                    and (row["activatedAt"] or 0) >= act_ms:
                continue
            # تایمرها هم با وضعیت بازیابی‌شده هم‌راستا می‌شوند: بدون این، ردیفی
            # که از PENDING به ACTIVE ارتقا می‌یابد «expiresAt چهارساعتهٔ» دورهٔ
            # قبل از ورود را نگه می‌دارد و همان لحظه MARKET_CLOSE می‌شود.
            # ژورنال ستون tp1HitAt ندارد ⇒ تایمرِ پس از حد سود ۱ صفر می‌ماند
            _emer_ms, _after_ms = _timer_profile({"market": _row_get(row, "market", market) or market,
                                                   "market_type": ""})
            new_emer = act_ms + _emer_ms
            _tp1_j = int(_row_get(row, "tp1HitAt", 0) or 0)
            new_exp = (_tp1_j + _after_ms) if _tp1_j > 0 else 0
            conn.execute(
                "UPDATE signal SET status=?, activatedAt=?, closedAt=?, closedPrice=COALESCE(?,0), "
                "resultPnl=COALESCE(?, resultPnl), emergencyAt=?, expiresAt=? WHERE rowid=?",
                (status, act_ms, closed_ms, closed_price, pnl, new_emer, new_exp, row["rid"]),
            )
            fixed += 1
            print(f"[signal] journal recovery {symbol} {sig_type} {row['status']}→{status} "
                  f"activated={act_ms} expires={new_exp}", flush=True)
        conn.execute("DROP TABLE IF EXISTS _migrate_tmp")
        conn.commit()
    except Exception as e:
        print(f"[signal] journal recovery failed: {e}")
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return fixed


def _safe_filters(raw):
    """`filtersJson` هرگز نباید کل restore را از کار بیندازد.

    یک ردیف با JSON خراب (مثلاً متن فارسی به‌جای آرایه) قبلاً باعث می‌شد
    `_restore_signal_state()` با استثنا متوقف شود و **همهٔ سیگنال‌های باز از
    حافظه گم شوند** — دقیقاً همان چیزی که کاربر دید. اینجا هر ورودی نامعتبر
    به آرایهٔ خالی/تکه‌های متنی تبدیل می‌شود تا بقیهٔ ردیف‌ها سالم بالا بیایند.
    """
    if not raw:
        return []
    if isinstance(raw, list):
        return raw
    try:
        v = json.loads(raw)
        return v if isinstance(v, list) else [str(v)]
    except Exception:
        parts = [p.strip() for p in str(raw).split("•") if p.strip()]
        return parts or [str(raw)]


def _history_candles_for(market, sym, count=300):
    try:
        if _is_crypto_market(market):
            return _fetch_crypto_klines(sym, "1h", count)
        if market == "forex":
            return fetch_forex_klines_cached(sym, "1h", count)
        if market == "tehran":
            return _tehran_klines(sym, "1h", count) or []
    except Exception as e:
        print("[signal] recalibrate candles failed %s %s: %s" % (market, sym, e))
    return []


def _recalibrate_one(conn, market, sig):
    """یک سیگنال باز را با فرمول ریتست دقیق (بدون بافر) هماهنگ می کند."""
    if sig.get("strategy") == "multi_engine_v1" or _is_v2_signal(sig):
        return False
    sym = sig.get("symbol")
    ts = int(sig.get("timestamp") or 0)
    side = sig.get("type")
    if not sym or not ts or side not in ("BUY", "SELL"):
        return False
    candles = _history_candles_for(market, sym)
    if not candles or len(candles) < 30:
        return False
    idx0 = None
    for i in range(len(candles) - 1, -1, -1):
        if candles[i][0] <= ts:
            idx0 = i
            break
    if idx0 is None or idx0 < 24:
        return False
    idx = None
    for off in (0, 1, 2, 3):
        j = idx0 - off
        if j < 24:
            break
        pw = candles[j - 24:j]
        ph = max(c[2] for c in pw)
        pl = min(c[3] for c in pw)
        if side == "BUY" and candles[j][4] > ph:
            idx = j
            break
        if side == "SELL" and candles[j][4] < pl:
            idx = j
            break
    if idx is None:
        idx = idx0
    prev = candles[idx - 24:idx]
    prev_high = max(c[2] for c in prev)
    prev_low = min(c[3] for c in prev)
    range_span = prev_high - prev_low
    if range_span <= 0:
        return False
    if side == "BUY":
        entry = prev_high
        mid = prev_low + 0.5 * range_span
        sl = mid
        risk = abs(entry - mid)
        tp1 = entry + GOLDEN_TP1_R * risk
        tp2 = entry + GOLDEN_TP2_R * risk
    else:
        entry = prev_low
        mid = prev_high - 0.5 * range_span
        sl = mid
        risk = abs(mid - entry)
        tp1 = entry - GOLDEN_TP1_R * risk
        tp2 = entry - GOLDEN_TP2_R * risk
    if risk <= 0:
        return False
    touched = False
    touch_ts = 0
    runaway = False
    for j in range(idx, len(candles)):
        h = candles[j][2]
        l = candles[j][3]
        if side == "BUY":
            if not touched:
                if l <= entry:
                    touched = True
                    touch_ts = candles[j][0]
                elif h >= tp1:
                    runaway = True
                    break
        else:
            if not touched:
                if h >= entry:
                    touched = True
                    touch_ts = candles[j][0]
                elif l <= tp1:
                    runaway = True
                    break
    now_ms = int(time.time() * 1000)
    if runaway:
        new_status = "EXPIRED"
    elif touched:
        new_status = "ACTIVE"
    else:
        new_status = "PENDING"
    sig["entry_price"] = _round_price(entry)
    sig["stop_loss"] = _round_price(sl)
    sig["target1"] = _round_price(tp1)
    sig["target2"] = _round_price(tp2)
    sig["entry_mode"] = "pullback"
    sig["status"] = new_status
    lev = sig.get("leverage") or 1
    try:
        p1 = abs((tp1 - entry) / entry * 100.0)
        p2 = abs((tp2 - entry) / entry * 100.0)
        sig["profit_target1"] = round(p1, 2)
        sig["profit_target2"] = round(p2, 2)
        sig["profit_target1_lev"] = round(p1 * lev, 2)
        sig["profit_target2_lev"] = round(p2 * lev, 2)
    except Exception:
        pass
    if new_status == "ACTIVE":
        if int(sig.get("activated_at") or 0) <= 0:
            sig["activated_at"] = touch_ts or now_ms
        sig["entered_at"] = sig["activated_at"]
        _emer_ms, _after_ms = _timer_profile(sig)
        sig["emergency_at"] = int(sig["activated_at"]) + _emer_ms
        sig["expires_at"] = 0
    elif new_status == "PENDING":
        sig["activated_at"] = 0
        sig["emergency_at"] = 0
        sig["expires_at"] = ts + SIGNAL_ENTRY_WINDOW_MS
    else:
        sig["activated_at"] = 0
        sig["closed_at"] = now_ms
        sig["closed_price"] = 0
        sig["result_pnl"] = 0.0
    breakout = ("شکست سقف ۲۴ ساعته با تایید حجم و روند" if side == "BUY"
                else "شکست کف ۲۴ ساعته با تایید حجم و روند")
    retest = "ورود با لیمیت ریتست دقیق سقف" if side == "BUY" else "ورود با لیمیت ریتست دقیق کف"
    warning = "ابطال در صورت لمس %s قبل از ورود" % _round_price(tp1)
    fl = [f for f in (sig.get("filters") or [])
          if ("باطل" not in str(f) and "ابطال" not in str(f)
              and "لیمیت ریتست" not in str(f) and "لیمیت پولبک" not in str(f)
              and "شکست سقف" not in str(f) and "شکست کف" not in str(f))]
    sig["filters"] = (fl + [breakout, retest, warning])[:5]
    cid = _canonical_signal_id(market, sym, side, ts)
    conn.execute(
        "UPDATE signal SET signalId=?, entryPrice=?, stopLoss=?, target1=?, target2=?, "
        "status=?, activatedAt=?, emergencyAt=?, expiresAt=?, closedAt=?, closedPrice=?, "
        "resultPnl=?, filtersJson=?, profitTarget1=?, profitTarget2=? WHERE id=?",
        (cid, sig["entry_price"], sig["stop_loss"], sig["target1"], sig["target2"],
         new_status, int(sig.get("activated_at") or 0), int(sig.get("emergency_at") or 0),
         int(sig.get("expires_at") or 0), int(sig.get("closed_at") or 0),
         sig.get("closed_price") or 0, sig.get("result_pnl"),
         json.dumps(sig.get("filters") or [], ensure_ascii=False),
         sig.get("profit_target1") or 0, sig.get("profit_target2") or 0, cid),
    )
    return True


def _recalibrate_open_signals():
    """یک بار در استارت: سیگنال های باز را با سطح ریتست دقیق هماهنگ می کند."""
    try:
        import sqlite3 as _sqlite3
        conn = _db_connect()
        conn.row_factory = _sqlite3.Row
        changed = 0
        try:
            for market in MARKET_BUCKETS:
                for sym in list(_active_signals[market].keys()):
                    sig = _active_signals[market][sym]
                    try:
                        if _recalibrate_one(conn, market, sig):
                            changed += 1
                    except Exception as e:
                        print("[signal] recalibrate skip %s %s: %s" % (market, sym, e))
                    if sig.get("status") == "EXPIRED":
                        _active_signals[market].pop(sym, None)
                        _completed_signals[market].append(sig.copy())
            if changed:
                conn.commit()
        finally:
            conn.close()
        if changed:
            print("[signal] recalibrated open signals: %d" % changed, flush=True)
    except Exception as e:
        print("[signal] recalibrate failed: %s" % e)


def _restore_signal_state():
    _seen_signals = set()
    # پاکسازی/یکسان‌سازی DB پیش از بارگذاری در حافظه؛ در غیر این صورت
    # ذخیرهٔ بعدی، مقادیر قدیمیِ داخل حافظه را دوباره می‌نویسد.
    _migrate_signal_state()
    try:
        import sqlite3 as _sqlite3
        conn = _db_connect()
        conn.row_factory = _sqlite3.Row
        try:
            _unarchive_recent_signals(conn)
            _archive_all_for_2engine(conn)
            conn.commit()
            rows = conn.execute(
                "SELECT * FROM signal WHERE status IS NOT NULL"
            ).fetchall()
            for r in rows:
                try:
                    d = dict(r)
                    if _is_hidden_archived_row(d):
                        continue
                    market = d.get("market")
                    if market == "crypto":
                        market = _bucket_for_market_type(d.get("marketType"))
                    if market not in SIGNAL_ALLOWED_BUCKETS or market not in _active_signals:
                        continue
                    # یک سیگنال ممکن است هم با کلید قدیمی و هم کلید جدید در DB باشد
                    # (کلید id قبلاً symbol-type-timestamp بود و حالا market:symbol-type-timestamp است)
                    if market == "tehran":
                        d["symbol"] = tehran_internal_key(d.get("symbol", ""))
                        d["name_fa"] = _tehran_name_for_display(
                            d.get("name_fa", ""), tehran_display_symbol(d["symbol"]))
                    uniq = (d.get("symbol", ""), d.get("type", ""), d.get("timestamp", 0))
                    if uniq in _seen_signals:
                        continue
                    _seen_signals.add(uniq)
                    status = d.get("status")
                    closed_at = d.get("closedAt") or 0
                    open_statuses = ("ACTIVE", "PENDING", "EMERGENCY", "TP1_HIT")
                    is_open = status in open_statuses and (
                        status != "TP1_HIT" or closed_at == 0
                    )
                    _filters = _safe_filters(d.get("filtersJson"))
                    sig = {
                        "signal_id": d.get("signalId") or f"restored_{int(int(d.get('timestamp') or 0)/1000)}",
                        "symbol": d.get("symbol", ""), "name_fa": d.get("nameFa", ""),
                        "type": d.get("type", "BUY"),
                        "entry_price": d.get("entryPrice", 0), "stop_loss": d.get("stopLoss", 0),
                        "target1": d.get("target1", 0), "target2": d.get("target2", 0),
                        "confidence": d.get("confidence", 0),
                        "size_pct": float(d.get("sizePct") or 0) or 5.0,
                        "rearms": 0,
                        "filters": _filters,
                        "entry_mode": ("pullback" if any(
                            ("پولبک" in str(f) or "ریتست" in str(f)) for f in _filters)
                            else "breakout"),
                        "timestamp": d.get("timestamp", 0), "expires_at": d.get("expiresAt", 0),
                        "market_type": d.get("marketType"), "leverage": d.get("leverage", 1),
                        "profit_target1": d.get("profitTarget1", 0), "profit_target2": d.get("profitTarget2", 0),
                        "profit_target1_lev": d.get("profitTarget1Lev", 0),
                        "profit_target2_lev": d.get("profitTarget2Lev", 0),
                        "issued_count": d.get("issuedCount", 1), "status": status,
                        "activated_at": d.get("activatedAt") or 0,
                        "entered_at": d.get("enteredAt") or d.get("activatedAt") or 0,
                        "emergency_at": d.get("emergencyAt") or 0,
                        "tp1_hit_at": d.get("tp1HitAt") or 0,
                        "closed_at": closed_at,
                        "closed_price": d.get("closedPrice") or 0,
                        "result_pnl": d.get("resultPnl"),
                        "result_pips": d.get("resultPips"),
                        "timeframe": d.get("timeframe") or "",
                        "market_price": d.get("marketPrice") or 0,
                    }
                    _meta = _engine_meta_from_filters(_filters)
                    if _meta:
                        _tf = d.get("timeframe") or "1h"
                        sig["strategy"] = "multi_engine_v1"
                        sig["engine"] = _meta["engine"]
                        sig["entry_mode"] = "pullback"
                        sig["wait_bars"] = _meta["wait_bars"]
                        sig["hold_bars"] = _meta["hold_bars"]
                        sig["lookback"] = _meta["lookback"]
                        sig["wait_ms"] = _meta["wait_bars"] * _tf_ms(_tf)
                        sig["hold_ms"] = _meta["hold_bars"] * _tf_ms(_tf)
                    if is_open:
                        # یک منبع حقیقت برای تایمرها؛ شرط‌های قبلی «اگر مقدار صفر
                        # بود» باعث می‌شد expiresAt چهارساعتهٔ کهنه روی یک معاملهٔ
                        # ۳۰ روزه باقی بماند و همان لحظه بسته شود.
                        _enforce_lifecycle_invariants(sig, log=True)
                        if status == "TP1_HIT" and sig["activated_at"] and sig["stop_loss"] != sig["entry_price"]:
                            sig["stop_loss"] = sig["entry_price"]
                        _active_signals[market][sig["symbol"]] = sig
                    else:
                        _completed_signals[market].append(sig)
                    if (sig["symbol"] not in _last_signal_by_symbol[market]
                            or sig.get("timestamp", 0) > _last_signal_by_symbol[market][sig["symbol"]].get("timestamp", 0)):
                        _last_signal_by_symbol[market][sig["symbol"]] = {
                            "entry_price": sig["entry_price"], "timestamp": sig.get("timestamp", 0),
                        }

                except Exception as e:
                    # یک ردیف خراب نباید کل restore را متوقف کند
                    print(f"[signal] restore row skipped id={d.get('id')} err={e!r}", flush=True)
        except Exception as e:
            print(f"[signal] restore state error: {e}")
        finally:
            conn.close()
        for m in _completed_signals:
            if len(_completed_signals[m]) > 200:
                _completed_signals[m] = _completed_signals[m][-200:]
        _recalibrate_open_signals()
    except Exception as e:
        print(f"[signal] restore state fatal: {e}")
    finally:
        _restore_done = True


def _lifecycle_audit():
    """بازرسی یکپارچگی چرخهٔ حیات (هر SIGNAL_AUDIT_INTERVAL ثانیه).

    سه ناسازگاری که تا الان بی‌صدا می‌ماند را آشکار و ترمیم می‌کند:
      ۱) ردیفِ واردشده در DB که expiresAt درست (۳۰ روز) ندارد
      ۲) ردیفِ بازِ DB که در حافظه نیست ⇒ هیچ‌کس پایشش نمی‌کند (زومبی)
      ۳) ژورنالِ ناسازگار/یتیم نسبت به جدول signal (منبع حقیقت signal است)
    """
    global _last_audit_ts
    now = time.time()
    if now - _last_audit_ts < SIGNAL_AUDIT_INTERVAL:
        return
    _last_audit_ts = now
    report = {"timer_repaired": 0, "zombie": 0, "restored": 0, "journal": 0, "errors": 0}
    try:
        for market in MARKET_BUCKETS:
            with DATA_LOCK:
                mem = {s: dict(a) for s, a in _active_signals[market].items()}
            for sym, sig in mem.items():
                if _enforce_lifecycle_invariants(sig, log=True):
                    report["timer_repaired"] += 1
                with DATA_LOCK:
                    if sym in _active_signals[market]:
                        _active_signals[market][sym] = sig
        conn = None
        try:
            conn = _db_connect()
            conn.row_factory = sqlite3.Row
            # ۱) ترمیم تایمرهای ردیف‌های واردشده (پروفایل‌محور بر اساس بازار)
            for _r in conn.execute(
                "SELECT rowid, market, marketType, tp1HitAt FROM signal "
                "WHERE activatedAt>0 AND closedAt=0 "
                "AND status IN ('ACTIVE','EMERGENCY','TP1_HIT') "
                "AND COALESCE(filtersJson,'') NOT LIKE '%wait_bars=%'"
            ).fetchall():
                _emer, _after = _timer_profile({"market": _row_get(_r, "market", "") or "",
                                                 "market_type": _row_get(_r, "marketType", "")})
                _tp1 = int(_row_get(_r, "tp1HitAt", 0) or 0)
                _want_exp = (_tp1 + _after) if _tp1 > 0 else 0
                cur = conn.execute(
                    "UPDATE signal SET emergencyAt=activatedAt+?, expiresAt=? WHERE rowid=?",
                    (_emer, _want_exp, _row_get(_r, "rowid", 0)),
                )
                report["timer_repaired"] += cur.rowcount or 0
            # ۲) ردیف‌های بازی که در حافظه نیستند: بسته می‌شوند (نه با expiresAt،
            #    بلکه صریحاً چون هیچ پایشی روی آن‌ها نیست)
            zombies = conn.execute(
                "SELECT * FROM signal WHERE closedAt=0 "
                "AND status IN ('PENDING','ACTIVE','EMERGENCY','TP1_HIT')"
            ).fetchall()
            if not _restore_done:
                zombies = []
            for r in zombies:
                market = r["market"]
                if market not in SIGNAL_ALLOWED_BUCKETS:
                    continue
                with DATA_LOCK:
                    live = _active_signals.get(market, {})
                    canonical = str(r["id"] or r["signalId"] or "")
                    tracked = any(str(a.get("signal_id") or a.get("id") or "") == canonical
                                  for a in live.values())
                    if not tracked:
                        tracked = r["symbol"] in live
                    if not tracked and market == "tehran":
                        tracked = tehran_internal_key(r["symbol"]) in live
                    if not tracked and int(r["activatedAt"] or 0) == 0:
                        restored = _signal_from_db_row(dict(r), market)
                        expiry = int(restored.get("expires_at") or 0)
                        if expiry <= 0 or expiry > int(now * 1000):
                            _enforce_lifecycle_invariants(restored, log=True)
                            restored["signal_id"] = canonical or restored["signal_id"]
                            restored["id"] = canonical
                            _active_signals[market][restored["symbol"]] = restored
                            report["restored"] += 1
                            print(f"[signal] audit restored untracked pending "
                                  f"{market} {r['symbol']} id={canonical}", flush=True)
                            continue
                if tracked:
                    continue
                if int(r["activatedAt"] or 0) > 0:
                    print(f"[signal] audit skipped zombie (entered, will re-restore) "
                          f"{market} {r['symbol']} was={r['status']}", flush=True)
                    continue
                conn.execute(
                    "UPDATE signal SET status='EXPIRED', closedAt=?, closedPrice=0, resultPnl=0 "
                    "WHERE id=? AND closedAt=0",
                    (int(now * 1000), r["id"]),
                )
                report["zombie"] += 1
                print(f"[signal] audit zombie closed {market} {r['symbol']} "
                      f"was={r['status']}", flush=True)
            conn.commit()
        finally:
            if conn:
                conn.close()
        # ۳) ژورنال: جدول signal منبع حقیقت است
        report["journal"] = learning.reconcile_journal() or 0
    except Exception as e:
        report["errors"] += 1
        print(f"[signal] audit failed: {e}")
    if any(v for v in report.values()):
        print(f"[signal] audit {report}", flush=True)


class _DualStackHTTPServer(ThreadingHTTPServer):
    """هم IPv4 و هم IPv6 را می‌پذیرد.

    با bind روی `0.0.0.0` سرور فقط IPv4 گوش می‌داد، در حالی که رکورد AAAA
    دامنه به همین سرور اشاره می‌کند. اندروید اول IPv6 را امتحان می‌کند و اگر
    مسیر IPv6 بسته باشد تا پایان connectTimeout (۳۰ ثانیه) صبر می‌کند و بعد
    IPv4 را می‌زند؛ نتیجه: بارگذاری اولیهٔ ۳۰ ثانیه‌ای.
    """

    address_family = socket.AF_INET6

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except OSError:
            pass
        super().server_bind()


def _serve_dual_stack(port):
    try:
        _DualStackHTTPServer(("::", port), UnifiedHandler).serve_forever()
    except OSError as e:
        print(f"[server] dual-stack bind failed ({e}); falling back to IPv4 only")
        ThreadingHTTPServer(("0.0.0.0", port), UnifiedHandler).serve_forever()


def _warm_signal_caches():
    try:
        ensure_crypto_candles()
        for tf in SIGNAL_TIMEFRAMES[_parent_market("crypto_futures")]:
            ensure_crypto_candles_tf(tf)
        ensure_forex_candles()
        for tf in SIGNAL_TIMEFRAMES["forex"]:
            ensure_forex_candles_tf(tf)
        print("[signal] warm cache ready", flush=True)
    except Exception as e:
        print(f"[signal] warm cache failed: {e}", flush=True)


if __name__ == "__main__":
    # اطمینان از وجود دیتابیس، جدول‌های VIP و مهاجرت از JSON (یک‌بار)
    try:
        from db_schema import init_db
        init_db()
        with VIP_LOCK:
            _vip_migrate_from_json()
        _vip_ensure_plans()
    except Exception as e:
        print(f"[VIP] خطا در init دیتابیس: {e}")
    try:
        learning.ensure_schema()
        _synced = learning.sync_from_signal_table()
        if _synced:
            print(f"[learning] journal synced from signal table: {_synced} rows")
    except Exception as e:
        print(f"[learning] init failed: {e}")
    _restore_signal_state()
    try:
        lbank_source.start_live(sorted(SIGNAL_ALLOWED_SYMBOLS),
                                ("1m",) + tuple(SIGNAL_TIMEFRAMES["crypto_futures"]))
    except Exception as e:
        print(f"[lbank] live start failed: {e}", flush=True)
    threading.Thread(target=_warm_signal_caches, daemon=True).start()
    threading.Thread(target=_monitor_active_signals_loop, daemon=True).start()
    threading.Thread(target=_signal_emission_loop, daemon=True).start()
    print(f"BazarBan unified server running on port {PORT}")
    print(f"VIP data dir: {VIP_DATA_DIR}")
    print(f"Database: {DB_PATH}")
    _serve_dual_stack(PORT)

