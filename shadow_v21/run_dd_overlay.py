#!/usr/bin/env python3
import argparse
import csv
import json
import os

from shadow_v21.dd_overlay import OVERLAY_MODES, choose, metrics, select_trades


def load_v2_split(path, oos_start):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("variant") not in ("v2_split", "v2_split_ref"):
                continue
            if (r.get("issued_at") or "") < oos_start:
                continue
            rows.append(r)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trades", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--oos-start", default="2025-01-01")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    trades = load_v2_split(args.trades, args.oos_start)
    results = {}
    skips = {}
    for mode in OVERLAY_MODES:
        selected, skip = select_trades(trades, mode)
        results[mode] = metrics(selected)
        results[mode]["mode"] = mode
        skips[mode] = skip
    winner, verdict = choose(results)
    report = {"oos_start": args.oos_start, "input_trades": len(trades),
              "results": results, "skips": skips,
              "winner": winner, "verdict": verdict}
    with open(os.path.join(args.out, "dd_overlay.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    cols = ["mode", "trades", "win_rate", "expectancy_R", "PF", "max_DD_R",
            "top10_profit_share", "consecutive_losses_max", "BTC_expectancy",
            "ETH_expectancy", "LONG_expectancy", "SHORT_expectancy", "fees_R",
            "ambiguous_touch_count"]
    lines = ["# V2 Split drawdown overlays", "",
             "| " + " | ".join(cols) + " |",
             "|" + "|".join(["---"] * len(cols)) + "|"]
    for mode in OVERLAY_MODES:
        m = results[mode]
        lines.append("| " + " | ".join(str(m.get(c, "")) for c in cols) + " |")
    lines += ["", "Winner: `%s`" % winner, "Verdict: **%s**" % verdict]
    with open(os.path.join(args.out, "dd_overlay.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(json.dumps({"winner": winner, "verdict": verdict}, ensure_ascii=False))
    print(os.path.join(args.out, "dd_overlay.md"))


if __name__ == "__main__":
    main()
