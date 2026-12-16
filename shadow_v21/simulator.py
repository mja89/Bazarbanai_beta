"""Pure V2 split-exit simulator shared by live shadow and nightly replay."""

TF_MS = {
    "1m": 60 * 1000,
    "5m": 5 * 60 * 1000,
    "15m": 15 * 60 * 1000,
    "1h": 60 * 60 * 1000,
    "4h": 4 * 60 * 60 * 1000,
    "1d": 24 * 60 * 60 * 1000,
}
TP1_R = 1.5
TP2_R = 3.0
WAIT_BARS_1H = 6
HOLD_BARS_1H = 48


def num(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def index_before(candles, ts):
    lo, hi = 0, len(candles)
    while lo < hi:
        mid = (lo + hi) // 2
        if int(candles[mid][0]) <= ts:
            lo = mid + 1
        else:
            hi = mid
    return lo - 1


def regime_ok(candles_4h, ts, side, ema_fn, last_valid_fn):
    idx = index_before(candles_4h, ts)
    if idx < 210:
        return False
    closes = [float(k[4]) for k in candles_4h[:idx + 1]]
    e200 = last_valid_fn(ema_fn(closes, 200))
    e50 = last_valid_fn(ema_fn(closes, 50))
    if e200 is None or e50 is None:
        return False
    slope_ok = closes[-1] > closes[-6] if side == "BUY" else closes[-1] < closes[-6]
    if side == "BUY":
        return closes[-1] > e200 and e50 > e200 and slope_ok
    return closes[-1] < e200 and e50 < e200 and slope_ok


def breakout_atr(sig):
    atr_v = num(sig.get("_atr"))
    last = num(sig.get("_last_close"))
    high = num(sig.get("_h24"))
    low = num(sig.get("_l24"))
    if atr_v <= 0:
        return 0.0
    if sig.get("type") == "BUY":
        return (last - high) / atr_v
    return (low - last) / atr_v


def simulate_split(candles, issued_ts, sig, now_ts=None, fee_pct=0.06,
                   slippage_pct=0.03, funding_pct=0.01):
    side = sig["type"]
    entry = num(sig["entry_price"])
    sl = num(sig["stop_loss"])
    tp1 = num(sig["target1"])
    tp2 = num(sig["target2"])
    risk = abs(entry - sl)
    if risk <= 0:
        return None
    wait_ms = int(num(sig.get("_wait_ms")) or WAIT_BARS_1H * TF_MS["1h"])
    hold_ms = int(num(sig.get("_hold_ms")) or HOLD_BARS_1H * TF_MS["1h"])
    expires = issued_ts + wait_ms
    start_idx = index_before(candles, issued_ts - 1) + 1
    filled_at = 0
    tp1_at = 0
    tp1_done = False
    be_sl = entry
    status = "OPEN"
    closed_at = 0
    closed_price = 0.0
    ambiguous = 0
    mfe = 0.0
    mae = 0.0
    confirmed = False
    confirm_at = 0
    just_filled = False

    for j in range(start_idx, len(candles)):
        ts, o, h, l, c, _v = candles[j]
        if ts < issued_ts:
            continue
        if not filled_at:
            if ts > expires:
                status = "EXPIRED"
                closed_at = expires
                closed_price = entry
                break
            if side == "BUY":
                fill = l <= entry
                runaway = h >= tp1
            else:
                fill = h >= entry
                runaway = l <= tp1
            if fill:
                filled_at = ts
                confirm_at = ts + TF_MS["1h"]
                closed_price = entry
                just_filled = True
            elif runaway:
                status = "EXPIRED"
                closed_at = ts
                closed_price = entry
                break
            else:
                continue

        if not confirmed:
            if (side == "BUY" and l <= sl) or (side == "SELL" and h >= sl):
                if just_filled:
                    return _result("SL_HIT", -1.0, -1.0, 0.0, mfe, mae,
                                   1, ts, sl, filled_at, 0, 0, 0)
                return _result("ENTRY_CONFIRM_FAIL", 0.0, 0.0, 0.0, 0, 0,
                               0, ts, entry, filled_at, 0, 0, 0)
            if ts < confirm_at:
                just_filled = False
                continue
            ok = c >= entry if side == "BUY" else c <= entry
            if not ok:
                return _result("ENTRY_CONFIRM_FAIL", 0.0, 0.0, 0.0, 0, 0,
                               0, ts, entry, filled_at, 0, 0, 0)
            confirmed = True
        just_filled = False

        if side == "BUY":
            hit_sl = l <= (be_sl if tp1_done else sl)
            hit_tp1 = h >= tp1
            hit_tp2 = h >= tp2
            fav = (h - entry) / risk
            adv = (entry - l) / risk
        else:
            hit_sl = h >= (be_sl if tp1_done else sl)
            hit_tp1 = l <= tp1
            hit_tp2 = l <= tp2
            fav = (entry - l) / risk
            adv = (h - entry) / risk
        mfe = max(mfe, fav)
        mae = max(mae, adv)

        if hit_sl and (hit_tp1 or hit_tp2):
            ambiguous = 1
            hit_tp1 = False
            hit_tp2 = False
        if hit_sl:
            status = "BREAK_EVEN" if tp1_done else "SL_HIT"
            closed_price = be_sl if tp1_done else sl
            closed_at = ts
            break
        if not tp1_done and hit_tp1:
            tp1_done = True
            tp1_at = ts
            be_sl = entry
            if hit_tp2:
                status = "TP2_HIT"
                closed_price = tp2
                closed_at = ts
                break
            continue
        if tp1_done and hit_tp2:
            status = "TP2_HIT"
            closed_price = tp2
            closed_at = ts
            break
        if filled_at and ts >= filled_at + hold_ms:
            status = "TIME_EXIT"
            closed_price = c
            closed_at = ts
            break

    if status == "OPEN":
        if not candles:
            return None
        closed_at = int(now_ts or candles[-1][0])
        last_price = candles[-1][4]
        for k in reversed(candles):
            if int(k[0]) <= closed_at:
                last_price = k[4]
                break
        closed_price = float(last_price)

    if side == "BUY":
        raw_r = (closed_price - entry) / risk
    else:
        raw_r = (entry - closed_price) / risk
    if status == "EXPIRED":
        raw_r = 0.0
    elif status == "TP1_HIT":
        raw_r = 0.75
    elif status == "TP2_HIT":
        raw_r = 0.75 + 0.5 * TP2_R
    elif status == "BREAK_EVEN":
        raw_r = 0.75
    elif status == "SL_HIT":
        raw_r = -1.0
    cost_r = 0.0
    if status not in ("EXPIRED", "ENTRY_CONFIRM_FAIL"):
        sl_pct = risk / entry
        fee = fee_pct / 100.0 * 2
        slip = slippage_pct / 100.0 * 2
        funding = funding_pct / 100.0 * max(
            1.0, (closed_at - filled_at) / (8 * 3600 * 1000))
        cost_r = (fee + slip + funding) / sl_pct if sl_pct > 0 else 0.0
    return _result(status, raw_r, raw_r - cost_r, cost_r, mfe, mae,
                   ambiguous, closed_at, closed_price, filled_at, tp1_at,
                   tp1_done, 0)


def _result(status, gross_r, net_r, cost_r, mfe, mae, ambiguous, closed_at,
            closed_price, filled_at, tp1_at, tp1_done, confirmed):
    return {
        "status": status,
        "gross_r": round(gross_r, 6),
        "r_multiple": round(net_r, 6),
        "cost_r": round(cost_r, 6),
        "mfe_r": round(mfe, 6),
        "mae_r": round(mae, 6),
        "ambiguous_touch": ambiguous,
        "activated_at": filled_at,
        "tp1_at": tp1_at,
        "closed_at": closed_at,
        "closed_price": closed_price,
        "tp1_done": tp1_done,
        "confirmed": confirmed,
    }
