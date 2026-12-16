"""Drawdown overlays for the frozen V2 split trade stream."""

from datetime import datetime, timezone

OVERLAY_MODES = ("base", "A", "C", "D", "A+C", "C+D", "A+C+D")
EXCLUDE_STATUSES = ("EXPIRED", "ENTRY_CONFIRM_FAIL")


def parse_ts(value):
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return 0.0


def num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _modes(mode):
    return set() if mode == "base" else set(mode.split("+"))


def _closed_before(accepted, issued_ts):
    out = []
    for t in accepted:
        closed = parse_ts(t.get("closed_at"))
        if closed and closed <= issued_ts:
            out.append(t)
    return sorted(out, key=lambda t: parse_ts(t.get("closed_at")))


def _cooldown_until(accepted, issued_ts):
    closed = _closed_before(accepted, issued_ts)
    losses = 0
    latest = 0.0
    for t in reversed(closed):
        if num(t.get("r_multiple")) < 0:
            losses += 1
            if losses == 1:
                latest = parse_ts(t.get("closed_at"))
            if losses >= 4:
                return latest + 48 * 3600
        else:
            break
    if losses >= 3:
        return latest + 24 * 3600
    return 0.0


def _daily_loss_hit(accepted, issued_ts):
    day = datetime.fromtimestamp(issued_ts, tz=timezone.utc).date()
    total = 0.0
    for t in _closed_before(accepted, issued_ts):
        closed = parse_ts(t.get("closed_at"))
        if datetime.fromtimestamp(closed, tz=timezone.utc).date() == day:
            total += num(t.get("r_multiple"))
    return total <= -2.0


def _overlaps(accepted, issued_ts):
    for t in accepted:
        start = parse_ts(t.get("issued_at"))
        end = parse_ts(t.get("closed_at")) or start
        if start <= issued_ts < end:
            return True
    return False


def overlay_block_reason(accepted, issued_ts, mode):
    modes = _modes(mode)
    if "A" in modes and issued_ts < _cooldown_until(accepted, issued_ts):
        return "A_COOLDOWN"
    if "C" in modes and _daily_loss_hit(accepted, issued_ts):
        return "C_DAILY_STOP"
    if "D" in modes and _overlaps(accepted, issued_ts):
        return "D_OVERLAP"
    return ""


def select_trades(trades, mode):
    ordered = sorted(trades, key=lambda t: parse_ts(t.get("issued_at")))
    accepted = []
    skipped = {"cooldown": 0, "daily_loss": 0, "overlap": 0}
    for t in ordered:
        if t.get("status") in EXCLUDE_STATUSES:
            continue
        issued = parse_ts(t.get("issued_at"))
        reason = overlay_block_reason(accepted, issued, mode)
        if reason == "A_COOLDOWN":
            skipped["cooldown"] += 1
            continue
        if reason == "C_DAILY_STOP":
            skipped["daily_loss"] += 1
            continue
        if reason == "D_OVERLAP":
            skipped["overlap"] += 1
            continue
        accepted.append(t)
    return accepted, skipped


def metrics(trades):
    trades = [t for t in trades if t.get("status") not in EXCLUDE_STATUSES]
    vals = [num(t.get("r_multiple")) for t in trades]
    n = len(vals)
    wins = [v for v in vals if v > 0]
    losses = [v for v in vals if v < 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    ordered = sorted(trades, key=lambda t: parse_ts(t.get("closed_at")))
    equity = peak = max_dd = 0.0
    consec = max_consec = 0
    for t in ordered:
        r = num(t.get("r_multiple"))
        equity += r
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
        consec = consec + 1 if r < 0 else 0
        max_consec = max(max_consec, consec)
    top = sum(sorted(wins, reverse=True)[:10])
    def exp_for(pred):
        xs = [num(t.get("r_multiple")) for t in trades if pred(t)]
        return round(sum(xs) / len(xs), 4) if xs else 0.0
    return {
        "trades": n,
        "win_rate": round(len(wins) / n, 4) if n else 0.0,
        "expectancy_R": round(sum(vals) / n, 4) if n else 0.0,
        "PF": round(gross_win / gross_loss, 4) if gross_loss else None,
        "max_DD_R": round(max_dd, 4),
        "top10_profit_share": round(top / gross_win, 4) if gross_win else 0.0,
        "consecutive_losses_max": max_consec,
        "BTC_expectancy": exp_for(lambda t: t.get("symbol") == "BTCUSDT"),
        "ETH_expectancy": exp_for(lambda t: t.get("symbol") == "ETHUSDT"),
        "LONG_expectancy": exp_for(lambda t: t.get("side") == "BUY"),
        "SHORT_expectancy": exp_for(lambda t: t.get("side") == "SELL"),
        "fees_R": round(sum(num(t.get("cost_r")) for t in trades), 4),
        "ambiguous_touch_count": sum(int(num(t.get("ambiguous_touch"))) for t in trades),
        "sum_R": round(sum(vals), 4),
    }


def is_winner(m):
    return (m["max_DD_R"] < 12 and (m["PF"] or 0) > 1.45 and
            m["expectancy_R"] > 0.24 and m["trades"] >= 140 and
            m["top10_profit_share"] < 0.35)


def choose(results):
    winners = [mode for mode in OVERLAY_MODES if is_winner(results[mode])]
    if winners:
        return max(winners, key=lambda mode: (results[mode]["expectancy_R"], -results[mode]["max_DD_R"])), "GO"
    candidates = [(m["max_DD_R"], mode) for mode, m in results.items()
                  if m["expectancy_R"] > 0.24]
    if candidates:
        return min(candidates)[1], "CONDITIONAL"
    return None, "NO-GO"
