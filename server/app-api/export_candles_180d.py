#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""استخراج کندل ۱ساعته ۱۸۰ روز گذشته برای نمادهای اصلی و بسته‌بندی در ZIP.

خروجی: /opt/bazarbanai/app-api/candles_180d.zip  (هر نماد یک CSV)
ستون‌ها: datetime (UTC، YYYY-MM-DD HH:MM:SS), open, high, low, close, volume
"""
import csv
import datetime as dt
import io
import json
import os
import time
import urllib.request
import zipfile

OUT_ZIP = "/opt/bazarbanai/app-api/candles_180d.zip"
WORK = "/tmp/candles_180d"
DAYS = 180
BINANCE_BASES = ["https://api.binance.com", "https://data-api.binance.vision",
                 "https://api1.binance.com", "https://api2.binance.com"]
UA = {"User-Agent": "BazarBan/1.0"}

BINANCE_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
YAHOO_SYMBOLS = [("GC=F", "XAUUSD")]  # طلای جهانی؛ نام فایل: XAUUSD.csv


def http_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_binance(symbol, start_ms, end_ms):
    out, cur = [], start_ms
    while cur < end_ms:
        got = None
        for base in BINANCE_BASES:
            url = ("%s/api/v3/klines?symbol=%s&interval=1h&startTime=%d&endTime=%d&limit=1000"
                   % (base, symbol, cur, end_ms))
            try:
                data = http_json(url)
                if isinstance(data, list):
                    got = data
                    break
            except Exception:
                continue
        if not got:
            break
        for k in got:
            out.append((int(k[0]), float(k[1]), float(k[2]), float(k[3]),
                        float(k[4]), float(k[5])))
        if len(got) < 1000:
            break
        cur = int(got[-1][0]) + 1
    return out


def fetch_yahoo(symbol, range_="6mo"):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s?interval=60m&range=%s"
           % (symbol, range_))
    data = http_json(url)
    res = (data.get("chart", {}).get("result") or [None])[0]
    if not res:
        return []
    ts = res.get("timestamp") or []
    q = (res.get("indicators", {}).get("quote") or [{}])[0]
    o, h, l, c, v = (q.get("open") or [], q.get("high") or [], q.get("low") or [],
                     q.get("close") or [], q.get("volume") or [])
    out = []
    for i, t in enumerate(ts):
        try:
            oo, hh, ll, cc = o[i], h[i], l[i], c[i]
            if None in (oo, hh, ll, cc):
                continue
            vol = v[i] if i < len(v) and v[i] is not None else 0.0
            out.append((int(t) * 1000, float(oo), float(hh), float(ll), float(cc), float(vol)))
        except Exception:
            continue
    return out


def clean(rows):
    rows = sorted(rows, key=lambda x: x[0])
    seen = set()
    out = []
    for ts, o, h, l, c, v in rows:
        if ts in seen:
            continue
        if None in (o, h, l, c) or c is None or c <= 0:
            continue
        seen.add(ts)
        out.append((ts, o, h, l, c, v if v is not None else 0.0))
    return out


def write_csv(path, rows):
    with io.open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["datetime", "open", "high", "low", "close", "volume"])
        for ts, o, h, l, c, v in rows:
            d = dt.datetime.utcfromtimestamp(ts / 1000).strftime("%Y-%m-%d %H:%M:%S")
            w.writerow([d, o, h, l, c, v])


def main():
    os.makedirs(WORK, exist_ok=True)
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - DAYS * 86400 * 1000
    files = []

    for sym in BINANCE_SYMBOLS:
        rows = clean(fetch_binance(sym, start_ms, end_ms))
        p = os.path.join(WORK, sym + ".csv")
        write_csv(p, rows)
        files.append((sym + ".csv", p, len(rows)))
        print("  %-9s rows=%d  (%s .. %s)" % (
            sym, len(rows),
            dt.datetime.utcfromtimestamp(rows[0][0] / 1000).strftime("%Y-%m-%d %H:%M") if rows else "-",
            dt.datetime.utcfromtimestamp(rows[-1][0] / 1000).strftime("%Y-%m-%d %H:%M") if rows else "-"))

    for ysym, name in YAHOO_SYMBOLS:
        try:
            rows = clean(fetch_yahoo(ysym))
        except Exception as e:
            print("  %-9s FAILED: %s" % (name, e))
            rows = []
        p = os.path.join(WORK, name + ".csv")
        write_csv(p, rows)
        files.append((name + ".csv", p, len(rows)))
        print("  %-9s rows=%d (Yahoo %s)" % (name, len(rows), ysym))

    if os.path.exists(OUT_ZIP):
        os.remove(OUT_ZIP)
    with zipfile.ZipFile(OUT_ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for name, p, _n in files:
            z.write(p, arcname=name)

    size = os.path.getsize(OUT_ZIP)
    print("\nZIP: %s (%d bytes, %.1f KB)" % (OUT_ZIP, size, size / 1024.0))
    for name, _p, n in files:
        print("  %-12s %d rows" % (name, n))


if __name__ == "__main__":
    main()
