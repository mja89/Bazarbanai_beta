#!/usr/bin/env python3
"""Nightly replay, live-vs-replay comparison and kill switch for V2.1."""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

APP_DIR = os.environ.get("BAZARBAN_APP_DIR", "/opt/bazarbanai/app-api")
WORK_DIR = os.environ.get("SHADOW_WORK", "/opt/bazarbanai/rescue/shadow_v21_work")
os.environ["DISABLE_FCM"] = "1"
os.environ.setdefault("BAZARBAN_DB", "/opt/bazarbanai/rescue/snapshot/research.db")
sys.path.insert(0, APP_DIR)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lbank_source  # noqa: E402
import server as S  # noqa: E402

from shadow_v21.core import LevelError, finalize_levels, route_allowed, source_guard  # noqa: E402
from shadow_v21.compare import compare_live, kill_decision  # noqa: E402
from shadow_v21.dd_overlay import metrics, parse_ts, select_trades  # noqa: E402
from shadow_v21.frozen import load_frozen  # noqa: E402
from shadow_v21.market_data import ensure_dir, fetch_range  # noqa: E402
from shadow_v21.simulator import (TF_MS, breakout_atr, index_before,  # noqa: E402
                                  regime_ok, simulate_split)

SYMBOLS = ("BTCUSDT", "ETHUSDT")
NAMES = {"BTCUSDT": "بیت‌کوین", "ETHUSDT": "اتریوم"}
TF1 = 3600 * 1000


def iso(ms):
    return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, path)


def read_events(path):
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("issued_at") and row.get("symbol"):
                    rows.append(row)
    except OSError:
        return []
    return rows


def build_replay(symbol, c1, c4, c5, frozen, start_ms, now_ms):
    first = max(0, index_before(c1, start_ms - TF1))
    out = []
    for i in range(first, len(c1)):
        ts = int(c1[i][0])
        issued = ts + TF1
        if issued > now_ms:
            break
        window = c1[:i + 1]
        try:
            sig = S._engine_breakout_retest(window, "crypto", "1h", symbol, NAMES[symbol])
        except Exception as exc:
            out.append({"candle_open": iso(ts), "issued_at": iso(issued),
                        "symbol": symbol, "side": "", "decision": "REJECT",
                        "reason": "ENGINE_ERROR", "detail": str(exc)[:200]})
            continue
        if not sig:
            continue
        side = sig.get("type", "")
        base = {
            "candle_open": iso(ts), "issued_at": iso(issued), "symbol": symbol,
            "side": side, "entry": sig.get("entry_price"),
            "stop": sig.get("stop_loss"), "tp1": sig.get("target1"),
            "tp2": sig.get("target2"), "atr": round(float(sig.get("_atr") or 0), 8),
            "breakout_atr": round(breakout_atr(sig), 6),
            "quality": sig.get("_quality"), "engine": "breakout_retest",
            "data_source": "lbank", "frozen_id": frozen["frozen_id"],
        }
        reason = ""
        try:
            source_guard("lbank", False, symbol, frozen["frozen_id"])
            ok, reason = route_allowed("breakout_retest", queue_enabled=False)
            if not ok:
                raise LevelError(reason)
            if not regime_ok(c4, ts, side, S.ema, S.last_valid):
                raise LevelError("REGIME")
            ba = breakout_atr(sig)
            if not (0.1 <= ba <= 0.8):
                raise LevelError("ATR_BOUNDS")
            finalize_levels(sig, "1h", sig.get("_atr"))
        except Exception as exc:
            base.update({"decision": "REJECT", "reason": str(exc)})
            out.append(base)
            continue
        sim = simulate_split(c5, issued, sig, now_ts=now_ms)
        base.update({"decision": "ACCEPT", "reason": "accepted", "sig": sig})
        if sim:
            base.update(sim)
            base["trades"] = {
                "issued_at": iso(issued),
                "closed_at": iso(sim["closed_at"]),
                "r_multiple": sim["r_multiple"],
                "cost_r": sim["cost_r"],
                "status": sim["status"],
                "symbol": symbol,
                "side": side,
                "ambiguous_touch": sim["ambiguous_touch"],
                "entry": base["entry"],
                "stop": base["stop"],
                "tp1": base["tp1"],
                "tp2": base["tp2"],
            }
        out.append(base)
    return out



