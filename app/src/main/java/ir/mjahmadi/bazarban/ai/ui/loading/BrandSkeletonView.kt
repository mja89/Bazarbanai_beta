package ir.mjahmadi.bazarban.ai.ui.loading

import android.animation.ValueAnimator
import android.content.Context
import android.util.AttributeSet
import android.view.View
import android.view.animation.LinearInterpolator
import android.widget.LinearLayout
import ir.mjahmadi.bazarban.ai.R
import kotlin.math.PI
import kotlin.math.sin

class BrandSkeletonView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
    defStyleAttr: Int = 0
) : LinearLayout(context, attrs, defStyleAttr) {

    private var shimmer1: View? = null
    private var shimmer2: View? = null
    private var pulseDot: View? = null
    private var animator: ValueAnimator? = null

    override fun onFinishInflate() {
        super.onFinishInflate()
        shimmer1 = findViewById(R.id.shimmer1)
        shimmer2 = findViewById(R.id.shimmer2)
        pulseDot = findViewById(R.id.pulseDot)
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        post { start() }
    }

    override fun onDetachedFromWindow() {
        stop()
        super.onDetachedFromWindow()
    }

    private fun start() {
        if (animator != null) return
        animator = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = 1_500L
            repeatCount = ValueAnimator.INFINITE
            interpolator = LinearInterpolator()
            addUpdateListener { valueAnimator ->
                val phase = valueAnimator.animatedValue as Float
                moveShimmer(shimmer1, phase)
                moveShimmer(shimmer2, phase)
                pulseDot?.let {
                    val pulse = ((sin(phase * 2.0 * PI - PI / 2.0) + 1.0) / 2.0).toFloat()
                    it.alpha = 0.35f + 0.65f * pulse
                    it.scaleX = 0.8f + 0.35f * pulse
                    it.scaleY = 0.8f + 0.35f * pulse
                }
            }
            start()
        }
    }

    private fun moveShimmer(view: View?, phase: Float) {
        val target = view ?: return
        val parentWidth = (target.parent as? View)?.width ?: 0
        if (parentWidth <= 0) return
        val width = target.width.coerceAtLeast(dp(96))
        target.translationX = -width + (parentWidth + width) * phase
    }

    private fun stop() {
        animator?.cancel()
        animator = null
    }

    private fun dp(value: Int): Int =
        (value * resources.displayMetrics.density).toInt()
}
