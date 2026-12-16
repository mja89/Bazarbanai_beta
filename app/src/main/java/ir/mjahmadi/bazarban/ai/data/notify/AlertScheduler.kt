package ir.mjahmadi.bazarban.ai.data.notify

import android.content.Context
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import java.util.concurrent.TimeUnit

/**
 * زمان‌بندی هشدارها بر اساس قابلیت دستگاه:
 *
 * - دستگاه با Google Play Services (اکثر گوشی‌ها):
 *     FCM آنی → WorkManager متوقف می‌شود.
 * - دستگاه بدون Play Services (مانند هواوی):
 *     WorkManager هر ۱۵ دقیقه (روش قبلی).
 *
 * تشخیص بر اساس وجود Play Services است تا تمام گوشی‌های بدون
 * گوگل‌پلی (چه قدیمی و چه هواوی) پوشش داده شوند.
 */
object AlertScheduler {

    const val WORK_NAME = "signal_alerts"
    const val INTERVAL_MINUTES = 15L

    /**
     * روش مناسب را بر اساس دستگاه راه‌اندازی می‌کند.
     * اگر FCM در دسترس باشد، توکن گرفته شده و روی سرور ثبت می‌شود
     * و WorkManager لغو می‌گردد. در غیر این صورت WorkManager فعال می‌شود.
     */
    fun setupOptimal(context: Context) {
        val app = context.applicationContext
        if (FcmCapability.isFcmAvailable(app)) {
            // دستگاه دارای Play Services → FCM
            cancel(app)
            FcmCapability.fetchAndRegisterToken { token ->
                if (token != null) {
                    AppFcmRegistration.registerToken(app, token)
                }
            }
        } else {
            // دستگاه بدون Play Services (هواوی و ...) → WorkManager
            schedule(app)
        }
    }

    fun schedule(context: Context) {
        val req = PeriodicWorkRequestBuilder<SignalAlertWorker>(INTERVAL_MINUTES, TimeUnit.MINUTES)
            .setConstraints(
                Constraints.Builder()
                    .setRequiredNetworkType(NetworkType.CONNECTED)
                    .build()
            )
            .build()
        WorkManager.getInstance(context.applicationContext).enqueueUniquePeriodicWork(
            WORK_NAME, ExistingPeriodicWorkPolicy.KEEP, req
        )
    }

    fun cancel(context: Context) {
        WorkManager.getInstance(context.applicationContext).cancelUniqueWork(WORK_NAME)
    }

    /**
     * آیا این دستگاه از FCM استفاده می‌کند؟
     * برای تصمیم‌گیری در مورد چک محلی پس از هر رفرش.
     */
    fun usesFcm(context: Context): Boolean = FcmCapability.isFcmAvailable(context)
}
