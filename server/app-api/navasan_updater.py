import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
import updater_market as U
import updater_persian_price_crypto as P
from db_helper import update_section
from db_schema import get_db, init_db

ENV_FILE = "/root/.bazarban_navasan.env"
STATE_FILE = "/opt/bazarbanai/data/navasan_state.json"
API_URL = "http://api.navasan.tech/latest/"
MAX_PER_KEY = 120
THROTTLE_SEC = 420
FALLBACK_AFTER_SEC = 3600
TEHRAN = timezone(timedelta(hours=3, minutes=30))

TEHRAN_MAP = {
    "price_dollar_rl": ("usd_sell", 10, "دلار آزاد"),
    "price_eur": ("eur", 10, "یورو"),
    "price_aed": ("aed_sell", 10, "درهم امارات"),
    "geram18": ("18ayar", 10, "طلای ۱۸ عیار"),
    "price_try": ("try", 10, "لیر ترکیه"),
    "price_tether": ("usdt", 10, "تتر"),
    "mesghal": ("abshodeh", 10000, "مثقال طلا"),
    "gerami": ("gerami", 10000, "سکه گرمی"),
    "nim": ("nim", 10000, "نیم سکه"),
    "rob": ("rob", 10000, "ربع سکه"),
    "sekeb": ("bahar", 10000, "سکه بهار آزادی"),
    "sekee": ("sekkeh", 10000, "سکه امامی"),
    "ons": ("usd_xau", 1, "اونس طلا"),
}

CRYPTO_MAP = {
    "bch": ("BCH", "بیت کوین کش", "Bitcoin Cash", "crypto"),
    "btc": ("BTC", "بیت کوین", "Bitcoin", "crypto"),
    "dash": ("DASH", "دش", "Dash", "crypto"),
    "eos": ("EOS", "ای او اس", "EOS", "crypto"),
    "eth": ("ETH", "اتریوم", "Ethereum", "crypto"),
    "ltc": ("LTC", "لایت کوین", "Litecoin", "crypto"),
    "xrp": ("XRP", "ریپل", "XRP", "crypto"),
    "usdt": ("USDT", "تتر", "Tether", "stablecoin"),
    "bnb": ("BNB", "بایننس کوین", "BNB", "crypto"),
    "doge": ("DOGE", "دوج کوین", "Dogecoin", "crypto"),
    "sol": ("SOL", "سولانا", "Solana", "crypto"),
    "ada": ("ADA", "کاردانو", "Cardano", "crypto"),
    "shib": ("SHIB", "شیبا اینو", "Shiba Inu", "crypto"),
    "avax": ("AVAX", "آوالانچ", "Avalanche", "crypto"),
    "matic": ("MATIC", "متیک", "Polygon", "crypto"),
    "dot": ("DOT", "پولکادات", "Polkadot", "crypto"),
    "xlm": ("XLM", "استلار", "Stellar", "crypto"),
    "ton": ("GRAM", "گرام", "Gram", "crypto"),
    "trx": ("TRX", "ترون", "TRON", "crypto"),
    "uni": ("UNI", "یونی سواپ", "Uniswap", "crypto"),
    "link": ("LINK", "چین لینک", "Chainlink", "crypto"),
    "atom": ("ATOM", "کازماس", "Cosmos", "crypto"),
    "xmr": ("XMR", "مونرو", "Monero", "crypto"),
    "etc": ("ETC", "اتریوم کلاسیک", "Ethereum Classic", "crypto"),
    "fil": ("FIL", "فایل کوین", "Filecoin", "crypto"),
    "icp": ("ICP", "آی سی پی", "Internet Computer", "crypto"),
    "hbar": ("HBAR", "هدرا", "Hedera", "crypto"),
    "vet": ("VET", "وی چین", "VeChain", "crypto"),
    "near": ("NEAR", "نیر پروتکل", "NEAR Protocol", "crypto"),
    "qnt": ("QNT", "کوانت", "Quant", "crypto"),
    "mkr": ("MKR", "میکر", "Maker", "crypto"),
    "aave": ("AAVE", "آوه", "Aave", "crypto"),
    "grt": ("GRT", "گراف", "The Graph", "crypto"),
    "algo": ("ALGO", "الگورند", "Algorand", "crypto"),
    "axs": ("AXS", "اکسی", "Axie Infinity", "crypto"),
    "stx": ("STX", "استک", "Stacks", "crypto"),
    "egld": ("EGLD", "مولتیورس", "MultiversX", "crypto"),
    "sand": ("SAND", "سندباکس", "The Sandbox", "crypto"),
    "theta": ("THETA", "تتا", "Theta", "crypto"),
}


def tehran_day():
    return (int(time.time()) + 12600) // 86400


def load_keys():
    values = {}
    with open(ENV_FILE, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return [values[name] for name in ("ALT_API_KEY_1", "ALT_API_KEY_2") if values.get(name)]


def fresh_state():
    return {
        "day": tehran_day(),
        "counts": {"1": 0, "2": 0},
        "active": 1,
        "last_attempt": 0,
        "last_success": 0,
        "last_fallback": 0,
    }


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as handle:
            state = json.load(handle)
        if state.get("day") != tehran_day():
            return fresh_state()
        defaults = fresh_state()
        for key, value in defaults.items():
            state.setdefault(key, value)
        return state
    except Exception as error:
        print("navasan state reset:", type(error).__name__)
        return fresh_state()


def save_state(state):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(STATE_FILE))
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    os.replace(tmp, STATE_FILE)


def fetch(key):
    url = API_URL + "?api_key=" + quote(key) + "&dollar_rate=true"
    request = Request(url, headers={"User-Agent": "BazarbanUpdater/1.0"})
    with urlopen(request, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))


