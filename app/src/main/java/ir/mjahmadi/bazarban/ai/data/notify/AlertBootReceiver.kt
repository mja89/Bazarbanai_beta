package ir.mjahmadi.bazarban.ai.data.notify

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

class AlertBootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            if (AlertPrefs(context).masterEnabled) {
                AlertScheduler.setupOptimal(context)
            }
        }
    }
}
