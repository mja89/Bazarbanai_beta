import json
import logging
import os
import tempfile
import time
from datetime import datetime
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

import config
from db_helper import update_section
from db_schema import init_db, get_db
from market_archive import save_ticks, aggregate_ticks
import time

os.makedirs(os.path.dirname(config.LOG_FILE), exist_ok=True)

logging.basicConfig(
    filename=config.LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

# نمادهای بازار تهران که snapshot می‌گیریم (برای سیگنال)
SYMBOLS_TEHRAN = [
    ("geram18", "طلای ۱۸ عیار"),
    ("price_dollar_rl", "دلار آزاد"),
    ("sekee", "تمام سکه"),
    ("nimsekee", "نیم سکه"),
    ("robsekee", "ربع سکه"),
    ("price_tether", "تتر"),
    ("price_try", "لیر ترکیه"),
    ("price_aed", "درهم امارات"),
    ("price_eur", "یورو"),
]

SNAPSHOT_INTERVAL_SEC = 300  # هر ۵ دقیقه

# این نمادها به دلار قیمت‌گذاری می‌شوند و نباید ریال→تومان شوند.
USD_PRICE_SYMBOLS = {"ons", "oil", "oil_brent"}


def normalize_price(name, price):
    try:
        p = float(price or 0)
    except (TypeError, ValueError):
        return 0.0
    if p <= 0 or name in USD_PRICE_SYMBOLS:
        return p
    return p / 10.0


def fetch():
    req = Request(config.API_URL, headers=config.HEADERS)

    with urlopen(req, timeout=config.TIMEOUT) as r:
        if r.status != 200:
            raise Exception(f"HTTP {r.status}")

        return json.loads(r.read().decode("utf-8"))

def build(data):

    indicators = data["response"]["indicators"]

    result = {
        "success": True,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(indicators),
        "data": {}
    }

    for item in indicators:

        result["data"][item["name"]] = {
            "title": item["title"],
            "price": normalize_price(item["name"], item["p"]),
            "change": item["d"],
            "change_percent": item["dp"],
            "updated_at": item["updated_at"]
        }

    return result

def save_json(data):
    """ذخیره JSON برای سازگاری با سرویس‌های قدیمی"""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(config.OUTPUT_FILE))

    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(
            data,
            f,
            ensure_ascii=False,
            separators=(",", ":")
        )

    os.replace(tmp, config.OUTPUT_FILE)

def _tehran_day():
    """روز عددی تهران (UTC+3:30) — مرز نیمه‌شب تهران، نه UTC"""
    return (int(time.time()) + 12600) // 86400


def _compute_change(c, name, price, dp):
    """
    محاسبه درصد تغییر نسبت به «بستن روز قبل» با استفاده از market_ref.
    تا زمانی که price تغییر نکرده، درصد آخرین جلسه پابرجا میماند (صفر نمیشود)؛
    اولین حرکت در روز نو یعنی جلسه جدید → پایه = آخرین قیمت ساکن قبلی.

    seed اولیه: وقتی ردیف وجود ندارد و tgju یک dp معتبر داده، پایه
    back-calculate میشود (price/(1+dp/100)) تا درصد اولیه مطابق سایت باشد.
    """

    day = _tehran_day()
    c.execute("SELECT prev_close, last_price, last_move_day FROM market_ref WHERE id = ?", (name,))
    row = c.fetchone()
    if row is None:
        if dp and price > 0:
            prev_close = price / (1.0 + dp / 100.0)
        else:
            prev_close = price
        c.execute(
            "INSERT OR REPLACE INTO market_ref (id, prev_close, last_price, last_move_day) VALUES (?,?,?,?)",
            (name, prev_close, price, day)
        )
        return (price - prev_close) / prev_close * 100.0 if prev_close else 0.0
    prev_close, last_price, move_day = float(row[0]), float(row[1]), int(row[2])
    if price != last_price:
        if move_day != day and last_price > 0:
            prev_close = last_price
        move_day = day
    change = (price - prev_close) / prev_close * 100.0 if prev_close else 0.0
    c.execute(
        "INSERT OR REPLACE INTO market_ref (id, prev_close, last_price, last_move_day) VALUES (?,?,?,?)",
        (name, prev_close, price, move_day)
    )
    return change