def stamped(entry, generated):
    timestamp = int(entry.get("timestamp") or 0)
    return datetime.fromtimestamp(timestamp, TEHRAN).strftime("%Y-%m-%d %H:%M:%S") if timestamp else generated


def percent_change(value, change):
    previous = value - change
    return (change / previous * 100.0) if previous > 0 else 0.0


def build_tehran(raw):
    generated = datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M:%S")
    data = {"success": True, "source": "navasan", "updated_at": generated, "count": 0, "data": {}}
    for name, (item, factor, title) in TEHRAN_MAP.items():
        entry = raw.get(item)
        if not entry:
            continue
        try:
            price = float(entry["value"]) * factor
            change_raw = entry.get("change")
            change = float(change_raw) * factor if change_raw not in (None, "") else 0.0
            data["data"][name] = {
                "title": title,
                "price": price,
                "change": change,
                "change_percent": percent_change(price, change),
                "updated_at": stamped(entry, generated),
            }
        except Exception as error:
            print("navasan tehran item", name, type(error).__name__)
    data["count"] = len(data["data"])
    return data


def build_crypto(raw):
    generated = datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for item, (symbol, name, name_en, kind) in CRYPTO_MAP.items():
        entry = raw.get(item)
        if not entry:
            continue
        try:
            price_toman = float(entry["value"])
            change_toman = float(entry["change"]) if entry.get("change") not in (None, "") else 0.0
            toman_pct = percent_change(price_toman, change_toman)
            price_usd = float(entry.get("dollar_rate") or 0)
            usd_pct_raw = entry.get("dollar_rate_24h_change")
            usd_pct = float(usd_pct_raw) if usd_pct_raw not in (None, "") else toman_pct
            if symbol == "USDT":
                price_usd = 1.0
                usd_pct = toman_pct
            rows.append((
                symbol, name, name_en, "", kind, price_toman, price_usd,
                toman_pct, usd_pct, 0.0, stamped(entry, generated),
            ))
        except Exception as error:
            print("navasan crypto item", item, type(error).__name__)
    return {
        "success": True,
        "source": "navasan",
        "updated_at": generated,
        "count": len(rows),
        "data": rows,
    }


def save_crypto_json(data):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(config.PERSIAN_PRICE_CRYPTO_FILE))
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, config.PERSIAN_PRICE_CRYPTO_FILE)


def save_crypto_sqlite(data):
    def write(conn):
        cursor = conn.cursor()
        cursor.execute("DELETE FROM crypto_market")
        cursor.executemany(
            "INSERT INTO crypto_market"
            " (symbol,name,nameEn,icon,type,priceToman,priceUsd,changeToman,changeUsd,volumeIrt,updatedAt)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            data["data"],
        )
        conn.commit()
    update_section("crypto_market", write)


def run_fallbacks():
    try:
        U.main()
    except Exception as error:
        print("tgju fallback", type(error).__name__, str(error)[:120])
    try:
        P.main()
    except Exception as error:
        print("persian crypto fallback", type(error).__name__, str(error)[:120])


def maybe_fallback(state, now):
    if now - int(state["last_success"]) <= FALLBACK_AFTER_SEC:
        return False
    if now - int(state["last_fallback"]) < THROTTLE_SEC:
        return False
    state["last_fallback"] = now
    save_state(state)
    run_fallbacks()
    print("navasan fallback triggered")
    return True


def main():
    init_db()
    state = load_state()
    now = int(time.time())
    keys = load_keys()
    if len(keys) < 2:
        print("navasan keys missing")
        maybe_fallback(state, now)
        return
    if now - int(state["last_attempt"]) < THROTTLE_SEC:
        maybe_fallback(state, now)
        return
    active = int(state["active"]) if int(state["active"]) in (1, 2) else 1
    if int(state["counts"].get(str(active), 0)) >= MAX_PER_KEY:
        active = 2 if active == 1 else 1
    if int(state["counts"].get(str(active), 0)) >= MAX_PER_KEY:
        state["last_attempt"] = now
        save_state(state)
        print("navasan quota exhausted")
        maybe_fallback(state, now)
        return
    try:
        raw = fetch(keys[active - 1])
    except HTTPError as error:
        print("navasan HTTP", error.code)
        state["last_attempt"] = now
        if error.code in (401, 429, 503):
            state["active"] = 2 if active == 1 else 1
        save_state(state)
        maybe_fallback(state, now)
        return
    except Exception as error:
        print("navasan fetch", type(error).__name__, str(error)[:120])
        state["last_attempt"] = now
        save_state(state)
        maybe_fallback(state, now)
        return
    tehran = build_tehran(raw)
    crypto = build_crypto(raw)
    if tehran["count"] < 10 or crypto["count"] < 30:
        print("navasan incomplete tehran=", tehran["count"], "crypto=", crypto["count"])
        state["last_attempt"] = now
        save_state(state)
        maybe_fallback(state, now)
        return
    state["counts"][str(active)] = int(state["counts"].get(str(active), 0)) + 1
    state["last_attempt"] = now
    state["active"] = 2 if state["counts"][str(active)] >= MAX_PER_KEY else active
    save_state(state)
    try:
        U.attach_pct_changes(tehran)
        U.save_json(tehran)
        U.save_sqlite(tehran)
        U.record_snapshot(tehran)
        U.save_closed_tehran_candles()
        save_crypto_json(crypto)
        save_crypto_sqlite(crypto)
        state["last_success"] = now
        save_state(state)
        print("navasan ok key=", active, "tehran=", tehran["count"], "crypto=", crypto["count"], "counts=", state["counts"])
    except Exception as error:
        print("navasan write", type(error).__name__, str(error)[:120])


if __name__ == "__main__":
    main()
