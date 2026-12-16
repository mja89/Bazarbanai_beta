"""LBank-only candle cache used by the isolated V2.1 shadow."""

import csv
import os
import time

from shadow_v21.simulator import TF_MS


def ensure_dir(path):
    os.makedirs(path, exist_ok=True)
    return path


def now_ms():
    return int(time.time() * 1000)


def _load(path):
    if not os.path.exists(path):
        return []
    rows = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                ts = int(r["open_time"])
                row = (ts, float(r["open"]), float(r["high"]),
                       float(r["low"]), float(r["close"]),
                       float(r.get("volume") or 0))
            except (KeyError, TypeError, ValueError):
                continue
            if min(row[1:5]) > 0:
                rows[ts] = row
    return [rows[k] for k in sorted(rows)]


def _save(path, rows):
    ensure_dir(os.path.dirname(path))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["open_time", "open", "high", "low", "close", "volume"])
        for row in rows:
            w.writerow(row)


def fetch_range(source, symbol, tf, start_ms, end_ms, cache_dir, sleep_s=0.0):
    path = os.path.join(cache_dir, "%s_%s.csv" % (symbol, tf))
    cached = [r for r in _load(path) if start_ms <= int(r[0]) <= end_ms]
    if cached and int(cached[-1][0]) >= end_ms - TF_MS[tf]:
        return cached
    rows = {}
    cursor = end_ms
    for _ in range(200):
        batch = source.fetch_klines(symbol, tf, 1000, end_time=cursor)
        if not batch:
            break
        added = 0
        for r in batch:
            ts = int(r[0])
            if start_ms <= ts <= end_ms and ts not in rows:
                rows[ts] = (ts, float(r[1]), float(r[2]), float(r[3]),
                            float(r[4]), float(r[5]) if len(r) > 5 else 0.0)
                added += 1
        oldest = min(int(r[0]) for r in batch)
        if oldest >= cursor or (added == 0 and oldest >= cursor - TF_MS[tf]):
            break
        cursor = oldest
        if cursor <= start_ms:
            break
        if sleep_s:
            time.sleep(sleep_s)
    if rows:
        _save(path, [rows[k] for k in sorted(rows)])
    return [rows[k] for k in sorted(rows)]


def fetch_recent(source, symbol, tf, limit, cache_dir):
    rows = source.fetch_klines(symbol, tf, limit)
    path = os.path.join(cache_dir, "%s_%s.csv" % (symbol, tf))
    if rows:
        _save(path, [tuple(int(x) if i == 0 else float(x) for i, x in enumerate(r))
                     for r in rows])
    return [tuple(int(x) if i == 0 else float(x) for i, x in enumerate(r))
            for r in rows]
