package ir.mjahmadi.bazarban.ai.data.api

import android.util.Log
import ir.mjahmadi.bazarban.ai.data.manager.SyncProgress
import ir.mjahmadi.bazarban.ai.data.model.Signal
import ir.mjahmadi.bazarban.ai.data.model.SignalType
import ir.mjahmadi.bazarban.ai.utils.Constants
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * دریافت سیگنال‌های معاملاتی از موتور سیگنال سرور (پورت 9002).
 * سرور فقط به دستگاه‌های دارای اشتراک VIP فعال سیگنال می‌دهد.
 */
object SignalApi {

    /**
     * دریافت سیگنال‌های یک بازار.
     * @param market "crypto" یا "forex"
     * @param deviceId شناسه یکتای دستگاه (هش SHA-256)
     */
    suspend fun getSignals(
        market: String,
        deviceId: String
    ): Result<List<Signal>> = withContext(Dispatchers.IO) {
        try {
            val url = URL("${Constants.SIGNAL_API_URL}/$market?device_id=$deviceId")
            val connection = url.openConnection() as HttpURLConnection
            connection.requestMethod = "GET"
            connection.connectTimeout = 8000
            connection.readTimeout = 30000
            connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 10)")
            connection.setRequestProperty("Accept", "application/json")

            val responseCode = connection.responseCode
            val stream =
                if (responseCode in 200..299) connection.inputStream else connection.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            SyncProgress.addApiBytes(body.toByteArray(Charsets.UTF_8).size.toLong())
            connection.disconnect()

            if (responseCode == 403) {
                return@withContext Result.failure(Exception(parseMessage(body)))
            }
            if (responseCode !in 200..299) {
                return@withContext Result.failure(Exception(parseMessage(body)))
            }

            val json = JSONObject(body)
            if (!json.optBoolean("success", false)) {
                return@withContext Result.failure(Exception(parseMessage(body)))
            }

            Result.success(parseSignals(json.optJSONArray("signals"), market))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    private fun parseMessage(body: String): String {
        return try {
            JSONObject(body).optString("message", "خطا در دریافت سیگنال")
        } catch (e: Exception) {
            "خطا در دریافت سیگنال"
        }
    }

    private fun parseSignals(jsonArray: JSONArray?, market: String): List<Signal> {
        if (jsonArray == null) return emptyList()
        // فقط وقتی سرور expires_at نداد؛ پنجرهٔ اول ورود ۴ ساعت است
        val defaultValidityMs = 4 * 3600 * 1000L
        val list = mutableListOf<Signal>()
        for (i in 0 until jsonArray.length()) {
            try {
                val obj = jsonArray.getJSONObject(i)
                val type = if (obj.optString("type") == "BUY") SignalType.BUY
                           else if (obj.optString("type") == "SELL") SignalType.SELL
                           else SignalType.NEUTRAL
                val symbol = obj.optString("symbol", "-")
                val timestamp = obj.optLong("timestamp", 0L)
                val marketType = obj.optString("market_type").ifEmpty { null }
                val expiresAt = obj.optLong("expires_at", 0L).takeIf { it > 0 }
                    ?: (timestamp + defaultValidityMs)
                list.add(
                    Signal(
                        // بازار کریپتو به اسپات و فیوچرز تقسیم شده: یک نماد می‌تواند هم‌زمان
                        // در هر دو سطل سیگنال داشته باشد، پس نوع بازار جزئی از کلید است.
                        id = obj.optString("signal_id", "").ifEmpty { obj.optString("id", "") }
                            .ifEmpty { "${marketType ?: "-"}-$symbol-$type-$timestamp" },
                        signalId = obj.optString("signal_id", ""),
                        symbol = symbol,
                        nameFa = obj.optString("name_fa", symbol),
                        type = type,
                        entryPrice = obj.optDouble("entry_price", 0.0),
                        stopLoss = obj.optDouble("stop_loss", 0.0),
                        target1 = obj.optDouble("target1", 0.0),
                        target2 = obj.optDouble("target2", 0.0),
                        filters = parseFilters(obj.optJSONArray("filters")),
                        confidence = obj.optInt("confidence", 0),
                        timestamp = timestamp,
                        expiresAt = expiresAt,
                        marketType = marketType,
                        leverage = obj.optInt("leverage", 1),
                        profitTarget1 = obj.optDouble("profit_target1", 0.0),
                        profitTarget2 = obj.optDouble("profit_target2", 0.0),
                        profitTarget1Lev = obj.optDouble("profit_target1_lev", 0.0),
                        profitTarget2Lev = obj.optDouble("profit_target2_lev", 0.0),
                        isVip = true,
                        issuedCount = obj.optInt("issued_count", 1).coerceAtLeast(1),
                        status = obj.optString("status", "ACTIVE"),
                        activatedAt = obj.optLong("activated_at", 0L),
                        enteredAt = obj.optLong("entered_at", 0L).takeIf { it > 0L }
                            ?: obj.optLong("activated_at", 0L),
                        emergencyAt = obj.optLong("emergency_at", 0L),
                        tp1HitAt = obj.optLong("tp1_hit_at", 0L),
                        closedAt = obj.optLong("closed_at", 0L),
                        closedPrice = obj.optDouble("closed_price", 0.0),
                        resultPnl = if (obj.has("result_pnl") && !obj.isNull("result_pnl")) {
                            obj.optDouble("result_pnl")
                        } else {
                            null
                        },
                        timeframe = obj.optString("timeframe", ""),
                        marketPrice = obj.optDouble("market_price", 0.0),
                        sizePct = obj.optDouble("size_pct", 5.0),
                        resultPips = if (obj.has("result_pips") && !obj.isNull("result_pips")) {
                            obj.optDouble("result_pips")
                        } else {
                            null
                        },
                        rearms = obj.optInt("rearms", 0),
                        hardExpiresAt = obj.optLong("hard_expires_at", 0L)
                    )
                )
            } catch (e: Exception) {
                Log.w("SignalApi", "skip malformed signal at index $i: ${e.message}")
            }

        }
        return list
    }

    private fun parseFilters(jsonArray: JSONArray?): List<String> {
        if (jsonArray == null) return emptyList()
        val list = mutableListOf<String>()
        for (i in 0 until jsonArray.length()) {
            list.add(jsonArray.optString(i))
        }
        return list
    }
}
