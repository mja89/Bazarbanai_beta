package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.data.model.IranMarketItem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.URL

object TgjuApi {

    private const val API_URL = "http://api.example.com:9000/prices"

    private val ICONS = mapOf(
        "price_dollar_rl" to "💵",
        "price_eur" to "💶",
        "price_try" to "🇹🇷",
        "price_aed" to "🇦🇪",
        "geram18" to "🥇",
        "geram24" to "🥇",
        "mesghal" to "⚖️",
        "gerami" to "🪙",
        "nim" to "🪙",
        "rob" to "🪙",
        "sekeb" to "🪙",
        "sekee" to "🪙",
        "ons" to "🥇"
    )

    private val DISPLAY_ORDER = listOf(
        "price_dollar_rl",
        "price_eur",
        "price_aed",
        "price_try",
        "geram18",
        "geram24",
        "sekee",
        "sekeb",
        "mesghal",
        "nim",
        "rob",
        "gerami",
        "ons"
    )

    suspend fun getIranMarketData(): Result<List<IranMarketItem>> = withContext(Dispatchers.IO) {
        try {
            val data = fetchData(API_URL)
            val items = parseData(data)
            if (items.isEmpty()) {
                Result.failure(Exception("داده‌ای از سرور دریافت نشد"))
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

    private fun parseData(jsonString: String): List<IranMarketItem> {
        try {
            val json = JSONObject(jsonString)
            if (!json.optBoolean("success", false)) {
                return emptyList()
            }

            val dataObj = json.optJSONObject("data") ?: return emptyList()
            val itemsByKey = mutableMapOf<String, IranMarketItem>()
            val keys = dataObj.keys()

            while (keys.hasNext()) {
                val key = keys.next()
                val itemJson = dataObj.optJSONObject(key) ?: continue

                val title = itemJson.optString("title", key).trim()
                val priceRial = itemJson.optDouble("price", 0.0)
                val changePercent = itemJson.optDouble("change_percent", 0.0)
                val updatedAt = itemJson.optString("updated_at", "")

                val priceToman = if (key == "ons") {
                    priceRial  // انس طلا به دلار است، تقسیم بر ۱۰ نمی‌شود
                } else {
                    priceRial / 10.0
                }

                itemsByKey[key] = IranMarketItem(
                    id = key,
                    name = title,
                    icon = ICONS[key] ?: "💰",
                    price = priceToman,
                    changePercent = changePercent,
                    updateTime = updatedAt
                )
            }

            return DISPLAY_ORDER.mapNotNull { itemsByKey[it] }

        } catch (e: Exception) {
            e.printStackTrace()
            return emptyList()
        }
    }

    fun getMockData(): List<IranMarketItem> {
        return listOf(
            IranMarketItem("price_dollar_rl", "دلار", "💵", 1935000.0, 0.0, ""),
            IranMarketItem("price_eur", "یورو", "💶", 2205300.0, 0.0, ""),
            IranMarketItem("price_aed", "درهم امارات", "🇦🇪", 531940.0, 0.0, ""),
            IranMarketItem("price_try", "لیر ترکیه", "🇹🇷", 40800.0, 0.0, ""),
            IranMarketItem("geram18", "طلای ۱۸ عیار", "🥇", 18810200.0, 0.0, ""),
            IranMarketItem("geram24", "طلای ۲۴ عیار", "🥇", 25080000.0, 0.0, ""),
            IranMarketItem("sekee", "سکه امامی", "🪙", 187985000.0, 0.0, ""),
            IranMarketItem("sekeb", "سکه بهار آزادی", "🪙", 184095000.0, 0.0, ""),
            IranMarketItem("mesghal", "مثقال طلا", "⚖️", 81484000.0, 0.0, ""),
            IranMarketItem("nim", "نیم سکه", "🪙", 95500000.0, 0.0, ""),
            IranMarketItem("rob", "ربع سکه", "🪙", 53500000.0, 0.0, ""),
            IranMarketItem("gerami", "سکه گرمی", "🪙", 27500000.0, 0.0, ""),
            IranMarketItem("ons", "انس طلا (دلاری)", "🥇", 4083.26, 0.64, "")
        )
    }
}