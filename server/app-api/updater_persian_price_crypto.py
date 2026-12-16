import json
import logging
import os
import tempfile
from datetime import datetime
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

import config
from db_helper import update_section

os.makedirs(os.path.dirname(config.PERSIAN_PRICE_CRYPTO_LOG), exist_ok=True)

logging.basicConfig(
    filename=config.PERSIAN_PRICE_CRYPTO_LOG,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

WALLEX_URL = "https://api.wallex.ir/v1/markets"

ASSETS = {
    "USDT":  {"fa": "تتر",            "en": "Tether",    "type": "stablecoin", "tmn": "USDTTMN",  "usdt": None},
    "USDC":  {"fa": "یو اس دی کوین",  "en": "USD Coin",  "type": "stablecoin", "tmn": "USDCTMN",  "usdt": "USDCUSDT"},
    "USDS":  {"fa": "یو اس دی اس",    "en": "USDS",      "type": "stablecoin", "tmn": "USDSTMN",  "usdt": "USDSUSDT"},
    "BTC":   {"fa": "بیت کوین",       "en": "Bitcoin",   "type": "crypto",     "tmn": "BTCTMN",   "usdt": "BTCUSDT"},
    "ETH":   {"fa": "اتریوم",         "en": "Ethereum",  "type": "crypto",     "tmn": "ETHTMN",   "usdt": "ETHUSDT"},
    "BNB":   {"fa": "بایننس کوین",    "en": "BNB",       "type": "crypto",     "tmn": "BNBTMN",   "usdt": "BNBUSDT"},
    "TRX":   {"fa": "ترون",           "en": "TRON",      "type": "crypto",     "tmn": "TRXTMN",   "usdt": "TRXUSDT"},
    "SOL":   {"fa": "سولانا",         "en": "Solana",    "type": "crypto",     "tmn": "SOLTMN",   "usdt": "SOLUSDT"},
    "GRAM":  {"fa": "گرام",           "en": "GRAM",      "type": "crypto",     "tmn": "GRAMTMN",  "usdt": "GRAMUSDT"},
    "SHIB":  {"fa": "شیبا اینو",      "en": "Shiba Inu", "type": "crypto",     "tmn": "SHIBTMN",  "usdt": "SHIBUSDT"},
    "DOGE":  {"fa": "دوج کوین",       "en": "Dogecoin",  "type": "crypto",     "tmn": "DOGETMN",  "usdt": "DOGEUSDT"},
    "PEPE":  {"fa": "پپه",            "en": "Pepe",      "type": "crypto",     "tmn": "PEPETMN",  "usdt": "PEPEUSDT"},
}

PREV_FILE = "/opt/bazarbanai/app-api/crypto_market_prev.json"


def fetch_wallex():
    try:
        req = Request(WALLEX_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
        return data.get("result", {}).get("symbols", {})
    except Exception as e:
        logging.error(f"wallex: {e}")
        return {}


def parse_price(val):
    try:
        s = str(val).replace("-", "").strip()
        if not s or s == "-":
            return 0
        return float(s)
    except (ValueError, TypeError):
        return 0


def load_prev():
    try:
        with open(PREV_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_prev(data):
    prev = {}
    for sym, item in data.get("data", {}).items():
        prev[sym] = {
            "price_toman": item["price_toman"],
            "price_usd": item["price_usd"],
        }
    fd, tmp = tempfile.mkstemp(dir="/opt/bazarbanai/app-api")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(prev, f, ensure_ascii=False)
    os.replace(tmp, PREV_FILE)


def save_json(data):
    """ذخیره JSON برای سازگاری"""
    fd, tmp = tempfile.mkstemp(
        dir=os.path.dirname(config.PERSIAN_PRICE_CRYPTO_FILE)
    )
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, config.PERSIAN_PRICE_CRYPTO_FILE)


def save_sqlite(data):
    """ذخیره در دیتابیس SQLite — سازگار با Room"""
    now = data.get("updated_at", "")
    
    def write(conn):
        c = conn.cursor()
        c.execute("DELETE FROM crypto_market")
        
        rows = []
        for symbol, item in data.get("data", {}).items():
            rows.append((
                symbol,
                item.get("name", ""),
                item.get("name_en", ""),
                item.get("icon", ""),
                item.get("type", ""),
                item.get("price_toman", 0),
                item.get("price_usd", 0),
                item.get("change_toman", 0),
                item.get("change_usd", 0),
                item.get("volume_irt", 0),
                now
            ))
        
        c.executemany(
            "INSERT INTO crypto_market (symbol, name, nameEn, icon, type, priceToman, priceUsd, changeToman, changeUsd, volumeIrt, updatedAt) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            rows
        )
        conn.commit()
    
    update_section("crypto_market", write)


def build(symbols, prev):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    items = {}

    binance_prices = {}
    binance_changes = {}
    try:
        with open("/opt/bazarbanai/app-api/crypto.json", "r", encoding="utf-8") as f:
            bd = json.load(f)
        for sym, item in bd.get("data", {}).items():
            binance_prices[sym] = item.get("price", 0)
            binance_changes[sym] = item.get("change_percent_24h", 0)
    except Exception:
        pass

    usdttmn = parse_price(symbols.get("USDTTMN", {}).get("stats", {}).get("lastPrice", 0))
    if usdttmn <= 0:
        usdttmn = prev.get("USDT", {}).get("price_toman", 0) / max(prev.get("USDT", {}).get("price_usd", 1.0), 0.01)

    for sym, meta in ASSETS.items():
        price_usd = binance_prices.get(sym, 0)
        change_usd = binance_changes.get(sym, 0)

        tmn_pair = symbols.get(meta["tmn"], {})
        tmn_stats = tmn_pair.get("stats", {})
        price_toman = parse_price(tmn_stats.get("lastPrice", 0))
        change_toman = tmn_stats.get("24h_ch", 0) or 0

        if sym == "USDT":
            price_usd = 1.0
            change_usd = change_toman

        if sym == "USDS":
            price_usd = 1.0
            change_usd = 0.0

        if price_toman <= 0 and price_usd > 0 and usdttmn > 0:
            price_toman = price_usd * usdttmn

        if sym != "USDT" and price_usd <= 0:
            continue

        items[sym] = {
            "symbol": sym,
            "name": meta["fa"],
            "name_en": meta["en"],
            "icon": "",
            "type": meta["type"],
            "price_toman": price_toman,
            "price_usd": price_usd,
            "change_toman": change_toman,
            "change_usd": change_usd,
            "volume_irt": 0,
            "updated_at": now,
        }

    usdt_toman = items.get("USDT", {}).get("price_toman", 0)

    return {
        "success": True,
        "source": "persian",
        "updated_at": now,
        "usdt_toman": usdt_toman,
        "data": items,
    }


def main():
    try:
        symbols = fetch_wallex()
        if not symbols:
            logging.error("wallex returned empty")
            return

        prev = load_prev()
        data = build(symbols, prev)
        save_json(data)
        save_sqlite(data)
        save_prev(data)

        usdt_t = data["usdt_toman"]
        count = len(data["data"])
        logging.info(f"crypto updated — USDT={usdt_t} items={count} source=wallex")
    except (HTTPError, URLError) as e:
        logging.error(str(e))
    except Exception as e:
        logging.exception(e)


if __name__ == "__main__":
    main()
