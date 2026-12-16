package ir.mjahmadi.bazarban.ai.data.notify

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import ir.mjahmadi.bazarban.ai.MainActivity
import ir.mjahmadi.bazarban.ai.R

object AlertNotifier {

    const val CH_NEW_SIGNAL = "alert_new_signal"
    const val CH_NEAR_ENTRY = "alert_near_entry"
    const val CH_TP_SL = "alert_tp_sl"
    const val CH_VIP = "alert_vip"
    const val CH_MESSAGE = "alert_message"

    const val EXTRA_OPEN = "alert_open"

    fun ensureChannels(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val mgr = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        listOf(
            NotificationChannel(CH_NEW_SIGNAL, "سیگنال جدید", NotificationManager.IMPORTANCE_DEFAULT),
            NotificationChannel(CH_NEAR_ENTRY, "نزدیکی به ورود", NotificationManager.IMPORTANCE_DEFAULT),
            NotificationChannel(CH_TP_SL, "حد سود و حد ضرر", NotificationManager.IMPORTANCE_DEFAULT),
            NotificationChannel(CH_VIP, "اشتراک VIP", NotificationManager.IMPORTANCE_DEFAULT),
            NotificationChannel(CH_MESSAGE, "صندوق پیام", NotificationManager.IMPORTANCE_DEFAULT)
        ).forEach { mgr.createNotificationChannel(it) }
    }

    fun newSignal(context: Context, market: String, symbol: String, nameFa: String, type: String, prefs: AlertPrefs) {
        val dir = if (type == "SELL") "فروش" else "خرید"
        val marketName = when (market) {
            "crypto" -> "کریپتو"
            "forex" -> "فارکس"
            else -> "بازار تهران"
        }
        push(
            context, prefs, CH_NEW_SIGNAL,
            "سیگنال $dir جدید ($marketName)",
            "$nameFa ($symbol) — برای جزئیات ضربه بزنید",
            "signals:$market"
        )
    }

    fun nearEntry(context: Context, market: String, symbol: String, nameFa: String, prefs: AlertPrefs) {
        push(
            context, prefs, CH_NEAR_ENTRY,
            "نزدیک شدن به نقطه ورود",
            "$nameFa ($symbol) نزدیک ورود است — آماده معامله باشید",
            "signals:$market"
        )
    }

    fun entryTouched(context: Context, market: String, symbol: String, nameFa: String, prefs: AlertPrefs) {
        push(
            context, prefs, CH_NEAR_ENTRY,
            "ورود به معامله",
            "$nameFa ($symbol) وارد معامله شد",
            "signals:$market"
        )
    }

    fun tpSl(
        context: Context, market: String, symbol: String, nameFa: String,
        status: String, pnl: Double?, prefs: AlertPrefs, pips: Double? = null
    ) {
        val title = when (status) {
            "TP1_HIT" -> "حد سود اول فعال شد"
            "TP2_HIT" -> "حد سود دوم فعال شد"
            "SL_HIT" -> "حد ضرر فعال شد"
            "BREAK_EVEN" -> "معامله سر به سر بسته شد"
            else -> "وضعیت معامله تغییر کرد"
        }
        val pnlText = when {
            market == "forex" && pips != null -> " (سود/زیان: ${"%.1f".format(pips)} پیپ)"
            pnl != null -> " (سود/زیان: ${"%.2f".format(pnl)}٪)"
            else -> ""
        }
        push(
            context, prefs, CH_TP_SL,
            title,
            "$nameFa ($symbol)$pnlText",
            "signals:$market"
        )
    }

    fun vipExpiry(context: Context, days: Int, prefs: AlertPrefs) {
        push(
            context, prefs, CH_VIP,
            "پایان اشتراک نزدیک است",
            if (days <= 1) "اشتراک VIP شما فردا به پایان می‌رسد — تمدید کنید"
            else "فقط $days روز تا پایان اشتراک VIP مانده است",
            "vip"
        )
    }

    private fun push(
        context: Context, prefs: AlertPrefs,
        channel: String, title: String, text: String, open: String
    ) {
        ensureChannels(context)
        buildAndNotify(context, prefs, channel, title, text, open)
    }

    /**
     * ارسال نوتیفیکیشن از سمت FCM (بدون نیاز به آپدیت prefs).
     */
    fun pushFcm(
        context: Context, channel: String, title: String, text: String, open: String
    ) {
        ensureChannels(context)
        buildAndNotify(context, AlertPrefs(context), channel, title, text, open)
    }

    private fun buildAndNotify(
        context: Context, prefs: AlertPrefs,
        channel: String, title: String, text: String, open: String
    ) {
        ensureChannels(context)
        val intent = Intent(context, MainActivity::class.java).apply {
            putExtra(EXTRA_OPEN, open)
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pending = PendingIntent.getActivity(
            context, open.hashCode(), intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val notif = NotificationCompat.Builder(context, channel)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .setAutoCancel(true)
            .setContentIntent(pending)
            .build()
        try {
            NotificationManagerCompat.from(context).notify(prefs.nextNotifId(), notif)
        } catch (_: SecurityException) {}
    }
}
