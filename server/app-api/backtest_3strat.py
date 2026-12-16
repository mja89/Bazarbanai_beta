#!/usr/bin/env python3
import json, os, sys, time, sqlite3, datetime
sys.path.insert(0, "/opt/bazarbanai/app-api")
import server as S

DB = os.environ.get("BAZARBAN_DB", "/opt/bazarbanai/data/bazarban.db")
MIDNIGHT_YESTERDAY = int(datetime.datetime(2026, 11, 8, tzinfo=datetime.timezone.utc).timestamp() * 1000)

TIMEFRAMES = ["15m", "1h", "4h"]
CKPT = "/tmp/bt3_{}.json"
GOLDEN_MAX_SL_PCT = S.GOLDEN_MAX_SL_PCT

def db():
    return sqlite3.connect(DB, timeout=30)

def walk(candles, i, side, entry, sl, tp1, tp2, risk):
    buy = side == "BUY"
    filled = False; filled_at = 0; tp1_done = False; tp1_at = 0; be_sl = entry
    j = i + 1; n = len(candles)
    while j < n:
        ts, o, h, l, c, _v = candles[j]
        if not filled:
            if buy:
                if h >= tp1: return "EXPIRED", 0.0, ts, None, j, tp1_at, filled_at
                if l <= entry: filled = True; filled_at = ts
                else: j += 1; continue
            else:
                if l <= tp1: return "EXPIRED", 0.0, ts, None, j, tp1_at, filled_at
                if h >= entry: filled = True; filled_at = ts
                else: j += 1; continue
        if filled and filled_at == candles[-1][0]:
            return "OPEN_AT_END", 0.0, candles[-1][0], candles[-1][4], n - 1, tp1_at, filled_at
        if buy: hit_tp1=h>=tp1; hit_tp2=h>=tp2; hit_sl=l<=sl; hit_be=l<=be_sl
        else: hit_tp1=l<=tp1; hit_tp2=l<=tp2; hit_sl=h>=sl; hit_be=h>=be_sl
        if not tp1_done:
            if hit_sl: return "SL_HIT", -1.0, ts, sl, j, tp1_at, filled_at
            if hit_tp1:
                tp1_done=True; tp1_at=ts; sl=be_sl
                if hit_tp2: return "TP2_HIT", 0.5*S.GOLDEN_TP1_R+0.5*S.GOLDEN_TP2_R, ts, tp2, j, tp1_at, filled_at
        else:
            if hit_be: return "BREAK_EVEN", 0.5*S.GOLDEN_TP1_R, ts, be_sl, j, tp1_at, filled_at
            if hit_tp2: return "TP2_HIT", 0.5*S.GOLDEN_TP1_R+0.5*S.GOLDEN_TP2_R, ts, tp2, j, tp1_at, filled_at
        j += 1
    if not filled: return "EXPIRED", 0.0, candles[-1][0], None, n-1, tp1_at, filled_at
    last = candles[-1]
    xr = ((last[4]-entry) if buy else (entry-last[4])) / risk
    if tp1_done: return "TP1_HIT", 0.5*S.GOLDEN_TP1_R+0.5*xr, last[0], last[4], n-1, tp1_at, filled_at
    return "OPEN_AT_END", xr, last[0], last[4], n-1, tp1_at, filled_at

def finalize(status, entry, tp1, closed_price, lev, buy):
    if status in ("EXPIRED","OPEN_AT_END") or entry<=0: return 0.0
    if status=="SL_HIT":
        raw=(entry-closed_price)/entry if buy else (closed_price-entry)/entry
        return round(-abs(raw)*100.0*lev,2)
    if status=="MARKET_CLOSE":
        x=closed_price or entry
        raw=(x-entry)/entry if buy else (entry-x)/entry
        return round(raw*100.0*lev,2)
    x=closed_price or entry
    t1=((tp1-entry) if buy else (entry-tp1))/entry
    xr=((x-entry) if buy else (entry-x))/entry
    return round(((t1+xr)/2.0)*100.0*lev,2)

def get_candles(market, symbol, tf):
    conn = db()
    if market=="tehran":
        rows = conn.execute("SELECT ts, open, high, low, close, volume FROM tehran_candle WHERE symbol=? AND tf=? ORDER BY ts ASC",(symbol,tf)).fetchall()
        conn.close()
        return [(int(ts)*1000,float(o),float(h),float(l),float(c),float(v or 0)) for ts,o,h,l,c,v in rows]
    else:
        rows = conn.execute("SELECT open_time, open, high, low, close, volume FROM market_candles WHERE market=? AND symbol=? AND timeframe=? ORDER BY open_time ASC",(market,symbol,tf)).fetchall()
        conn.close()
        return [(int(ts),float(o),float(h),float(l),float(c),float(v or 0)) for ts,o,h,l,c,v in rows]

