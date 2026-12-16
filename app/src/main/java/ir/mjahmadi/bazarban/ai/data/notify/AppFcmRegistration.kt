package ir.mjahmadi.bazarban.ai.data.notify

import android.content.Context
import android.util.Log
import ir.mjahmadi.bazarban.ai.utils.Constants
import ir.mjahmadi.bazarban.ai.utils.DeviceInfo
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject

/**
 * ثبت/تمدید توکن FCM روی سرور.
 *
 * endpoint: POST {BASE_URL}/fcm/register
 * body: { device_id, token }
 *
 * سرور این توکن‌ها را ذخیره کرده و هنگام صدور سیگنال جدید،
 * push می‌فرستد.
 */
object AppFcmRegistration {

    private const val TAG = "AppFcmRegistration"
    private val client = OkHttpClient.Builder().build()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    fun registerToken(context: Context, token: String) {
        scope.launch {
            try {
                val deviceId = DeviceInfo.getDeviceId(context)
                val json = JSONObject().apply {
                    put("device_id", deviceId)
                    put("token", token)
                    put("platform", "android")
                }
                val body = json.toString().toRequestBody("application/json".toMediaType())
                val request = Request.Builder()
                    .url("${Constants.BASE_URL}/fcm/register")
                    .post(body)
                    .build()
                client.newCall(request).execute().use { resp ->
                    Log.d(TAG, "register status=${resp.code}")
                }
            } catch (e: Exception) {
                Log.w(TAG, "register failed", e)
            }
        }
    }
}
