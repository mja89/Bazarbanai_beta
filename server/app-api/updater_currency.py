#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
آپدیتر ارزهای جهانی (exchangerate-api)
========================================
هر ۱ ساعت اجرا می‌شود توسط systemd timer.
داده‌ها را از exchangerate-api.com دانلود و در جدول currency ذخیره می‌کند.
"""
import json
import logging
import os
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from urllib.error import HTTPError

from db_helper import update_section

LOG_FILE = "/opt/bazarbanai/app-api/logs/currency_updater.log"
DATA_DIR = "/opt/bazarbanai/app-api"
API_URL = "https://api.exchangerate-api.com/v4/latest/USD"

CURRENCY_NAMES_FA = {
    "EUR": "یورو",
    "GBP": "پوند انگلیس",
    "JPY": "ین ژاپن",
    "CHF": "فرانک سوئیس",
    "CAD": "دلار کانادا",
    "AUD": "دلار استرالیا",
    "CNY": "یوان چین",
    "INR": "روپیه هند",
    "KRW": "ون کره جنوبی",
    "TRY": "لیر ترکیه",
    "RUB": "روبل روسیه",
    "BRL": "رئال برزیل",
    "MXN": "پزو مکزیک",
    "SEK": "کرون سوئد",
    "NOK": "کرون نروژ",
    "DKK": "کرون دانمارک",
    "PLN": "زلوتي لهستان",
    "THB": "بات تایلند",
    "IDR": "روپیه اندونزی",
    "MYR": "رینگیت مالزی",
    "SGD": "دلار سنگاپور",
    "HKD": "دلار هنگ کنگ",
    "TWD": "دلار تایوان",
    "ZAR": "رند آفریقای جنوبی",
    "SAR": "ریال عربستان",
    "AED": "درهم امارات",
    "QAR": "ریال قطر",
    "KWD": "دینار کویت",
    "BHD": "دینار بحرین",
    "OMR": "ریال عمان",
    "JOD": "دینار اردن",
    "EGP": "جور مصر",
    "PKR": "روپیه پاکستان",
    "BDT": "تaka بنگلادش",
    "VND": "dong ویتنام",
    "PHP": "پزو فیلیپین",
    "CZK": "کرون چک",
    "HUF": "فرینگت مجارستان",
    "RON": "لئو رومانی",
    "BGN": "لف بلغارستان",
    "HRK": "کونا کرواسی",
    "ISK": "کرون ایسلند",
    "NZD": "دلار نیوزیلند",
    "XAU": "طلا (اونس)",
    "XAG": "نقره (اونس)",
    "BTC": "بیت‌کوین",
    "ETH": "اتریوم",
}

os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)


def fetch_data():
    req = urllib.request.Request(API_URL, headers={
        "User-Agent": "Mozilla/5.0 BazarBan/1.0",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    try:
        data = fetch_data()
        rates = data.get("rates", {})
        if not rates:
            logging.warning("no currency data received")
            return

        now_ts = int(time.time())

        def write(conn):
            c = conn.cursor()
            c.execute("DELETE FROM currency")
            for code, rate in rates.items():
                name_fa = CURRENCY_NAMES_FA.get(code, code)
                c.execute("""
                    INSERT INTO currency (code, nameFa, rate, changePercent, lastUpdate)
                    VALUES (?,?,?,?,?)
                """, (code, name_fa, rate, 0, now_ts))

        update_section("currency", write)
        logging.info("currency updated (%d items)", len(rates))

    except Exception as e:
        logging.exception("currency update failed: %s", e)


if __name__ == "__main__":
    main()
