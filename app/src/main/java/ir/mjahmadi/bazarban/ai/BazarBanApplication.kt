package ir.mjahmadi.bazarban.ai

import android.app.Application
import android.os.Environment
import ir.mjahmadi.bazarban.ai.data.cache.CryptoCache
import ir.mjahmadi.bazarban.ai.data.cache.CurrencyCache
import ir.mjahmadi.bazarban.ai.data.cache.MarketCache
import ir.mjahmadi.bazarban.ai.data.cache.ForexCache
import ir.mjahmadi.bazarban.ai.data.cache.StockCache
import ir.mjahmadi.bazarban.ai.utils.FontManager
import java.io.File
import java.io.PrintWriter
import java.io.StringWriter
import ir.mjahmadi.bazarban.ai.utils.PersianDateUtils
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class BazarBanApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        MarketCache.init(this)
        CurrencyCache.init(this)
        CryptoCache.init(this)
        ForexCache.init(this)
        StockCache.init(this)
        FontManager.init(this)

        Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
            try {
                val dir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
                dir.mkdirs()
                val file = File(dir, "bazarban_crash.log")
                val sw = StringWriter()
                throwable.printStackTrace(PrintWriter(sw))
                val timestamp = PersianDateUtils.tehranStamp(System.currentTimeMillis(), "yyyy-MM-dd HH:mm:ss")
                val log = "\n\n===== CRASH $timestamp =====\nThread: ${thread.name}\n$sw\n"
                file.appendText(log)
            } catch (_: Exception) {}
        }
    }
}
