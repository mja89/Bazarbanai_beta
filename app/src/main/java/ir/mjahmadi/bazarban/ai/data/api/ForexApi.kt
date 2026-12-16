package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.data.model.Forex
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.URL

object ForexApi {

    private const val API_URL = "http://api.example.com:9000/forex"

    private val PAIRS = listOf(
        "EUR/USD" to "یورو/دلار",
        "GBP/USD" to "پوند/دلار",
        "USD/JPY" to "دلار/ین",
        "USD/CHF" to "دلار/فرانک",
        "USD/CAD" to "دلار/دلار کانادا",
        "AUD/USD" to "دلار استرالیا/دلار",
        "NZD/USD" to "دلار نیوزیلند/دلار",
        "EUR/GBP" to "یورو/پوند",
        "EUR/JPY" to "یورو/ین",
        "GBP/JPY" to "پوند/ین",
        "EUR/CHF" to "یورو/فرانک",
        "XAU/USD" to "طلا (انس)",
        "XAG/USD" to "نقره (انس)",
        "USD/CNY" to "دلار/یوان چین",
        "USD/TRY" to "دلار/لیر ترکیه",
        "USD/RUB" to "دلار/روبل روسیه",
        "USD/INR" to "دلار/روپیه هند",
        "USD/BRL" to "دلار/رئال برزیل",
        "USD/KRW" to "دلار/وون کره",
    )

    suspend fun getForexRates(): Result<List<Forex>> = withContext(Dispatchers.IO) {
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

    private fun parseData(jsonString: String): List<Forex> {
        try {
            val json = JSONObject(jsonString)
            if (!json.optBoolean("success", false)) {
                return emptyList()
            }

            val data = json.optJSONObject("data") ?: return emptyList()
            val list = mutableListOf<Forex>()

            for ((pair, nameFa) in PAIRS) {
                val obj = data.optJSONObject(pair) ?: continue
                val rate = obj.optDouble("rate", 0.0)
                if (rate > 0) {
                    list.add(
                        Forex(
                            pair = pair,
                            nameFa = nameFa,
                            rate = rate,
                            changePercent = obj.optDouble("change_percent_24h", 0.0),
                            lastUpdate = System.currentTimeMillis()
                        )
                    )
                }
            }

            return list
        } catch (e: Exception) {
            e.printStackTrace()
            return emptyList()
        }
    }
}
