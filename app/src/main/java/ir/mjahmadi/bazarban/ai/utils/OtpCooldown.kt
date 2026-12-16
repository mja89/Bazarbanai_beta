package ir.mjahmadi.bazarban.ai.utils

import android.content.Context
import android.os.CountDownTimer
import com.google.android.material.button.MaterialButton

object OtpCooldown {

    const val DEFAULT_SECONDS = 120L
    private const val PREFS = "otp_cooldown"

    fun key(purpose: String, phone: String): String =
        "${purpose.trim().lowercase()}:${phone.trim()}"

    fun remaining(context: Context, key: String): Long {
        val deadline = prefs(context).getLong(key, 0L)
        return (deadline - System.currentTimeMillis()).coerceAtLeast(0L)
    }

    fun mark(context: Context, key: String, seconds: Long = DEFAULT_SECONDS) {
        prefs(context).edit()
            .putLong(key, System.currentTimeMillis() + seconds.coerceAtLeast(1L) * 1000L)
            .apply()
    }

    fun clear(context: Context, key: String) {
        prefs(context).edit().remove(key).apply()
    }

    fun begin(
        button: MaterialButton,
        context: Context,
        key: String,
        idleText: String,
        seconds: Long = DEFAULT_SECONDS
    ): CountDownTimer? {
        mark(context, key, seconds)
        return attach(button, context, key, idleText)
    }

    fun attach(
        button: MaterialButton,
        context: Context,
        key: String,
        idleText: String
    ): CountDownTimer? {
        val remaining = remaining(context, key)
        if (remaining <= 0L) {
            clear(context, key)
            button.isEnabled = true
            button.text = idleText
            return null
        }
        button.isEnabled = false
        val appContext = context.applicationContext
        val timer = object : CountDownTimer(remaining, 1000L) {
            override fun onTick(millisUntilFinished: Long) {
                button.text = "درخواست مجدد تا ${format(millisUntilFinished)}"
            }

            override fun onFinish() {
                clear(appContext, key)
                button.isEnabled = true
                button.text = idleText
            }
        }
        timer.start()
        return timer
    }

    fun format(millis: Long): String {
        val totalSeconds = ((millis + 999L) / 1000L).coerceAtLeast(0L)
        val minutes = totalSeconds / 60L
        val seconds = totalSeconds % 60L
        return faDigits(String.format(java.util.Locale.US, "%d:%02d", minutes, seconds))
    }

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    private fun faDigits(text: String): String = text.map { ch ->
        if (ch in '0'..'9') '۰' + (ch - '0') else ch
    }.joinToString("")
}
