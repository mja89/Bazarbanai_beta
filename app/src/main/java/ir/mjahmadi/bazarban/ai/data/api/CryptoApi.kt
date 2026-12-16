package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.data.model.Crypto
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.URL

object CryptoApi {

    private const val API_URL = "http://api.example.com:9000/crypto"

    private val NAME_FA = mapOf(
        "BTC" to "بیت‌کوین",
        "ETH" to "اتریوم",
        "USDT" to "تتر",
        "BNB" to "بایننس کوین",
        "USDC" to "یو‌اس‌دی کوین",
        "XRP" to "ریپل",
        "SOL" to "سولانا",
        "TRX" to "ترون",
        "DOGE" to "دوج‌کوین",
        "ADA" to "کاردانو",
        "AVAX" to "آوالانچ",
        "DOT" to "پولکادات",
        "LINK" to "چین‌لینک",
        "LTC" to "لایت‌کوین",
        "BCH" to "بیت‌کوین کش",
        "SHIB" to "شیبا اینو",
        "PEPE" to "پپه",
        "SUI" to "سویی",
        "UNI" to "یونی‌سواپ",
        "NEAR" to "نیر پروتکل",
        "ATOM" to "کازماس",
        "ETC" to "اتریوم کلاسیک",
        "ICP" to "اینترنت کامپیوتر",
        "FIL" to "فایل‌کوین",
        "AAVE" to "آوه",
        "ALGO" to "الگورند",
        "XLM" to "استلار",
        "XMR" to "مونرو",
        "TON" to "گرام",
        "GRAM" to "گرام",
        "DASH" to "دش",
        "EOS" to "ای او اس",
        "MATIC" to "متیک",
        "HBAR" to "هدرا",
        "VET" to "وی چین",
        "QNT" to "کوانت",
        "MKR" to "میکر",
        "GRT" to "گراف",
        "AXS" to "اکسی",
        "STX" to "استک",
        "EGLD" to "مولتیورس",
        "SAND" to "سندباکس",
        "THETA" to "تتا"
    )

    suspend fun getCryptoMarkets(): Result<List<Crypto>> = withContext(Dispatchers.IO) {
        try {
            val jsonString = fetchData(API_URL)
            val items = parseData(jsonString)
            if (items.isEmpty()) {
                Result.failure(Exception("داده‌ای یافت نشد"))
            } else {
                Result.success(items)
            }
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    private fun fetchData(urlString: String): String {
        val url = URL(urlString)
        val connection = url.openConnection()
        connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 10)")
        connection.setRequestProperty("Accept", "application/json")
        connection.connectTimeout = 15000
        connection.readTimeout = 15000
        return connection.getInputStream().bufferedReader().use { it.readText() }
    }

    private fun parseData(jsonString: String): List<Crypto> {
        try {
            val json = JSONObject(jsonString)
            if (!json.optBoolean("success", false)) {
                return emptyList()
            }

            val dataObj = json.optJSONObject("data") ?: return emptyList()
            val list = mutableListOf<Crypto>()
            val rankMap = mutableMapOf<String, Int>()
            val keys = dataObj.keys()

            while (keys.hasNext()) {
                val key = keys.next()
                val obj = dataObj.optJSONObject(key) ?: continue

                val symbol = obj.optString("symbol", key).uppercase()
                val name = obj.optString("name", symbol)
                val price = obj.optDouble("price", 0.0)
                val changePercent = obj.optDouble("change_percent_24h", 0.0)
                val rank = obj.optInt("rank", 9999)
                rankMap[key] = rank

                if (price > 0) {
                    list.add(
                        Crypto(
                            id = key,
                            symbol = symbol,
                            name = name,
                            nameFa = NAME_FA[symbol] ?: name,
                            price = price,
                            changePercent24h = changePercent,
                            marketCap = obj.optDouble("market_cap", 0.0),
                            volume24h = obj.optDouble("volume_24h", 0.0),
                            lastUpdate = System.currentTimeMillis()
                        )
                    )
                }
            }

            return list.sortedBy { rankMap[it.id] ?: 9999 }

        } catch (e: Exception) {
            e.printStackTrace()
            return emptyList()
        }
    }
}