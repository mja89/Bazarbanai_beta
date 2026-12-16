package ir.mjahmadi.bazarban.ai.ui.loading

import android.animation.ValueAnimator
import android.content.Context
import android.util.AttributeSet
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.animation.LinearInterpolator
import android.widget.LinearLayout
import ir.mjahmadi.bazarban.ai.BuildConfig
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.databinding.ViewBrandLoadingBinding
import kotlin.math.PI
import kotlin.math.sin

class BrandLoadingView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
    defStyleAttr: Int = 0
) : LinearLayout(context, attrs, defStyleAttr) {

    private val binding: ViewBrandLoadingBinding =
        ViewBrandLoadingBinding.inflate(LayoutInflater.from(context), this)

    private var animator: ValueAnimator? = null

    init {
        orientation = VERTICAL
        gravity = Gravity.CENTER_HORIZONTAL
        setBackgroundResource(R.drawable.bg_dialog_card)
        setPadding(dp(22), dp(18), dp(22), dp(16))
    }

    fun setMode(mode: BrandLoadingMode, message: String? = null) {
        binding.ivBrandIcon.setImageResource(
            when (mode) {
                BrandLoadingMode.PASSWORD_UPDATE -> R.drawable.ic_brand_lock
                BrandLoadingMode.DEVICE_SYNC -> R.drawable.ic_brand_sync
                BrandLoadingMode.OTP_SEND,
                BrandLoadingMode.OTP_VERIFY -> R.drawable.ic_brand_sms
                BrandLoadingMode.CHART -> R.drawable.ic_brand_chart
                else -> R.drawable.logo_bazarban
            }
        )
        binding.pbBrandCircle.isIndeterminate = true
        binding.tvBrandDetail.visibility = View.GONE
        binding.tvBrandMessage.text = message ?: defaultMessage(mode)
        if (mode == BrandLoadingMode.PASSWORD_UPDATE ||
            mode == BrandLoadingMode.DEVICE_SYNC ||
            mode == BrandLoadingMode.OTP_SEND ||
            mode == BrandLoadingMode.OTP_VERIFY ||
            mode == BrandLoadingMode.CHART
        ) {
            binding.ivBrandIcon.setPadding(dp(8), dp(8), dp(8), dp(8))
        } else {
            binding.ivBrandIcon.setPadding(0, 0, 0, 0)
        }
    }

    fun setDataProgress(percent: Int, detail: String?) {
        val safe = percent.coerceIn(0, 100)
        binding.pbBrandCircle.isIndeterminate = true
        binding.tvBrandMessage.text = "درحال بارگذاری اطلاعات ... - $safe٪"
        binding.tvBrandDetail.visibility =
            if (BuildConfig.FLAVOR == "internal" && !detail.isNullOrBlank()) View.VISIBLE else View.GONE
        binding.tvBrandDetail.text = detail.orEmpty()
    }

    fun start() {
        if (animator != null) return
        animator = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = 1_600L
            repeatCount = ValueAnimator.INFINITE
            interpolator = LinearInterpolator()
            addUpdateListener { valueAnimator ->
                val phase = valueAnimator.animatedValue as Float
                val pulse = ((sin(phase * 2.0 * PI - PI / 2.0) + 1.0) / 2.0).toFloat()
                binding.ivBrandIcon.alpha = 0.82f + 0.18f * pulse
            }
            start()
        }
    }

    fun stop() {
        animator?.cancel()
        animator = null
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        start()
    }

    override fun onDetachedFromWindow() {
        stop()
        super.onDetachedFromWindow()
    }

    private fun defaultMessage(mode: BrandLoadingMode): String = when (mode) {
        BrandLoadingMode.AUTH_INITIAL -> "در حال ساخت حساب کاربری ..."
        BrandLoadingMode.AUTH_RETURNING -> "درحال ورود به حساب کاربری ..."
        BrandLoadingMode.ANALYSIS -> "در حال پردازش داده‌ها و تحلیل هوشمند..."
        BrandLoadingMode.PASSWORD_UPDATE -> "در حال به‌روزرسانی و ایمن‌سازی رمز ورود..."
        BrandLoadingMode.DEVICE_SYNC -> "در حال ثبت و همگام‌سازی شناسه دستگاه جدید..."
        BrandLoadingMode.DATA_LOAD -> "درحال بارگذاری اطلاعات ..."
        BrandLoadingMode.OTP_SEND -> "درحال ارسال کد تایید ..."
        BrandLoadingMode.OTP_VERIFY -> "درحال اعتبارسنجی ..."
        BrandLoadingMode.CHART -> "در حال بارگذاری نمودار..."
        BrandLoadingMode.PROFILE_UPDATE -> "در حال ذخیره اطلاعات کاربری..."
    }

    private fun dp(value: Int): Int =
        (value * resources.displayMetrics.density).toInt()
}
