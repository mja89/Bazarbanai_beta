package ir.mjahmadi.bazarban.ai.ui.widget

import android.content.Context
import android.util.AttributeSet
import android.util.TypedValue
import androidx.appcompat.widget.AppCompatTextView

class AutoFitTextView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
    defStyleAttr: Int = android.R.attr.textViewStyle
) : AppCompatTextView(context, attrs, defStyleAttr) {

    var minTextSizeSp: Float = 8f
    var maxTextSizeSp: Float = 0f

    init {
        maxLines = 1
        isSingleLine = true
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)

        val mode = MeasureSpec.getMode(widthMeasureSpec)
        if (mode == MeasureSpec.UNSPECIFIED) return

        val availableWidth = MeasureSpec.getSize(widthMeasureSpec) - paddingLeft - paddingRight
        if (availableWidth <= 0) return

        val scaledDensity = resources.displayMetrics.scaledDensity
        val minPx = minTextSizeSp * scaledDensity
        val maxPx = if (maxTextSizeSp > 0) maxTextSizeSp * scaledDensity else 0f
        var textWidth = paint.measureText(text.toString())
        var sizePx = textSize
        var guard = 0

        while (textWidth > availableWidth && sizePx > minPx && guard < 30) {
            sizePx = (sizePx - 0.5f * scaledDensity).coerceAtLeast(minPx)
            setTextSize(TypedValue.COMPLEX_UNIT_PX, sizePx)
            textWidth = paint.measureText(text.toString())
            guard++
        }

        if (maxPx > 0 && sizePx > maxPx) {
            setTextSize(TypedValue.COMPLEX_UNIT_PX, maxPx)
        }

        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
    }
}
