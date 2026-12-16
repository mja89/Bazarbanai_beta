import sqlite3
import time
from datetime import datetime, timezone, timedelta
from db_schema import DB_PATH

INTERVALS = {"5m": 300000, "15m": 900000, "1h": 3600000, "4h": 14400000, "1d": 86400000, "1w": 604800000, "1M": 0, "1y": 0}


def bucket(ts, tf):
    d = datetime.fromtimestamp(ts / 1000, timezone.utc)
    if tf == "1w":
        d = (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        return int(d.timestamp() * 1000)
    if tf in ("1M", "1y"):
        d = d.replace(month=1 if tf == "1y" else d.month, day=1, hour=0, minute=0, second=0, microsecond=0)
        return int(d.timestamp() * 1000)
    return ts // INTERVALS[tf] * INTERVALS[tf]


def connect():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.execute("PRAGMA busy_timeout=30000")
    c.execute("CREATE TABLE IF NOT EXISTS market_candles (market TEXT NOT NULL, symbol TEXT NOT NULL, timeframe TEXT NOT NULL, open_time INTEGER NOT NULL, open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL, volume REAL NOT NULL DEFAULT 0, PRIMARY KEY(market,symbol,timeframe,open_time))")
    c.execute("CREATE TABLE IF NOT EXISTS market_ticks (market TEXT NOT NULL, symbol TEXT NOT NULL, ts INTEGER NOT NULL, price REAL NOT NULL, PRIMARY KEY(market,symbol,ts))")
    return c


def save_candles(market, symbol, timeframe, rows):
    now = int(time.time() * 1000)
    duration = INTERVALS[timeframe]
    data = []
    for k in rows:
        ts = int(k[0])
        if ts < 100000000000:
            ts *= 1000
        ts = bucket(ts, timeframe)
        if duration and ts + duration <= now and min(float(k[1]), float(k[2]), float(k[3]), float(k[4])) > 0:
            data.append((market, symbol, timeframe, ts, *map(float, k[1:6])))
    with connect() as c:
        c.executemany("INSERT OR REPLACE INTO market_candles VALUES (?,?,?,?,?,?,?,?,?)", data)


def load_candles(market, symbol, timeframe, limit=250, before=None):
    sql = "SELECT open_time,open,high,low,close,volume FROM market_candles WHERE market=? AND symbol=? AND timeframe=?"
    params = [market, symbol, timeframe]
    if before:
        sql += " AND open_time < ?"
        params.append(int(before))
    sql += " ORDER BY open_time DESC LIMIT ?"
    params.append(int(limit))
    with connect() as c:
        rows = c.execute(sql, params).fetchall()
    return list(reversed(rows))


def save_ticks(market, values, ts=None):
    ts = int(ts or time.time() * 1000)
    rows = [(market, str(symbol), ts, float(price)) for symbol, price in values.items() if float(price) > 0]
    with connect() as c:
        c.executemany("INSERT OR IGNORE INTO market_ticks VALUES (?,?,?,?)", rows)


def aggregate_ticks(market, symbol, ts, price):
    with connect() as c:
        for tf in INTERVALS:
            start = bucket(ts, tf)
            c.execute("INSERT INTO market_candles VALUES (?,?,?,?,?,?,?,?,0) ON CONFLICT(market,symbol,timeframe,open_time) DO UPDATE SET high=max(high,excluded.high),low=min(low,excluded.low),close=excluded.close", (market, symbol, tf, start, price, price, price, price))


def rollup(market, symbol, rows):
    now = int(time.time() * 1000)
    groups = {tf: {} for tf in INTERVALS if tf != "5m"}
    for row in rows:
        ts = int(row[0])
        if ts + INTERVALS["5m"] > now:
            continue
        for tf, buckets in groups.items():
            start = bucket(ts, tf)
            buckets.setdefault(start, []).append(row)
    with connect() as c:
        for tf, buckets in groups.items():
            values = []
            for start, bars in buckets.items():
                bars.sort(key=lambda x: x[0])
                if tf in ("15m", "1h", "4h"):
                    needed = INTERVALS[tf] // INTERVALS["5m"]
                    if len(bars) != needed or bars[0][0] != start or bars[-1][0] != start + (needed - 1) * INTERVALS["5m"]:
                        continue
                else:
                    continue
                values.append((market, symbol, tf, start, bars[0][1], max(x[2] for x in bars), min(x[3] for x in bars), bars[-1][4], sum(x[5] for x in bars)))
            c.executemany("INSERT OR REPLACE INTO market_candles VALUES (?,?,?,?,?,?,?,?,?)", values)
