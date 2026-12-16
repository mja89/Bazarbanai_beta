package ir.mjahmadi.bazarban.ai.ui.signal

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.util.AttributeSet
import android.view.View
import androidx.core.content.ContextCompat
import androidx.core.content.res.ResourcesCompat
import ir.mjahmadi.bazarban.ai.R
import java.util.Locale
import kotlin.math.abs

class SignalCardView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
    defStyleAttr: Int = 0
) : View(context, attrs, defStyleAttr) {

    companion object {
        // ================================================================
        // مختصات قابل تنظیم — فقط این اعداد را تغییر بده
        // همه مقادیر بر حسب dp هستند
        // ================================================================

        // ابعاد کارت
        const val CARD_W = 320f
        const val CARD_H = 400f

        // هدر: لوگو + نام بازاربان
        const val HDR_LOGO_X = 16f
        const val HDR_LOGO_Y = 16f
        const val HDR_LOGO_SZ = 40f
        const val HDR_NAME_X = 64f
        const val HDR_NAME_Y = 32f
        const val HDR_SUB_X = 64f
        const val HDR_SUB_Y = 50f

        // خط جداکننده ۱
        const val DIV1_Y = 66f

        // نماد معاملاتی
        const val SYM_X = 20f
        const val SYM_Y = 90f

        // مشخصات سیگنال (نوع | تایم‌فریم | اهرم | اطمینان)
        const val DET_X = 20f
        const val DET_Y = 116f

        // موقعیت و وضعیت
        const val POS_X = 20f
        const val POS_Y = 148f

        // قیمت فعلی
        const val PRV_X = 20f
        const val PRV_Y = 178f

        // خط جداکننده ۲
        const val DIV2_Y = 200f

        // نقاط معامله — ردیف اول
        const val LV1_LBL_X = 20f
        const val LV1_LBL_Y = 222f
        const val LV1_VAL_X = 20f
        const val LV1_VAL_Y = 242f
        const val LV1R_LBL_X = 170f
        const val LV1R_LBL_Y = 222f
        const val LV1R_VAL_X = 170f
        const val LV1R_VAL_Y = 242f

        // نقاط معامله — ردیف دوم
        const val LV2_LBL_X = 20f
        const val LV2_LBL_Y = 272f
        const val LV2_VAL_X = 20f
        const val LV2_VAL_Y = 292f
        const val LV2R_LBL_X = 170f
        const val LV2R_LBL_Y = 272f
        const val LV2R_VAL_X = 170f
        const val LV2R_VAL_Y = 292f

        // فوتر
        const val FTR_X = 20f
        const val FTR_Y = 330f

        // واترمارک
        const val WM_TOP_X = 280f
        const val WM_TOP_Y = 28f
        const val WM_BOT_X = 20f
        const val WM_BOT_Y = 380f

        // پس‌زمینه کارت — برای تعویض به تصویر قالب، فقط نام resource را عوض کن
        private val CARD_BG_RES = R.drawable.bg_share_card

        // رنگ‌ها
        const val CLR_GREEN = "#00C853"
        const val CLR_RED = "#FF1744"
        const val CLR_WHITE = "#FFFFFF"
        const val CLR_GRAY = "#A6AAA7"
        const val CLR_GOLD = "#F7BB35"
        const val CLR_DIVIDER = "#3A3D40"

        // اندازه فونت (sp)
        const val FS_HEADER_NAME = 19f
        const val FS_HEADER_SUB = 10f
        const val FS_SYMBOL = 20f
        const val FS_DETAILS = 12f
        const val FS_POSITION = 16f
        const val FS_PRICE = 12f
        const val FS_LEVEL_LABEL = 10f
        const val FS_LEVEL_VALUE = 14f
        const val FS_FOOTER = 10f
        const val FS_WATERMARK = 9f
    }

    var data: SignalPreviewData = SignalPreviewData()
        set(value) {
            field = value
            invalidate()
        }

    private val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val dividerPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val labelPaint = Paint(Paint.ANTI_ALIAS_FLAG)

    private val typeFaceRegular: Typeface? = try {
        ResourcesCompat.getFont(context, R.font.defaultfont)
    } catch (_: Exception) { null }

    private val typeFaceBold: Typeface? = try {
        ResourcesCompat.getFont(context, R.font.secondheaderfont)
    } catch (_: Exception) { null }

    private val typeFaceTitle: Typeface? = try {
        ResourcesCompat.getFont(context, R.font.titlefont)
    } catch (_: Exception) { null }

    init {
        dividerPaint.apply {
            color = Color.parseColor(CLR_DIVIDER)
            strokeWidth = 1f
            style = Paint.Style.STROKE
        }
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val w = MeasureSpec.getSize(widthMeasureSpec)
        val h = (w * CARD_H / CARD_W).toInt()
        setMeasuredDimension(w, h)
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val s = width.toFloat() / CARD_W
        drawCard(canvas, data, s)
    }

    private fun drawCard(canvas: Canvas, d: SignalPreviewData, s: Float) {
        drawBackground(canvas, s)
        drawWatermarks(canvas, d, s)
        drawHeader(canvas, s)
        drawDivider(canvas, DIV1_Y, s)
        drawSymbol(canvas, d, s)
        drawDetails(canvas, d, s)
        drawPosition(canvas, d, s)
        drawPrice(canvas, d, s)
        drawDivider(canvas, DIV2_Y, s)
        drawLevels(canvas, d, s)
        drawFooter(canvas, s)
    }

    private fun drawBackground(canvas: Canvas, s: Float) {
        val drawable: Drawable? = ContextCompat.getDrawable(context, CARD_BG_RES)
        if (drawable != null) {
            val w = (CARD_W * s).toInt()
            val h = (CARD_H * s).toInt()
            drawable.setBounds(0, 0, w, h)
            drawable.draw(canvas)
        } else {
            val rect = RectF(0f, 0f, CARD_W * s, CARD_H * s)
            val gradient = LinearGradient(
                0f, 0f, 0f, CARD_H * s,
                intArrayOf(
                    Color.parseColor("#2A2510"),
                    Color.parseColor("#191A1C"),
                    Color.parseColor("#141517")
                ),
                floatArrayOf(0f, 0.5f, 1f),
                Shader.TileMode.CLAMP
            )
            bgPaint.shader = gradient
            canvas.drawRoundRect(rect, 16f * s, 16f * s, bgPaint)
            bgPaint.shader = null
            borderPaint.apply {
                style = Paint.Style.STROKE
                strokeWidth = 2f * s
                color = Color.parseColor(CLR_GOLD)
            }
            canvas.drawRoundRect(rect, 16f * s, 16f * s, borderPaint)
        }
    }

    private fun drawWatermarks(canvas: Canvas, d: SignalPreviewData, s: Float) {
        textPaint.apply {
            color = Color.parseColor(CLR_GOLD)
            textSize = FS_WATERMARK * s
            alpha = 40
            typeface = typeFaceBold
        }
        canvas.drawText("BZ-PREVIEW", WM_TOP_X * s, WM_TOP_Y * s, textPaint)
        canvas.drawText("BZ-PREVIEW", WM_BOT_X * s, WM_BOT_Y * s, textPaint)
        textPaint.alpha = 255
    }

    private fun drawHeader(canvas: Canvas, s: Float) {
        val logo: Drawable? = ContextCompat.getDrawable(context, R.drawable.logo_bazarban)
        if (logo != null) {
            val sz = (HDR_LOGO_SZ * s).toInt()
            val x = (HDR_LOGO_X * s).toInt()
            val y = (HDR_LOGO_Y * s).toInt()
            logo.setBounds(x, y, x + sz, y + sz)
            logo.draw(canvas)
        }

        textPaint.apply {
            color = Color.WHITE
            textSize = FS_HEADER_NAME * s
            typeface = typeFaceTitle
            textAlign = Paint.Align.LEFT
        }
        canvas.drawText("\u0628\u0627\u0632\u0627\u0631\u0628\u0627\u0646", HDR_NAME_X * s, HDR_NAME_Y * s, textPaint)

        textPaint.apply {
            color = Color.parseColor(CLR_GRAY)
            textSize = FS_HEADER_SUB * s
            typeface = typeFaceRegular
        }
        canvas.drawText("\u0633\u06cc\u06af\u0646\u0627\u0644 \u0647\u0648\u0634\u0645\u0646\u062f \u0645\u0639\u0627\u0645\u0644\u0627\u062a\u06cc", HDR_SUB_X * s, HDR_SUB_Y * s, textPaint)
    }

    private fun drawDivider(canvas: Canvas, yDp: Float, s: Float) {
        canvas.drawLine(16f * s, yDp * s, (CARD_W - 16f) * s, yDp * s, dividerPaint)
    }

    private fun drawSymbol(canvas: Canvas, d: SignalPreviewData, s: Float) {
        val color = if (d.signalType == "BUY") Color.parseColor(CLR_GREEN) else Color.parseColor(CLR_RED)
        textPaint.apply {
            this.color = color
            textSize = FS_SYMBOL * s
            typeface = typeFaceBold
            textAlign = Paint.Align.LEFT
        }
        canvas.drawText(d.symbol, SYM_X * s, SYM_Y * s, textPaint)
    }

    private fun drawDetails(canvas: Canvas, d: SignalPreviewData, s: Float) {
        val typeFa = if (d.signalType == "BUY") "\u062e\u0631\u06cc\u062f" else "\u0641\u0631\u0648\u0634"
        val text = "$typeFa | ${d.timeframe} | \u0627\u0647\u0631\u0645 ${d.leverage}x | \u0627\u0637\u0645\u06cc\u0646\u0627\u0646 ${d.confidence}%"
        textPaint.apply {
            color = Color.WHITE
            textSize = FS_DETAILS * s
            typeface = typeFaceRegular
        }
        canvas.drawText(text, DET_X * s, DET_Y * s, textPaint)
    }

    private fun drawPosition(canvas: Canvas, d: SignalPreviewData, s: Float) {
        val sign = if (d.positionChange >= 0) "+" else ""
        val text = "\u0648\u0636\u0639\u06cc\u062a: $sign${formatPm(d.positionChange)}\u2030 / ${d.status}"
        val color = if (d.positionChange >= 0) Color.parseColor(CLR_GREEN) else Color.parseColor(CLR_RED)
        textPaint.apply {
            this.color = color
            textSize = FS_POSITION * s
            typeface = typeFaceBold
        }
        canvas.drawText(text, POS_X * s, POS_Y * s, textPaint)
    }

    private fun drawPrice(canvas: Canvas, d: SignalPreviewData, s: Float) {
        val text = "Current Price: ${formatPrice(d.currentPrice)}"
        textPaint.apply {
            color = Color.parseColor(CLR_GRAY)
            textSize = FS_PRICE * s
            typeface = typeFaceRegular
        }
        canvas.drawText(text, PRV_X * s, PRV_Y * s, textPaint)
    }

    private fun drawLevels(canvas: Canvas, d: SignalPreviewData, s: Float) {
        labelPaint.apply {
            color = Color.parseColor(CLR_GRAY)
            textSize = FS_LEVEL_LABEL * s
            typeface = typeFaceRegular
        }
        textPaint.apply {
            color = Color.WHITE
            textSize = FS_LEVEL_VALUE * s
            typeface = typeFaceBold
        }

        canvas.drawText("\u0648\u0631\u0648\u062f", LV1_LBL_X * s, LV1_LBL_Y * s, labelPaint)
        canvas.drawText(formatPrice(d.entry), LV1_VAL_X * s, LV1_VAL_Y * s, textPaint)

        textPaint.color = Color.parseColor(CLR_GREEN)
        canvas.drawText("TP1", LV1R_LBL_X * s, LV1R_LBL_Y * s, labelPaint)
        canvas.drawText(formatPrice(d.tp1), LV1R_VAL_X * s, LV1R_VAL_Y * s, textPaint)

        textPaint.color = Color.WHITE
        canvas.drawText("TP2", LV2_LBL_X * s, LV2_LBL_Y * s, labelPaint)
        canvas.drawText(formatPrice(d.tp2), LV2_VAL_X * s, LV2_VAL_Y * s, textPaint)

        textPaint.color = Color.parseColor(CLR_RED)
        canvas.drawText("SL", LV2R_LBL_X * s, LV2R_LBL_Y * s, labelPaint)
        canvas.drawText(formatPrice(d.sl), LV2R_VAL_X * s, LV2R_VAL_Y * s, textPaint)
    }

    private fun drawFooter(canvas: Canvas, s: Float) {
        textPaint.apply {
            color = Color.parseColor(CLR_GRAY)
            textSize = FS_FOOTER * s
            typeface = typeFaceRegular
        }
        canvas.drawText("\u0645\u0628\u0646\u0627\u06cc \u0642\u06cc\u0645\u062a\u200c\u06af\u0630\u0627\u0631\u06cc: \u0635\u0631\u0627\u0641\u06cc \u0628\u0627\u06cc\u0646\u0646\u0633", FTR_X * s, FTR_Y * s, textPaint)
    }

    fun toBitmap(bitmapWidth: Int = 900): Bitmap {
        val bitmapHeight = (bitmapWidth * CARD_H / CARD_W).toInt()
        val bitmap = Bitmap.createBitmap(bitmapWidth, bitmapHeight, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val scale = bitmapWidth.toFloat() / CARD_W
        drawCard(canvas, data, scale)
        return bitmap
    }

    private fun formatPrice(p: Double): String {
        if (p <= 0) return "\u2014"
        val abs = abs(p)
        return when {
            abs >= 1000 -> String.format(Locale.US, "%,.0f", p)
            abs >= 100 -> String.format(Locale.US, "%,.2f", p)
            abs >= 1 -> String.format(Locale.US, "%,.3f", p)
            else -> String.format(Locale.US, "%.6f", p)
        }
    }

    private fun formatPm(v: Double): String {
        val abs = abs(v)
        return if (abs == abs.toLong().toDouble()) {
            abs.toLong().toString()
        } else {
            String.format(Locale.US, "%.1f", abs)
        }
    }
}
