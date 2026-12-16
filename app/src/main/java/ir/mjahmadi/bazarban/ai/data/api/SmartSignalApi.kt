package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.utils.Constants
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

object SmartSignalApi {

    data class Position(
        val entry: Double,
        val stopLoss: Double,
        val tp1: Double,
        val tp2: Double,
        val riskReward: String,
        val sizePct: Double,
        val leverage: Int
    )

    data class AnalysisItem(
        val type: String,
        val asset: String,
        val title: String,
        val reasons: List<String>,
        val prediction: String,
        val confidence: Int,
        val sentimentScore: Double = 0.0,
        val sentimentLabel: String = "neutral",
        val position: Position? = null
    )

    data class SmartAnalysisResponse(
        val success: Boolean,
        val updatedAt: String,
        val count: Int,
        val signals: List<AnalysisItem>,
        val overview: String
    )

    suspend fun getSmartAnalysis(): Result<SmartAnalysisResponse> = withContext(Dispatchers.IO) {
        try {
            val url = URL("${Constants.SMART_SIGNAL_URL}/signals/smart")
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
            connection.disconnect()

            if (responseCode !in 200..299) {
                val msg = try {
                    JSONObject(body).optString("error", "خطا در دریافت تحلیل")
                } catch (e: Exception) {
                    "خطا در دریافت تحلیل"
                }
                return@withContext Result.failure(Exception(msg))
            }

            val json = JSONObject(body)
            if (!json.optBoolean("success", false)) {
                return@withContext Result.failure(Exception(json.optString("error", "تحلیل در دسترس نیست")))
            }

            val signalsArray = json.optJSONArray("signals") ?: JSONArray()
            val signals = mutableListOf<AnalysisItem>()
            for (i in 0 until signalsArray.length()) {
                try {
                    val obj = signalsArray.getJSONObject(i)
                    val reasonsArray = obj.optJSONArray("reasons") ?: JSONArray()
                    val reasons = mutableListOf<String>()
                    for (j in 0 until reasonsArray.length()) {
                        reasons.add(reasonsArray.optString(j))
                    }
                    val positionObj = obj.optJSONObject("position")
                    val position = if (positionObj != null) {
                        Position(
                            entry = positionObj.optDouble("entry", 0.0),
                            stopLoss = positionObj.optDouble("stop_loss", 0.0),
                            tp1 = positionObj.optDouble("tp1", 0.0),
                            tp2 = positionObj.optDouble("tp2", 0.0),
                            riskReward = positionObj.optString("risk_reward", "1:0"),
                            sizePct = positionObj.optDouble("size_pct", 0.0),
                            leverage = positionObj.optInt("leverage", 1)
                        )
                    } else {
                        null
                    }
                    signals.add(
                        AnalysisItem(
                            type = obj.optString("type", "NEUTRAL"),
                            asset = obj.optString("asset", ""),
                            title = obj.optString("title", ""),
                            reasons = reasons,
                            prediction = obj.optString("prediction", ""),
                            confidence = obj.optInt("confidence", 50),
                            sentimentScore = obj.optDouble("sentiment_score", 0.0),
                            sentimentLabel = obj.optString("sentiment_label", "neutral"),
                            position = position
                        )
                    )
                } catch (e: Exception) {
                }
            }

            Result.success(
                SmartAnalysisResponse(
                    success = true,
                    updatedAt = json.optString("updated_at", ""),
                    count = json.optInt("count", 0),
                    signals = signals,
                    overview = json.optString("overview", "")
                )
            )
        } catch (e: Exception) {
            Result.failure(e)
        }
    }
}