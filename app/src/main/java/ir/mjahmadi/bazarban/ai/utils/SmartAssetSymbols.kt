package ir.mjahmadi.bazarban.ai.utils

object SmartAssetSymbols {

    data class Target(val symbol: String, val market: String)

    private val targets = mutableMapOf<String, Target>()

    private fun put(target: Target, vararg names: String) {
        names.forEach { targets[key(it)] = target }
    }

    init {
        put(Target("TEHRAN_geram18", Constants.MARKET_TEHRAN),
            "طلای ۱۸ عیار", "طلای 18 عیار")
        put(Target("TEHRAN_sekee", Constants.MARKET_TEHRAN),
            "سکه بهار آزادی", "سکه امامی", "سکه")
        put(Target("TEHRAN_price_dollar_rl", Constants.MARKET_TEHRAN),
            "دلار به تومان", "دلار آمریکا", "دلار")
        put(Target("TEHRAN_price_tether", Constants.MARKET_TEHRAN),
            "تتر به تومان", "تتر", "یو اس دی کوین", "USDT")
        put(Target("TEHRAN_price_aed", Constants.MARKET_TEHRAN),
            "درهم به تومان", "درهم امارات", "درهم")
        put(Target("TEHRAN_price_eur", Constants.MARKET_TEHRAN),
            "یورو به تومان", "یورو")
        put(Target("TEHRAN_price_try", Constants.MARKET_TEHRAN),
            "لیر ترکیه", "لیر")
        put(Target("TEHRAN_oil", Constants.MARKET_TEHRAN),
            "نفت خام (WTI)", "نفت خام WTI", "نفت خام", "نفت")
        put(Target("TEHRAN_oil_brent", Constants.MARKET_TEHRAN),
            "نفت برنت (Brent)", "نفت برنت", "برنت")
        put(Target("XAU/USD", Constants.MARKET_FOREX),
            "انس طلا", "اونس طلا", "انس")
        put(Target("", Constants.MARKET_TEHRAN), "بورس تهران")

        put(Target("BTCUSDT", Constants.MARKET_CRYPTO), "بیت‌کوین", "بیت کوین", "بیتکوین")
        put(Target("ETHUSDT", Constants.MARKET_CRYPTO), "اتریوم", "اتر")
        put(Target("SOLUSDT", Constants.MARKET_CRYPTO), "سولانا")
        put(Target("XRPUSDT", Constants.MARKET_CRYPTO), "ریپل")
        put(Target("DOGEUSDT", Constants.MARKET_CRYPTO), "دوج‌کوین", "دوج کوین")
        put(Target("SHIBUSDT", Constants.MARKET_CRYPTO), "شیبا اینو", "شیبا")
        put(Target("PEPEUSDT", Constants.MARKET_CRYPTO), "پپه")
        put(Target("ADAUSDT", Constants.MARKET_CRYPTO), "کاردانو")
        put(Target("BNBUSDT", Constants.MARKET_CRYPTO), "بایننس کوین", "بی‌ان‌بی")
        put(Target("LTCUSDT", Constants.MARKET_CRYPTO), "لایت‌کوین", "لایت کوین")
        put(Target("TONUSDT", Constants.MARKET_CRYPTO), "تون‌کوین", "تون کوین")
        put(Target("DOTUSDT", Constants.MARKET_CRYPTO), "پولکادات")
        put(Target("LINKUSDT", Constants.MARKET_CRYPTO), "چین‌لینک", "چین لینک")
        put(Target("AVAXUSDT", Constants.MARKET_CRYPTO), "آوالانچ")
        put(Target("POLUSDT", Constants.MARKET_CRYPTO), "پالیگان", "پولیگان")
        put(Target("SUIUSDT", Constants.MARKET_CRYPTO), "سویی")
        put(Target("APTUSDT", Constants.MARKET_CRYPTO), "آپتوس")
        put(Target("ARBUSDT", Constants.MARKET_CRYPTO), "آربیتروم")
        put(Target("OPUSDT", Constants.MARKET_CRYPTO), "اوپتیمیزم")
        put(Target("UNIUSDT", Constants.MARKET_CRYPTO), "یونی‌سواپ", "یونی سواپ")
        put(Target("AAVEUSDT", Constants.MARKET_CRYPTO), "آوی")
        put(Target("BCHUSDT", Constants.MARKET_CRYPTO), "بیت‌کوین کش", "بیت کوین کش")
        put(Target("ATOMUSDT", Constants.MARKET_CRYPTO), "اتم", "کازموس")
        put(Target("FILUSDT", Constants.MARKET_CRYPTO), "فایل‌کوین", "فایل کوین")
        put(Target("INJUSDT", Constants.MARKET_CRYPTO), "اینجکتیو")
        put(Target("RENDERUSDT", Constants.MARKET_CRYPTO), "رندر")
        put(Target("FETUSDT", Constants.MARKET_CRYPTO), "فچ")
        put(Target("TIAUSDT", Constants.MARKET_CRYPTO), "تیا")
        put(Target("SEIUSDT", Constants.MARKET_CRYPTO), "سی")
        put(Target("PAXGUSDT", Constants.MARKET_CRYPTO), "پی‌ایکس‌جی", "طلای دیجیتال")
    }

    fun resolve(asset: String): Target? = targets[key(asset)]

    fun hasSymbol(symbol: String): Boolean =
        targets.values.any { matches(it.symbol, symbol) }

    fun matches(targetSymbol: String, symbol: String): Boolean {
        if (targetSymbol.isBlank() || symbol.isBlank()) return false
        val a = normalizeSymbol(targetSymbol)
        val b = normalizeSymbol(symbol)
        if (a == b) return true
        if (a.removePrefix("TEHRAN") == b.removePrefix("TEHRAN")) return true
        return a.removeSuffix("USDT") == b.removeSuffix("USDT")
    }

    private fun normalizeSymbol(value: String): String =
        value.uppercase().replace("/", "").replace("-", "").replace("_", "").replace(" ", "")

    fun key(text: String): String {
        val normalized = text.lowercase()
            .replace("\u200c", "")
            .replace("\u200e", "")
            .replace("\u200f", "")
            .replace("ي", "ی")
            .replace("ك", "ک")
            .replace(" ", "")
            .replace("-", "")
            .replace("_", "")
            .replace("(", "")
            .replace(")", "")
        return buildString {
            normalized.forEach { ch ->
                append(
                    when (ch) {
                        in '۰'..'۹' -> ('0' + (ch - '۰'))
                        in '٠'..'٩' -> ('0' + (ch - '٠'))
                        else -> ch
                    }
                )
            }
        }
    }
}
