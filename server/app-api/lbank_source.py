import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import requests

LBANK_REST_BASES = ("https://api.lbank.info", "https://api.lbkex.com")
LBANK_WS_BASES = ("wss://api.lbank.info/ws/V2/", "wss://www.lbkex.net/ws/V2/")
LBANK_V3_REST = "https://openapi.lbank.com/api/v3/market/kline"
LBANK_V3_WS = "wss://openapi.lbank.com/wss/openapi/public"
BINANCE_REST_BASES = ("https://data-api.binance.vision", "https://api.binance.com")

REST_INTERVALS = {
    "1m": "minute1",
    "5m": "minute5",
    "15m": "minute15",
    "30m": "minute30",
    "1h": "hour1",
    "4h": "hour4",
    "8h": "hour8",
    "12h": "hour12",
    "1d": "day1",
    "1w": "week1",
    "1M": "month1",
}
WS_INTERVALS = {
    "1m": "1min",
    "5m": "5min",
    "15m": "15min",
    "30m": "30min",
    "1h": "1hr",
    "4h": "4hr",
    "1d": "day",
    "1w": "week",
    "1M": "month",
}
WS_INTERVAL_KEYS = {v: k for k, v in WS_INTERVALS.items()}
INTERVAL_MS = {
    "1m": 60_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "4h": 14_400_000,
    "8h": 28_800_000,
    "12h": 43_200_000,
    "1d": 86_400_000,
    "1w": 604_800_000,
}

DEFAULT_SYMBOLS = (
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
    "ADAUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT", "NEARUSDT",
    "SUIUSDT", "APTUSDT", "ARBUSDT", "OPUSDT", "POLUSDT",
    "UNIUSDT", "AAVEUSDT", "LTCUSDT", "BCHUSDT", "ATOMUSDT",
    "FILUSDT", "INJUSDT", "RENDERUSDT", "FETUSDT", "TIAUSDT",
    "SEIUSDT", "SUSDT", "DOGEUSDT", "TONUSDT", "PAXGUSDT",
)
DEFAULT_TIMEFRAMES = ("15m", "1h", "4h")
PAIR_ALIASES = {"ton_usdt": "gram_usdt"}
PAIR_REVERSE_ALIASES = {v: k for k, v in PAIR_ALIASES.items()}

_LIVE_LOCK = threading.RLock()
_LIVE_CANDLES = {}
_LIVE_PRICES = {}
_LIVE_LAST_MSG = 0.0
_LIVE_CONNECTED = False
_STARTED = threading.Event()
_STOP = threading.Event()
_THREAD = None


def to_pair(symbol):
    s = str(symbol or "").strip().upper().replace("/", "").replace("-", "")
    if not s.endswith("USDT") or len(s) <= 4:
        return None
    pair = s[:-4].lower() + "_usdt"
    return PAIR_ALIASES.get(pair, pair)


def _from_pair(pair):
    text = str(pair or "").strip().lower()
    symbol = PAIR_REVERSE_ALIASES.get(text)
    if symbol:
        return symbol
    try:
        base, quote = text.split("_", 1)
        return base.upper() + quote.upper()
    except ValueError:
        return ""


def _parse_kbar_time(value):
    text = str(value or "").strip()
    if not text:
        return 0
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except (TypeError, ValueError):
        return 0


def _request(path, params):
    last_err = None
    headers = {"User-Agent": "BazarBan/1.0", "Accept": "application/json"}
    for base in LBANK_REST_BASES:
        try:
            r = requests.get(base + path, params=params, headers=headers, timeout=20)
            if r.status_code != 200:
                last_err = RuntimeError("HTTP %s from %s" % (r.status_code, base))
                continue
            data = r.json()
            if str(data.get("result")).lower() != "true":
                last_err = RuntimeError("%s: %s" % (base, data.get("msg") or data))
                continue
            return data
        except Exception as e:
            last_err = e
    raise RuntimeError(str(last_err) if last_err else "LBank request failed")