def run_once():
    frozen = load_frozen()
    work = ensure_dir(WORK_DIR)
    state = load_json(os.path.join(work, "state.json"), {})
    start_ms = int(parse_ts(state.get("started_at")) * 1000)
    end_ms = int(parse_ts(state.get("ends_at")) * 1000)
    now_ms = int(time.time() * 1000)
    if not start_ms:
        raise RuntimeError("shadow has not started")
    live = read_events(os.path.join(work, "events.jsonl"))
    live = [r for r in live if start_ms <= parse_ts(r.get("issued_at")) * 1000 <= now_ms]
    replay_all = []
    trades = []
    latest_bar = 0
    data = {}
    fetch_start = start_ms - 40 * 86400 * 1000
    for symbol in SYMBOLS:
        c1 = fetch_range(lbank_source, symbol, "1h", fetch_start, now_ms, work, 0.1)
        c4 = fetch_range(lbank_source, symbol, "4h", fetch_start - 40 * 86400 * 1000,
                         now_ms, work, 0.1)
        c5 = fetch_range(lbank_source, symbol, "5m", fetch_start, now_ms, work, 0.1)
        data[symbol] = {"1h": len(c1), "4h": len(c4), "5m": len(c5)}
        if c1:
            latest_bar = max(latest_bar, int(c1[-1][0]) + TF1)
        rows = build_replay(symbol, c1, c4, c5, frozen, start_ms, now_ms)
        replay_all.extend(rows)
        for r in rows:
            if r.get("trades"):
                trades.append(r["trades"])
    live_ready = bool(state.get("last_run")) and parse_ts(state.get("last_run")) >= start_ms / 1000
    compare = compare_live(live, replay_all)
    accepted, skipped = select_trades(trades, frozen["overlay"]["name"])
    all_metrics = metrics(accepted)
    closed = [t for t in accepted if t.get("status") not in ("OPEN", "OPEN_AT_END")]
    closed_metrics = metrics(closed)
    stale = bool(latest_bar and now_ms - latest_bar > 2 * TF1)
    if not latest_bar:
        stale = True
    report = {
        "frozen_id": frozen["frozen_id"],
        "generated_at": iso(now_ms),
        "started_at": iso(start_ms),
        "ends_at": iso(end_ms),
        "day": min(13, int((now_ms - start_ms) / (86400 * 1000))),
        "window_complete": now_ms >= end_ms,
        "data": data,
        "compare": compare,
        "live_ready": live_ready,
        "skips": skipped,
        "metrics": all_metrics,
        "closed_metrics": closed_metrics,
        "accepted": len(accepted),
        "open_trades": len([t for t in accepted if t.get("status") == "OPEN"]),
        "stale": stale,
        "kill_reasons": [],
        "production_orders": False,
    }
    report["kill_reasons"] = kill_decision(report)
    report["killed"] = bool(report["kill_reasons"])
    write_json(os.path.join(work, "replay_report.json"), report)
    write_json(os.path.join(work, "accepted.json"), accepted)
    write_json(os.path.join(work, "kill.json"), {
        "killed": report["killed"],
        "reasons": report["kill_reasons"],
        "at": report["generated_at"],
    })
    report_dir = ensure_dir(os.path.join(work, "reports"))
    day = report["day"]
    path = os.path.join(report_dir, "day-%02d.md" % day)
    lines = [
        "# V2.1 Shadow — روز %02d" % day,
        "",
        "- بازه: `%s` تا `%s`" % (report["started_at"], report["ends_at"]),
        "- کاندیدهای Live: %d" % compare["live_candidates"],
        "- کاندیدهای Replay: %d" % compare["replay_candidates"],
        "- تطابق Replay: %.2f%%" % (compare["match_rate"] * 100),
        "- پذیرفته‌شده پس از overlay: %d" % report["accepted"],
        "- معاملات بسته: %d" % closed_metrics["trades"],
        "- Expectancy: %.4fR" % closed_metrics["expectancy_R"],
        "- PF: %s" % closed_metrics["PF"],
        "- Max DD: %.4fR" % closed_metrics["max_DD_R"],
        "- ضرر متوالی: %d" % closed_metrics["consecutive_losses_max"],
        "- Kill: **%s**" % ("YES" if report["killed"] else "NO"),
        "- دلایل Kill: %s" % (", ".join(report["kill_reasons"]) or "—"),
        "- سفارش واقعی: ندارد",
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(json.dumps({"day": day, "match_rate": compare["match_rate"],
                      "accepted": len(accepted), "killed": report["killed"],
                      "reasons": report["kill_reasons"]}, ensure_ascii=False))
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    if args.once:
        run_once()
        return
    try:
        run_once()
    except Exception as exc:
        print("shadow replay error: %s" % exc, file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
