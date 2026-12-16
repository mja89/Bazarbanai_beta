package ir.mjahmadi.bazarban.ai.data.notify

import android.app.Activity
import android.content.Context
import android.util.Log
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailability
import com.google.firebase.messaging.FirebaseMessaging

/**
 * انتخاب روش دریافت نوتیفیکیشن بر اساس قابلیت دستگاه:
 * - دستگاه با Google Play Services → FCM (آنی)
 * - دستگاه بدون Play Services (مانند هواوی) → WorkManager (۱۵ دقیقه)
 *
 * تشخیص بر اساس وجود Play Services انجام می‌شود که دقیق‌تر از نام برند است.
 */
object FcmCapability {

    private const val TAG = "FcmCapability"

    /**
     * آیا دستگاه Google Play Services سالم دارد؟
     */
    fun hasPlayServices(context: Context): Boolean {
        return try {
            GoogleApiAvailability.getInstance()
                .isGooglePlayServicesAvailable(context) == ConnectionResult.SUCCESS
        } catch (_: Exception) {
            Log.w(TAG, "Play Services check failed")
            false
        }
    }

    /**
     * آیا FCM در این دستگاه قابل استفاده است؟
     * (Play Services موجود باشد)
     */
    fun isFcmAvailable(context: Context): Boolean = hasPlayServices(context)

    /**
     * دریافت توکن FCM و ارسال آن به سرور.
     * فقط در دستگاه‌های دارای Play Services صدا زده می‌شود.
     */
    fun fetchAndRegisterToken(activity: Activity? = null, onToken: (String?) -> Unit = {}) {
        try {
            FirebaseMessaging.getInstance().token
                .addOnCompleteListener { task ->
                    if (!task.isSuccessful) {
                        Log.w(TAG, "Fetching FCM token failed", task.exception)
                        onToken(null)
                        return@addOnCompleteListener
                    }
                    val token = task.result
                    Log.d(TAG, "FCM token: ${token?.take(20)}...")
                    onToken(token)
                }
        } catch (e: Exception) {
            Log.w(TAG, "FCM not available", e)
            onToken(null)
        }
    }
}
