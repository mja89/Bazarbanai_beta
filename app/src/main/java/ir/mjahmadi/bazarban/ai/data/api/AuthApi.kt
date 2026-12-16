package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.utils.Constants
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

data class OtpRequestResult(
    val success: Boolean,
    val message: String,
    val mock: Boolean,
    val devCode: String,
    val retryAfter: Int = 0
)

data class OtpVerifyResult(
    val success: Boolean,
    val message: String,
    val verifyToken: String
)

class LoginDeviceMismatchException(message: String) : Exception(message)

data class AuthMessageResult(
    val success: Boolean,
    val message: String,
    val retryAfter: Int = 0
)

data class AuthUser(
    val registered: Boolean,
    val phone: String,
    val fullName: String,
    val email: String,
    val subscribed: Boolean,
    val subscriptionType: String,
    val expiresAt: Long?,
    val daysLeft: Int?,
    val recoveryCode: String,
    val pending: Boolean
)

object AuthApi {

    suspend fun requestOtp(phone: String, purpose: String = "register"): Result<OtpRequestResult> =
        withContext(Dispatchers.IO) {
            try {
                val json = JSONObject(
                    postJson(
                        Constants.AUTH_OTP_REQUEST_URL,
                        mapOf("phone" to phone, "purpose" to purpose)
                    )
                )
                Result.success(
                    OtpRequestResult(
                        success = json.optBoolean("success", false),
                        message = json.optString("message", "خطا"),
                        mock = json.optBoolean("mock", false),
                        devCode = json.optString("dev_code", ""),
                        retryAfter = json.optInt("retry_after", 0)
                    )
                )
            } catch (e: Exception) {
                Result.failure(e)
            }
        }

    suspend fun verifyOtp(phone: String, code: String): Result<OtpVerifyResult> =
        withContext(Dispatchers.IO) {
            try {
                val json = JSONObject(
                    postJson(
                        Constants.AUTH_OTP_VERIFY_URL,
                        mapOf("phone" to phone, "code" to code)
                    )
                )
                Result.success(
                    OtpVerifyResult(
                        success = json.optBoolean("success", false),
                        message = json.optString("message", "خطا"),
                        verifyToken = json.optString("verify_token", "")
                    )
                )
            } catch (e: Exception) {
                Result.failure(e)
            }
        }