def in_kill_zone(ts_ms):
    t = time.gmtime(ts_ms / 1000.0)
    minute = t.tm_hour * 60 + t.tm_min
    return 0 <= minute < 270  # 00:00-04:30 UTC

def run_backtest(market, symbol, name_fa, tf, candles, tf_map):
    trades = []
    n = len(candles)
    STEP = 5
    i = 210
    # Dedup state: track last signal per symbol
    last_signal_ts = 0
    last_signal_side = None
    active_until = 0  # timestamp until which symbol is "active"
    positions = []  # (side, entry_ts) for portfolio limit
    while i < n - 1:
        now_ms = candles[i][0]
        window = candles[:i+1]
        # Kill zone check
        if in_kill_zone(now_ms):
            i += STEP; continue
        # Dedup: if symbol has active signal, skip
        if now_ms < active_until:
            i += STEP; continue
        # Portfolio limit: max 2 same-side
        same_side_count = sum(1 for p in positions if p[0] == "BUY" and now_ms < p[1])
        # We'll check after getting signal type
        # Run all 3 engines on this specific timeframe, pick best
        try:
            c = tf_map.get(tf, {}).get(symbol) if isinstance(tf_map.get(tf), dict) else tf_map.get(tf)
            if not c or len(c) < 60:
                base = None
            else:
                candidates = []
                for en, efn in [("breakout_retest", S._engine_breakout_retest), ("volume_absorption", S._engine_volume_absorption), ("squeeze_order_block", S._engine_squeeze_order_block)]:
                    try:
                        sig = efn(c, market if market != "crypto_futures" else "crypto", tf, symbol, name_fa)
                        if sig:
                            sig["_engine"] = en
                            candidates.append(sig)
                    except Exception:
                        pass
                if candidates:
                    # Pick best by quality, then by timeframe rank
                    best = None; best_key = None
                    for sig in candidates:
                        key = (float(sig.get("_quality") or 0), 1)
                        if best is None or key > best_key:
                            best, best_key = sig, key
                    base = best
                else:
                    base = None
        except Exception:
            base = None
        if not base:
            i += STEP; continue
        # BTC alignment penalty
        if market in ("crypto_futures",) or market == "crypto":
            try:
                btc_candles = tf_map.get("1h", {}).get("BTCUSDT") if isinstance(tf_map.get("1h"), dict) else None
                if btc_candles and len(btc_candles) >= 200 and not S._btc_alignment_ok(symbol, base.get("type"), btc_candles):
                    base["_btc_penalty"] = 0.35
                    base["_quality"] = round(max(0.0, (base.get("_quality") or 0.0) - 0.35), 3)
                    base["confidence"] = max(40, min(95, int(base.get("confidence") or 40) - 12))
            except Exception:
                pass
        # Quality threshold: skip if quality too low
        quality = float(base.get("_quality") or 0)
        if quality < 0.3:
            i += STEP; continue
        # Cooldown: 30 min between signals
        if last_signal_ts > 0 and (now_ms - last_signal_ts) < 30 * 60 * 1000:
            i += STEP; continue
        entry = base["entry_price"]; sl = base["stop_loss"]; tp1 = base["target1"]; tp2 = base["target2"]
        risk = abs(entry - sl)
        if risk <= 0: i += STEP; continue
        sl_pct = risk / entry * 100.0
        if sl_pct > GOLDEN_MAX_SL_PCT: i += STEP; continue
        # Portfolio limit check
        side = base["type"]
        if side == "BUY":
            if sum(1 for p in positions if p[0]=="BUY" and now_ms < p[1]) >= 2:
                i += STEP; continue
        else:
            if sum(1 for p in positions if p[0]=="SELL" and now_ms < p[1]) >= 2:
                i += STEP; continue
        status, r, closed_at, closed_price, last_idx, tp1_at, entry_at = walk(candles, i, side, entry, sl, tp1, tp2, risk)
        if status == "OPEN_AT_END" or status == "EXPIRED":
            i += STEP; continue
        buy = side == "BUY"
        lev = base.get("leverage", 1)
        cp = closed_price if closed_price else (entry if status != "EXPIRED" else 0)
        pnl = finalize(status, entry, tp1, cp, lev, buy)
        engine_name = base.get("_engine") or base.get("engine") or "unknown"
        filters = list(base.get("filters") or []) + ["engine=" + engine_name, "is_backtest=true", "BT_3STRAT_V2"]
        ts = int(candles[i][0])
        trades.append({"market": market, "symbol": base["symbol"], "name_fa": name_fa, "type": side,
            "entry": entry, "stop_loss": sl, "target1": tp1, "target2": tp2, "timestamp": ts,
            "timeframe": tf, "filters": filters, "leverage": lev, "status": status,
            "closed_at": closed_at or ts, "closed_price": cp or 0, "tp1_at": tp1_at or 0,
            "entry_at": entry_at or ts, "resultPnl": pnl, "confidence": base.get("confidence", 70),
            "size_pct": base.get("size_pct", 5.0), "profit_target1": base.get("profit_target1", 0),
            "profit_target2": base.get("profit_target2", 0), "profit_target1_lev": base.get("profit_target1_lev", 0),
            "profit_target2_lev": base.get("profit_target2_lev", 0), "engine": engine_name})
        # Update dedup state
        last_signal_ts = now_ms
        active_until = now_ms + 4 * 3600 * 1000  # 4h entry window
        positions.append((side, now_ms + 24 * 3600 * 1000))  # 24h position hold
        i = max(i + STEP, last_idx + 1)
    return trades

