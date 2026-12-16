import json
import requests
import logging
from datetime import datetime
from config import (
    BINANCE_BASES,
    TOP_N,
    EXCLUDE_SUFFIX,
    EXCLUDE_BASES,
    COINGECKO_API_KEY,
    CRYPTO_URL,
    VS_CURRENCY,
    ORDER,
    PER_PAGE,
    PAGE,
    CRYPTO_OUTPUT_FILE,
    CRYPTO_LOG_FILE,
    TIMEOUT
)
from db_helper import update_section
from market_archive import save_candles, save_ticks
import time

logging.basicConfig(
    filename=CRYPTO_LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

# نام انگلیسی برای نمادهای معروف — Binance فقط نماد می‌دهد نه نام
SYMBOL_NAMES = {
    "BTC": "Bitcoin", "ETH": "Ethereum", "USDT": "Tether", "USDC": "USD Coin",
    "BNB": "BNB", "XRP": "XRP", "SOL": "Solana", "DOGE": "Dogecoin",
    "ADA": "Cardano", "TRX": "TRON", "AVAX": "Avalanche", "DOT": "Polkadot",
    "LINK": "Chainlink", "LTC": "Litecoin", "BCH": "Bitcoin Cash",
    "SHIB": "Shiba Inu", "SUI": "Sui", "UNI": "Uniswap", "NEAR": "NEAR Protocol",
    "ATOM": "Cosmos", "ETC": "Ethereum Classic", "ICP": "Internet Computer",
    "FIL": "Filecoin", "AAVE": "Aave", "ALGO": "Algorand", "XLM": "Stellar",
    "XMR": "Monero",
}


def fetch_binance_ticker():
    """تایکر ۲۴ ساعته همه نمادها — چند آدرس جایگزین"""
    last_err = None
    for base in BINANCE_BASES:
        url = f"{base}/api/v3/ticker/24hr"
        try:
            r = requests.get(url, timeout=TIMEOUT)
            if r.status_code != 200:
                last_err = RuntimeError(f"{url} → HTTP {r.status_code}")
                continue
            data = r.json()
            if not isinstance(data, list):
                last_err = RuntimeError(f"پاسخ غیرمنتظره از {base}")
                continue
            return data
        except Exception as e:
            last_err = e
    raise last_err


def build_from_binance():
    tickers = fetch_binance_ticker()
    coins = []
    for t in tickers:
        sym = t.get("symbol", "")
        if not sym.endswith("USDT"):
            continue
        base = sym[:-4]
        if (len(base) > 3 and base.endswith(EXCLUDE_SUFFIX)) or base in EXCLUDE_BASES:
            continue
        if base.startswith("1000"):
            continue
        try:
            price = float(t.get("lastPrice"))
            change = float(t.get("priceChangePercent"))
            volume = float(t.get("quoteVolume"))
        except (TypeError, ValueError):
            continue
        if price <= 0:
            continue
        coins.append({"base": base, "price": price, "change": change, "volume": volume})

    coins.sort(key=lambda c: c["volume"], reverse=True)
    top = coins[:TOP_N]

    # تتر جفت USDT ندارد؛ با قیمت ثابت ~۱ دلار در رتبه ۳ مثل کوین‌گیکو قرار می‌گیرد
    usdt = {"base": "USDT", "price": 1.0, "change": 0.0, "volume": 0.0}
    top.insert(min(2, len(top)), usdt)

    output = {
        "success": True,
        "source": "binance",
        "updated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(top),
        "data": {}
    }
    for i, c in enumerate(top, start=1):
        output["data"][c["base"]] = {
            "name": SYMBOL_NAMES.get(c["base"], c["base"]),
            "symbol": c["base"],
            "price": c["price"],
            "change_percent_24h": c["change"],
            "market_cap": 0.0,
            "volume_24h": c["volume"],
            "rank": i
        }
    return output


def build_from_coingecko():
    """fallback وقتی Binance در دسترس نباشد"""
    headers = {
        "x-cg-demo-api-key": COINGECKO_API_KEY,
        "accept": "application/json"
    }
    params = {
        "vs_currency": VS_CURRENCY,
        "order": ORDER,
        "per_page": PER_PAGE,
        "page": PAGE,
        "sparkline": "false",
        "price_change_percentage": "24h"
    }
    r = requests.get(CRYPTO_URL, headers=headers, params=params, timeout=TIMEOUT)
    if r.status_code != 200:
        raise RuntimeError(f"CoinGecko HTTP {r.status_code}")
    coins = r.json()
    output = {
        "success": True,
        "source": "coingecko",
        "updated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(coins),
        "data": {}
    }
    for coin in coins:
        output["data"][coin["id"]] = {
            "name": coin["name"],
            "symbol": coin["symbol"].upper(),
            "price": coin["current_price"],
            "change_percent_24h": coin.get("price_change_percentage_24h"),
            "market_cap": coin["market_cap"],
            "volume_24h": coin["total_volume"],
            "rank": coin["market_cap_rank"]
        }
    return output


def save_json(output):
    """ذخیره JSON برای سازگاری"""
    with open(CRYPTO_OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


def save_sqlite(output):
    """ذخیره در دیتابیس SQLite — سازگار با Room"""
    now_ms = int(datetime.utcnow().timestamp() * 1000)
    
    NAME_FA = {
        "BTC": "بیت‌کوین", "ETH": "اتریوم", "USDT": "تتر", "BNB": "بایننس کوین",
        "USDC": "یو‌اس‌دی کوین", "XRP": "ریپل", "SOL": "سولانا", "TRX": "ترون",
        "DOGE": "دوج‌کوین", "ADA": "کاردانو", "AVAX": "آوالانچ", "DOT": "پولکادات",
        "LINK": "چین‌لینک", "LTC": "لایت‌کوین", "BCH": "بیت‌کوین کش",
        "SHIB": "شیبا اینو", "SUI": "سویی", "UNI": "یونی‌سواپ", "NEAR": "نیر پروتکل",
        "ATOM": "کازماس", "ETC": "اتریوم کلاسیک", "ICP": "اینترنت کامپیوتر",
        "FIL": "فایل‌کوین", "AAVE": "آوه", "ALGO": "الگورند", "XLM": "استلار",
        "XMR": "مونرو"
    }
    
    def write(conn):
        c = conn.cursor()
        c.execute("DELETE FROM crypto")
        
        rows = []
        for symbol, item in output.get("data", {}).items():
            rows.append((
                symbol,
                symbol,
                item.get("name", ""),
                NAME_FA.get(symbol, item.get("name", "")),
                item.get("price", 0),
                item.get("change_percent_24h", 0),
                item.get("market_cap", 0),
                item.get("volume_24h", 0),
                now_ms
            ))
        
        c.executemany(
            "INSERT INTO crypto (id, symbol, name, nameFa, price, changePercent24h, marketCap, volume24h, lastUpdate) VALUES (?,?,?,?,?,?,?,?,?)",
            rows
        )
        conn.commit()
    
    update_section("crypto", write)


def update_crypto():
    try:
        output = build_from_binance()
    except Exception as e:
        logging.warning("Binance در دسترس نبود: %s → fallback CoinGecko", e)
        try:
            output = build_from_coingecko()
        except Exception as e2:
            logging.error(str(e2))
            print(e2)
            return
    
    save_json(output)
    save_sqlite(output)

    # آرشیو دائمی کندل‌های کریپتو (۳۰ نماد ثابت)
    try:
        import server as S
        from concurrent.futures import ThreadPoolExecutor, as_completed
        symbols = sorted(S.SIGNAL_ALLOWED_SYMBOLS)
        def collect(pair):
            sym, tf = pair
            rows = S.fetch_binance_klines(sym, tf, 250)
            save_candles("crypto", sym, tf, rows)
            return len(rows)
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = {pool.submit(collect, (s, tf)): (s, tf) for s in symbols for tf in ("5m", "15m", "1h", "4h", "1d")}
            for f in as_completed(jobs):
                try:
                    f.result()
                except Exception:
                    pass
        # تیک‌های نمایشی
        try:
            import json, urllib.request
            for base in S.BINANCE_BASES:
                try:
                    req = urllib.request.Request(base + "/api/v3/ticker/price", headers={"User-Agent": "BazarBan/1.0"})
                    with urllib.request.urlopen(req, timeout=25) as r:
                        data = json.load(r)
                    save_ticks("crypto", {x["symbol"]: x["price"] for x in data if x.get("symbol") in symbols})
                    break
                except Exception:
                    pass
        except Exception:
            pass
    except Exception as e:
        logging.warning("archive error: %s", e)

    logging.info("crypto updated (source=%s, count=%s)", output.get("source"), output.get("count"))


if __name__ == "__main__":
    update_crypto()
