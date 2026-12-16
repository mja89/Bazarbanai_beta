package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.data.model.PurchaseRequestResult
import ir.mjahmadi.bazarban.ai.data.model.VipPlan
import ir.mjahmadi.bazarban.ai.utils.Constants
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

object VipPurchaseApi {

    /** دریافت لیست پلن‌ها + کارت و صاحب کارت */
    suspend fun getPlans(): Result<Pair<List<VipPlan>, Pair<String, String>>> =
        withContext(Dispatchers.IO) {
            try {
                val connection = URL(Constants.VIP_PLANS_URL).openConnection() as HttpURLConnection
                connection.requestMethod = "GET"
                connection.connectTimeout = 10000
                connection.readTimeout = 10000
                connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 10)")
                connection.setRequestProperty("Accept", "application/json")

                val responseCode = connection.responseCode
                val stream =
                    if (responseCode in 200..299) connection.inputStream else connection.errorStream
                val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
                connection.disconnect()

                val json = JSONObject(body)
                if (!json.optBoolean("success", false)) throw Exception("خطا در دریافت پلن‌ها")
                val cardNumber = json.optString("card_number", "")
                val cardHolder = json.optString("card_holder", "")
                val plans = json.optJSONArray("plans")
                val list = mutableListOf<VipPlan>()
                if (plans != null) {
                    for (i in 0 until plans.length()) {
                        val p = plans.optJSONObject(i)
                        list.add(
                            VipPlan(
                                plan = p.optString("plan"),
                                label = p.optString("label"),
                                days = p.optInt("days", 0),
                                amount = p.optLong("amount", 0L)
                            )
                        )
                    }
                }
                Result.success(list to (cardNumber to cardHolder))
            } catch (e: Exception) {
                Result.failure(e)
            }
        }

    /** درخواست پرداخت برای یک پلن — کارت/مبلغ/شناسه پرداخت برمی‌گرداند */
    suspend fun requestPurchase(deviceId: String, plan: String): Result<PurchaseRequestResult> =
        withContext(Dispatchers.IO) {
            try {
                val body = postJson(Constants.VIP_PURCHASE_REQUEST_URL, mapOf("device_id" to deviceId, "plan" to plan))
                val json = JSONObject(body)
                Result.success(
                    PurchaseRequestResult(
                        success = json.optBoolean("success", false),
                        message = json.optString("message", "خطا"),
                        cardNumber = json.optString("card_number", ""),
                        cardHolder = json.optString("card_holder", ""),
                        amount = json.optLong("amount", 0L),
                        days = json.optInt("days", 0),
                        plan = json.optString("plan", ""),
                        label = json.optString("label", ""),
                        ref = json.optString("ref", ""),
                        recoveryCode = json.optString("recovery_code", ""),
                        renew = json.optBoolean("renew", false),
                        prevName = json.optString("prev_name", ""),
                        prevPhone = json.optString("prev_phone", "")
                    )
                )
            } catch (e: Exception) {
                Result.failure(e)
            }
        }

    /** ثبت واریز + مشخصات خریدار — وضعیت به «در انتظار تأیید ادمین» می‌رود */
    suspend fun registerDeposit(
        ref: String,
        deviceId: String,
        depositId: String,
        depositCard: String,
        tracking: String,
        reference: String
    ): Result<Pair<Boolean, String>> =
        withContext(Dispatchers.IO) {
            try {
                val body = postJson(
                    Constants.VIP_PURCHASE_REGISTER_URL,
                    mapOf(
                        "ref" to ref,
                        "device_id" to deviceId,
                        "deposit_id" to depositId,
                        "deposit_card" to depositCard,
                        "tracking" to tracking,
                        "reference" to reference
                    )
                )
                val json = JSONObject(body)
                Result.success(
                    json.optBoolean("success", false) to json.optString("message", "خطا")
                )
            } catch (e: Exception) {
                Result.failure(e)
            }
        }

    /** درخواست انتقال اشتراک به دستگاه دیگر — اطلاع‌رسانی به ادمین از سمت سرور */
    suspend fun requestTransfer(
        name: String,
        phone: String,
        recoveryCode: String,
        newDeviceId: String,
        oldDeviceId: String = ""
    ): Result<Pair<Boolean, String>> =
        withContext(Dispatchers.IO) {
            try {
                val body = postJson(
                    Constants.VIP_TRANSFER_REQUEST_URL,
                    mapOf(
                        "name" to name,
                        "phone" to phone,
                        "recovery_code" to recoveryCode,
                        "new_device_id" to newDeviceId,
                        "old_device_id" to oldDeviceId
                    )
                )
                val json = JSONObject(body)
                Result.success(
                    json.optBoolean("success", false) to json.optString("message", "خطا")
                )
            } catch (e: Exception) {
                Result.failure(e)
            }
        }

    /** وضعیت کامل «بررسی اشتراک»: vip + pending */
    suspend fun checkStatus(deviceId: String): Result<StatusResult> =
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
                connection.disconnect()

                val json = JSONObject(body)
                val vip = json.optBoolean("vip", false)
                val pending = json.optBoolean("pending", false)
                val expiresAt =
                    if (json.has("expires_at") && !json.isNull("expires_at")) {
                        json.optLong("expires_at") * 1000L
                    } else null
                val recoveryCode =
                    if (json.has("recovery_code") && !json.isNull("recovery_code")) {
                        json.optString("recovery_code", "")
                    } else ""
                val name =
                    if (json.has("name") && !json.isNull("name")) json.optString("name", "") else ""
                val phone =
                    if (json.has("phone") && !json.isNull("phone")) json.optString("phone", "") else ""
                Result.success(
                    StatusResult(
                        vip = vip,
                        pending = pending,
                        expiresAt = expiresAt,
                        recoveryCode = recoveryCode,
                        name = name,
                        phone = phone
                    )
                )
            } catch (e: Exception) {
                Result.failure(e)
            }
        }

    private suspend fun postJson(urlStr: String, fields: Map<String, String>): String =
        withContext(Dispatchers.IO) {
            val connection = URL(urlStr).openConnection() as HttpURLConnection
            try {
                connection.requestMethod = "POST"
                connection.doOutput = true
                connection.connectTimeout = 15000
                connection.readTimeout = 15000
                connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 10)")
                connection.setRequestProperty("Accept", "application/json")
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")

                val requestBody = JSONObject()
                for ((k, v) in fields) requestBody.put(k, v)
                OutputStreamWriter(connection.outputStream, Charsets.UTF_8).use {
                    it.write(requestBody.toString())
                }

                val responseCode = connection.responseCode
                val stream =
                    if (responseCode in 200..299) connection.inputStream else connection.errorStream
                stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            } finally {
                connection.disconnect()
            }
        }
}

/** نتیجه «بررسی اشتراک» */
data class StatusResult(
    val vip: Boolean,
    val pending: Boolean,
    val expiresAt: Long?,
    val recoveryCode: String = "",
    val name: String = "",
    val phone: String = ""
)