def _request_v3_klines(pair, interval, limit, end_time=None):
    v3_limit = max(1, min(int(limit or 250), 1000))
    step = INTERVAL_MS.get(interval, 3_600_000)
    body = {
        "category": "spot",
        "symbol": pair,
        "interval": interval,
        "limit": v3_limit,
    }
    if end_time:
        body["endTime"] = int(end_time)
        body["startTime"] = int(end_time) - v3_limit * step
    r = requests.post(
        LBANK_V3_REST,
        json=body,
        headers={
            "Content-Type": "application/json",
            "ex-timestamp": str(time.time_ns()),
        },
        timeout=20,
    )
    if r.status_code != 200:
        raise RuntimeError("HTTP %s from LBank V3" % r.status_code)
    data = r.json()
    if int(data.get("code") or 0) != 200:
        raise RuntimeError("LBank V3: %s" % (data.get("message") or data))
    items = (data.get("data") or {}).get("list") or []
    rows = []
    for k in items:
        try:
            ts = int(k.get("timestamp"))
            o, h, l, c, v = (float(k.get("open")), float(k.get("high")),
                             float(k.get("low")), float(k.get("close")),
                             float(k.get("qty") or 0))
            if ts > 0 and min(o, h, l, c) > 0:
                rows.append((ts, o, h, l, c, v))
        except (TypeError, ValueError):
            continue
    rows.sort(key=lambda x: x[0])
    if end_time:
        rows = [k for k in rows if k[0] < int(end_time)]
    return rows[-v3_limit:]


def fetch_klines(symbol, interval="1h", limit=250, end_time=None):
    pair = to_pair(symbol)
    if not pair:
        raise ValueError("invalid LBank symbol")
    lb_type = REST_INTERVALS.get(interval)
    if not lb_type:
        raise ValueError("unsupported LBank interval: %s" % interval)
    limit = max(1, min(int(limit or 250), 2000))
    try:
        rows = _request_v3_klines(pair, interval, limit, end_time=end_time)
        if rows:
            return rows
    except Exception:
        pass
    step = INTERVAL_MS.get(interval, 3_600_000) // 1000
    end_sec = int(end_time / 1000) if end_time else int(time.time())
    start_sec = max(0, end_sec - limit * step)
    data = _request("/v2/kline.do", {
        "symbol": pair,
        "size": limit,
        "type": lb_type,
        "time": start_sec,
    })
    rows = []
    for k in data.get("data") or []:
        try:
            ts = int(k[0])
            if ts < 100_000_000_000:
                ts *= 1000
            o, h, l, c, v = (float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5] or 0))
            if ts > 0 and min(o, h, l, c) > 0:
                rows.append((ts, o, h, l, c, v))
        except (TypeError, ValueError, IndexError):
            continue
    rows.sort(key=lambda x: x[0])
    if end_time:
        rows = [k for k in rows if k[0] < int(end_time)]
    return rows[-limit:]


def fetch_tail(symbol, interval, last_ts, max_loops=6):
    rows_all = []
    end = None
    for _ in range(max_loops):
        rows = fetch_klines(symbol, interval, 1000, end_time=end)
        if not rows:
            break
        rows_all.extend(rows)
        earliest = min(int(k[0]) for k in rows)
        if earliest <= int(last_ts):
            break
        end = earliest
    return [r for r in rows_all if int(r[0]) > int(last_ts)]


def _fetch_binance_klines(symbol, interval, limit):
    last_err = None
    for base in BINANCE_REST_BASES:
        url = "%s/api/v3/klines" % base
        try:
            resp = requests.get(url, params={
                "symbol": str(symbol).upper(), "interval": interval, "limit": int(limit),
            }, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, list) or not data:
                raise RuntimeError("binance invalid response")
            rows = [
                (int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]))
                for k in data
            ]
            tf_ms = INTERVAL_MS.get(interval, 3_600_000)
            if int(time.time() * 1000) - int(rows[-1][0]) > max(2 * tf_ms, 900_000):
                raise RuntimeError("binance klines stale")
            return rows
        except Exception as e:
            last_err = e
    raise last_err


def backfill(symbols=None, timeframes=None, limit=500, workers=6):
    from market_archive import save_candles

    symbols = tuple(symbols or DEFAULT_SYMBOLS)
    timeframes = tuple(timeframes or DEFAULT_TIMEFRAMES)
    jobs = [(sym, tf) for sym in symbols for tf in timeframes]
    stats = {"ok": 0, "failed": 0, "candles": 0, "errors": [], "fallback": 0}

    def run(job):
        sym, tf = job
        try:
            rows = fetch_klines(sym, tf, limit)
            source = "lbank"
        except Exception:
            rows = _fetch_binance_klines(sym, tf, limit)
            source = "binance"
        if rows:
            save_candles("crypto", sym, tf, rows)
        return sym, tf, len(rows), source

    with ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
        futures = {ex.submit(run, job): job for job in jobs}
        for fut in as_completed(futures):
            sym, tf = futures[fut]
            try:
                _, _, count, source = fut.result()
                stats["ok"] += 1
                stats["candles"] += count
                if source != "lbank":
                    stats["fallback"] += 1
                print("[lbank] backfill %s %s: %d candles src=%s" % (sym, tf, count, source), flush=True)
            except Exception as e:
                stats["failed"] += 1
                stats["errors"].append("%s %s: %s" % (sym, tf, e))
                print("[lbank] backfill failed %s %s: %s" % (sym, tf, e), flush=True)
    print("[lbank] backfill done ok=%d failed=%d fallback=%d candles=%d" % (
        stats["ok"], stats["failed"], stats["fallback"], stats["candles"]), flush=True)
    return stats


