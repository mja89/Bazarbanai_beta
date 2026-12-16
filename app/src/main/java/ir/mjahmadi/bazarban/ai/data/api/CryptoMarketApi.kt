package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.data.model.CryptoMarketItem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.URL
import java.util.Locale

object CryptoMarketApi {

    private const val API_URL = "http://api.example.com:9000/prices/crypto"

    suspend fun getCryptoMarketData(): Result<List<CryptoMarketItem>> =
        withContext(Dispatchers.IO) {
            try {
                val url = URL(API_URL)
                val conn = url.openConnection()
                conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 10)")
                conn.setRequestProperty("Accept", "application/json")
                conn.connectTimeout = 15000
                conn.readTimeout = 15000
                val json = conn.getInputStream().bufferedReader().use { it.readText() }

                val root = JSONObject(json)
                if (!root.optBoolean("success", false)) {
                    return@withContext Result.failure(Exception("سرور داده‌ای برنگرداند"))
                }

                val data = root.optJSONObject("data") ?: return@withContext Result.failure(
                    Exception("ساختار داده نامعتبر")
                )

                val items = mutableListOf<CryptoMarketItem>()
                val keys = data.keys()

                while (keys.hasNext()) {
                    val key = keys.next()
                    val obj = data.optJSONObject(key) ?: continue
                    val rawSymbol = obj.optString("symbol", key).uppercase(Locale.ROOT)
                    val symbol = if (rawSymbol == "TON") "GRAM" else rawSymbol
                    items.add(
                        CryptoMarketItem(
                            symbol = symbol,
                            name = obj.optString("name", key).ifBlank { symbol },
                            nameEn = obj.optString("name_en", ""),
                            icon = obj.optString("icon", ""),
                            type = obj.optString("type", "crypto"),
                            priceToman = obj.optDouble("price_toman", 0.0),
                            priceUsd = obj.optDouble("price_usd", 0.0),
                            changeToman = obj.optDouble("change_toman", 0.0),
                            changeUsd = obj.optDouble("change_usd", 0.0),
                            volumeIrt = obj.optDouble("volume_irt", 0.0),
                            updatedAt = obj.optString("updated_at", ""),
                        )
                    )
                }

                val primary = listOf(
                    "USDT", "USDC", "USDS",
                    "BTC", "ETH", "BNB",
                    "SOL", "TRX", "GRAM",
                    "DOGE", "SHIB", "PEPE"
                )
                val sorted = primary.mapNotNull { s -> items.find { it.symbol == s } } +
                    items.filterNot { it.symbol in primary }.sortedBy { it.symbol }

                Result.success(sorted)
            } catch (e: Exception) {
                Result.failure(e)
            }
        }
}
