#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
آپدیتر بورس تهران (BrsApi)
===========================
هر ۵ دقیقه اجرا می‌شود توسط systemd timer.
فقط در ساعات کاری بورس (شنبه-چهارشنبه ۰۹:۰۰-۱۴:۰۰) اپدیت می‌کند.
"""
import json
import logging
import os
import urllib.request
from datetime import datetime, timezone, timedelta
from urllib.error import HTTPError

from db_helper import update_section

LOG_FILE = "/opt/bazarbanai/app-api/logs/stock_updater.log"
DATA_DIR = "/opt/bazarbanai/app-api"
API_KEY = "BZ769hqj2meLRBYJh8QPAGrk9MBgU7s3"
API_URL = f"https://Api.BrsApi.ir/Tsetmc/AllSymbols.php?key={API_KEY}"

TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))

IRAN_HOLIDAYS_2026 = [
    "2026-03-20", "2026-03-21", "2026-03-22", "2026-03-23",
    "2026-03-24", "2026-03-25", "2026-03-26", "2026-03-27",
    "2026-03-28", "2026-03-29", "2026-03-30", "2026-03-31",
    "2026-04-01",
    "2026-04-02",
    "2026-06-04",
    "2026-08-25",
    "2026-09-01",
    "2026-09-02",
    "2026-10-14",
    "2026-10-24",
    "2026-11-03",
    "2026-11-04",
    "2026-12-04",
    "2026-12-13",
]

os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)


def is_market_open():
    now = datetime.now(TEHRAN_TZ)
    weekday = now.weekday()
    hour = now.hour
    minute = now.minute
    date_str = now.strftime("%Y-%m-%d")

    if weekday in (3, 4):
        return False

    if date_str in IRAN_HOLIDAYS_2026:
        return False

    current_minutes = hour * 60 + minute
    market_open = 9 * 60
    market_close = 14 * 60

    if current_minutes < market_open or current_minutes >= market_close:
        return False

    return True


def fetch_data():
    req = urllib.request.Request(API_URL, headers={
        "User-Agent": "Mozilla/5.0 BazarBan/1.0",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def parse_stock(obj):
    buy_rows = []
    for i in range(1, 6):
        buy_rows.append({
            "count": obj.get(f"zd{i}", 0),
            "volume": obj.get(f"qd{i}", 0),
            "price": obj.get(f"pd{i}", 0),
        })
    sell_rows = []
    for i in range(1, 6):
        sell_rows.append({
            "count": obj.get(f"zo{i}", 0),
            "volume": obj.get(f"qo{i}", 0),
            "price": obj.get(f"po{i}", 0),
        })

    return {
        "symbol": obj.get("l18", ""),
        "name": obj.get("l30", ""),
        "isin": obj.get("isin", ""),
        "id": obj.get("id", 0),
        "industry": obj.get("cs", ""),
        "industryId": obj.get("cs_id", 0),
        "totalShares": obj.get("z", 0),
        "baseVolume": obj.get("bvol", 0),
        "marketValue": obj.get("mv", 0),
        "eps": obj.get("eps", 0),
        "pe": obj.get("pe", 0),
        "minAllowed": obj.get("tmin", 0),
        "maxAllowed": obj.get("tmax", 0),
        "minPrice": obj.get("pmin", 0),
        "maxPrice": obj.get("pmax", 0),
        "yesterdayPrice": obj.get("py", 0),
        "firstPrice": obj.get("pf", 0),
        "lastPrice": obj.get("pl", 0),
        "lastPriceChange": obj.get("plc", 0),
        "lastPriceChangePercent": obj.get("plp", 0),
        "closePrice": obj.get("pc", 0),
        "closePriceChange": obj.get("pcc", 0),
        "closePriceChangePercent": obj.get("pcp", 0),
        "tradeCount": obj.get("tno", 0),
        "tradeVolume": obj.get("tvol", 0),
        "tradeValue": obj.get("tval", 0),
        "buyIndividualCount": obj.get("Buy_CountI", 0),
        "buyInstitutionalCount": obj.get("Buy_CountN", 0),
        "sellIndividualCount": obj.get("Sell_CountI", 0),
        "sellInstitutionalCount": obj.get("Sell_CountN", 0),
        "buyIndividualVolume": obj.get("Buy_I_Volume", 0),
        "buyInstitutionalVolume": obj.get("Buy_N_Volume", 0),
        "sellIndividualVolume": obj.get("Sell_I_Volume", 0),
        "sellInstitutionalVolume": obj.get("Sell_N_Volume", 0),
        "buyRowsJson": json.dumps(buy_rows, ensure_ascii=False),
        "sellRowsJson": json.dumps(sell_rows, ensure_ascii=False),
        "time": obj.get("time", ""),
    }


def main():
    if not is_market_open():
        print("market closed")
        return

    try:
        raw = fetch_data()
        stocks = [parse_stock(item) for item in raw if item.get("l18") and item.get("pc", 0) > 0]

        if not stocks:
            logging.warning("no stock data received")
            return

        def write(conn):
            c = conn.cursor()
            c.execute("DELETE FROM stock")
            for s in stocks:
                c.execute("""
                    INSERT INTO stock (symbol, name, isin, id, industry, industryId,
                        totalShares, baseVolume, marketValue, eps, pe,
                        minAllowed, maxAllowed, minPrice, maxPrice,
                        yesterdayPrice, firstPrice, lastPrice, lastPriceChange, lastPriceChangePercent,
                        closePrice, closePriceChange, closePriceChangePercent,
                        tradeCount, tradeVolume, tradeValue,
                        buyIndividualCount, buyInstitutionalCount, sellIndividualCount, sellInstitutionalCount,
                        buyIndividualVolume, buyInstitutionalVolume, sellIndividualVolume, sellInstitutionalVolume,
                        buyRowsJson, sellRowsJson, time)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        s["symbol"], s["name"], s["isin"], s["id"], s["industry"], s["industryId"],
                        s["totalShares"], s["baseVolume"], s["marketValue"], s["eps"], s["pe"],
                        s["minAllowed"], s["maxAllowed"], s["minPrice"], s["maxPrice"],
                        s["yesterdayPrice"], s["firstPrice"], s["lastPrice"], s["lastPriceChange"], s["lastPriceChangePercent"],
                        s["closePrice"], s["closePriceChange"], s["closePriceChangePercent"],
                        s["tradeCount"], s["tradeVolume"], s["tradeValue"],
                        s["buyIndividualCount"], s["buyInstitutionalCount"], s["sellIndividualCount"], s["sellInstitutionalCount"],
                        s["buyIndividualVolume"], s["buyInstitutionalVolume"], s["sellIndividualVolume"], s["sellInstitutionalVolume"],
                        s["buyRowsJson"], s["sellRowsJson"], s["time"],
                    ))

        update_section("stock", write)
        logging.info("stock updated (%d items)", len(stocks))

    except Exception as e:
        logging.exception("stock update failed: %s", e)


if __name__ == "__main__":
    main()
