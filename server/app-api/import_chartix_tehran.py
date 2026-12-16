#!/usr/bin/env python3
import argparse
import calendar
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone

DB_PATH = os.environ.get("BAZARBAN_DB") or "/opt/bazarbanai/data/bazarban.db"
TF_MAP = {"m15": "15m", "h1": "1h", "h4": "4h", "1d": "1d", "1w": "1w"}
SYMBOL_KEYS = {
    "gold18": "geram18",
    "gold24": "geram24",
    "gold18mesghal": "mesghal",
    "abshodehazer": "abshodehazer",
    "sekkejadidemami": "sekee",
    "sekkeqadim": "sekeb",
    "sekkeqadimemami": "sekeb",
    "sekkeqadidemami": "sekeb",
    "nim-sekke": "nim",
    "rob-sekke": "rob",
    "sekke-1-grami": "gerami",
    "tdt": "price_dollar_rl",
    "eurirr": "price_eur",
    "gbpirr": "price_gbp",
    "derham": "price_aed",
    "tryirr": "price_try",
    "usdtirt": "price_tether",
}
DATE_SUFFIX = re.compile(r"_\d{4}_\d{2}_\d{2}_\d{4}$")
TF_RE = re.compile(r"_(m15|h1|h4|1d|1w)_chartix$", re.I)
TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--csv-dir", default="Chart Data/extracted")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--batch", type=int, default=1000)
    return p.parse_args()


def file_parts(path):
    name = os.path.splitext(os.path.basename(path))[0]
    lower = name.lower()
    m = TF_RE.search(lower)
    if not m:
        return None, None
    tf = TF_MAP.get(m.group(1))
    base = re.sub(r"_chartix$", "", name, flags=re.I)
    base = re.sub(r"_(m15|h1|h4|1d|1w)$", "", base, flags=re.I)
    prefix = DATE_SUFFIX.sub("", base)
    return prefix, tf


def read_rows(path):
    out = []
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            sep = "\t" if "\t" in line else ","
            parts = [p.strip().strip("<>").strip() for p in line.split(sep)]
            if not parts:
                continue
            head = parts[0].upper()
            if head.startswith("DTYYYYMMDD") or head == "DATE":
                continue
            if len(parts) < 7:
                continue
            try:
                stamp = datetime.strptime(parts[0] + parts[1].strip().zfill(6), "%Y%m%d%H%M%S")
                vals = [float(x) for x in parts[2:7]]
            except (ValueError, TypeError):
                continue
            ts = calendar.timegm(stamp.timetuple())
            out.append((ts, vals[0], vals[1], vals[2], vals[3], vals[4]))
    return out


def fmt_date(ts):
    return datetime.fromtimestamp(ts, TEHRAN_TZ).strftime("%Y-%m-%d %H:%M")


def scan(csv_dir, live):
    items = []
    for root, _, files in os.walk(csv_dir):
        for fn in sorted(files):
            if not fn.lower().endswith(".csv"):
                continue
            path = os.path.join(root, fn)
            prefix, tf = file_parts(path)
            if not tf:
                items.append({"path": path, "status": "رد: تایمفریم نامشخص", "file": fn, "key": "-", "tf": "-", "rows": 0, "ratio": 0.0, "factor": 0.0, "data": []})
                continue
            key = SYMBOL_KEYS.get(prefix.lower())
            if not key:
                items.append({"path": path, "status": "رد: نگاشت نماد نامشخص", "file": prefix, "key": "-", "tf": tf, "rows": 0, "ratio": 0.0, "factor": 0.0, "data": []})
                continue
            price = live.get(key)
            if not price or price <= 0:
                items.append({"path": path, "status": f"رد: کلید {key} در iran_market نیست", "file": prefix, "key": key, "tf": tf, "rows": 0, "ratio": 0.0, "factor": 0.0, "data": []})
                continue
            rows = read_rows(path)
            if not rows:
                items.append({"path": path, "status": "رد: ردیف معتبر نیست", "file": prefix, "key": key, "tf": tf, "rows": 0, "ratio": 0.0, "factor": 0.0, "data": []})
                continue
            last_close = max(rows, key=lambda r: r[0])[4]
            ratio = last_close / price
            if 0.7 <= ratio <= 1.4:
                factor = 1.0
            elif 7.0 <= ratio <= 14.0:
                factor = 0.1
            else:
                items.append({"path": path, "status": f"رد: نسبت قیمت {ratio:.3f} خارج از محدوده", "file": prefix, "key": key, "tf": tf, "rows": len(rows), "ratio": ratio, "factor": 0.0, "data": []})
                continue
            data = [(ts, o * factor, h * factor, l * factor, c * factor, v) for ts, o, h, l, c, v in rows]
            items.append({
                "path": path,
                "status": "آماده",
                "file": prefix,
                "key": key,
                "tf": tf,
                "rows": len(data),
                "ratio": ratio,
                "factor": factor,
                "start": fmt_date(data[0][0]),
                "end": fmt_date(data[-1][0]),
                "data": data,
            })
    return sorted(items, key=lambda x: (x["key"], x["tf"]))


def print_table(items):
    print("نماد       کلید                  TF    ردیف  شروع              پایان             نسبت    ضریب  وضعیت")
    for it in items:
        print(f"{it['file'][:10]:10}  {it['key'][:20]:20}  {it['tf']:4}  {it['rows']:5}  {it.get('start','-')[:16]:16}  {it.get('end','-')[:16]:16}  {it['ratio']:6.3f}  {it['factor']:5.2f}  {it['status']}")


def main():
    args = parse_args()
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA busy_timeout=30000")
    live = {str(r[0]): float(r[1]) for r in conn.execute("SELECT id,price FROM iran_market") if r[1]}
    items = scan(args.csv_dir, live)
    print_table(items)
    ready = [it for it in items if it["status"] == "آماده"]
    print(f"خلاصه: {len(items)} فایل، {len(ready)} آماده، {len(items) - len(ready)} رد")
    if args.dry_run:
        conn.close()
        return
    sql = "INSERT OR IGNORE INTO tehran_candle (symbol,tf,ts,open,high,low,close,volume) VALUES (?,?,?,?,?,?,?,?)"
    total = 0
    for it in ready:
        symbol = "TEHRAN_" + it["key"]
        before = conn.total_changes
        for i in range(0, len(it["data"]), max(1, args.batch)):
            batch = [(symbol, it["tf"], ts, o, h, l, c, v) for ts, o, h, l, c, v in it["data"][i:i + max(1, args.batch)]]
            with conn:
                conn.executemany(sql, batch)
        inserted = conn.total_changes - before
        total += inserted
        print(f"درج {symbol} {it['tf']}: {inserted}new / {it['rows'] - inserted}exist")
    conn.close()
    print(f"جمع ردیفهای جدید: {total}")


if __name__ == "__main__":
    main()
