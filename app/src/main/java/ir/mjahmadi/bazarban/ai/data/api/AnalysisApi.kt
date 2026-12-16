package ir.mjahmadi.bazarban.ai.data.api

import com.google.gson.Gson
import ir.mjahmadi.bazarban.ai.data.model.SymbolAnalysis
import ir.mjahmadi.bazarban.ai.utils.Constants
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

object AnalysisApi {

    private val gson = Gson()

    suspend fun getAnalysis(symbol: String): Result<SymbolAnalysis> = withContext(Dispatchers.IO) {
        var connection: HttpURLConnection? = null
        try {
            val encoded = URLEncoder.encode(symbol, "UTF-8")
            val url = "${Constants.BASE_URL}/api/analysis/$encoded"
            connection = URL(url).openConnection() as HttpURLConnection
            connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 10)")
            connection.setRequestProperty("Accept", "application/json")
            connection.setRequestProperty("Connection", "close")
            connection.connectTimeout = 15000
            connection.readTimeout = 30000
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val raw = stream?.bufferedReader()?.use { it.readText() } ?: ""
            if (raw.isBlank()) {
                return@withContext Result.failure(Exception("پاسخی از سرور دریافت نشد"))
            }
            val parsed = gson.fromJson(raw, SymbolAnalysis::class.java)
                ?: return@withContext Result.failure(Exception("پاسخ نامعتبر از سرور"))
            Result.success(parsed)
        } catch (e: Exception) {
            Result.failure(e)
        } finally {
            connection?.disconnect()
        }
    }
}
