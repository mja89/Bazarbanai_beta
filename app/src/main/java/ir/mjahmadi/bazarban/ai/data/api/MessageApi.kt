package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.data.db.entity.MessageEntity
import ir.mjahmadi.bazarban.ai.data.manager.SyncProgress
import ir.mjahmadi.bazarban.ai.utils.Constants
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/**
 * دریافت صندوق پیام و ارسال پاسخ کاربر.
 */
object MessageApi {

    data class MessagesBundle(
        val publicMsgs: List<MessageEntity>,
        val privateMsgs: List<MessageEntity>
    )

    suspend fun fetch(deviceId: String): Result<MessagesBundle> = withContext(Dispatchers.IO) {
        try {
            val url = URL("${Constants.BASE_URL}/messages?device_id=${URLEncoder.encode(deviceId, "UTF-8")}")
            val connection = url.openConnection() as HttpURLConnection
            connection.requestMethod = "GET"
            connection.connectTimeout = 20000
            connection.readTimeout = 20000
            connection.setRequestProperty("Accept", "application/json")

            val responseCode = connection.responseCode
            val stream =
                if (responseCode in 200..299) connection.inputStream else connection.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            SyncProgress.addApiBytes(body.toByteArray(Charsets.UTF_8).size.toLong())
            connection.disconnect()

            if (responseCode !in 200..299) {
                return@withContext Result.failure(Exception("دریافت پیام‌ها ناموفق بود"))
            }

            val json = JSONObject(body)
            if (!json.optBoolean("success", false)) {
                return@withContext Result.failure(Exception("دریافت پیام‌ها ناموفق بود"))
            }

            Result.success(
                MessagesBundle(
                    publicMsgs = parseMessages(json.optJSONArray("public"), "public"),
                    privateMsgs = parseMessages(json.optJSONArray("private"), "private")
                )
            )
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun sendReply(deviceId: String, messageId: Int, body: String): Result<Int> =
        withContext(Dispatchers.IO) {
            try {
                val payload = JSONObject().apply {
                    put("device_id", deviceId)
                    put("message_id", messageId)
                    put("body", body)
                }
                val connection =
                    URL("${Constants.BASE_URL}/messages/reply").openConnection() as HttpURLConnection
                connection.requestMethod = "POST"
                connection.connectTimeout = 20000
                connection.readTimeout = 20000
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }

                val responseCode = connection.responseCode
                val stream =
                    if (responseCode in 200..299) connection.inputStream else connection.errorStream
                val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
                connection.disconnect()

                if (responseCode !in 200..299) {
                    return@withContext Result.failure(Exception("ارسال پاسخ ناموفق بود"))
                }
                val json = JSONObject(text)
                if (!json.optBoolean("success", false)) {
                    return@withContext Result.failure(Exception("ارسال پاسخ ناموفق بود"))
                }
                Result.success(json.optInt("id", 0))
            } catch (e: Exception) {
                Result.failure(e)
            }
        }

    private fun parseMessages(array: JSONArray?, scope: String): List<MessageEntity> {
        if (array == null) return emptyList()
        val list = mutableListOf<MessageEntity>()
        for (i in 0 until array.length()) {
            val obj = array.optJSONObject(i) ?: continue
            val replies = obj.optJSONArray("replies")
            val repliesJson = if (replies != null) {
                val out = JSONArray()
                for (j in 0 until replies.length()) {
                    val r = replies.optJSONObject(j) ?: continue
                    out.put(
                        JSONObject().apply {
                            put("id", r.optInt("id", 0))
                            put("body", r.optString("body", ""))
                            put("created_at", r.optLong("created_at", 0) * 1000)
                        }
                    )
                }
                out.toString()
            } else "[]"
            list.add(
                MessageEntity(
                    id = obj.optInt("id", 0),
                    scope = scope,
                    title = obj.optString("title", ""),
                    body = obj.optString("body", ""),
                    createdAt = obj.optLong("created_at", 0) * 1000,
                    repliesJson = repliesJson
                )
            )
        }
        return list
    }
}
