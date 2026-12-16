"""Pure invariants for the isolated V2.1 shadow path."""

SL_MAX_PCT_BY_TF = {"15m": 1.5, "1h": 2.5, "4h": 4.5}
LEVEL_FIELDS = ("entry_price", "stop_loss", "target1", "target2")


class LevelError(ValueError):
    pass


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def finalize_levels(candidate, timeframe, atr, min_sl_atr=1.0,
                    sl_max_by_tf=None, allow_unsorted_tp=False):
    """Validate and freeze Entry/Stop/TP1/TP2 exactly once.

    Returns a new dict. The input candidate is never mutated.
    Raises LevelError with a stable reason code on rejection.
    """
    sig = dict(candidate)
    side = str(sig.get("type") or "").upper()
    entry = _num(sig.get("entry_price"))
    stop = _num(sig.get("stop_loss"))
    tp1 = _num(sig.get("target1"))
    tp2 = _num(sig.get("target2"))
    atr_v = _num(atr)
    if side not in ("BUY", "SELL"):
        raise LevelError("INVALID_SIDE")
    if min(entry, stop, tp1, tp2) <= 0:
        raise LevelError("INVALID_LEVEL")
    if atr_v <= 0:
        raise LevelError("INVALID_ATR")

    risk = abs(entry - stop)
    if risk + max(1e-9, 1e-4 * atr_v) < min_sl_atr * atr_v:
        raise LevelError("MIN_SL_ATR")
    risk_pct = risk / entry * 100.0
    max_pct = (sl_max_by_tf or SL_MAX_PCT_BY_TF).get(str(timeframe), 0.0)
    if max_pct and risk_pct > max_pct:
        raise LevelError("SL_MAX_PCT")

    if side == "BUY":
        if stop >= entry:
            raise LevelError("INVALID_SL_SIDE")
        if not allow_unsorted_tp and not (tp1 > entry and tp2 > tp1):
            raise LevelError("INVALID_TP_ORDER")
    else:
        if stop <= entry:
            raise LevelError("INVALID_SL_SIDE")
        if not allow_unsorted_tp and not (tp1 < entry and tp2 < tp1):
            raise LevelError("INVALID_TP_ORDER")

    sig.update({
        "entry_price": entry,
        "stop_loss": stop,
        "target1": tp1,
        "target2": tp2,
        "_atr": atr_v,
        "_risk": risk,
        "_sl_pct": risk_pct,
        "_levels_frozen": True,
        "_level_source": "engine",
    })
    return sig


def assert_levels_unchanged(frozen, candidate):
    """Raise if any level differs from the frozen candidate."""
    for field in LEVEL_FIELDS:
        if _num(frozen.get(field)) != _num(candidate.get(field)):
            raise LevelError("LEVEL_CHANGED_%s" % field.upper())
    return True


def advisory_only(signal, decision, market, symbol, timeframe, atr, model="signal_ai"):
    """Record an AI decision for audit without gating issuance.

    Returns the untouched signal, the gate-log row, and emit=True always.
    """
    action = str((decision or {}).get("action") or "HOLD").upper()
    row = {
        "market": market,
        "symbol": symbol,
        "side": str(signal.get("type") or ""),
        "action": action,
        "score": int((decision or {}).get("score") or 0),
        "failed_rule": (decision or {}).get("failed_rule"),
        "reason": str((decision or {}).get("reason") or "")[:200],
        "model": model,
        "entry": _num(signal.get("entry_price")),
        "stop_loss": _num(signal.get("stop_loss")),
        "tp1": _num(signal.get("target1")),
        "tp2": _num(signal.get("target2")),
        "atr": _num(atr),
        "timeframe": timeframe,
    }
    return dict(signal), row, True


def fixed_risk_size(entry, stop, risk_pct=0.25, max_size_pct=100.0):
    """Return notional size_pct from a fixed risk budget and stop distance.

    confidence is intentionally not an input.
    """
    entry = _num(entry)
    stop = _num(stop)
    if entry <= 0 or stop <= 0:
        raise LevelError("INVALID_LEVEL")
    sl_frac = abs(entry - stop) / entry
    if sl_frac <= 0:
        raise LevelError("INVALID_SL_DISTANCE")
    size_pct = float(risk_pct) / sl_frac
    capped = size_pct > float(max_size_pct)
    if capped:
        size_pct = float(max_size_pct)
    return {
        "size_pct": round(size_pct, 6),
        "risk_pct": float(risk_pct),
        "sl_pct": round(sl_frac * 100.0, 6),
        "capped": capped,
        "confidence_ignored": True,
    }


class SourceError(RuntimeError):
    pass


def source_guard(source, fallback_used=False, symbol="", cycle_id=None):
    """Allow only LBank. Any fallback blocks the cycle and returns a log row."""
    src = str(source or "").strip().lower()
    ok = src == "lbank" and not fallback_used
    row = {
        "cycle_id": cycle_id,
        "symbol": symbol,
        "source": src or "unknown",
        "fallback_used": bool(fallback_used),
        "action": "ALLOW" if ok else "BLOCK",
        "reason": "" if ok else "DATA_SOURCE_FALLBACK",
    }
    if not ok:
        raise SourceError(row["reason"])
    return row


def resolve_same_candle(sl_hit=False, tp_hit=False, entry_touch=False):
    """Resolve intrabar ambiguity in favour of SL without tick data."""
    sl_hit = bool(sl_hit)
    tp_hit = bool(tp_hit)
    entry_touch = bool(entry_touch)
    if sl_hit:
        return {
            "exit": "SL",
            "ambiguous": bool(tp_hit or entry_touch),
            "reason": "SL_FIRST",
        }
    if tp_hit:
        return {"exit": "TP", "ambiguous": False, "reason": "TP"}
    if entry_touch:
        return {"exit": "ENTRY", "ambiguous": False, "reason": "ENTRY"}
    return {"exit": None, "ambiguous": False, "reason": ""}


ALLOWED_ENGINES = ("breakout_retest",)


def route_allowed(engine, queue_enabled=False):
    """V2.1 shadow route: only breakout_retest, never the 24h queue."""
    eng = str(engine or "").strip()
    if queue_enabled:
        return False, "QUEUE_DISABLED"
    if eng not in ALLOWED_ENGINES:
        return False, "ENGINE_DISABLED"
    return True, "ALLOWED"
