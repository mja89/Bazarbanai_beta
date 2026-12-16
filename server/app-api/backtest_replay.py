#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بک‌تست تاریخی استراتژی «گلدن‌میکس ۱» (یک‌باره، قابل اجرای مجدد).

پارامترهای استراتژی:
  - ورود: ریتست دقیق سقف/کف ۲۴ ساعته (بدون بافر)
  - فیلتر روند: 1H EMA 200 (خرید بالای آن، فروش زیر آن)
  - فیلتر حجم: حجم کندل شکست > ۱.۲ × میانگین ۲۰ کندل
  - حد ضرر: نقطهٔ میانی ۵۰٪ رنج ۲۴ ساعته
  - هدف ۱: ۱.۵R (خروج ۵۰٪ + انتقال استاپ به ورود)
  - هدف ۲: ۳.۰R برای ۵۰٪ باقی‌مانده
  - ابطال فرار: لمس هدف ۱ قبل از ورود ⇒ EXPIRED

قبل از درج، تمام ردیف‌های بک‌تست قبلی از جدول signal پاک می‌شوند؛ سپس
معاملات بستهٔ شبیه‌سازی جدید با resultPnl معتبر درج می‌شوند. هیچ مدلی صدا
زده نمی‌شود و سیگنال‌های لایو دست‌نخورده می‌مانند.