def live_candle(symbol, interval):
    with _LIVE_LOCK:
        return _LIVE_CANDLES.get(symbol, {}).get(interval)


def live_price(symbol):
    with _LIVE_LOCK:
        return _LIVE_PRICES.get(symbol, 0.0)


def merge_live(symbol, interval, rows):
    out = [list(r) for r in (rows or [])]
    tf_ms = INTERVAL_MS.get(interval, 3_600_000)
    now_ms = int(time.time() * 1000)
    row = live_candle(symbol, interval)
    if row:
        ts, o, h, l, c, v = int(row[0]), float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
        if out:
            last_ts = int(out[-1][0])
            if ts == last_ts:
                out[-1][2] = max(float(out[-1][2]), h)
                out[-1][3] = min(float(out[-1][3]), l)
                out[-1][4] = c
                out[-1][5] = max(float(out[-1][5]), v)
            elif ts > last_ts:
                out.append([ts, o, h, l, c, v])
        else:
            out.append([ts, o, h, l, c, v])
    px = live_price(symbol)
    if px > 0 and out:
        last_ts = int(out[-1][0])
        bucket_ts = now_ms // tf_ms * tf_ms
        if bucket_ts == last_ts:
            out[-1][2] = max(float(out[-1][2]), px)
            out[-1][3] = min(float(out[-1][3]), px)
            out[-1][4] = px
        elif bucket_ts > last_ts and now_ms - bucket_ts < tf_ms:
            prev_c = float(out[-1][4])
            out.append([bucket_ts, prev_c, max(prev_c, px), min(prev_c, px), px, 0.0])
    return [tuple(r) for r in out]


def live_status():
    with _LIVE_LOCK:
        age = time.time() - _LIVE_LAST_MSG if _LIVE_LAST_MSG else None
        return {
            "started": _STARTED.is_set(),
            "connected": _LIVE_CONNECTED,
            "last_message_age": round(age, 1) if age is not None else None,
            "symbols": len(_LIVE_CANDLES),
            "candles": sum(len(v) for v in _LIVE_CANDLES.values()),
        }


def _store_live(symbol, interval, ts, o, h, l, c, v):
    global _LIVE_LAST_MSG
    if not symbol or not interval or ts <= 0 or min(o, h, l, c) <= 0:
        return
    with _LIVE_LOCK:
        _LIVE_CANDLES.setdefault(symbol, {})[interval] = (ts, o, h, l, c, v)
        _LIVE_PRICES[symbol] = c
        _LIVE_LAST_MSG = time.time()


def _handle_message(msg):
    if not isinstance(msg, dict):
        return
    tps = msg.get("tps")
    if isinstance(tps, dict) and str(tps.get("t") or "") == "kline":
        data = msg.get("data") or {}
        symbol = _from_pair(data.get("s"))
        interval = str(data.get("pd") or "")
        if interval not in INTERVAL_MS:
            return
        try:
            ts = int(data.get("t"))
            o, h, l, c, v = (float(data.get("o")), float(data.get("h")),
                             float(data.get("l")), float(data.get("c")),
                             float(data.get("v") or 0))
        except (TypeError, ValueError):
            return
        _store_live(symbol, interval, ts, o, h, l, c, v)
        return
    action = str(msg.get("action") or "").lower()
    if action in ("ping", "pong"):
        return
    if str(msg.get("type") or "") != "kbar":
        return
    k = msg.get("kbar") or {}
    symbol = _from_pair(msg.get("pair"))
    interval = WS_INTERVAL_KEYS.get(str(k.get("slot") or ""))
    if not symbol or not interval:
        return
    ts = _parse_kbar_time(k.get("t"))
    try:
        o, h, l, c, v = (float(k.get("o")), float(k.get("h")), float(k.get("l")),
                         float(k.get("c")), float(k.get("v") or 0))
    except (TypeError, ValueError):
        return
    _store_live(symbol, interval, ts, o, h, l, c, v)


