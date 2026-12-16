#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""گزارش سلامت و کیفیت موتور سیگنال و دروازهٔ ریسک.

فقط می‌خواند و یک فایل JSON می‌نویسد؛ هیچ تغییری در سیگنال‌ها نمی‌دهد.
معیارها:
  - نرخ پر شدن ورود (fill rate) و تأخیر فعال‌سازی
  - نرخ برد/باخت، انتظار ریاضی بر حسب R (ریسک اولیه از ژورنال)
  - نرخ انقضا
  - هیستوگرام ردِ دروازه بر اساس شمارهٔ بند
  - سلامت مدل‌ها (model_usage) و ریسک همبستگی موقعیت‌های باز

اجرا:  python3 engine_report.py [--days 7]
"""
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone

DB_PATH = os.environ.get("BAZARBAN_DB", "/opt/bazarbanai/data/bazarban.db")
OUT_PATH = os.environ.get("BAZARBAN_ENGINE_REPORT", "/opt/bazarbanai/data/engine_report.json")
TEHRAN = timezone(timedelta(hours=3, minutes=30))
WIN = {"TP1_HIT", "TP2_HIT"}
LOSS = {"SL_HIT"}
FLAT = {"BREAK_EVEN", "MARKET_CLOSE"}
CLOSED = WIN | LOSS | FLAT
BUCKETS = ("crypto_spot", "crypto_futures", "forex", "tehran")
RULE_FA = {
    1: "خلاف روند تایم بالاتر", 2: "ADX زیر ۲۰", 3: "RSI اشباع",
    4: "حدضرر کمتر از ۱.۰ ATR", 5: "فاصلهٔ ورود بیش از ۰.۳ ATR",
    6: "استاپ پشت‌سرهم/نرخ برد کم", 7: "ساختار/سطح مخالف",
    8: "استیبل‌کوین/نوسان بی‌معنا",
    9: "رد کیفی مدل/مدل در دسترس نبود",
}


def db():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000")
    return c


def pct(a, b):
    return round(a * 100.0 / b, 1) if b else 0.0


def r_multiple(entry, sl, closed, side):
    try:
        entry, sl, closed = float(entry or 0), float(sl or 0), float(closed or 0)
        risk = abs(entry - sl)
        if risk <= 0 or closed <= 0:
            return None
        sign = 1 if str(side).upper() == "BUY" else -1
        return round((closed - entry) * sign / risk, 2)
    except (TypeError, ValueError):
        return None


def bucket_stats(conn, market, since_s):
    sigs = [dict(r) for r in conn.execute(
        "SELECT * FROM signal WHERE market=? AND timestamp>=?", (market, since_s * 1000))]
    issued = len(sigs)
    activated = [s for s in sigs if (s.get("activatedAt") or 0) > 0
                 or (s.get("status") or "") in CLOSED or s.get("status") == "ACTIVE"]
    expired = [s for s in sigs if s.get("status") == "EXPIRED"]
    wins = [s for s in sigs if s.get("status") in WIN]
    losses = [s for s in sigs if s.get("status") in LOSS]
    flats = [s for s in sigs if s.get("status") in FLAT]
    delays = [(s["activatedAt"] - s["timestamp"]) / 60000.0 for s in activated
              if s.get("activatedAt") and s.get("timestamp")]
    judged = len(wins) + len(losses)
    rs = []
    journal = {r["signal_id"]: dict(r) for r in conn.execute(
        "SELECT * FROM analysis_journal WHERE market=? AND created_at>=?", (market, since_s))}
    for s in sigs:
        j = journal.get(s.get("id"))
        if not j:
            continue
        r = r_multiple(j.get("entry"), j.get("stop_loss"), j.get("closed_price"), j.get("sig_type"))
        if r is not None:
            rs.append(r)
    pnls = [float(j["pnl"]) for j in journal.values()
            if j.get("pnl") is not None and (j.get("status") or "") in CLOSED]
    return {
        "issued": issued,
        "activated": len(activated),
        "fill_rate": pct(len(activated), issued),
        "expired": len(expired),
        "expiry_rate": pct(len(expired), issued),
        "wins": len(wins),
        "losses": len(losses),
        "flats": len(flats),
        "win_rate": pct(len(wins), judged),
        "avg_r": round(sum(rs) / len(rs), 2) if rs else None,
        "expectancy_r": round(sum(rs) / len(rs), 2) if rs else None,
        "avg_pnl": round(sum(pnls) / len(pnls), 2) if pnls else None,
        "median_activation_min": round(sorted(delays)[len(delays) // 2], 1) if delays else None,
        "open": sum(1 for s in sigs if s.get("status") in ("ACTIVE", "PENDING")),
    }


def gate_stats(conn, since_s):
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM signal_gate_log WHERE ts>=?", (since_s,))]
    total = len(rows)
    approves = [r for r in rows if (r.get("action") or "").upper() in ("BUY", "SELL")]
    rules = {}
    for r in rows:
        if (r.get("action") or "").upper() in ("BUY", "SELL"):
            continue
        k = r.get("failed_rule")
        k = int(k) if str(k).isdigit() else 0
        rules[k] = rules.get(k, 0) + 1
    models = {}
    for r in rows:
        m = r.get("model") or "—"
        models[m] = models.get(m, 0) + 1
    return {
        "decisions": total,
        "approves": len(approves),
        "holds": total - len(approves),
        "approve_rate": pct(len(approves), total),
        "holds_by_rule": {str(k): {"count": v, "label": RULE_FA.get(k, "نامشخص")}
                          for k, v in sorted(rules.items(), key=lambda x: -x[1])},
        "by_model": models,
    }


def model_health(conn, since_s):
    rows = [dict(r) for r in conn.execute(
        "SELECT model, ok, seconds FROM model_usage WHERE ts>=?", (since_s,))]
    out = {}
    for r in rows:
        m = r.get("model") or "—"
        d = out.setdefault(m, {"calls": 0, "ok": 0, "fail": 0, "seconds": []})
        d["calls"] += 1
        d["ok" if r.get("ok") else "fail"] += 1
        if r.get("seconds"):
            d["seconds"].append(float(r["seconds"]))
    for d in out.values():
        secs = d.pop("seconds")
        d["avg_seconds"] = round(sum(secs) / len(secs), 2) if secs else None
    return out


def exposure(conn):
    rows = [dict(r) for r in conn.execute(
        "SELECT market, type, COUNT(*) n FROM signal WHERE status IN ('ACTIVE','PENDING') "
        "GROUP BY market, type")]
    by_bucket = {}
    for r in rows:
        by_bucket.setdefault(r["market"], {})[r["type"]] = r["n"]
    return by_bucket


def main():
    days = 7
    if "--days" in sys.argv:
        try:
            days = max(1, int(sys.argv[sys.argv.index("--days") + 1]))
        except Exception:
            pass
    since_s = int(time.time()) - days * 86400
    conn = db()
    try:
        buckets = {m: bucket_stats(conn, m, since_s) for m in BUCKETS}
        try:
            gate = gate_stats(conn, since_s)
        except sqlite3.OperationalError:
            gate = {"decisions": 0, "approves": 0, "holds": 0, "approve_rate": 0,
                    "holds_by_rule": {}, "by_model": {}}
        health = model_health(conn, since_s * 1)
        expo = exposure(conn)
        last_sig = conn.execute("SELECT MAX(timestamp) t FROM signal").fetchone()["t"] or 0
    finally:
        conn.close()

    now = int(time.time())
    alerts = []
    if last_sig and now - last_sig / 1000.0 > 36 * 3600:
        alerts.append({"code": "stale_engine", "level": "warn",
                       "text": "بیش از ۳۶ ساعت هیچ سیگنالی صادر نشده"})
    for m, st in buckets.items():
        if st["issued"] >= 5 and st["expiry_rate"] >= 50:
            alerts.append({"code": "high_expiry", "level": "warn", "market": m,
                           "text": f"{m}: {st['expiry_rate']}٪ منقضی"})
        if st["wins"] + st["losses"] >= 5 and st["win_rate"] < 35:
            alerts.append({"code": "low_win_rate", "level": "warn", "market": m,
                           "text": f"{m}: نرخ برد {st['win_rate']}٪"})
        for side, n in (expo.get(m) or {}).items():
            if n > 3:
                alerts.append({"code": "correlation", "level": "warn", "market": m,
                               "text": f"{m}: {n} موقعیت باز هم‌جهت ({side})"})
    if health and all(v.get("ok", 0) == 0 for v in health.values()):
        alerts.append({"code": "model_down", "level": "crit",
                       "text": "هیچ فراخوانی موفقی از مدل‌ها ثبت نشده"})

    report = {
        "generated_at": datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M:%S"),
        "window_days": days,
        "buckets": buckets,
        "gate": gate,
        "model_health": health,
        "open_exposure": expo,
        "alerts": alerts,
    }
    tmp = OUT_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT_PATH)

    print(f"[engine-report] {report['generated_at']} | {days} روز")
    for m, st in buckets.items():
        print(f"  {m}: صادر {st['issued']} | پر شدن {st['fill_rate']}٪ | برد {st['win_rate']}٪ "
              f"| R میانگین {st['avg_r']} | انقضا {st['expiry_rate']}٪")
    print(f"  دروازه: {gate['decisions']} تصمیم | تأیید {gate['approve_rate']}٪ | "
          f"ردها {gate['holds_by_rule']}")
    for a in alerts:
        print(f"  ALERT[{a['level']}] {a['text']}")
    print(f"  → {OUT_PATH}")


if __name__ == "__main__":
    main()
