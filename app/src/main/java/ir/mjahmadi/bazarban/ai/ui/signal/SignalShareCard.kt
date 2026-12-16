package ir.mjahmadi.bazarban.ai.ui.signal

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.net.Uri
import android.view.View
import android.view.ViewGroup
import androidx.core.content.FileProvider
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.model.Signal
import ir.mjahmadi.bazarban.ai.data.model.SignalType
import ir.mjahmadi.bazarban.ai.data.model.forexPipSize
import ir.mjahmadi.bazarban.ai.databinding.ViewSignalShareBinding
import ir.mjahmadi.bazarban.ai.utils.DeviceInfo
import ir.mjahmadi.bazarban.ai.utils.PriceFormat
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest
import java.util.Locale
import kotlin.math.abs
import ir.mjahmadi.bazarban.ai.utils.Constants

/**
 * ساخت کارت اشتراک قابل‌انتشار (تصویری) از وضعیت فعلی سیگنال.
 *
 * کارت شامل نقطه ورود، حد ضرر، اهداف، سود/ضرر لحظه‌ای و لوگوی بازاربان است.
 * یک کد اختصاصی (حاصل از هش شناسه دستگاه) به‌صورت واترمارک کم‌رنگ در دو گوشه
 * درج می‌شود تا در صورت انتشار کارت در شبکه‌های اجتماعی، پخش‌کننده قابل شناسایی
 * باشد؛ کد برای کاربر قابل‌دیدن نیست و ما آن را نمی‌فهمانیم.
 */
object SignalShareCard {

