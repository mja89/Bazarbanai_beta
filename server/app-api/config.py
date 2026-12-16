import os
API_URL = (
    "https://api.tgju.org/v1/market/tmp?"
    "keys=price_dollar_rl,price_eur,price_aed,price_try,"
    "geram18,geram24,mesghal,ons,sekee,sekeb,nim,rob,gerami,"
    "price_tether,"
    "oil,oil_brent"
)
OUTPUT_FILE = os.environ.get("MARKET_OUTPUT_FILE", "market.json")
TMP_FILE = os.environ.get("MARKET_TMP_FILE", "market.json.tmp")
TIMEOUT = 20
HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json"
}
LOG_FILE = os.environ.get("UPDATER_LOG_FILE", "logs/updater.log")

# ارز دیجیتال — منبع اصلی: Binance (تایکر ۲۴ ساعته همه نمادها، بدون نیاز به کلید)
BINANCE_BASES = [
    "https://data-api.binance.vision",
    "https://api.binance.com",
    "https://api.binance.us",
]
TOP_N = 250
# نمادهای لوریج‌شده و استیبل‌کوین‌های فرعی که در فهرست نمایش داده نمی‌شوند
EXCLUDE_SUFFIX = ("UP", "DOWN")
EXCLUDE_BASES = {
    "FDUSD", "TUSD", "USDP", "DAI", "BUSD", "AEUR", "EURI", "EURT",
    "PYUSD", "USDE", "USDS", "USD1", "EURCV", "USDR", "USDLR", "BTCDOM",
}

# فارکس — نرخ و تغییر ۲۴ ساعته (یاهو اصلی → Twelve Data پشتیبان → CDN آخرین راه)
TWELVEDATA_API_KEY = "ba6af4151b5443909ae5e752da09fa3d"
FOREX_OUTPUT_FILE = os.environ.get("FOREX_OUTPUT_FILE", "forex.json")
FOREX_LOG_FILE = os.environ.get("FOREX_LOG_FILE", "logs/forex_updater.log")
# (جفت‌ارز, نماد یاهو, نماد Twelve Data, نام فارسی)
FOREX_PAIRS = [
    ("EUR/USD", "EURUSD=X", "EUR/USD", "یورو/دلار"),
    ("GBP/USD", "GBPUSD=X", "GBP/USD", "پوند/دلار"),
    ("USD/JPY", "USDJPY=X", "USD/JPY", "دلار/ین"),
    ("USD/CHF", "USDCHF=X", "USD/CHF", "دلار/فرانک"),
    ("USD/CAD", "USDCAD=X", "USD/CAD", "دلار/دلار کانادا"),
    ("AUD/USD", "AUDUSD=X", "AUD/USD", "دلار استرالیا/دلار"),
    ("NZD/USD", "NZDUSD=X", "NZD/USD", "دلار نیوزیلند/دلار"),
    ("EUR/GBP", "EURGBP=X", "EUR/GBP", "یورو/پوند"),
    ("EUR/JPY", "EURJPY=X", "EUR/JPY", "یورو/ین"),
    ("GBP/JPY", "GBPJPY=X", "GBP/JPY", "پوند/ین"),
    ("EUR/CHF", "EURCHF=X", "EUR/CHF", "یورو/فرانک"),
    ("GC=F", "GC=F", "GC=F", "طلا (انس)"),
    ("XAG/USD", "XAGUSD=X", "XAG/USD", "نقره (انس)"),
    ("USD/CNY", "USDCNY=X", "USD/CNY", "دلار/یوان چین"),
    ("USD/TRY", "USDTRY=X", "USD/TRY", "دلار/لیر ترکیه"),
    ("USD/RUB", "USDRUB=X", "USD/RUB", "دلار/روبل روسیه"),
    ("USD/INR", "USDINR=X", "USD/INR", "دلار/روپیه هند"),
    ("USD/BRL", "USDBRL=X", "USD/BRL", "دلار/رئال برزیل"),
    ("USD/KRW", "USDKRW=X", "USD/KRW", "دلار/وون کره"),
]

# CoinGecko — فقط وقتی Binance در دسترس نباشد
COINGECKO_API_KEY = "CG-SKgJ8BJzkjsVLPU8s7brvCNd"
CRYPTO_URL = "https://api.coingecko.com/api/v3/coins/markets"
VS_CURRENCY = "usd"
ORDER = "market_cap_desc"
PER_PAGE = 250
PAGE = 1
CRYPTO_OUTPUT_FILE = os.environ.get("CRYPTO_OUTPUT_FILE", "crypto.json")
CRYPTO_LOG_FILE = os.environ.get("CRYPTO_LOG_FILE", "logs/crypto_updater.log")

# قیمت تومانی و دلاری ارزهای دیجیتال برای داشبورد
PERSIAN_PRICE_CRYPTO_FILE = os.environ.get("CRYPTO_MARKET_FILE", "crypto_market.json")
PERSIAN_PRICE_CRYPTO_LOG = os.environ.get("CRYPTO_MARKET_LOG", "logs/persian_price_crypto_updater.log")