def attach_pct_changes(data):
    """
    محاسبه درصد/مقدار تغییر خودمان برای همه نمادها با استفاده از market_ref
    و ذخیره در data تا هم JSON و هم SQLite مقدار یکسانی بگیرند.
    """
    conn = get_db()
    try:
        c = conn.cursor()
        for name, item in data.get("data", {}).items():
            price = float(item.get("price", 0))
            raw_dp = float(item.get("change_percent", 0) or 0)
            change = _compute_change(c, name, price, raw_dp)
            item["change_percent"] = change
            item["change"] = round(price - prev_close_of(c, name), 2) if prev_close_of(c, name) else 0
        conn.commit()
    finally:
        conn.close()


def prev_close_of(c, name):
    c.execute("SELECT prev_close FROM market_ref WHERE id = ?", (name,))
    row = c.fetchone()
    return float(row[0]) if row else 0.0


def save_sqlite(data):
    """ذخیره در دیتابیس SQLite — سازگار با Room"""
    ICONS = {
        "price_dollar_rl": "💵", "price_eur": "💶", "price_try": "🇹🇷",
        "price_aed": "🇦🇪", "geram18": "🥇", "geram24": "🥇",
        "mesghal": "⚖️", "gerami": "🪙", "nim": "🪙",
        "rob": "🪙", "sekeb": "🪙", "sekee": "🪙", "ons": "🥇"
    }
    def write(conn):
        c = conn.cursor()
        c.execute("DELETE FROM iran_market")
        
        rows = []
        for name, item in data.get("data", {}).items():
            # قیمت‌ها در build یک‌بار نرمال شده‌اند (ریالی→تومان)؛ اینجا نباید دوباره تقسیم شوند.
            price = float(item.get("price", 0))
            change = float(item.get("change_percent", 0))
            rows.append((
                name,
                item.get("title", ""),
                ICONS.get(name, "💰"),
                price,
                change,
                item.get("updated_at", "")
            ))
        
        c.executemany(
            "INSERT INTO iran_market (id, name, icon, price, changePercent, updateTime) VALUES (?,?,?,?,?,?)",
            rows
        )
        conn.commit()
    
    update_section("iran_market", write)


