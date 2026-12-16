package ir.mjahmadi.bazarban.ai.data.notify

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import ir.mjahmadi.bazarban.ai.BuildConfig
import ir.mjahmadi.bazarban.ai.MainActivity
import ir.mjahmadi.bazarban.ai.data.manager.GlobalSyncManager

class SignalAlertWorker(appContext: Context, params: WorkerParameters) :
    CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        if (!BuildConfig.VIP_SIGNALS_ENABLED) return Result.success()
        if (MainActivity.isForeground) return Result.success()
        return try {
            val result = GlobalSyncManager.syncSignals(applicationContext)
            if (result.success) {
                SignalAlertChecker.check(applicationContext)
            }
            Result.success()
        } catch (_: Exception) {
            Result.retry()
        }
    }
}
