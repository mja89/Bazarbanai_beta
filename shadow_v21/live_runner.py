#!/usr/bin/env python3
"""Hourly isolated V2.1 shadow recorder. It never writes production signals."""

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

import fcm_push  # noqa: E402
import lbank_source  # noqa: E402
import server as S  # noqa: E402

for _name in ("_fcm_disabled",):
    setattr(fcm_push, _name, lambda: True)
fcm_push._send_fcm_message = lambda message: (True, None)
fcm_push._tokens_for_device = lambda device_id: []
fcm_push._all_tokens = lambda: []
for _fn in ("send_new_signal", "send_near_entry", "send_entry_touched",
            "send_tp_sl", "send_vip_expiry", "send_app_message", "_broadcast"):
    setattr(fcm_push, _fn, lambda *a, **k: None)
fcm_push.register_token = lambda *a, **k: {"success": True, "disabled": True}
fcm_push.unregister_token = lambda *a, **k: {"success": True, "disabled": True}

from shadow_v21.core import LevelError, finalize_levels, route_allowed, source_guard  # noqa: E402
from shadow_v21.dd_overlay import overlay_block_reason, parse_ts  # noqa: E402
from shadow_v21.frozen import load_frozen  # noqa: E402
from shadow_v21.market_data import ensure_dir, fetch_recent  # noqa: E402
from shadow_v21.simulator import breakout_atr, regime_ok  # noqa: E402

TF_MS = 60 * 60 * 1000
SYMBOLS = ("BTCUSDT", "ETHUSDT")
NAMES = {"BTCUSDT": "بیت‌کوین", "ETHUSDT": "اتریوم"}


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


def append_jsonl(path, row):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def load_accepted(work_dir):
    rows = load_json(os.path.join(work_dir, "accepted.json"), [])
    out = []
    for r in rows:
        closed = r.get("closed_at") or ""
        if closed:
            out.append(r)
    return out


def new_state(now_ms):
    start = now_ms // TF_MS * TF_MS
    return {
        "started_at": iso(start),
        "ends_at": iso(start + 14 * 86400 * 1000),
        "last_processed": {s: start - 2 * TF_MS for s in SYMBOLS},
        "candidates_total": 0,
        "rejects_by_reason": {},
        "last_run": "",
    }


def evaluate(symbol, candles_1h, candles_4h, accepted, frozen, last_done=0):
    bars = [b for b in candles_1h if int(b[0]) + TF_MS <= int(time.time() * 1000)]
    if len(bars) < 220:
        return []
    out = []
    for bar in bars:
        ts = int(bar[0])
        if ts <= int(last_done):
            continue
        window = [b for b in candles_1h if int(b[0]) <= ts]
        try:
            sig = S._engine_breakout_retest(window, "crypto", "1h", symbol, NAMES[symbol])
        except Exception as exc:
            out.append({"candle_open": iso(ts), "issued_at": iso(ts + TF_MS),
                        "symbol": symbol, "side": "", "decision": "REJECT",
                        "reason": "ENGINE_ERROR", "detail": str(exc)[:200]})
            continue
        if not sig:
            continue
        side = sig.get("type", "")
        issued = ts + TF_MS
        base = {
            "candle_open": iso(ts),
            "issued_at": iso(issued),
            "symbol": symbol,
            "side": side,
            "entry": sig.get("entry_price"),
            "stop": sig.get("stop_loss"),
            "tp1": sig.get("target1"),
            "tp2": sig.get("target2"),
            "atr": round(float(sig.get("_atr") or 0), 8),
            "breakout_atr": round(breakout_atr(sig), 6),
            "quality": sig.get("_quality"),
            "engine": "breakout_retest",
            "data_source": "lbank",
            "frozen_id": frozen["frozen_id"],
        }
        reason = ""
        try:
            source_guard("lbank", False, symbol, frozen["frozen_id"])
            ok, reason = route_allowed("breakout_retest", queue_enabled=False)
            if not ok:
                raise LevelError(reason)
            if frozen.get("overlay", {}).get("name"):
                reason = overlay_block_reason(accepted, issued / 1000.0, frozen["overlay"]["name"])
                if reason:
                    raise LevelError(reason)
            if not regime_ok(candles_4h, ts, side, S.ema, S.last_valid):
                raise LevelError("REGIME")
            ba = breakout_atr(sig)
            if not (0.1 <= ba <= 0.8):
                raise LevelError("ATR_BOUNDS")
            finalize_levels(sig, "1h", sig.get("_atr"))
        except Exception as exc:
            base.update({"decision": "REJECT", "reason": str(exc)})
            out.append(base)
            continue
        base.update({"decision": "ACCEPT", "reason": "accepted_provisional",
                     "level_source": "engine", "levels_frozen": True})
        out.append(base)
    return out


def run_once():
    frozen = load_frozen()
    work = ensure_dir(WORK_DIR)
    state_path = os.path.join(work, "state.json")
    events_path = os.path.join(work, "events.jsonl")
    state = load_json(state_path, None) or new_state(int(time.time() * 1000))
    kill = load_json(os.path.join(work, "kill.json"), {})
    if kill.get("killed"):
        state["last_run"] = iso(int(time.time() * 1000))
        state["status"] = "KILLED"
        write_json(state_path, state)
        return state
    accepted = load_accepted(work)
    now = int(time.time() * 1000)
    if now > parse_ts(state["ends_at"]) * 1000 + 2 * 86400 * 1000:
        state["last_run"] = iso(now)
        state["status"] = "FINISHED"
        write_json(state_path, state)
        return state
    added = 0
    for symbol in SYMBOLS:
        c1 = fetch_recent(lbank_source, symbol, "1h", 500, work)
        c4 = fetch_recent(lbank_source, symbol, "4h", 500, work)
        last_done = int(state["last_processed"].get(symbol, 0))
        new_bars = [b for b in c1 if int(b[0]) > last_done and int(b[0]) + TF_MS <= now]
        if not new_bars:
            continue
        candidates = evaluate(symbol, c1, c4, accepted, frozen, last_done)
        for c in candidates:
            c["logged_at"] = iso(now)
            append_jsonl(events_path, c)
            state["candidates_total"] += 1
            if c["decision"] == "REJECT":
                reason = c.get("reason") or "UNKNOWN"
                state["rejects_by_reason"][reason] = state["rejects_by_reason"].get(reason, 0) + 1
        state["last_processed"][symbol] = int(new_bars[-1][0])
        added += len(candidates)
    state["last_run"] = iso(now)
    write_json(state_path, state)
    write_json(os.path.join(work, "live_summary.json"), {
        "frozen_id": frozen["frozen_id"],
        "started_at": state["started_at"],
        "ends_at": state["ends_at"],
        "last_run": state["last_run"],
        "candidates_total": state["candidates_total"],
        "rejects_by_reason": state["rejects_by_reason"],
        "new_candidates": added,
        "production_orders": False,
    })
    return state


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    if args.once:
        state = run_once()
        print(json.dumps(state, ensure_ascii=False))
        return
    while True:
        try:
            run_once()
        except Exception as exc:
            print("shadow live error: %s" % exc, file=sys.stderr)
        time.sleep(60)


if __name__ == "__main__":
    main()