def record_snapshot(data):
    """ثبت snapshot قیمت‌های لحظه‌ای بازار تهران برای ساخت کندل مجازی."""
    now = int(time.time())
    # گرد کردن به نزدیک‌ترین ۵ دقیقه
    ts = (now // SNAPSHOT_INTERVAL_SEC) * SNAPSHOT_INTERVAL_SEC
    try:
        conn = get_db()
        c = conn.cursor()
        for tgju_name, item in data.get("data", {}).items():
            if tgju_name in USD_PRICE_SYMBOLS:
                continue
            if not item:
                continue
            price = float(item.get("price", 0))
            if price <= 0:
                continue
            symbol = f"TEHRAN_{tgju_name}"
            c.execute(
                "INSERT OR REPLACE INTO price_snapshot (symbol, ts, price) VALUES (?,?,?)",
                (symbol, ts, price)
            )
        conn.commit()
        conn.close()
        from market_archive import save_ticks, aggregate_ticks
        values = {"TEHRAN_" + name: float(item.get("price", 0))
                  for name, item in data.get("data", {}).items()
                  if name not in USD_PRICE_SYMBOLS and float(item.get("price", 0)) > 0}
        stamp = now * 1000
        save_ticks("tehran", values, stamp)
        for symbol, price in values.items():
            aggregate_ticks("tehran", symbol, stamp, price)
    except Exception as e:
        logging.error(f"snapshot error: {e}")


def build_candles(symbol, interval_sec=3600, min_candles=50):
    """ساخت کندل OHLCV از snapshot‌های ذخیره‌شده.

    Args:
        symbol: مثلاً "TEHRAN_geram18"
        interval_sec: طول هر کندل به ثانیه (پیش‌فرض ۳۶۰۰ = ۱ ساعت)
        min_candles: حداقل تعداد کندل مورد نیاز
    Returns:
        list of (ts_ms, open, high, low, close, volume=0) — سازگار با analyze()
    """
    try:
        conn = get_db()
        c = conn.cursor()
        rows = c.execute(
            "SELECT ts, price FROM price_snapshot WHERE symbol = ? ORDER BY ts ASC",
            (symbol,)
        ).fetchall()
        conn.close()
    except Exception:
        return []

    if len(rows) < 2:
        return []

    candles = []
    bucket_start = None
    bucket_prices = []

    for ts, price in rows:
        if bucket_start is None:
            bucket_start = (ts // interval_sec) * interval_sec
        bucket_ts = (ts // interval_sec) * interval_sec
        if bucket_ts != bucket_start and bucket_prices:
            candles.append((
                bucket_start * 1000,  # ms
                bucket_prices[0],      # open
                max(bucket_prices),    # high
                min(bucket_prices),    # low
                bucket_prices[-1],     # close
                0.0                    # volume (TGJU ندارد)
            ))
            bucket_start = bucket_ts
            bucket_prices = [price]
        else:
            bucket_prices.append(price)

    # آخرین باکت
    if bucket_prices and bucket_start is not None:
        candles.append((
            bucket_start * 1000,
            bucket_prices[0],
            max(bucket_prices),
            min(bucket_prices),
            bucket_prices[-1],
            0.0
        ))

    # پاکسازی باکت‌های خالی یا ناقص
    candles = [c for c in candles if c[4] > 0]

    return candles[-min_candles:] if len(candles) >= min_candles else candles

TF_INTERVALS = {"1m": 60, "5m": 300, "15m": 900,
                "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800}


def load_history_candles(symbol, timeframe, min_candles=60):
    """کندل‌های واقعی (OHLC + حجم) از جدول tehran_candle.

    این‌ها خروجی CHARTIX تیگرجو هستند: تا ~۸۰۰۰ کندل برای تایم‌فریم‌های
    درون‌روزی و کل تاریخ برای ۱D/۱W. برخلاف snapshot، حجم واقعی دارد و
    بنابراین اندیکاتور «حجم تأییدکننده» در تحلیل تهران واقعاً کار می‌کند.
    """
    interval_sec = TF_INTERVALS.get(timeframe)
    if not interval_sec:
        return []
    try:
        conn = get_db()
        rows = conn.execute(
            "SELECT ts, open, high, low, close, volume FROM tehran_candle"
            " WHERE symbol=? AND tf=? ORDER BY ts ASC",
            (symbol, timeframe)).fetchall()
        conn.close()
    except Exception:
        return []
    out = []
    for ts, o, h, l, c, v in rows:
        if c and c > 0:
            out.append((int(ts) * 1000, float(o), float(h), float(l), float(c), float(v or 0.0)))
    return out[-min_candles:] if len(out) >= min_candles else out


def build_candles_merged(symbol, timeframe, interval_sec=None, min_candles=60):
    """ادغام تاریخچهٔ واقعی با snapshotهای زنده.

    تاریخچه تا آخرین کندلِ واردشده می‌آید و از آن به بعد (یعنی بعد از
    ۲۰۲۶-۱۰-۰۱ که snapshotها شروع شدند) کندل از snapshot ساخته می‌شود؛
    نقاط مشترک با تاریخچه جایگزین می‌شوند تا روز نرود.
    """
    hist = load_history_candles(symbol, timeframe, min_candles=0)
    if interval_sec is None:
        interval_sec = TF_INTERVALS.get(timeframe, 3600)
    live = build_candles(symbol, interval_sec=interval_sec, min_candles=0) if interval_sec else []
    if not hist:
        return live[-min_candles:] if len(live) >= min_candles else live
    if not live:
        return hist[-min_candles:] if len(hist) >= min_candles else hist
    merged = {c[0]: c for c in hist}
    for c in live:
        merged[c[0]] = c
    out = [merged[k] for k in sorted(merged)]
    return out[-min_candles:] if len(out) >= min_candles else out


def main():

    try:

        init_db()

        raw = fetch()

        data = build(raw)

        attach_pct_changes(data)

        save_json(data)
        save_sqlite(data)
        record_snapshot(data)

        # آرشیو دائمی تیک‌های TGJU
        try:
            values = {"TEHRAN_" + name: float(item.get("price", 0)) for name, item in data.get("data", {}).items() if name not in USD_PRICE_SYMBOLS and float(item.get("price", 0)) > 0}
            stamp = int(time.time() * 1000)
            save_ticks("tehran", values, stamp)
            for symbol, price in values.items():
                aggregate_ticks("tehran", symbol, stamp, price)
        except Exception as e:
            logging.error(f"archive tick error: {e}")
        logging.info("prices updated")

    except (HTTPError, URLError) as e:

        logging.error(str(e))

    except Exception as e:

        logging.exception(e)

if __name__ == "__main__":
    main()
