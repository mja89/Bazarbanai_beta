package ir.mjahmadi.bazarban.ai.ui.signal

import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.model.Signal
import ir.mjahmadi.bazarban.ai.data.model.SignalType
import ir.mjahmadi.bazarban.ai.data.model.forexPipSize
import ir.mjahmadi.bazarban.ai.databinding.ItemSignalBinding
import ir.mjahmadi.bazarban.ai.utils.Constants
import ir.mjahmadi.bazarban.ai.utils.PersianDateUtils
import ir.mjahmadi.bazarban.ai.utils.PriceFormat
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class SignalAdapter : ListAdapter<Signal, SignalAdapter.ViewHolder>(DiffCallback()) {

    var onShareClick: ((Signal) -> Unit)? = null
    var onChartClick: ((Signal) -> Unit)? = null

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val binding = ItemSignalBinding.inflate(
            LayoutInflater.from(parent.context), parent, false
        )
        return ViewHolder(binding, onShareClick, onChartClick)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        holder.bind(getItem(position))
    }

    class ViewHolder(
        private val binding: ItemSignalBinding,
        private val onShareClick: ((Signal) -> Unit)?,
        private val onChartClick: ((Signal) -> Unit)?
    ) : RecyclerView.ViewHolder(binding.root) {

        fun bind(signal: Signal) {
            bindButtons(signal)
            bindHeader(signal)
            bindLevels(signal)
            bindStatus(signal)
            bindReason(signal)
            bindWarning(signal)
        }

        private fun bindButtons(signal: Signal) {
            val entered = entryAt(signal) > 0L || signal.closedAt > 0L
            val shareable = signal.status == "ACTIVE" ||
                signal.status == "TP1_HIT" || signal.status == "EMERGENCY" ||
                (signal.status != "PENDING" && signal.status != "EXPIRED" && entered)
            binding.btnShare.isEnabled = shareable
            binding.btnShare.alpha = if (shareable) 1.0f else 0.35f
            binding.btnShare.setOnClickListener {
                if (shareable) onShareClick?.invoke(signal)
            }
            binding.btnChart.setOnClickListener {
                onChartClick?.invoke(signal)
            }
        }

        private fun bindHeader(signal: Signal) {
            val isBuy = signal.type == SignalType.BUY
            binding.tvTypeBadge.text = when (signal.type) {
                SignalType.BUY -> "خرید"
                SignalType.SELL -> "فروش"
                else -> "خنثی"
            }
            binding.tvTypeBadge.setBackgroundResource(
                if (isBuy) R.drawable.bg_signal_badge_buy else R.drawable.bg_signal_badge_sell
            )
            binding.tvMarketName.text = marketName(signal)
            binding.tvSymbol.text = compactSymbol(signal)
            binding.tvTimeframe.text = if (signal.timeframe.isEmpty()) "—" else signal.timeframe.uppercase(Locale.US)
            binding.tvConfidence.text =
                "حجم سبد ${trimNum(signal.sizePct)}٪ — ضریب اطمینان ${signal.confidence}٪"
        }

        private fun bindLevels(signal: Signal) {
            binding.tvEntry.text = formatPrice(signal.entryPrice)
            binding.tvStopLoss.text = formatPrice(signal.stopLoss)
            binding.tvTarget1.text = formatPrice(signal.target1)
            binding.tvTarget2.text = formatPrice(signal.target2)
            binding.lblEntry.text = "ورود"
            binding.lblStopLoss.text = "حد ضرر SL"
            binding.lblTarget1.text = "حد سود ۱ TP1"
            binding.lblTarget2.text = "حد سود ۲ TP2"
            binding.lblStopLoss.setTextColor(Color.parseColor("#8A8D91"))
            binding.lblTarget1.setTextColor(Color.parseColor("#8A8D91"))
            binding.lblTarget2.setTextColor(Color.parseColor("#8A8D91"))
            if (!isClosed(signal)) return
            val result = pnlPercentText(signal)
            when (signal.status) {
                "SL_HIT" -> {
                    binding.lblStopLoss.text = "حد ضرر · نتیجه: $result"
                    binding.lblStopLoss.setTextColor(Color.parseColor("#FF6B81"))
                }
                "BREAK_EVEN" -> {
                    binding.lblStopLoss.text = "حد ضرر · سر به سر"
                    binding.lblStopLoss.setTextColor(Color.parseColor("#8A8D91"))
                }
                "TP1_HIT" -> {
                    binding.lblTarget1.text = "حد سود ۱ · نتیجه: $result"
                    binding.lblTarget1.setTextColor(Color.parseColor("#4ADE80"))
                    binding.lblTarget2.text = "حد سود ۲ · لمس نشد"
                    binding.lblTarget2.setTextColor(Color.parseColor("#8A8D91"))
                }
                "TP2_HIT" -> {
                    binding.lblTarget2.text = "حد سود ۲ · نتیجه: $result"
                    binding.lblTarget2.setTextColor(Color.parseColor("#16A34A"))
                }
            }
        }

        private fun bindStatus(signal: Signal) {
            val now = System.currentTimeMillis()
            val expired = signal.expiresAt in 1..now
            when {
                signal.status == "PENDING" -> bindPending(signal, expired)
                isClosed(signal) -> bindClosed(signal)
                isEntered(signal) -> bindActive(signal)
                else -> bindPending(signal, expired)
            }
        }

        private fun bindPending(signal: Signal, expired: Boolean) {
            binding.boxPending.visibility = View.VISIBLE
            binding.boxActive.visibility = View.GONE
            binding.boxClosed.visibility = View.GONE
            binding.boxStatus.setBackgroundResource(
                if (expired) R.drawable.bg_signal_box_neutral else R.drawable.bg_signal_box_pending
            )
            val label = if (expired) "منقضی شد" else "در انتظار ورود"
            val color = if (expired) COLOR_NEUTRAL else COLOR_PENDING
            setStatusPill(label, color)
            val price = if (signal.marketPrice > 0) formatMarketPrice(signal.marketPrice) else "—"
            binding.tvPendingPrice.text = "قیمت فعلی: $price"
            binding.tvPendingPrice.setTextColor(Color.parseColor("#FFFFFF"))
            val deadline = if (signal.hardExpiresAt > 0) signal.hardExpiresAt else signal.expiresAt
            val remaining = deadline - System.currentTimeMillis()
            if (!expired && deadline > 0 && remaining > 0) {
                val h = remaining / 3_600_000
                val m = (remaining % 3_600_000) / 60_000
                val s = (remaining % 60_000) / 1_000
                binding.tvEntryTimer.text = "مهلت ورود: $h:${String.format("%02d", m)}:${String.format("%02d", s)}"
                binding.tvEntryTimer.visibility = View.VISIBLE
            } else {
                binding.tvEntryTimer.visibility = View.GONE
            }
        }

        private fun bindActive(signal: Signal) {
            binding.boxPending.visibility = View.GONE
            binding.boxActive.visibility = View.VISIBLE
            binding.boxClosed.visibility = View.GONE
            binding.boxStatus.setBackgroundResource(R.drawable.bg_signal_box_active)
            val label = when (signal.status) {
                "EMERGENCY" -> "اضطراری"
                "TP1_HIT" -> "فعال — TP1"
                else -> "فعال"
            }
            setStatusPill(label, COLOR_ACTIVE)

            val entryTime = entryAt(signal)
            binding.tvEntryInfo.text = "ورود: ${formatPrice(signal.entryPrice)} | ${dateBoth(entryTime)}"
            binding.tvEntryInfo.setTextColor(Color.parseColor("#FFFFFF"))

            val pnlValue = when {
                isForex(signal) -> livePips(signal)
                signal.marketType == "futures" && signal.leverage > 1 -> livePnl(signal) * signal.leverage
                else -> livePnl(signal)
            }
            val pnlText = when {
                isForex(signal) -> formatSignedPips(livePips(signal))
                signal.marketType == "futures" && signal.leverage > 1 ->
                    formatSignedPnl(livePnl(signal) * signal.leverage)
                else -> formatSignedPnl(livePnl(signal))
            }
            val pnlColor = if (pnlValue >= 0) Color.parseColor("#4ADE80") else Color.parseColor("#FF6B81")
            val current = if (signal.marketPrice > 0) formatMarketPrice(signal.marketPrice) else "—"
            binding.tvCurrentInfo.text = "قیمت فعلی: $current | $pnlText"
            binding.tvCurrentInfo.setTextColor(pnlColor)

            if (signal.tp1HitAt > 0) {
                binding.tvTp1Info.text = "هدف ۱: خورده ✓ | ${dateBoth(signal.tp1HitAt)}"
                binding.tvTp1Info.setTextColor(Color.parseColor("#4ADE80"))
            } else {
                binding.tvTp1Info.text = "هدف ۱: لمس نشد | در انتظار"
                binding.tvTp1Info.setTextColor(Color.parseColor("#8A8D91"))
            }
            if (signal.status == "TP2_HIT" && signal.closedAt > 0) {
                binding.tvTp2Info.text = "هدف ۲: خورده ✓ | ${dateBoth(signal.closedAt)}"
                binding.tvTp2Info.setTextColor(Color.parseColor("#16A34A"))
            } else {
                binding.tvTp2Info.text = "هدف ۲: لمس نشد | در انتظار"
                binding.tvTp2Info.setTextColor(Color.parseColor("#8A8D91"))
            }
            binding.tvActiveNote.text = if (signal.tp1HitAt > 0) {
                "۵۰٪ حجم در هدف ۱ بسته و حد ضرر به نقطه ورود منتقل شد."
            } else {
                "سیگنال فعال — تا بسته شدن یا رسیدن به هدف"
            }
            binding.tvActiveNote.setTextColor(Color.parseColor("#8A8D91"))
        }

        private fun bindClosed(signal: Signal) {
            binding.boxPending.visibility = View.GONE
            binding.boxActive.visibility = View.GONE
            binding.boxClosed.visibility = View.VISIBLE
            val resultColor = resultColor(signal)
            binding.boxStatus.setBackgroundResource(
                when (resultColor) {
                    COLOR_WIN -> R.drawable.bg_signal_box_win
                    COLOR_LOSS -> R.drawable.bg_signal_box_loss
                    else -> R.drawable.bg_signal_box_neutral
                }
            )
            setStatusPill(closedStatusLabel(signal), resultColor)
            val closeTime = signal.closedAt.takeIf { it > 0 }
                ?: signal.tp1HitAt.takeIf { it > 0 }
                ?: signal.emergencyAt.takeIf { it > 0 }
                ?: signal.timestamp
            binding.tvClosedInfo.text = "وضعیت نهایی: ${dateBoth(closeTime)}"
            binding.tvClosedInfo.setTextColor(Color.parseColor("#FFFFFF"))
            binding.tvClosedResult.text = "نتیجه نهایی: ${pnlPercentText(signal)}"
            binding.tvClosedResult.setTextColor(resultColor)
            binding.tvClosedSummary.text = closedSummary(signal)
            binding.tvClosedSummary.setTextColor(Color.parseColor("#8A8D91"))
        }

        private fun bindReason(signal: Signal) {
            val engineFilter = signal.filters.firstOrNull { it.startsWith("engine=") }
            val engineName = engineFilter?.substringAfter("engine=")?.substringBefore(" ") ?: ""
            val isBacktest = signal.filters.any { it == "is_backtest=true" }
            val strategyFa = when (engineName.lowercase(Locale.US)) {
                "breakout_retest" -> "شکست و ریتست ۲۴ ساعته"
                "volume_absorption" -> "جذب حجم"
                "squeeze_order_block" -> "فشردگی اوردربلاک"
                else -> if (signal.filters.any { it.contains("۲۴ ساعته") }) "شکست ۲۴ ساعته" else ""
            }
            if (strategyFa.isEmpty()) {
                binding.tvStrategyBadge.visibility = View.GONE
            } else {
                binding.tvStrategyBadge.text = if (isBacktest) "بک تست — $strategyFa" else strategyFa
                binding.tvStrategyBadge.visibility = View.VISIBLE
            }
            val reasons = signal.filters.filter {
                !it.startsWith("engine=") && it != "is_backtest=true" && !it.contains("آرشیو")
            }
            binding.tvReason.text = if (reasons.isEmpty()) {
                "دلیل صدور: شکست محدوده قیمتی و ریتست سطح شکست."
            } else {
                "دلیل صدور: " + reasons.joinToString(" • ")
            }
            binding.tvReason.setTextColor(Color.parseColor("#A6AAA7"))
            binding.tvProfit.text = profitText(signal)
            binding.tvTimestamp.text = if (signal.timestamp > 0) {
                "صدور: ${dateBoth(signal.timestamp)}"
            } else ""
            if (signal.issuedCount > 1) {
                binding.tvIssuedCount.text =
                    "این سیگنال ${signal.issuedCount} مرتبه در شرایط بازار صادر شده است"
                binding.tvIssuedCount.visibility = View.VISIBLE
            } else {
                binding.tvIssuedCount.visibility = View.GONE
            }
        }

        private fun bindWarning(signal: Signal) {
            val base = "مدیریت ریسک: حجم مناسب، حد ضرر رعایت شود. سیگنال توصیه مالی نیست."
            binding.tvWarning.text = when (signal.marketType) {
                "futures" -> "$base اهرم ×${signal.leverage} ریسک را چند برابر میکند."
                "forex" -> "$base سود و زیان فارکس بر حسب پیپ است."
                "tehran" -> "$base نوسان بازار تهران میتواند لحظهای باشد."
                else -> base
            }
        }

        private fun setStatusPill(text: String, color: Int) {
            binding.tvStatus.text = text
            binding.tvStatus.setTextColor(color)
            val drawable = GradientDrawable()
            drawable.shape = GradientDrawable.RECTANGLE
            drawable.cornerRadius = 20f
            drawable.setColor(Color.argb(38, Color.red(color), Color.green(color), Color.blue(color)))
            drawable.setStroke(1, color)
            binding.tvStatus.background = drawable
        }

        private fun marketName(signal: Signal): String = when (signal.marketType) {
            "futures" -> "کریپتو فیوچرز"
            "forex" -> "فارکس"
            "tehran" -> "بازار تهران"
            "spot" -> "کریپتو اسپات"
            else -> "سیگنال"
        }

        private fun compactSymbol(signal: Signal): String {
            val sym = Constants.displaySymbol(signal.symbol).ifEmpty { signal.symbol }
            return if (signal.marketType == "futures") sym.replace("/", "") else sym
        }

        private fun isForex(signal: Signal): Boolean = signal.marketType == "forex"

        private fun pipSize(signal: Signal): Double = forexPipSize(signal.symbol)

        private fun entryAt(signal: Signal): Long =
            signal.enteredAt.takeIf { it > 0L } ?: signal.activatedAt

        private fun isEntered(signal: Signal): Boolean =
            entryAt(signal) > 0L || signal.closedAt > 0L || signal.status in setOf(
                "ACTIVE", "EMERGENCY", "TP1_HIT", "TP2_HIT", "SL_HIT", "BREAK_EVEN", "MARKET_CLOSE"
            )

        private fun isClosed(signal: Signal): Boolean =
            signal.closedAt > 0L || (isEntered(signal) && signal.status in setOf(
                "TP2_HIT", "SL_HIT", "BREAK_EVEN", "MARKET_CLOSE", "EXPIRED", "CANCELLED"
            ))

        private fun closedStatusLabel(signal: Signal): String = when (signal.status) {
            "TP1_HIT" -> "بسته شد (TP1)"
            "TP2_HIT" -> "بسته شد (TP2)"
            "SL_HIT" -> "بسته شد (حد ضرر)"
            "BREAK_EVEN" -> "بسته شد (سر به سر)"
            "MARKET_CLOSE" -> "بسته شد (تسویه)"
            "EXPIRED" -> "منقضی شد"
            "CANCELLED" -> "فیل شد"
            else -> "بسته شد"
        }

        private fun closedSummary(signal: Signal): String = when (signal.status) {
            "TP2_HIT" -> "معامله با حد سود دوم بسته شد"
            "TP1_HIT" -> "معامله با حد سود اول بسته شد (۵۰٪ حجم)"
            "SL_HIT" -> "معامله با حد ضرر بسته شد"
            "BREAK_EVEN" -> "معامله سر به سر (ریسک فری) بسته شد"
            "MARKET_CLOSE" -> "معامله در پایان بازه بسته شد"
            "EXPIRED", "CANCELLED" -> "سیگنال منقضی شد و وارد معامله نشد"
            else -> "معامله بسته شد"
        }

        private fun resultValue(signal: Signal): Double {
            signal.resultPips?.let { return it }
            signal.resultPnl?.let { return it }
            if (signal.entryPrice <= 0 || signal.closedPrice <= 0) return 0.0
            val dir = if (signal.type == SignalType.SELL) -1.0 else 1.0
            return if (isForex(signal)) {
                dir * (signal.closedPrice - signal.entryPrice) / pipSize(signal)
            } else if (signal.tp1HitAt > 0) {
                pnlPartialTp1(signal, signal.closedPrice)
            } else {
                dir * (signal.closedPrice - signal.entryPrice) / signal.entryPrice * 100.0
            }
        }

        private fun resultColor(signal: Signal): Int {
            if (signal.status == "BREAK_EVEN" || signal.status == "EXPIRED" || signal.status == "CANCELLED") {
                return COLOR_NEUTRAL
            }
            val value = resultValue(signal)
            return when {
                value > 0.0001 -> COLOR_WIN
                value < -0.0001 -> COLOR_LOSS
                else -> COLOR_NEUTRAL
            }
        }

        private fun livePips(signal: Signal): Double {
            if (signal.entryPrice <= 0 || signal.marketPrice <= 0) return 0.0
            val direction = if (signal.type == SignalType.SELL) -1.0 else 1.0
            return direction * (signal.marketPrice - signal.entryPrice) / pipSize(signal)
        }

        private fun pnlPartialTp1(signal: Signal, exitPrice: Double): Double {
            val entry = signal.entryPrice
            val tp1 = signal.target1
            if (entry <= 0 || tp1 <= 0 || exitPrice <= 0) return 0.0
            val dir = if (signal.type == SignalType.SELL) -1.0 else 1.0
            val t1Rel = dir * (tp1 - entry) / entry
            val xRel = dir * (exitPrice - entry) / entry
            return (t1Rel + xRel) / 2.0 * 100.0
        }

        private fun livePnl(signal: Signal): Double {
            if (signal.entryPrice <= 0 || signal.marketPrice <= 0) return 0.0
            if (signal.status == "TP1_HIT" && signal.tp1HitAt > 0 && signal.closedAt == 0L) {
                return pnlPartialTp1(signal, signal.marketPrice)
            }
            val direction = if (signal.type == SignalType.SELL) -1.0 else 1.0
            return (signal.marketPrice - signal.entryPrice) / signal.entryPrice * direction * 100.0
        }

        private fun pnlPercentText(signal: Signal): String {
            if (isForex(signal)) {
                val pips = signal.resultPips ?: run {
                    if (signal.entryPrice > 0 && signal.closedPrice > 0) {
                        val dir = if (signal.type == SignalType.SELL) -1.0 else 1.0
                        dir * (signal.closedPrice - signal.entryPrice) / pipSize(signal)
                    } else 0.0
                }
                return formatSignedPips(pips)
            }
            val pnl = signal.resultPnl ?: run {
                if (signal.entryPrice > 0 && signal.closedPrice > 0) {
                    if (signal.tp1HitAt > 0) pnlPartialTp1(signal, signal.closedPrice)
                    else {
                        val dir = if (signal.type == SignalType.SELL) -1.0 else 1.0
                        dir * (signal.closedPrice - signal.entryPrice) / signal.entryPrice * 100.0
                    }
                } else signal.profitTarget1
            }
            return formatSignedPnl(pnl)
        }

        private fun profitText(signal: Signal): String {
            if (signal.profitTarget1 <= 0 && signal.profitTarget2 <= 0) return ""
            if (isForex(signal) && signal.entryPrice > 0) {
                val pip = pipSize(signal)
                val dir = if (signal.type == SignalType.SELL) -1.0 else 1.0
                val p1 = dir * (signal.target1 - signal.entryPrice) / pip
                val p2 = dir * (signal.target2 - signal.entryPrice) / pip
                val sl = dir * (signal.stopLoss - signal.entryPrice) / pip
                return "هدف ۱: ${formatSignedPips(p1)} • هدف ۲: ${formatSignedPips(p2)}" +
                    " • حد ضرر: ${formatSignedPips(sl)}"
            }
            val realizedT2 = if (signal.entryPrice > 0 && signal.target1 > 0) {
                pnlPartialTp1(signal, signal.target2)
            } else signal.profitTarget2
            if (signal.marketType == "futures" && signal.leverage > 1) {
                val lev = signal.leverage.toDouble()
                return "سود هدف ۱: +${trimNum(signal.profitTarget1)}٪ ×${signal.leverage} = " +
                    "+${trimNum(signal.profitTarget1 * lev)}٪ • سود هدف ۲: " +
                    "+${trimNum(realizedT2)}٪ ×${signal.leverage} = +${trimNum(realizedT2 * lev)}٪" +
                    " (پس از بستن ۵۰٪ در هدف ۱)"
            }
            return "سود هدف ۱: +${trimNum(signal.profitTarget1)}٪ • سود هدف ۲: " +
                "+${trimNum(realizedT2)}٪ (پس از بستن ۵۰٪ در هدف ۱)"
        }

        private fun formatSignedPips(pips: Double): String {
            val sign = if (pips >= 0) "+" else "-"
            return sign + trimNum(if (pips < 0) -pips else pips) + " پیپ"
        }

        private fun formatSignedPnl(pnl: Double): String {
            val sign = if (pnl >= 0) "+" else "-"
            return sign + trimNum(if (pnl < 0) -pnl else pnl) + "٪"
        }

        private fun dateBoth(millis: Long): String {
            if (millis <= 0) return "—"
            val jalali = PersianDateUtils.formatCompactJalali(millis) ?: ""
            return gregorianStamp(millis) + if (jalali.isEmpty()) "" else " | $jalali"
        }

        private fun gregorianStamp(millis: Long): String =
            GREGORIAN_STAMP.get()?.format(Date(millis)) ?: ""

        private fun trimNum(value: Double): String {
            return if (value == value.toLong().toDouble()) {
                value.toLong().toString()
            } else {
                String.format(Locale.US, "%.1f", value)
            }
        }

        private fun formatPrice(price: Double): String {
            return when {
                price >= 1000 -> String.format(Locale.US, "%.0f", price)
                price >= 100 -> String.format(Locale.US, "%.2f", price)
                price >= 1 -> String.format(Locale.US, "%.3f", price)
                price >= 0.001 -> String.format(Locale.US, "%.6f", price)
                else -> PriceFormat.format(price)
            }
        }

        private fun formatMarketPrice(price: Double): String {
            return when {
                price >= 1000 -> String.format(Locale.US, "%,.0f", price)
                price >= 100 -> String.format(Locale.US, "%,.2f", price)
                price >= 1 -> String.format(Locale.US, "%,.3f", price)
                price >= 0.001 -> String.format(Locale.US, "%.6f", price)
                else -> PriceFormat.format(price)
            }
        }
    }

    class DiffCallback : DiffUtil.ItemCallback<Signal>() {
        override fun areItemsTheSame(old: Signal, new: Signal) = old.id == new.id
        override fun areContentsTheSame(old: Signal, new: Signal) = old == new
    }

    private companion object {
        val COLOR_WIN = Color.parseColor("#4ADE80")
        val COLOR_LOSS = Color.parseColor("#FF6B81")
        val COLOR_NEUTRAL = Color.parseColor("#8A8D91")
        val COLOR_PENDING = Color.parseColor("#F59E0B")
        val COLOR_ACTIVE = Color.parseColor("#60A5FA")
        val GREGORIAN_STAMP: ThreadLocal<SimpleDateFormat> =
            object : ThreadLocal<SimpleDateFormat>() {
                override fun initialValue(): SimpleDateFormat =
                    PersianDateUtils.tehranFormat("yyyy-MM-dd HH:mm")
            }
    }
}