def _subscribe_v3(ws, symbols, intervals):
    pairs = []
    for sym in symbols:
        pair = to_pair(sym)
        if pair and pair not in pairs:
            pairs.append(pair)
    for interval in intervals:
        if interval not in INTERVAL_MS:
            continue
        for i in range(0, len(pairs), 30):
            ws.send(json.dumps({
                "op": "sub",
                "ts": int(time.time() * 1000),
                "tid": "kline-%s-%s" % (interval, uuid.uuid4().hex[:8]),
                "tps": [{
                    "t": "kline",
                    "ch": "spot",
                    "p": {"pairs": pairs[i:i + 30], "pd": interval},
                }],
            }))


def _run_ws(api, url, symbols, intervals):
    import websocket

    global _LIVE_CONNECTED, _LIVE_LAST_MSG

    ws = websocket.create_connection(url, timeout=20, enable_multithread=True)
    ws.settimeout(30)
    if api == "v3":
        _subscribe_v3(ws, symbols, intervals)
    else:
        for sym in symbols:
            pair = to_pair(sym)
            if not pair:
                continue
            for interval in intervals:
                slot = WS_INTERVALS.get(interval)
                if not slot:
                    continue
                ws.send(json.dumps({
                    "action": "subscribe",
                    "subscribe": "kbar",
                    "kbar": slot,
                    "pair": pair,
                }))
    with _LIVE_LOCK:
        _LIVE_CONNECTED = True
        _LIVE_LAST_MSG = time.time()
    print("[lbank] ws connected %s api=%s symbols=%d intervals=%s" % (
        url, api, len(symbols), ",".join(intervals)), flush=True)
    try:
        while not _STOP.is_set():
            try:
                raw = ws.recv()
            except websocket.WebSocketTimeoutException:
                if time.time() - _LIVE_LAST_MSG > 120:
                    raise RuntimeError("LBank ws stale")
                if api == "v3":
                    ws.send(json.dumps({"op": "ping", "ts": int(time.time() * 1000)}))
                else:
                    ws.send(json.dumps({"action": "ping", "ping": uuid.uuid4().hex}))
                continue
            if not raw:
                raise RuntimeError("LBank ws closed")
            try:
                msg = json.loads(raw)
            except (TypeError, ValueError):
                continue
            op = str(msg.get("op") or "").lower()
            action = str(msg.get("action") or "").lower()
            if op == "ping":
                ws.send(json.dumps({"op": "pong", "ts": msg.get("ts")}))
                continue
            if api == "v3" and op == "pong":
                continue
            if action == "ping":
                ws.send(json.dumps({"action": "pong", "pong": msg.get("ping")}))
                continue
            _handle_message(msg)
    finally:
        with _LIVE_LOCK:
            _LIVE_CONNECTED = False
        try:
            ws.close()
        except Exception:
            pass


def _run_forever(symbols, intervals):
    targets = [("v3", LBANK_V3_WS)] + [("v2", u) for u in LBANK_WS_BASES]
    backoff = 5
    idx = 0
    while not _STOP.is_set():
        api, url = targets[idx % len(targets)]
        idx += 1
        try:
            _run_ws(api, url, symbols, intervals)
            backoff = 5
        except Exception as e:
            print("[lbank] ws error %s (%s): %s" % (url, api, e), flush=True)
        if _STOP.is_set():
            break
        time.sleep(backoff)
        backoff = min(backoff * 2, 60)


def start_live(symbols=None, intervals=None):
    global _THREAD
    try:
        import websocket
    except Exception as e:
        print("[lbank] websocket-client unavailable: %s" % e, flush=True)
        return False
    if _STARTED.is_set():
        return True
    symbols = tuple(symbols or DEFAULT_SYMBOLS)
    intervals = tuple(intervals or ("1m", "15m", "1h", "4h"))
    _STOP.clear()
    _STARTED.set()
    _THREAD = threading.Thread(target=_run_forever, args=(symbols, intervals), daemon=True)
    _THREAD.start()
    return True


def stop_live():
    _STOP.set()
    _STARTED.clear()


def _main():
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--backfill", action="store_true")
    p.add_argument("--limit", type=int, default=500)
    p.add_argument("--symbols", default="")
    p.add_argument("--timeframes", default="")
    args = p.parse_args()
    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()] or None
    timeframes = [s.strip() for s in args.timeframes.split(",") if s.strip()] or None
    if args.backfill:
        backfill(symbols, timeframes, args.limit)
    else:
        p.print_help()


if __name__ == "__main__":
    _main()
