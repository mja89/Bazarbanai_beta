"""Pure live-vs-replay comparison and kill rules."""


def compare_live(live, replay, tolerance_atr=0.05):
    def key(row):
        return (row.get("symbol"), row.get("issued_at"), row.get("side", ""))

    live_map = {}
    duplicate = 0
    for row in live:
        if not row.get("side"):
            continue
        k = key(row)
        if k in live_map:
            duplicate += 1
            continue
        live_map[k] = row
    replay_map = {key(r): r for r in replay if r.get("side")}
    matched = level_mismatch = 0
    for k, lrow in live_map.items():
        rrow = replay_map.get(k)
        if not rrow:
            continue
        atr = float(rrow.get("atr") or 0)
        tol = max(1e-9, tolerance_atr * atr)
        ok = all(abs(float(lrow.get(f) or 0) - float(rrow.get(f) or 0)) <= tol
                 for f in ("entry", "stop", "tp1", "tp2"))
        if ok:
            matched += 1
        else:
            level_mismatch += 1
    live_only = len([k for k in live_map if k not in replay_map])
    replay_only = len([k for k in replay_map if k not in live_map])
    total = max(1, max(len(live_map), len(replay_map)))
    rate = 1.0 if not live_map and not replay_map else matched / total
    return {
        "live_candidates": len(live_map),
        "replay_candidates": len(replay_map),
        "matched": matched,
        "level_mismatch": level_mismatch,
        "live_only": live_only,
        "replay_only": replay_only,
        "duplicates": duplicate,
        "match_rate": round(rate, 4),
    }


def kill_decision(report):
    reasons = []
    if report.get("live_ready", True):
        if report["compare"]["match_rate"] < 0.90:
            reasons.append("REPLAY_MATCH_LT_90")
        if report["compare"]["level_mismatch"]:
            reasons.append("LEVEL_CHANGED")
        if report["compare"]["duplicates"]:
            reasons.append("DUPLICATE_SIGNAL")
        if report["compare"]["live_only"] or report["compare"]["replay_only"]:
            reasons.append("LIVE_REPLAY_DIVERGENCE")
    if report["stale"]:
        reasons.append("STALE_DATA")
    if report["closed_metrics"]["max_DD_R"] > 8:
        reasons.append("DRAWDOWN_GT_8R")
    if report["closed_metrics"]["consecutive_losses_max"] >= 6:
        reasons.append("SIX_LOSSES")
    return reasons