def insert_trades(conn, trades):
    ins = 0
    for t in trades:
        if t["status"] in ("OPEN_AT_END", "EXPIRED"): continue
        ts = int(t["timestamp"])
        cid = S._canonical_signal_id(t["market"], t["symbol"], t["type"], ts)
        expired = False
        activated = int(t.get("entry_at") or ts)
        closed_price = t.get("closed_price") or t["entry"]
        closed_at = int(t.get("closed_at") or 0)
        if closed_at <= 0: closed_at = ts
        tp1_at = int(t.get("tp1_at") or 0) if t["status"] in ("TP1_HIT", "TP2_HIT", "BREAK_EVEN") else 0
        entry = t["entry"]
        p1 = abs((t["target1"] - entry) / entry * 100.0) if entry else 0
        p2 = abs((t["target2"] - entry) / entry * 100.0) if entry else 0
        lev = t.get("leverage", 1)
        cur = conn.execute("INSERT OR IGNORE INTO signal (id,signalId,symbol,nameFa,type,entryPrice,stopLoss,target1,target2,filtersJson,confidence,timestamp,expiresAt,marketType,leverage,profitTarget1,profitTarget2,profitTarget1Lev,profitTarget2Lev,isVip,issuedCount,status,market,activatedAt,emergencyAt,tp1HitAt,closedAt,closedPrice,resultPnl,resultPips,timeframe,marketPrice,sizePct) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, cid, t["symbol"], t.get("name_fa", ""), t["type"], t["entry"], t["stop_loss"], t["target1"], t["target2"],
             json.dumps(t["filters"], ensure_ascii=False), t.get("confidence", 70), ts, ts + S.SIGNAL_ENTRY_WINDOW_MS,
             ("futures" if t["market"] == "crypto_futures" else t["market"]), lev, round(p1, 2), round(p2, 2), round(p1 * lev, 2), round(p2 * lev, 2), 0, 1,
             t["status"], t["market"], activated, 0, tp1_at, closed_at, closed_price, t["resultPnl"], None, t.get("timeframe") or "1h", closed_price, t.get("size_pct", 5.0)))
        if cur.rowcount: ins += 1
    return ins

def get_candles(market, symbol, tf):
    conn = db()
    if market == "tehran":
        rows = conn.execute("SELECT ts, open, high, low, close, volume FROM tehran_candle WHERE symbol=? AND tf=? ORDER BY ts ASC", (symbol, tf)).fetchall()
        conn.close()
        return [(int(ts)*1000, float(o), float(h), float(l), float(c), float(v or 0)) for ts, o, h, l, c, v in rows]
    else:
        rows = conn.execute("SELECT open_time, open, high, low, close, volume FROM market_candles WHERE market=? AND symbol=? AND timeframe=? ORDER BY open_time ASC", (market, symbol, tf)).fetchall()
        conn.close()
        return [(int(ts), float(o), float(h), float(l), float(c), float(v or 0)) for ts, o, h, l, c, v in rows]

def save_ckpt(name, trades):
    with open(CKPT.format(name), "w") as f: json.dump(trades, f)

def load_ckpt(name):
    try:
        with open(CKPT.format(name)) as f: return json.load(f)
    except: return None

