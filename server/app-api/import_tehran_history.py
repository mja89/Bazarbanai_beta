#!/usr/bin/env python3
"""یکپارچه‌سازی تاریخچهٔ کندل بازار تهران (خروجی CHARTIX تیگرجو).

CSVهای پوشهٔ `tehran chart` را می‌خواند و در جدول `tehran_candle` می‌ریزد تا
نمودار و تحلیل بازار تهران به‌جای snapshotهای ۵ دقیقه‌ای (که فقط ۷ روز اخیر را
پوشش می‌دهند) از OHLC + حجم واقعی و تا سال‌ها سابقه استفاده کند.

نحوهٔ اجرا (روی سرور، با کپی دیتابیس یا مستقیم):
    python3 import_tehran_history.py /path/to/tehran chart
"""
import csv
import os
import sys
import time
import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# پوشهٔ ورودی → نام نماد داخلی پروژه (همان کلیدی که موتور استفاده می‌کند)
DIR_TO_SYMBOL = {
    "K18": "TEHRAN_geram18",
    "USD": "TEHRAN_price_dollar_rl",
    "EUR": "TEHRAN_price_eur",
    "AED": "TEHRAN_price_aed",
    "TRY": "TEHRAN_price_try",
    "Sekkeh": "TEHRAN_sekee",
}

# نام فایل → تایم‌فریم استاندارد پروژه
TF_ALIASES = [
    ("m1", "1m"), ("m5", "5m"), ("m15", "15m"),
    ("H1", "1h"), ("H4", "4h"), ("1D", "1d"), ("1W", "1w"),
]

# واحد هر بازار متفاوت است (اندازه‌گیری‌شده با مقایسهٔ ۱ روزهٔ CSV با اسنپ‌شات
# همان روز که تومان است): CSV طلا و سکه از قبل تومان‌اند، اما CSV ارزها ریال است
# و باید بر ۱۰ تقسیم شود. برای `ons` (دلار آمریکا) اصلاً استفاده نمی‌شود.
CSV_DIV_10 = {
    "TEHRAN_price_dollar_rl",
    "TEHRAN_price_eur",
    "TEHRAN_price_aed",
    "TEHRAN_price_try",
}


def detect_tf(filename):
    """تایم‌فریم را از نام فایل تشخیص می‌دهد.

    نام‌ها دو شکل دارند: `TDT_H4_CHARTIX` و `H4.csv`؛ پس پسوند `_CHARTIX`
    و پیشوند نام نماد را کنار می‌گذاریم تا فقط بخش تایم‌فریم باقی بماند.
    ترتیب مهم است: `m1` باید پیش از `m15` بررسی شود.
    """
    base = os.path.splitext(os.path.basename(filename))[0]
    if base.upper().endswith("_CHARTIX"):
        base = base[: -len("_CHARTIX")]
    parts = base.split("_")
    for part in reversed(parts):
        for marker, tf in TF_ALIASES:
            if part == marker:
                return tf
    for marker, tf in TF_ALIASES:
        if base == marker:
            return tf
    return None


def needs_toman_div10(symbol):
    """آیا CSV این نماد ریال است و باید به تومان تبدیل شود؟

    نکتهٔ مهم: TGJU برای **طلا و سکه** تومان می‌دهد ولی برای **ارزها** ریال.
    تقسیم دادن طلا/سکه هم قیمت را ۱۰ برابر کوچک می‌کرد و نمودار و سیگنال را
    خراب می‌کرد (نسبت ۱.۰۰ برای این دو در برابر ۹.۹ برای ارزها اندازه‌گیری شد).
    """
    return symbol in CSV_DIV_10


def parse_stamp(date_str, time_str):
    d = datetime.datetime.strptime(date_str.strip(), "%Y%m%d")
    t = (time_str or "000000").strip().zfill(6)
    hh, mm, ss = int(t[0:2]), int(t[2:4]), int(t[4:6])
    if hh >= 24:  # بعضی کندل‌های TGJU ساعت 24 را دارند
        hh = 23
        mm = 59
    return int((d + datetime.timedelta(hours=hh, minutes=mm, seconds=ss)).timestamp())


def parse_num(v):
    v = (v or "").strip().replace(",", "")
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        return None


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "/opt/bazarbanai/tehran-chart"
    if not os.path.isdir(src):
        print(f"پوشه پیدا نشد: {src}")
        return 1

    import db_schema
    db_schema.init_db()
    from db_helper import get_db

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tehran_candle (
            symbol TEXT NOT NULL, tf TEXT NOT NULL, ts INTEGER NOT NULL,
            open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL,
            close REAL NOT NULL, volume REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (symbol, tf, ts))
    """)

    total = 0
    for d in sorted(os.listdir(src)):
        pdir = os.path.join(src, d)
        if not os.path.isdir(pdir):
            continue
        symbol = DIR_TO_SYMBOL.get(d)
        if not symbol:
            print(f"  ! پوشهٔ ناشناخته نادیده گرفته شد: {d}")
            continue
        for fname in sorted(os.listdir(pdir)):
            if not fname.lower().endswith(".csv"):
                continue
            tf = detect_tf(fname)
            if not tf:
                print(f"  ! تایم‌فریم ناشناخته: {fname}")
                continue
            rows = []
            with open(os.path.join(pdir, fname), encoding="utf-8", errors="replace") as fh:
                for r in csv.reader(fh):
                    if len(r) < 6:
                        continue
                    if not r[0].strip().isdigit():
                        continue  # سطر سرستون
                    o, h, l, c = (parse_num(r[2]), parse_num(r[3]), parse_num(r[4]), parse_num(r[5]))
                    v = parse_num(r[6]) if len(r) > 6 else None
                    if None in (o, h, l, c) or c <= 0:
                        continue
                    try:
                        ts = parse_stamp(r[0], r[1])
                    except ValueError:
                        continue
                    if needs_toman_div10(symbol):
                        o, h, l, c = o / 10.0, h / 10.0, l / 10.0, c / 10.0
                    vol = (v or 0) / 10.0 if v is not None else 0.0
                    rows.append((symbol, tf, ts, o, h, l, c, vol))
            if not rows:
                print(f"  - {d}/{tf}: بدون سطر معتبر")
                continue
            rows.sort(key=lambda x: x[2])
            cur.executemany(
                "INSERT OR REPLACE INTO tehran_candle (symbol, tf, ts, open, high, low, close, volume)"
                " VALUES (?,?,?,?,?,?,?,?)", rows)
            span = f"{datetime.datetime.utcfromtimestamp(rows[0][2]):%Y-%m-%d} → " \
                   f"{datetime.datetime.utcfromtimestamp(rows[-1][2]):%Y-%m-%d}"
            print(f"  + {d:7} {tf:3} {len(rows):5d} کندل   {span}")
            total += len(rows)
    conn.commit()

    cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM tehran_candle")
    n, mn, mx = cur.fetchone()
    print(f"\nمجموع {total} سطر یکپارچه شد. جدول: {n} کندل "
          f"({datetime.datetime.utcfromtimestamp(mn):%Y-%m-%d} تا {datetime.datetime.utcfromtimestamp(mx):%Y-%m-%d})")
    for r in cur.execute("SELECT symbol, tf, COUNT(*) c FROM tehran_candle GROUP BY symbol, tf ORDER BY symbol, tf"):
        print("   %-24s %-4s %5d" % (r[0], r[1], r[2]))
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())