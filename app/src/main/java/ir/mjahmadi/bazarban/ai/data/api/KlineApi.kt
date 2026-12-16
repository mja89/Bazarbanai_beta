package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.data.model.Candle
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.EOFException
import java.net.HttpURLConnection
import java.net.SocketException
import java.net.URL
import java.net.URLEncoder
import java.util.Locale

data class KlineResponse(
    val candles: List<Candle>,
    val market: String,
    val hasVolume: Boolean,
    val hasMore: Boolean
)

object KlineApi {

    private const val API_URL = "http://api.example.com:9000/klines"

    val TIMEFRAMES = listOf("1m", "5m", "15m", "1h", "4h", "1d", "1w")

    fun timeframeLabel(tf: String): String = when (tf) {
        "1m" -> "1m"
        "5m" -> "5m"
        "15m" -> "15m"
        "1h" -> "1H"
        "4h" -> "4H"
        "1d" -> "1D"
        "1w" -> "1W"
        else -> tf.uppercase(Locale.US)
    }

    suspend fun getKlines(
        symbol: String,
        interval: String,
        limit: Int = 250,
        before: Long? = null
    ): Result<KlineResponse> = withContext(Dispatchers.IO) {
        val params = mutableListOf(
            "symbol=${URLEncoder.encode(symbol, "UTF-8")}",
            "interval=$interval",
            "limit=$limit"
        )
        if (before != null && before > 0) {
            params.add("before=$before")
        }
        val url = "$API_URL?${params.joinToString("&")}"
        var attempt = 0
        while (attempt < 2) {
            val connection = URL(url).openConnection() as HttpURLConnection
            try {
                connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 10)")
                connection.setRequestProperty("Accept", "application/json")
                connection.setRequestProperty("Accept-Encoding", "gzip")
                connection.setRequestProperty("Connection", "close")
                connection.connectTimeout = 15000
                connection.readTimeout = 45000

                val raw = connection.inputStream.use { input ->
                    val decoded = if (connection.contentEncoding?.contains("gzip", true) == true) {
                        java.util.zip.GZIPInputStream(input)
                    } else {
                        input
                    }
                    decoded.bufferedReader().use { it.readText() }
                }
                val response = parseData(raw, limit)
                return@withContext if (response.candles.isEmpty()) {
                    Result.failure(Exception(serverMessage(raw) ?: "دادهٔ نمودار دریافت نشد"))
                } else {
                    Result.success(response)
                }
            } catch (e: Exception) {
                if (attempt == 0 && isRetryable(e)) {
                    attempt++
                    continue
                }
                return@withContext Result.failure(e)
            } finally {
                connection.disconnect()
            }
        }
        Result.failure(Exception("دادهٔ نمودار دریافت نشد"))
    }

    private fun isRetryable(error: Exception): Boolean {
        val message = error.message?.lowercase(Locale.US).orEmpty()
        return error is EOFException || error is SocketException ||
            message.contains("unexpected end of stream") ||
            message.contains("connection reset") ||
            message.contains("broken pipe")
    }

    private fun serverMessage(jsonString: String): String? = try {
        JSONObject(jsonString).optString("message").takeIf { it.isNotBlank() }
    } catch (e: Exception) {
        null
    }

    private fun parseData(jsonString: String, limit: Int): KlineResponse {
        val json = JSONObject(jsonString)
        if (!json.optBoolean("success", false)) return KlineResponse(emptyList(), "", false, false)
        val arr = json.optJSONArray("klines") ?: return KlineResponse(emptyList(), "", false, false)
        val candles = mutableListOf<Candle>()
        for (i in 0 until arr.length()) {
            val row = arr.optJSONArray(i) ?: continue
            if (row.length() < 6) continue
            candles.add(
                Candle(
                    timestamp = row.optLong(0),
                    open = row.optDouble(1),
                    high = row.optDouble(2),
                    low = row.optDouble(3),
                    close = row.optDouble(4),
                    volume = row.optDouble(5)
                )
            )
        }
        return KlineResponse(
            candles = candles,
            market = json.optString("market"),
            hasVolume = json.optBoolean("has_volume", true),
            hasMore = candles.size >= limit
        )
    }
}