def main():
    conn = db()
    deleted = conn.execute("DELETE FROM signal WHERE timestamp < ?", (MIDNIGHT_YESTERDAY,)).rowcount
    conn.commit()
    print("Deleted %d old signals" % deleted)

    all_trades = []
    try:
        from updater_tgju import SYMBOLS_TEHRAN as ST
    except Exception:
        ST = [("geram18", "طلای ۱۸ عیار"), ("price_dollar_rl", "دلار آزاد"), ("sekee", "تمام سکه"),
              ("nimsekee", "نیم سکه"), ("robsekee", "ربع سکه"), ("price_tether", "تتر"),
              ("price_try", "لیر ترکیه"), ("price_aed", "درهم امارات"), ("price_eur", "یورو")]

    # Crypto
    ckpt = load_ckpt("crypto")
    if ckpt is not None:
        print("Crypto: loaded from checkpoint (%d trades)" % len(ckpt))
        all_trades.extend(ckpt)
    else:
        print("\n=== CRYPTO ===")
        crypto_trades = []
        for sym in sorted(S.SIGNAL_ALLOWED_SYMBOLS):
            name_fa = sym.replace("USDT", "")
            tf_map = {}
            for tf in TIMEFRAMES:
                tf_map[tf] = get_candles("crypto", sym, tf)
            tf_map["1h"] = {sym: tf_map["1h"]}  # wrap for _analyze_multi_engines
            # Actually, _analyze_multi_engines expects tf_map as dict of tf -> candles (list), not dict
            # Let me check: tf_map.get(tf) returns candles directly
            # But for crypto, tf_map should be {tf: {symbol: candles}}? No, looking at get_signals:
            # tf_map[tf] = ensure_crypto_candles_tf(tf) which returns {symbol: candles}
            # So tf_map = {tf: {symbol: candles}}
            # But _analyze_multi_engines does: c = (tf_map.get(tf) or {}).get(symbol)
            # So tf_map[tf] must be a dict. Let me fix.
            tf_map = {}
            for tf in TIMEFRAMES:
                tf_map[tf] = {sym: get_candles("crypto", sym, tf)}
            # BTC candles for alignment
            btc_candles = get_candles("crypto", "BTCUSDT", "1h")
            tf_map["1h"]["BTCUSDT"] = btc_candles
            for tf in TIMEFRAMES:
                candles = get_candles("crypto", sym, tf)
                if len(candles) < 210:
                    print("  skip %s %s: only %d" % (sym, tf, len(candles)))
                    continue
                trades = run_backtest("crypto_futures", sym, name_fa, tf, candles, tf_map)
                crypto_trades.extend(trades)
                print("  %s %s: %d signals" % (sym, tf, len(trades)))
        save_ckpt("crypto", crypto_trades)
        all_trades.extend(crypto_trades)
        print("Crypto total: %d" % len(crypto_trades))

    # Forex
    ckpt = load_ckpt("forex")
    if ckpt is not None:
        print("Forex: loaded from checkpoint (%d trades)" % len(ckpt))
        all_trades.extend(ckpt)
    else:
        print("\n=== FOREX ===")
        forex_trades = []
        for pair, name_fa in S.FOREX_PAIRS:
            tf_map = {}
            for tf in TIMEFRAMES:
                tf_map[tf] = {pair: get_candles("forex", pair, tf)}
            for tf in TIMEFRAMES:
                candles = get_candles("forex", pair, tf)
                if len(candles) < 210:
                    print("  skip %s %s: only %d" % (pair, tf, len(candles)))
                    continue
                trades = run_backtest("forex", pair, name_fa, tf, candles, tf_map)
                forex_trades.extend(trades)
                print("  %s %s: %d signals" % (pair, tf, len(trades)))
        save_ckpt("forex", forex_trades)
        all_trades.extend(forex_trades)
        print("Forex total: %d" % len(forex_trades))

    # Tehran
    ckpt = load_ckpt("tehran")
    if ckpt is not None:
        print("Tehran: loaded from checkpoint (%d trades)" % len(ckpt))
        all_trades.extend(ckpt)
    else:
        print("\n=== TEHRAN ===")
        tehran_trades = []
        for tgju, name_fa in ST:
            sym = "TEHRAN_" + tgju
            disp = S.tehran_display_symbol(sym)
            tf_map = {}
            for tf in TIMEFRAMES:
                tf_map[tf] = {sym: get_candles("tehran", sym, tf)}
            for tf in TIMEFRAMES:
                candles = get_candles("tehran", sym, tf)
                if len(candles) < 210:
                    print("  skip %s %s: only %d" % (sym, tf, len(candles)))
                    continue
                trades = run_backtest("tehran", disp, name_fa, tf, candles, tf_map)
                tehran_trades.extend(trades)
                print("  %s %s: %d signals" % (sym, tf, len(trades)))
        save_ckpt("tehran", tehran_trades)
        all_trades.extend(tehran_trades)
        print("Tehran total: %d" % len(tehran_trades))

    ins = insert_trades(conn, all_trades)
    conn.commit()
    from collections import Counter
    print("\n=== SUMMARY ===")
    print("Total signals:", len(all_trades))
    print("Inserted:", ins)
    print("By market:", dict(Counter(t["market"] for t in all_trades)))
    print("By engine:", dict(Counter(t["engine"] for t in all_trades)))
    print("By status:", dict(Counter(t["status"] for t in all_trades)))
    print("Total PnL:", round(sum(t["resultPnl"] for t in all_trades), 2))
    for n in ("crypto", "forex", "tehran"):
        try: os.remove(CKPT.format(n))
        except: pass
    conn.close()

if __name__ == "__main__":
    main()
