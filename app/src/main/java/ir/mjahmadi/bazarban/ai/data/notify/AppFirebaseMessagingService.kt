package ir.mjahmadi.bazarban.ai.data.notify

import android.content.Context
import android.util.Log
import ir.mjahmadi.bazarban.ai.BuildConfig
import ir.mjahmadi.bazarban.ai.data.manager.GlobalSyncManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import androidx.core.app.NotificationManagerCompat
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

/**
 * دریافت پیام‌های FCM.
 *
 * پیام‌های ما data-only هستند تا نوتیفیکیشن همیشه توسط اپ ساخته و دادهها سینک شوند:
 *   type: new_signal | near_entry | entry_touched | tp_sl | vip_expiry
 *   market: crypto | forex | tehran
 *   title, text: متن نمایش داده شده
 *   open: دیپ‌لینک (signals:crypto / vip / alerts)
 *
 * اگر اپ در پیش‌زمینه باشد، خودمان نوتیفیکیشن می‌سازیم
 * (Firebase پیش‌زمینه را به‌صورت پیش‌فرض نمایش نمی‌دهد).
 */
class AppFirebaseMessagingService : FirebaseMessagingService() {

    private val TAG = "AppFcm"

    override fun onMessageReceived(message: RemoteMessage) {
        super.onMessageReceived(message)
        Log.d(TAG, "FCM received from ${message.from}")

        val data = message.data
        val title = data["title"] ?: message.notification?.title
        val text = data["text"] ?: message.notification?.body
        val open = data["open"] ?: "signals:crypto"
        val type = data["type"] ?: ""

        if (!BuildConfig.VIP_SIGNALS_ENABLED) {
            when (type) {
                "new_signal", "near_entry", "entry_touched", "tp_sl", "vip_expiry" -> {
                    Log.d(TAG, "VIP signal notification disabled in this build")
                    return
                }
            }
        }

        if (title.isNullOrEmpty() || text.isNullOrEmpty()) {
            Log.w(TAG, "empty payload, ignoring")
            return
        }

        val context: Context = applicationContext
        val prefs = AlertPrefs(context)
        if (!prefs.masterEnabled) {
            Log.d(TAG, "alerts disabled, ignoring")
            return
        }

        // فیلتر بر اساس نوع پیام و تنظیمات کاربر
        when (type) {
            "new_signal" -> {
                val market = data["market"] ?: "crypto"
                if (!prefs.newSignalEnabled(market)) return
            }
            "near_entry", "entry_touched" -> if (!prefs.nearEntry) return
            "tp_sl" -> if (!prefs.tpSl) return
            "vip_expiry" -> if (!prefs.vipExpiry) return
        }

        AlertNotifier.ensureChannels(context)
        val channel = when (type) {
            "new_signal" -> AlertNotifier.CH_NEW_SIGNAL
            "near_entry", "entry_touched" -> AlertNotifier.CH_NEAR_ENTRY
            "tp_sl" -> AlertNotifier.CH_TP_SL
            "vip_expiry" -> AlertNotifier.CH_VIP
            "message" -> AlertNotifier.CH_MESSAGE
            else -> AlertNotifier.CH_NEW_SIGNAL
        }
        AlertNotifier.pushFcm(context, channel, title, text, open)

        if (type == "new_signal" || type == "near_entry" || type == "entry_touched" || type == "tp_sl") {
            CoroutineScope(Dispatchers.IO).launch {
                GlobalSyncManager.awaitIdle()
                var result = GlobalSyncManager.syncSignals(context)
                if (!result.success) {
                    GlobalSyncManager.awaitIdle()
                    result = GlobalSyncManager.syncSignals(context)
                }
            }
        }
    }

    override fun onNewToken(token: String) {
        super.onNewToken(token)
        Log.d(TAG, "new FCM token: ${token.take(20)}...")
        // ثبت/تمدید توکن روی سرور
        AppFcmRegistration.registerToken(applicationContext, token)
    }
}
