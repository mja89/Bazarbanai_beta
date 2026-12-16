package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.data.manager.SyncProgress
import ir.mjahmadi.bazarban.ai.utils.Constants
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/** وضعیت کامل اشتراک از سرور؛ منبع حقیقت برای تاریخ پایان و مشخصات کاربر. */
data class VipStatus(
    val vip: Boolean,
    val expiresAt: Long?,
    val daysLeft: Int?,
    val name: String,
    val phone: String,
    val recoveryCode: String,
    val pending: Boolean
)

object VipStatusApi {

    /**
     * دریافت وضعیت VIP دستگاه از سرور (ضد عقب کشیدن ساعت گوشی).
     * نام/تلفن/کد بازیابی هم برگردانده می‌شوند تا بعد از تمدید اشتراک،
     * پروفایل بدون نیاز به بازکردن «بررسی اشتراک» به‌روز شود.
     */
    suspend fun getVipStatus(deviceId: String): Result<VipStatus> =
        withContext(Dispatchers.IO) {
            try {
                val url = URL(
                    Constants.VIP_STATUS_URL +
                        "?device_id=" + URLEncoder.encode(deviceId, "UTF-8")
                )
                val connection = url.openConnection() as HttpURLConnection
                connection.requestMethod = "GET"
                connection.connectTimeout = 10000
                connection.readTimeout = 10000
                connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 10)")
                connection.setRequestProperty("Accept", "application/json")

                val responseCode = connection.responseCode
                val stream =
                    if (responseCode in 200..299) connection.inputStream else connection.errorStream
                val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
                SyncProgress.addApiBytes(body.toByteArray(Charsets.UTF_8).size.toLong())
                connection.disconnect()

                val json = JSONObject(body)
                val vip = json.optBoolean("vip", false)
                val expiresAt = if (json.has("expires_at") && !json.isNull("expires_at")) {
                    // سرور زمان پایان را به ثانیه برمی‌گرداند؛ داخل اپ میلی‌ثانیه لازم است
                    json.optLong("expires_at") * 1000L
                } else {
                    null
                }
                val daysLeft = if (json.has("days_left") && !json.isNull("days_left")) {
                    json.optInt("days_left")
                } else {
                    null
                }
                Result.success(
                    VipStatus(
                        vip = vip,
                        expiresAt = expiresAt,
                        daysLeft = daysLeft,
                        name = json.optString("name", ""),
                        phone = json.optString("phone", ""),
                        recoveryCode = json.optString("recovery_code", ""),
                        pending = json.optBoolean("pending", false)
                    )
                )
            } catch (e: Exception) {
                Result.failure(e)
            }
        }
}