    suspend fun register(
        verifyToken: String,
        fullName: String,
        email: String,
        password: String,
        deviceId: String
    ): Result<AuthUser> = withContext(Dispatchers.IO) {
        try {
            val json = JSONObject(
                postJson(
                    Constants.AUTH_REGISTER_URL,
                    mapOf(
                        "verify_token" to verifyToken,
                        "full_name" to fullName,
                        "email" to email,
                        "password" to password,
                        "device_id" to deviceId
                    )
                )
            )
            if (!json.optBoolean("success", false)) {
                return@withContext Result.failure(Exception(json.optString("message", "خطا")))
            }
            Result.success(parseUser(json.optJSONObject("user") ?: json))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun login(phone: String, password: String, deviceId: String): Result<AuthUser> =
        withContext(Dispatchers.IO) {
            try {
                val json = JSONObject(
                    postJson(
                        Constants.AUTH_LOGIN_URL,
                        mapOf(
                            "phone" to phone,
                            "password" to password,
                            "device_id" to deviceId
                        )
                    )
                )
                if (!json.optBoolean("success", false)) {
                    val message = json.optString("message", "خطا")
                    if (json.optString("code", "") == "DEVICE_MISMATCH") {
                        return@withContext Result.failure(LoginDeviceMismatchException(message))
                    }
                    return@withContext Result.failure(Exception(message))
                }
                Result.success(parseUser(json.optJSONObject("user") ?: json))
            } catch (e: Exception) {
                Result.failure(e)
            }
        }

    suspend fun logout(deviceId: String): Result<Boolean> = withContext(Dispatchers.IO) {
        try {
            val json = JSONObject(
                postJson(Constants.AUTH_LOGOUT_URL, mapOf("device_id" to deviceId))
            )
            Result.success(json.optBoolean("success", false))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun requestRecovery(phone: String, purpose: String): Result<AuthMessageResult> =
        withContext(Dispatchers.IO) {
            try {
                val json = JSONObject(
                    postJson(
                        Constants.AUTH_RECOVERY_REQUEST_URL,
                        mapOf("phone" to phone, "purpose" to purpose)
                    )
                )
                Result.success(
                    AuthMessageResult(
                        json.optBoolean("success", false),
                        json.optString("message", "خطا"),
                        json.optInt("retry_after", 0)
                    )
                )
            } catch (e: Exception) {
                Result.failure(e)
            }
        }

    suspend fun verifyRecovery(
        phone: String,
        code: String,
        purpose: String
    ): Result<OtpVerifyResult> = withContext(Dispatchers.IO) {
        try {
            val json = JSONObject(
                postJson(
                    Constants.AUTH_RECOVERY_VERIFY_URL,
                    mapOf("phone" to phone, "code" to code, "purpose" to purpose)
                )
            )
            Result.success(
                OtpVerifyResult(
                    success = json.optBoolean("success", false),
                    message = json.optString("message", "خطا"),
                    verifyToken = json.optString("verify_token", "")
                )
            )
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun transferDevice(
        phone: String,
        verifyToken: String,
        deviceId: String
    ): Result<AuthMessageResult> = withContext(Dispatchers.IO) {
        try {
            val json = JSONObject(
                postJson(
                    Constants.AUTH_DEVICE_TRANSFER_URL,
                    mapOf(
                        "phone" to phone,
                        "verify_token" to verifyToken,
                        "device_id" to deviceId
                    )
                )
            )
            Result.success(
                AuthMessageResult(
                    json.optBoolean("success", false),
                    json.optString("message", "خطا")
                )
            )
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun resetPassword(
        phone: String,
        verifyToken: String,
        newPassword: String
    ): Result<AuthMessageResult> = withContext(Dispatchers.IO) {
        try {
            val json = JSONObject(
                postJson(
                    Constants.AUTH_PASSWORD_RESET_URL,
                    mapOf(
                        "phone" to phone,
                        "verify_token" to verifyToken,
                        "new_password" to newPassword
                    )
                )
            )
            Result.success(
                AuthMessageResult(
                    json.optBoolean("success", false),
                    json.optString("message", "خطا")
                )
            )
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun updateProfile(
        deviceId: String,
        fullName: String,
        email: String
    ): Result<AuthUser> = withContext(Dispatchers.IO) {
        try {
            val json = JSONObject(
                postJson(
                    Constants.AUTH_PROFILE_UPDATE_URL,
                    mapOf(
                        "device_id" to deviceId,
                        "full_name" to fullName,
                        "email" to email
                    )
                )
            )
            if (!json.optBoolean("success", false)) {
                return@withContext Result.failure(Exception(json.optString("message", "خطا")))
            }
            Result.success(parseUser(json.optJSONObject("user") ?: json))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun getMe(deviceId: String): Result<AuthUser> = withContext(Dispatchers.IO) {
        try {
            val url = URL(
                Constants.AUTH_ME_URL +
                    "?device_id=" + URLEncoder.encode(deviceId, "UTF-8")
            )
            val connection = url.openConnection() as HttpURLConnection
            connection.requestMethod = "GET"
            connection.connectTimeout = 10000
            connection.readTimeout = 10000
            connection.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 10)")
            connection.setRequestProperty("Accept", "application/json")
            val responseCode = connection.responseCode
            val stream = if (responseCode in 200..299) connection.inputStream else connection.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            connection.disconnect()
            val json = JSONObject(body)
            if (!json.optBoolean("success", false)) {
                return@withContext Result.failure(Exception(json.optString("message", "خطا")))
            }
            Result.success(parseUser(json))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    private fun parseUser(json: JSONObject): AuthUser = AuthUser(
        registered = json.optBoolean("registered", false),
        phone = json.optString("phone", ""),
        fullName = json.optString("full_name", ""),
        email = json.optString("email", ""),
        subscribed = json.optBoolean("subscribed", false),
        subscriptionType = json.optString("subscription_type", ""),
        expiresAt = if (json.has("expires_at") && !json.isNull("expires_at")) {
            json.optLong("expires_at")
        } else null,
        daysLeft = if (json.has("days_left") && !json.isNull("days_left")) {
            json.optInt("days_left")
        } else null,
        recoveryCode = json.optString("recovery_code", ""),
        pending = json.optBoolean("pending", false)
    )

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
                for ((key, value) in fields) requestBody.put(key, value)
                OutputStreamWriter(connection.outputStream, Charsets.UTF_8).use {
                    it.write(requestBody.toString())
                }
                val responseCode = connection.responseCode
                val stream = if (responseCode in 200..299) connection.inputStream else connection.errorStream
                stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            } finally {
                connection.disconnect()
            }
        }
}
