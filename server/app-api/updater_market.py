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
        "source": "tgju",
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(indicators),
        "data": {}
    }

    for item in indicators:

        price = normalize_price(item["name"], item["p"])

        result["data"][item["name"]] = {
            "title": item["title"],
            "price": price,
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


TEHRAN_OFFSET_SEC = 12600


def tehran_bucket(ts, interval_sec):
    if int(interval_sec) == 604800:
        day = (int(ts) + TEHRAN_OFFSET_SEC) // 86400
        return (day - (day + 3) % 7) * 86400 - TEHRAN_OFFSET_SEC
    return ((int(ts) + TEHRAN_OFFSET_SEC) // int(interval_sec)) * int(interval_sec) - TEHRAN_OFFSET_SEC


def _tehran_tick_rows(symbol):
    """تیک‌های ذخیره‌شدهٔ بازار تهران (با در دسترس بودن دقیق‌تر از اسنپ‌شات ۵ دقیقهای)."""
    try:
        from market_archive import connect
        conn = connect()
        try:
            c = conn.cursor()
            c.execute(
                "SELECT ts, price FROM market_ticks WHERE market=? AND symbol=? AND price>0 ORDER BY ts ASC",
                ("tehran", symbol),
            )
            return [(int(ts) // 1000, float(price)) for ts, price in c.fetchall()]
        finally:
            conn.close()
    except Exception:
        return []


def _merge_candle_rows(rows):
    grouped = {}
    for k in sorted(rows, key=lambda x: int(x[0])):
        t = int(k[0])
        o, h, l, c, v = (float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5] or 0.0))
        row = grouped.get(t)
        if row is None:
            grouped[t] = [o, h, l, c, v]
        else:
            row[1] = max(row[1], h)
            row[2] = min(row[2], l)
            row[3] = c
            row[4] += v
    out = []
    for t, row in sorted(grouped.items()):
        o, h, l, c, v = row
        h = max(h, o, c)
        l = min(l, o, c)
        out.append((t, o, h, l, c, v))
    return out


def build_candles(symbol, interval_sec=3600, min_candles=50, before_ms=None):
    """ساخت کندل OHLCV از snapshot‌های ذخیره‌شده.

    Args:
        symbol: مثلاً "TEHRAN_geram18"
        interval_sec: طول هر کندل به ثانیه (پیشفرض ۳۶۰۰ = ۱ ساعت)
        min_candles: حداقل تعداد کندل مورد نیاز
    Returns:
        list of (ts_ms, open, high, low, close, volume=0) — سازگار با analyze()
    """
    if symbol.startswith("TEHRAN_"):
        try:
            rows = _tehran_tick_rows(symbol)
        except Exception:
            rows = []
    else:
        try:
            conn = get_db()
            c = conn.cursor()
            sql = "SELECT ts, price FROM price_snapshot WHERE symbol = ?"
            params = [symbol]
            if before_ms:
                sql += " AND ts < ?"
                params.append(float(before_ms) / 1000.0)
            sql += " ORDER BY ts ASC"
            rows = c.execute(sql, params).fetchall()
            conn.close()
        except Exception:
            return []
    if before_ms:
        rows = [row for row in rows if int(row[0]) * 1000 < before_ms]

    if before_ms:
        rows = [row for row in rows if int(row[0]) * 1000 < before_ms]
    if len(rows) < 2:
        return []

    candles = []
    bucket_start = None
    bucket_prices = []

    for ts, price in rows:
        if bucket_start is None:
            bucket_start = tehran_bucket(ts, interval_sec)
        bucket_ts = tehran_bucket(ts, interval_sec)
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


def save_closed_candles(symbol, timeframe, interval_sec=None):
    if timeframe not in ("15m", "1h", "4h", "1d", "1w"):
        return 0
    if interval_sec is None:
        interval_sec = TF_INTERVALS.get(timeframe)
    if not interval_sec:
        return 0
    current_bucket_ms = tehran_bucket(int(time.time()), interval_sec) * 1000
    try:
        rows = _tehran_tick_rows(symbol)
    except Exception as e:
        logging.error(f"closed candle tick lookup failed {symbol} {timeframe}: {e}")
        return 0
    rows = [(ts, price) for ts, price in rows if ts * 1000 < current_bucket_ms]
    buckets = {}
    for ts, price in rows:
        start = tehran_bucket(ts, interval_sec)
        prices = buckets.setdefault(start, [])
        prices.append(float(price))
    values = []
    for start in sorted(buckets):
        prices = buckets[start]
        if not prices or max(prices) <= 0:
            continue
        values.append(("TEHRAN_" + symbol if not symbol.startswith("TEHRAN_") else symbol,
                       timeframe, start, prices[0], max(prices), min(prices), prices[-1], 0.0))
    if not values:
        return 0
    try:
        conn = get_db()
        with conn:
            conn.executemany(
                "INSERT OR IGNORE INTO tehran_candle (symbol,tf,ts,open,high,low,close,volume) VALUES (?,?,?,?,?,?,?,?)",
                values)
        conn.close()
        return len(values)
    except Exception as e:
        logging.error(f"closed candle save failed {symbol} {timeframe}: {e}")
        return 0


def save_closed_tehran_candles():
    try:
        conn = get_db()
        symbols = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM price_snapshot ORDER BY symbol")]
        conn.close()
    except Exception as e:
        logging.error(f"closed candle symbols failed: {e}")
        return 0
    total = 0
    for symbol in symbols:
        for timeframe in ("15m", "1h", "4h", "1d", "1w"):
            total += save_closed_candles(symbol, timeframe)
    return total


def load_history_candles(symbol, timeframe, min_candles=60, before_ms=None):
    """کندل‌های واقعی (OHLC + حجم) از جدول tehran_candle.

    این‌ها خروجی CHARTIX تیگرجو هستند: تا ~۸۰۰۰ کندل برای تایمفریم‌های
    درونروزی و کل تاریخ برای ۱D/۱W. برخلاف snapshot، حجم واقعی دارد و
    بنابراین اندیکاتور «حجم تأییدکننده» در تحلیل تهران واقعاً کار میکند.
    """
    interval_sec = TF_INTERVALS.get(timeframe)
    if not interval_sec:
        return []
    try:
        conn = get_db()
        sql = "SELECT ts, open, high, low, close, volume FROM tehran_candle"
        sql += " WHERE symbol=? AND tf=?"
        params = [symbol, timeframe]
        if before_ms:
            sql += " AND ts < ?"
            params.append(float(before_ms) / 1000.0)
        sql += " ORDER BY ts ASC"
        rows = conn.execute(sql, params).fetchall()
        conn.close()
    except Exception:
        return []
    if before_ms:
        rows = [row for row in rows if int(row[0]) * 1000 < before_ms]
    normalized = []
    for ts, o, h, l, c, v in rows:
        if c and c > 0:
            start = tehran_bucket(ts, interval_sec) * 1000
            if before_ms and start >= before_ms:
                continue
            normalized.append((start, o, h, l, c, v or 0.0))
    out = _merge_candle_rows(normalized)
    return out[-min_candles:] if len(out) >= min_candles else out


def build_candles_merged(symbol, timeframe, interval_sec=None, min_candles=60, before_ms=None):
    """ادغام تاریخچهٔ واقعی با snapshotهای زنده.

    تاریخچه تا آخرین کندلِ واردشده میآید و از آن به بعد (یعنی بعد از
    ۲۰۲۶-۱۰-۰۱ که snapshotها شروع شدند) کندل از snapshot ساخته میشود؛
    نقاط مشترک با تاریخچه جایگزین میشوند تا روز نرود.
    """
    hist = load_history_candles(symbol, timeframe, min_candles=0, before_ms=before_ms)
    if interval_sec is None:
        interval_sec = TF_INTERVALS.get(timeframe, 3600)
    live = build_candles(symbol, interval_sec=interval_sec, min_candles=0, before_ms=before_ms) if interval_sec else []
    if not hist:
        return live[-min_candles:] if len(live) >= min_candles else live
    if not live:
        return hist[-min_candles:] if len(hist) >= min_candles else hist
    out = _merge_candle_rows(hist + live)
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
        save_closed_tehran_candles()

        logging.info("prices updated")

    except (HTTPError, URLError) as e:

        logging.error(str(e))

    except Exception as e:

        logging.exception(e)

if __name__ == "__main__":
    main()