    /** کد شناسایی پخش‌کننده — ثابت برای هر دستگاه، بدون اطلاع کاربر. */
    fun watermarkCode(context: Context): String {
        val digest = MessageDigest.getInstance("SHA-256")
            .digest(DeviceInfo.getDeviceId(context).toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
        val short = digest.take(8).uppercase(Locale.US)
        return "BZ-" + short.chunked(4).joinToString("-")
    }

    private fun formatPrice(price: Double): String {
        if (price <= 0) return "—"
        val abs = abs(price)
        return when {
            abs >= 1000 -> String.format(Locale.US, "%,.0f", price)
            abs >= 100 -> String.format(Locale.US, "%,.2f", price)
            abs >= 1 -> String.format(Locale.US, "%,.3f", price)
            abs >= 0.001 -> String.format(Locale.US, "%.6f", price)
            else -> PriceFormat.format(price)
        }
    }

    private fun trimNum(value: Double): String {
        return if (value == value.toLong().toDouble()) {
            value.toLong().toString()
        } else {
            String.format(Locale.US, "%.1f", value)
        }
    }

    /** سیگنال بسته شده است؟ (زمان بستن روی سرور ثبت شده) */
    private fun isClosed(signal: Signal): Boolean = signal.closedAt > 0L

    private fun isForex(signal: Signal): Boolean = signal.marketType == "forex"

    private fun pipSize(signal: Signal): Double = forexPipSize(signal.symbol)

    /**
     * سودِ سیگنالی که حد سود ۱ را خورده است (نیمی در T1 و نیمی در X بسته شده):
     * `نتیجه = (T1 + X) / (۲ × E) − 1` — میانگین دو قیمت خروج تقیم بر ورود.
     */
    private fun pnlPartialTp1(signal: Signal, exitPrice: Double): Double {
        val entry = signal.entryPrice
        val tp1 = signal.target1
        if (entry <= 0 || tp1 <= 0 || exitPrice <= 0) return 0.0
        val dir = if (signal.type == SignalType.SELL) -1.0 else 1.0
        val t1Rel = dir * (tp1 - entry) / entry
        val xRel = dir * (exitPrice - entry) / entry
        val lev = if (signal.leverage > 1) signal.leverage.toDouble() else 1.0
        return (t1Rel + xRel) / 2.0 * 100.0 * lev
    }

    /** درصد سود/ضرر لحظه‌ای نسبت به نقطهٔ ورود (با احتساب اهرم). */
    private fun livePnl(signal: Signal): Double {
        if (signal.entryPrice <= 0 || signal.marketPrice <= 0) return 0.0
        // پس از خوردن حد سود ۱، نیمی از حجم بسته شده ⇒ فقط باقی‌مانده رشد می‌کند
        if (signal.status == "TP1_HIT" && signal.tp1HitAt > 0 && signal.closedAt == 0L) {
            return pnlPartialTp1(signal, signal.marketPrice)
        }
        val direction = if (signal.type == SignalType.SELL) -1.0 else 1.0
        val raw = (signal.marketPrice - signal.entryPrice) / signal.entryPrice * direction * 100.0
        val lev = if (signal.leverage > 1) signal.leverage.toDouble() else 1.0
        return raw * lev
    }

    private fun pnlSignedText(pnl: Double): String {
        val sign = if (pnl >= 0) "+" else "-"
        return sign + trimNum(abs(pnl)) + "٪"
    }

    /** ساخت کارت و ذخیره مستقیم PNG؛ روی ترد IO صدا زده شود. */
    fun saveContextBitmap(context: Context, signal: Signal): Uri? {
        return try {
            val bitmap = buildBitmap(context, signal)
            savePng(context, bitmap)
        } catch (e: Exception) {
            null
        }
    }

    /** رندر کارت اشتراک به Bitmap (عرض ثابت، ارتفاع خودکار). */
    fun buildBitmap(context: Context, signal: Signal, widthPx: Int = 900): Bitmap {
        val binding = ViewSignalShareBinding.inflate(
            android.view.LayoutInflater.from(context)
        )
        val view = binding.root

        val typeColor = if (signal.type == SignalType.BUY) {
            Color.parseColor("#00C853")
        } else {
            Color.parseColor("#FF1744")
        }

        binding.tvCardSubtitle.text = "سیگنال هوشمند معاملاتی بازاربان"
        binding.tvTypeBadge.text = if (signal.type == SignalType.BUY) "خرید" else "فروش"
        binding.tvTypeBadge.setTextColor(typeColor)

        val sym = Constants.displaySymbol(signal.symbol)
        val name = signal.nameFa.ifEmpty { sym }
        binding.tvShareSymbol.text = "$sym — $name"
        binding.tvShareSymbol.setTextColor(typeColor)

        // سیگنالِ بسته ⇒ «قیمت/سود نهایی» از داده‌های قطعی سرور
        // (قیمت خروج و نتیجهٔ ثبت‌شده)؛ سیگنالِ باز ⇒ «قیمت/سود فعلی».
        val closed = isClosed(signal)
        val pnlText: String
        val pnlColor: Int
        if (closed) {
            val finalPnl = signal.resultPnl
            pnlText = if (isForex(signal) && signal.resultPips != null) {
                val pips = signal.resultPips
                (if (pips >= 0) "+" else "-") + trimNum(abs(pips)) + " پیپ"
            } else if (finalPnl != null) {
                val kind = if (finalPnl >= 0) "سود نهایی" else "ضرر نهایی"
                "$kind: ${pnlSignedText(finalPnl)}"
            } else {
                "—"
            }
            pnlColor = if ((signal.resultPips ?: finalPnl ?: 0.0) >= 0) {
                Color.parseColor("#00C853")
            } else {
                Color.parseColor("#FF1744")
            }
        } else {
            val pnl = livePnl(signal)
            val pnlLabel = if (pnl >= 0) "سود فعلی" else "ضرر فعلی"
            pnlText = "$pnlLabel: ${pnlSignedText(pnl)}"
            pnlColor = if (pnl >= 0) Color.parseColor("#00C853") else Color.parseColor("#FF1744")
        }
        binding.tvSharePnl.text = pnlText
        binding.tvSharePnl.setTextColor(pnlColor)

        val priceValue = if (closed) signal.closedPrice else signal.marketPrice
        val priceStr = if (priceValue > 0) {
            "$${formatPrice(priceValue)}"
        } else {
            "—"
        }
        binding.tvShareMarketPrice.text = if (closed) {
            "قیمت خروج: $priceStr"
        } else {
            "قیمت فعلی (بایننس): $priceStr"
        }

        binding.tvShareEntry.text = formatPrice(signal.entryPrice)
        binding.tvShareStopLoss.text = formatPrice(signal.stopLoss)
        binding.tvShareTarget1.text = formatPrice(signal.target1)
        binding.tvShareTarget2.text = formatPrice(signal.target2)

        val detail = buildList {
            add(statusFa(signal))
            if (signal.leverage > 1) {
                add("فیوچرز ×${signal.leverage}")
            } else if (signal.marketType == "forex") {
                add("فارکس ۱:۵۰۰")
            } else {
                add("اسپات")
            }
            add("ضریب اطمینان ${signal.confidence}٪")
        }.joinToString(" • ")
        binding.tvShareStatusDetail.text = detail

        val code = watermarkCode(context)
        binding.tvWatermarkTop.text = code
        binding.tvWatermarkBottom.text = code
        binding.tvShareFooter.text = "مبنای قیمت‌گذاری: صرافی بایننس"

        // اندازه‌گیری و رسم
        val widthSpec = View.MeasureSpec.makeMeasureSpec(widthPx, View.MeasureSpec.EXACTLY)
        val heightSpec = View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED)
        view.measure(widthSpec, heightSpec)
        view.layout(0, 0, view.measuredWidth, view.measuredHeight)

        val bitmap = Bitmap.createBitmap(view.measuredWidth, view.measuredHeight, Bitmap.Config.ARGB_8888)
        view.draw(Canvas(bitmap))
        return bitmap
    }

    private fun statusFa(signal: Signal): String = when (signal.status) {
        "PENDING" -> "در انتظار نقطه ورود"
        "ACTIVE" -> "سیگنال فعال"
        "EMERGENCY" -> "اضطراری"
        "TP1_HIT" -> "فعال - TP1"
        "TP2_HIT" -> "TP2 خورده"
        "SL_HIT" -> "حد ضرر خورده"
        "BREAK_EVEN" -> "سر به سر"
        "EXPIRED" -> "منقضی شده"
        else -> signal.status
    }

    /** ذخیره PNG در حافظه و برگرداندن Uri امن برای اشتراک. */
    fun savePng(context: Context, bitmap: Bitmap): Uri? {
        val dir = File(context.cacheDir, "share").apply { mkdirs() }
        val file = File(dir, "signal_${System.currentTimeMillis()}.png")
        return try {
            FileOutputStream(file).use { out ->
                bitmap.compress(Bitmap.CompressFormat.PNG, 100, out)
            }
            FileProvider.getUriForFile(
                context,
                context.packageName + ".fileprovider",
                file
            )
        } catch (e: Exception) {
            null
        }
    }

    /** Intent اشتراک تصویر. */
    fun shareIntent(context: Context, uri: Uri, symbol: String): Intent {
        return Intent(Intent.ACTION_SEND).apply {
            type = "image/png"
            putExtra(Intent.EXTRA_STREAM, uri)
            putExtra(Intent.EXTRA_TEXT, "سیگنال $symbol — بازاربان")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
    }
}