اجرا:  BAZARBAN_DB=/opt/bazarbanai/data/bazarban.db python3 backtest_replay.py
"""
import json
import os
import sqlite3
import sys
import time
import urllib.request

os.environ["DISABLE_FCM"] = "1"

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fcm_push  # noqa: E402

fcm_push._fcm_disabled = lambda: True
fcm_push._send_fcm_message = lambda message: (True, None)
fcm_push._tokens_for_device = lambda device_id: []
fcm_push._all_tokens = lambda: []
fcm_push.register_token = lambda *a, **k: {"success": True, "disabled": True}
fcm_push.unregister_token = lambda *a, **k: {"success": True, "disabled": True}
for _push_fn in ("send_new_signal", "send_near_entry", "send_entry_touched",
                 "send_tp_sl", "send_vip_expiry", "send_app_message", "_broadcast"):
    setattr(fcm_push, _push_fn, lambda *a, **k: None)

import server as S  # noqa: E402

try:
    from updater_market import SYMBOLS_TEHRAN as _SYM_TEHRAN
except Exception:
    _SYM_TEHRAN = []

BINANCE_BASES = getattr(S, "BINANCE_BASES", ["https://api.binance.com"])
DAY = 86400
MAX_LOOKBACK_DAYS = int(os.environ.get("BT_MAX_DAYS", "180"))
BT_LIMIT = int(os.environ.get("BT_LIMIT", "0"))
CANDLE_CAP = 20000

# ── پارامترهای استراتژی گلدن‌میکس ۱ ──
TP1_R = float(os.environ.get("BT_TP1_R", "1.5"))
TP2_R = float(os.environ.get("BT_TP2_R", "3.0"))
TREND_FILTER = "ema200"
VOLUME_FILTER = float(os.environ.get("BT_VOLUME_FILTER", "1.2"))
RETEST = "exact"
SL_MODE = "midpoint"
RUNAWAY_THRESHOLD = "target1"

BT_TAG = "بک‌تست تاریخی گلدن‌میکس ۱"
BT_DELETE_LIKE = "%تست تاریخی%"
MARKETS = [m.strip() for m in os.environ.get(
    "BT_MARKETS", "crypto_futures,forex,tehran").split(",") if m.strip()]

# هم‌راستا کردن موتور زنده با پارامترهای همین اجرا (پیش‌فرض‌ها یکی هستند)
S.GOLDEN_TP1_R = TP1_R
S.GOLDEN_TP2_R = TP2_R
S.GOLDEN_VOLUME_MULT = VOLUME_FILTER


def db():
    return sqlite3.connect(os.environ.get("BAZARBAN_DB", S.DB_PATH), timeout=30)


def earliest_ts(conn):
    cands = []
    for q in ("SELECT MIN(ts) FROM price_snapshot",
              "SELECT MIN(ts) FROM tehran_candle WHERE ts > 1600000000"):
        try:
            v = conn.execute(q).fetchone()[0]
            if v:
                cands.append(int(v))
        except Exception:
            pass
    try:
        v = conn.execute("SELECT MIN(timestamp) FROM signal").fetchone()[0]
        if v:
            cands.append(int(v) // 1000)
    except Exception:
        pass
    if not cands:
        return int(time.time()) - 30 * DAY
    return max(min(cands), int(time.time()) - MAX_LOOKBACK_DAYS * DAY)


def http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "BazarBan/1.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_binance_range(symbol, start_ms, end_ms, interval="1h"):
    out = []
    cur = start_ms
    while cur < end_ms and len(out) < CANDLE_CAP:
        got = None
        for base in BINANCE_BASES:
            url = ("%s/api/v3/klines?symbol=%s&interval=%s&startTime=%d&endTime=%d&limit=1000"
                   % (base, symbol, interval, cur, end_ms))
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
            out.append((int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])))
        if len(got) < 1000:
            break
        cur = int(got[-1][0]) + 1
    return out


def fetch_forex(symbol):
    try:
        return S.fetch_forex_klines(symbol, "1h", 2000)
    except Exception as e:
        print("  forex data fail %s: %s" % (symbol, e))
        return []


def fetch_tehran(symbol):
    out = []
    try:
        conn = db()
        rows = conn.execute(
            "SELECT ts, open, high, low, close, volume FROM tehran_candle "
            "WHERE symbol=? AND tf='1h' ORDER BY ts", (symbol,)).fetchall()
        conn.close()
        for ts, o, h, l, c, v in rows:
            ms = int(ts) * 1000 if ts < 1e12 else int(ts)
            out.append((ms, float(o), float(h), float(l), float(c), float(v or 0)))
    except Exception as e:
        print("  tehran data fail %s: %s" % (symbol, e))
    return out


def _mk(status, r, closed_at, closed_price, last_index, tp1_at=0, entry_at=0):
    return {"status": status, "r": round(r, 3), "closed_at": closed_at,
            "closed_price": closed_price, "_last_index": last_index,
            "tp1_at": int(tp1_at or 0), "entry_at": int(entry_at or 0)}


def _walk(candles, i, side, entry, sl, tp1, tp2, risk):
    """تسویهٔ سخت‌گیرانه: فرار پیش از ورود=۰، لمس هم‌زمان TP/SL=استاپ، ۵۰٪ در TP1."""
    buy = side == "BUY"
    filled = False
    filled_at = 0
    tp1_done = False
    tp1_at = 0
    be_sl = entry
    j = i + 1
    n = len(candles)
    while j < n:
        ts, o, h, l, c, _v = candles[j]
        if not filled:
            if buy:
                if h >= tp1:
                    return _mk("EXPIRED", 0.0, ts, None, j)
                if l <= entry:
                    filled = True
                    filled_at = ts
                else:
                    j += 1
                    continue
            else:
                if l <= tp1:
                    return _mk("EXPIRED", 0.0, ts, None, j)
                if h >= entry:
                    filled = True
                    filled_at = ts
                else:
                    j += 1
                    continue
        if filled and filled_at == candles[-1][0]:
            # ورود روی آخرین کندل داده: هیچ کندل بعدی برای ارزیابی TP/SL نیست،
            # پس معامله باز است و نباید با برچسب «پایان مهلت» بسته ثبت شود.
            return _mk("OPEN_AT_END", 0.0, candles[-1][0], candles[-1][4], n - 1,
                       entry_at=filled_at)
        if buy:
            hit_tp1 = h >= tp1
            hit_tp2 = h >= tp2
            hit_sl = l <= sl
            hit_be = l <= be_sl
        else:
            hit_tp1 = l <= tp1
            hit_tp2 = l <= tp2
            hit_sl = h >= sl
            hit_be = h >= be_sl
        if not tp1_done:
            if hit_sl:
                return _mk("SL_HIT", -1.0, ts, sl, j, entry_at=filled_at)
            if hit_tp1:
                tp1_done = True
                tp1_at = ts
                sl = be_sl
                if hit_tp2:
                    r = 0.5 * TP1_R + 0.5 * TP2_R
                    return _mk("TP2_HIT", r, ts, tp2, j, tp1_at=tp1_at, entry_at=filled_at)
        else:
            if hit_be:
                r = 0.5 * TP1_R
                return _mk("BREAK_EVEN", r, ts, be_sl, j, tp1_at=tp1_at, entry_at=filled_at)
            if hit_tp2:
                r = 0.5 * TP1_R + 0.5 * TP2_R
                return _mk("TP2_HIT", r, ts, tp2, j, tp1_at=tp1_at, entry_at=filled_at)
        j += 1
    if not filled:
        return _mk("EXPIRED", 0.0, candles[-1][0], None, n - 1)
    last = candles[-1]
    xr = ((last[4] - entry) if buy else (entry - last[4])) / risk
    if tp1_done:
        return _mk("TP1_HIT", 0.5 * TP1_R + 0.5 * xr, last[0], last[4], n - 1,
                   tp1_at=tp1_at, entry_at=filled_at)
    return _mk("OPEN_AT_END", xr, last[0], last[4], n - 1, entry_at=filled_at)


def _leverage(market, sig, window):
    try:
        atr_v = S.last_valid(S.atr(window, 14))
        prof = S._crypto_profile(market, atr_v, sig["entry_price"], sig["entry_price"],
                                 sig["target1"], sig["target2"], int(time.time() * 1000))
        return prof.get("leverage") or 1
    except Exception:
        return 1


def simulate(candles, market, symbol, name_fa, tf="1h"):
    trades = []
    n = len(candles)
    if n < 30:
        return trades
    i = 24
    while i < n - 1:
        window = candles[:i + 1]
        try:
            sig = S.analyze([k[4] for k in window], market, symbol, name_fa,
                            candles=window, timeframe=tf)
        except Exception:
            sig = None
        if not sig:
            i += 1
            continue
        entry = sig["entry_price"]
        sl = sig["stop_loss"]
        tp1 = sig["target1"]
        tp2 = sig["target2"]
        risk = abs(entry - sl)
        if risk <= 0:
            i += 1
            continue
        tr = _walk(candles, i, sig["type"], entry, sl, tp1, tp2, risk)
        tr.update({"market": market, "symbol": sig["symbol"], "name_fa": name_fa,
                   "type": sig["type"], "entry": entry, "stop_loss": sl, "target1": tp1,
                   "target2": tp2, "risk": risk, "timestamp": candles[i][0],
                   "timeframe": tf, "filters": list(sig.get("filters") or []),
                   "leverage": _leverage(market, sig, window)})
        trades.append(tr)
        i = max(i + 1, tr["_last_index"] + 1)
    return trades


def finalize(t):
    """درصد سود/زیان با قانون ۵۰٪ در هدف ۱ (میانگین دو قیمت خروج نسبت به ورود)."""
    st = t["status"]
    lev = t.get("leverage", 1)
    buy = t["type"] == "BUY"
    entry = t["entry"]
    tp1 = t["target1"]
    if st in ("EXPIRED", "OPEN_AT_END") or entry <= 0:
        return 0.0
    if st == "SL_HIT":
        raw = (entry - t["stop_loss"]) / entry if buy else (t["stop_loss"] - entry) / entry
        return round(-abs(raw) * 100.0 * lev, 2)
    if st == "MARKET_CLOSE":
        x = t.get("closed_price") or entry
        raw = (x - entry) / entry if buy else (entry - x) / entry
        return round(raw * 100.0 * lev, 2)
    x = t.get("closed_price") or entry
    t1 = ((tp1 - entry) if buy else (entry - tp1)) / entry
    xr = ((x - entry) if buy else (entry - x)) / entry
    return round(((t1 + xr) / 2.0) * 100.0 * lev, 2)


def clean_old_backtests(conn):
    cur = conn.execute("DELETE FROM signal WHERE filtersJson LIKE ?", (BT_DELETE_LIKE,))
    return cur.rowcount or 0


def insert_trades(conn, trades):
    ins = 0
    for t in trades:
        if t["status"] == "OPEN_AT_END":
            continue
        ts = int(t["timestamp"])
        cid = S._canonical_signal_id(t["market"], t["symbol"], t["type"], ts)
        filters = list(t.get("filters") or [])
        if BT_TAG not in filters:
            filters.append(BT_TAG)
        p1 = abs((t["target1"] - t["entry"]) / t["entry"] * 100.0) if t["entry"] else 0
        p2 = abs((t["target2"] - t["entry"]) / t["entry"] * 100.0) if t["entry"] else 0
        lev = t.get("leverage", 1)
        expired = t["status"] == "EXPIRED"
        activated = 0 if expired else int(t.get("entry_at") or ts)
        closed_price = 0 if expired else (t.get("closed_price") or t["entry"])
        closed_at = int(t.get("closed_at") or 0)
        if closed_at <= 0:
            closed_at = ts
        tp1_at = int(t.get("tp1_at") or 0) if t["status"] in (
            "TP1_HIT", "TP2_HIT", "BREAK_EVEN") else 0
        cur = conn.execute(
            "INSERT OR IGNORE INTO signal "
            "(id, signalId, symbol, nameFa, type, entryPrice, stopLoss, target1, target2, "
            "filtersJson, confidence, timestamp, expiresAt, marketType, leverage, "
            "profitTarget1, profitTarget2, profitTarget1Lev, profitTarget2Lev, isVip, issuedCount, "
            "status, market, activatedAt, emergencyAt, tp1HitAt, closedAt, closedPrice, "
            "resultPnl, resultPips, timeframe, marketPrice, sizePct) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, cid, t["symbol"], t.get("name_fa", ""), t["type"], t["entry"], t["stop_loss"],
             t["target1"], t["target2"], json.dumps(filters, ensure_ascii=False),
             70, ts, ts + S.SIGNAL_ENTRY_WINDOW_MS,
             ("futures" if t["market"] == "crypto_futures" else t["market"]), lev,
             round(p1, 2), round(p2, 2), round(p1 * lev, 2), round(p2 * lev, 2), 0, 1,
             t["status"], t["market"], activated, 0, tp1_at, closed_at, closed_price,
             t["resultPnl"], None, t.get("timeframe") or "1h", closed_price, 5.0),
        )
        if cur.rowcount:
            ins += 1
    return ins


def _stats(trades):
    total = len(trades)
    runaway = sum(1 for t in trades if t["status"] == "EXPIRED")
    open_end = sum(1 for t in trades if t["status"] == "OPEN_AT_END")
    judged = [t for t in trades if t["status"] not in ("EXPIRED", "OPEN_AT_END")]
    wins = sum(1 for t in judged if t["r"] > 0)
    gw = sum(t["r"] for t in judged if t["r"] > 0)
    gl = sum(-t["r"] for t in judged if t["r"] < 0)
    pf = (gw / gl) if gl > 0 else (gw if gw else 0.0)
    wr = (wins * 100.0 / len(judged)) if judged else 0.0
    total_r = sum(t["r"] for t in judged)
    avg_r = (total_r / len(judged)) if judged else 0.0
    by_status = {}
    for t in trades:
        by_status[t["status"]] = by_status.get(t["status"], 0) + 1
    return {
        "total": total, "runaway": runaway, "open_end": open_end,
        "judged": len(judged),
        "wins": wins, "win_rate": wr, "pf": pf, "total_r": total_r,
        "avg_r": avg_r, "by_status": by_status,
    }


def print_report(all_trades, start, end):
    print("\n" + "=" * 78)
    print("گزارش بک‌تست گلدن‌میکس ۱")
    print("=" * 78)
    print("پارامترها: TP1=%.1fR | TP2=%.1fR | روند=%s | حجم>%.1f×SMA20 | ریتست=%s | SL=%s | ابطال=%s"
          % (TP1_R, TP2_R, TREND_FILTER, VOLUME_FILTER, RETEST, SL_MODE, RUNAWAY_THRESHOLD))
    print("بازه: %s تا %s" % (time.strftime("%Y-%m-%d %H:%M", time.gmtime(start)),
                              time.strftime("%Y-%m-%d %H:%M", time.gmtime(end))))
    by = {}
    for t in all_trades:
        by.setdefault(t["market"], []).append(t)
    grand = []
    for m, ts in sorted(by.items()):
        st = _stats(ts)
        grand.extend(ts)
        print("- %-14s کل=%4d | فراری=%4d | باز‌پایان=%3d | بسته=%4d | برد=%5.1f%% | PF=%.2f | "
              "مجموع R=%8.1f | میانگین R=%+.2f"
              % (m, st["total"], st["runaway"], st["open_end"], st["judged"], st["win_rate"],
                 st["pf"], st["total_r"], st["avg_r"]))
        print("    وضعیت‌ها: %s" % ", ".join(
            "%s=%d" % (k, v) for k, v in sorted(st["by_status"].items())))
    if len(by) > 1:
        st = _stats(grand)
        print("-" * 78)
        print("- %-14s کل=%4d | فراری=%4d | باز‌پایان=%3d | بسته=%4d | برد=%5.1f%% | PF=%.2f | "
              "مجموع R=%8.1f | میانگین R=%+.2f"
              % ("جمع", st["total"], st["runaway"], st["open_end"], st["judged"], st["win_rate"],
                 st["pf"], st["total_r"], st["avg_r"]))
        print("    وضعیت‌ها: %s" % ", ".join(
            "%s=%d" % (k, v) for k, v in sorted(st["by_status"].items())))
    print("=" * 78)


def main():
    start = earliest_ts(db())
    end = int(time.time())
    start_ms, end_ms = start * 1000, end * 1000
    print("شروع بک‌تست گلدن‌میکس ۱: از %s تا %s"
          % (time.strftime("%Y-%m-%d %H:%M", time.gmtime(start)),
             time.strftime("%Y-%m-%d %H:%M", time.gmtime(end))))
    all_trades = []

    if "crypto_futures" in MARKETS:
        coins = [(s, n) for s, n in S.COINS if s in S.SIGNAL_ALLOWED_SYMBOLS]
        if BT_LIMIT:
            coins = coins[:BT_LIMIT]
        for sym, name_fa in coins:
            c = fetch_binance_range(sym, start_ms, end_ms, "1h")
            if c:
                all_trades += simulate(c, "crypto_futures", sym, name_fa)
                print("  crypto %-8s candles=%d" % (sym, len(c)))

    if "forex" in MARKETS:
        for pair, name_fa in S.FOREX_PAIRS:
            c = fetch_forex(pair)
            if c:
                c = [x for x in c if x[0] >= start_ms]
                all_trades += simulate(c, "forex", pair, name_fa)
                print("  forex  %-8s candles=%d" % (pair, len(c)))

    if "tehran" in MARKETS:
        for tgju, name_fa in _SYM_TEHRAN:
            inner = "TEHRAN_" + tgju
            c = fetch_tehran(inner)
            if c:
                c = [x for x in c if x[0] >= start_ms]
                all_trades += simulate(c, "tehran", S.tehran_display_symbol(inner), name_fa)
                print("  tehran %-20s candles=%d" % (tgju, len(c)))

    for t in all_trades:
        t["resultPnl"] = finalize(t)

    conn = db()
    removed = clean_old_backtests(conn)
    print("\nپاک‌سازی بک‌تست قبلی: %d ردیف حذف شد" % removed)
    ins = insert_trades(conn, all_trades)
    conn.commit()
    conn.close()
    open_end = sum(1 for t in all_trades if t["status"] == "OPEN_AT_END")
    print("درج شد: %d سابقهٔ بسته با resultPnl معتبر (باز در پایان بازه و درج‌نشده: %d)"
          % (ins, open_end))
    print_report(all_trades, start, end)


if __name__ == "__main__":
    main()
