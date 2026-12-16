import json
import requests
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from config import (
    TWELVEDATA_API_KEY,
    FOREX_PAIRS,
    FOREX_OUTPUT_FILE,
    FOREX_LOG_FILE,
    TIMEOUT
)
from db_helper import update_section
from market_archive import save_candles, save_ticks, rollup
import time

logging.basicConfig(
    filename=FOREX_LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

YAHOO_BASES = [
    "https://query1.finance.yahoo.com",
    "https://query2.finance.yahoo.com",
]
CDN_URL = "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json"
UA_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


def fetch_yahoo_h1(yahoo_symbol):
    """کندل‌های ساعتی ۵ روز از Yahoo — (time, open, high, low, close, volume)"""
    last_err = None
    for base in YAHOO_BASES:
        url = f"{base}/v8/finance/chart/{yahoo_symbol}?interval=1h&range=5d"
        try:
            r = requests.get(url, timeout=TIMEOUT, headers=UA_HEADERS)
            if r.status_code != 200:
                last_err = RuntimeError(f"{base} HTTP {r.status_code}")
                continue
            data = r.json()
            result = data["chart"]["result"][0]
            ts = result["timestamp"]
            q = result["indicators"]["quote"][0]
            o, h, l, c, v = q.get("open"), q.get("high"), q.get("low"), q.get("close"), q.get("volume")
            candles = []
            for i, t in enumerate(ts):
                if i >= len(c) or c[i] is None:
                    continue
                candles.append((
                    int(t),
                    float(o[i] or c[i]), float(h[i] or c[i]),
                    float(l[i] or c[i]), float(c[i]),
                    float(v[i] or 0.0),
                ))
            if len(candles) >= 2:
                return candles
            last_err = RuntimeError("Yahoo داده کافی نداد")
        except Exception as e:
            last_err = e
    raise last_err


def fetch_twelvedata_h1(pair):
    """کندل ساعتی از Twelve Data — فقط fallback (محدودیت ۸ درخواست/دقیقه دارد)"""
    url = (
        f"https://api.twelvedata.com/time_series?symbol={pair}&interval=1h"
        f"&outputsize=30&apikey={TWELVEDATA_API_KEY}"
    )
    r = requests.get(url, timeout=TIMEOUT)
    data = r.json()
    values = data.get("values") or []
    candles = []
    for item in reversed(values):
        dt = datetime.strptime(item["datetime"], "%Y-%m-%d %H:%M:%S")
        ts = int(dt.replace(tzinfo=timezone.utc).timestamp())
        candles.append((
            ts,
            float(item["open"]), float(item["high"]),
            float(item["low"]), float(item["close"]),
            float(item.get("volume") or 0.0),
        ))
    if len(candles) >= 2:
        return candles
    raise RuntimeError("Twelve Data داده کافی نداد")


def fetch_cdn_usd():
    """نرخ‌ها از CDN (فقط نرخ، بدون تغییر) — آخرین راه"""
    r = requests.get(CDN_URL, timeout=TIMEOUT, headers=UA_HEADERS)
    data = r.json()
    return data.get("usd") or {}


def change_from_candles(candles):
    """آخرین قیمت و تغییر ۲۴ ساعته (آخرین بستن نسبت به بستن ~۲۴ ساعت قبل)"""
    last = candles[-1][4]
    target = candles[-1][0] - 24 * 3600
    ref = None
    for c in reversed(candles[:-1]):
        if c[0] <= target:
            ref = c[4]
            break
    if ref is None:
        ref = candles[0][4]
    change = (last / ref - 1) * 100.0 if ref and ref > 0 else 0.0
    return last, change


def build_output():
    results = {}
    failures = {}

    def collect(futures):
        for fut in as_completed(futures):
            pair = futures[fut]
            try:
                rate, change = change_from_candles(fut.result())
                results[pair] = (rate, change)
                failures.pop(pair, None)
            except Exception as e:
                failures[pair] = str(e)[:120]

    # منبع اصلی: یاهو (موازی)
    with ThreadPoolExecutor(max_workers=10) as ex:
        futs = {}
        for pair, ysym, _, _ in FOREX_PAIRS:
            futs[ex.submit(fetch_yahoo_h1, ysym)] = pair
        collect(futs)

    source = "yahoo"
    missing = [p for p, *_ in FOREX_PAIRS if p not in results]
    if missing:
        # Twelve Data سهمیه ۸ درخواست/دقیقه دارد → ترتیبی با مکث
        for pair, _, tsym, _ in FOREX_PAIRS:
            if pair not in missing:
                continue
            try:
                rate, change = change_from_candles(fetch_twelvedata_h1(tsym))
                results[pair] = (rate, change)
                failures.pop(pair, None)
            except Exception as e:
                failures[pair] = str(e)[:120]
            time.sleep(8)
        if any(p in results for p in missing):
            source = "yahoo+twelvedata"

    missing = [p for p, *_ in FOREX_PAIRS if p not in results]
    if missing:
        # آخرین راه: CDN (نرخ بدون تغییر)
        try:
            usd = fetch_cdn_usd()
            for pair, _, _, _ in FOREX_PAIRS:
                if pair not in missing:
                    continue
                base, quote = pair.split("/")
                b = usd.get(base.lower())
                q = usd.get(quote.lower())
                if base == "USD":
                    rate = q
                elif quote == "USD":
                    rate = (1.0 / b) if b else 0.0
                else:
                    rate = (q / b) if b and b > 0 else 0.0
                if rate and rate > 0:
                    results[pair] = (rate, 0.0)  # CDN تغییر لحظه‌ای نمی‌دهد
                    failures.pop(pair, None)
            if any(p in results for p in missing):
                source = f"{source}+cdn" if source else "cdn"
        except Exception as e:
            logging.warning("CDN fallback failed: %s", e)

    if not results:
        return None

    output = {
        "success": True,
        "source": source,
        "updated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(results),
        "data": {}
    }
    for pair, _, _, name_fa in FOREX_PAIRS:
        if pair in results:
            rate, change = results[pair]
            output["data"][pair] = {
                "pair": pair,
                "name_fa": name_fa,
                "rate": round(rate, 6),
                "change_percent_24h": round(change, 2),
            }
    return output


def save_json(output):
    """ذخیره JSON برای سازگاری"""
    with open(FOREX_OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


def save_sqlite(output):
    """ذخیره در دیتابیس SQLite — سازگار با Room"""
    now_ms = int(datetime.utcnow().timestamp() * 1000)
    
    def write(conn):
        c = conn.cursor()
        c.execute("DELETE FROM forex")
        
        rows = []
        for pair, item in output.get("data", {}).items():
            rows.append((
                pair,
                item.get("name_fa", ""),
                item.get("rate", 0),
                item.get("change_percent_24h", 0),
                now_ms
            ))
        
        c.executemany(
            "INSERT INTO forex (pair, nameFa, rate, changePercent, lastUpdate) VALUES (?,?,?,?,?)",
            rows
        )
        conn.commit()
    
    update_section("forex", write)


def update_forex():
    try:
        output = build_output()
    except Exception as e:
        logging.error("forex update failed: %s", e)
        print(e)
        return
    if not output:
        logging.error("forex update failed: هیچ داده‌ای در دسترس نبود")
        return
    
    save_json(output)
    save_sqlite(output)

    # آرشیو دائمی کندل‌های فارکس (۲۰ نماد)
    try:
        import server as S
        import json, urllib.parse, urllib.request
        from concurrent.futures import ThreadPoolExecutor, as_completed
        symbols = [p for p, _ in S.FOREX_PAIRS] + ["^GSPC", "^IXIC"]
        def yahoo_rows(symbol, interval, period):
            ticker = symbol if symbol.startswith("^") else {"GC=F": "GC=F", "XAG/USD": "SI=F"}.get(symbol, S.to_yahoo_symbol(symbol))
            url = "https://query2.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(ticker, safe="=") + "?interval=" + interval + "&range=" + period
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                result = json.load(r)["chart"]["result"][0]
            q = result["indicators"]["quote"][0]
            rows = []
            for i, ts in enumerate(result.get("timestamp") or []):
                vals = [q.get(key, [])[i] for key in ("open", "high", "low", "close")]
                if all(v is not None and v > 0 for v in vals):
                    vol = (q.get("volume") or [0] * len(result["timestamp"]))[i] or 0
                    rows.append((ts * 1000, *vals, vol))
            return rows
        def fill(symbol):
            hourly = yahoo_rows(symbol, "60m", "3mo")
            five = yahoo_rows(symbol, "5m", "5d")
            save_candles("forex", symbol, "1h", hourly)
            save_candles("forex", symbol, "5m", five)
            rollup("forex", symbol, five)
            groups = {}
            for k in hourly:
                groups.setdefault(k[0] // 14400000 * 14400000, []).append(k)
            four = [(ts, v[0][1], max(x[2] for x in v), min(x[3] for x in v), v[-1][4], sum(x[5] for x in v)) for ts, v in sorted(groups.items()) if len(v) >= 4]
            save_candles("forex", symbol, "4h", four)
            if five:
                save_ticks("forex", {symbol: five[-1][4]})
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {pool.submit(fill, s): s for s in symbols}
            for f in as_completed(jobs):
                try:
                    f.result()
                except Exception:
                    pass
    except Exception as e:
        logging.warning("archive error: %s", e)

    logging.info("forex updated (source=%s, count=%s)", output["source"], output["count"])


if __name__ == "__main__":
    update_forex()
