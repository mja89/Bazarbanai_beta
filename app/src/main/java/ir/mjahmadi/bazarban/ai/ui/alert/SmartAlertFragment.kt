package ir.mjahmadi.bazarban.ai.ui.alert

import android.graphics.Color
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.TextView
import androidx.fragment.app.Fragment
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.databinding.FragmentSmartAlertBinding
import ir.mjahmadi.bazarban.ai.ui.analysis.SymbolAnalysisFragment
import ir.mjahmadi.bazarban.ai.utils.PersianDateUtils
import ir.mjahmadi.bazarban.ai.utils.SmartAssetSymbols
import org.json.JSONArray
import java.util.Locale
import androidx.core.content.ContextCompat

class SmartAlertFragment : Fragment() {

    private var _binding: FragmentSmartAlertBinding? = null
    private val binding get() = _binding!!

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentSmartAlertBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        binding.tvTitle.text = "تحلیل هوشمند بازار"
        binding.tvSubtitle.text = "آخرین به‌روزرسانی: ..."
        binding.btnRetry.visibility = View.GONE

        val dao = AppDatabase.getInstance(requireContext()).dao()
        dao.observeSmartAnalysis().observe(viewLifecycleOwner) { items ->
            if (items.isEmpty()) {
                binding.scrollAnalysis.visibility = View.GONE
                binding.errorContainer.visibility = View.VISIBLE
                binding.tvError.text = "تحلیلی موجود نیست"
                return@observe
            }
            showAnalysis(items)
        }
    }

    /** سن تحلیل بر حسب دقیقه (زمان ذخیره‌شده UTC است). */
    private fun ageMinutes(updatedAt: String): Long {
        return try {
            val parsed = java.text.SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US)
                .apply { timeZone = java.util.TimeZone.getTimeZone("UTC") }
                .parse(updatedAt)?.time ?: return 0L
            (System.currentTimeMillis() - parsed) / 60000L
        } catch (e: Exception) {
            0L
        }
    }

    private fun showAnalysis(items: List<ir.mjahmadi.bazarban.ai.data.db.entity.SmartAnalysisEntity>) {
        binding.scrollAnalysis.visibility = View.VISIBLE
        binding.errorContainer.visibility = View.GONE

        val updatedAt = items.firstOrNull()?.updatedAt ?: ""
        if (updatedAt.isNotBlank()) {
            val whenText = PersianDateUtils.formatTehranDateTime(updatedAt)
            val ageMin = ageMinutes(updatedAt)
            // هشدار کهنگی: اگر تحلیل در نیم‌ساعت گذشته صادر نشده باشد
            val isStale = whenText.isNotBlank() && ageMin > STALE_MINUTES
            binding.tvSubtitle.text = if (isStale) {
                "⚠ تحلیل به‌روز نیست · آخرین: $whenText"
            } else {
                "آخرین به‌روزرسانی: $whenText"
            }
            binding.tvSubtitle.setTextColor(if (isStale) {
                ContextCompat.getColor(requireContext(), R.color.warn_orange)
            } else {
                ContextCompat.getColor(requireContext(), R.color.text_secondary)
            })
        }

        binding.containerAnalysis.removeAllViews()

        val overview = items.filter { it.type == "OVERVIEW" }
        val bullish = items.filter { it.type == "BULLISH" }
        val bearish = items.filter { it.type == "BEARISH" }
        val neutral = items.filter { it.type == "NEUTRAL" }

        val analysisItems = items.filter { it.type != "OVERVIEW" }
        if (analysisItems.isNotEmpty()) {
            addMarketSentimentBar(analysisItems)
        }

        if (overview.isNotEmpty()) {
            addOverviewCard(overview.first())
        }

        if (bullish.isNotEmpty()) {
            addSectionHeader("📈 تحلیل‌های صعودی", "#00C853")
            bullish.forEach { addAnalysisCard(it) }
        }

        if (bearish.isNotEmpty()) {
            addSectionHeader("📉 تحلیل‌های نزولی", "#FF1744")
            bearish.forEach { addAnalysisCard(it) }
        }

        if (neutral.isNotEmpty()) {
            addSectionHeader("⚖️ تحلیل‌های خنثی", "#FADD40")
            neutral.forEach { addAnalysisCard(it) }
        }
    }

    private fun addOverviewCard(item: ir.mjahmadi.bazarban.ai.data.db.entity.SmartAnalysisEntity) {
        val cardView = LayoutInflater.from(requireContext())
            .inflate(R.layout.item_smart_analysis, binding.containerAnalysis, false)

        val tvTypeIndicator = cardView.findViewById<TextView>(R.id.tvTypeIndicator)
        val tvAssetName = cardView.findViewById<TextView>(R.id.tvAssetName)
        val tvConfidence = cardView.findViewById<TextView>(R.id.tvConfidence)
        val tvAnalysisTitle = cardView.findViewById<TextView>(R.id.tvAnalysisTitle)
        val containerReasons = cardView.findViewById<LinearLayout>(R.id.containerReasons)
        val tvPrediction = cardView.findViewById<TextView>(R.id.tvPrediction)

        tvTypeIndicator.text = "📊"
        tvTypeIndicator.setTextColor(Color.parseColor("#FADD40"))
        tvAssetName.text = item.asset
        tvAssetName.setTextColor(Color.parseColor("#FADD40"))
        tvConfidence.visibility = View.GONE
        tvAnalysisTitle.text = item.title
        containerReasons.visibility = View.GONE
        tvPrediction.text = item.prediction

        binding.containerAnalysis.addView(cardView)
    }

    private fun sentimentPercent(score: Double): String {
        val pct = Math.round(score * 100)
        val sign = when {
            pct > 0 -> "+"
            pct < 0 -> "-"
            else -> ""
        }
        return "$sign${Math.abs(pct)}٪"
    }

    private fun addMarketSentimentBar(
        items: List<ir.mjahmadi.bazarban.ai.data.db.entity.SmartAnalysisEntity>
    ) {
        val scored = items.filter { it.sentimentScore != 0.0 }
        if (scored.isEmpty()) return
        val avg = scored.map { it.sentimentScore }.average()
        val pctText = sentimentPercent(avg)
        val color = when {
            avg > 0.15 -> Color.parseColor("#00C853")
            avg < -0.15 -> Color.parseColor("#FF1744")
            else -> Color.parseColor("#FADD40")
        }
        val bar = TextView(requireContext()).apply {
            text = "سنتیمنت کلی بازار: $pctText"
            setTextColor(color)
            textSize = 14f
            typeface = android.graphics.Typeface.DEFAULT_BOLD
            setPadding(0, 6, 0, 12)
        }
        binding.containerAnalysis.addView(bar)
    }

    private fun addSectionHeader(title: String, color: String) {
        val header = TextView(requireContext()).apply {
            text = title
            setTextColor(Color.parseColor(color))
            textSize = 16f
            setPadding(0, 24, 0, 12)
        }
        binding.containerAnalysis.addView(header)
    }

    private fun addAnalysisCard(item: ir.mjahmadi.bazarban.ai.data.db.entity.SmartAnalysisEntity) {
        val cardView = LayoutInflater.from(requireContext())
            .inflate(R.layout.item_smart_analysis, binding.containerAnalysis, false)

        val tvTypeIndicator = cardView.findViewById<TextView>(R.id.tvTypeIndicator)
        val tvAssetName = cardView.findViewById<TextView>(R.id.tvAssetName)
        val tvConfidence = cardView.findViewById<TextView>(R.id.tvConfidence)
        val tvAnalysisTitle = cardView.findViewById<TextView>(R.id.tvAnalysisTitle)
        val containerReasons = cardView.findViewById<LinearLayout>(R.id.containerReasons)
        val tvPrediction = cardView.findViewById<TextView>(R.id.tvPrediction)
        val rowSentiment = cardView.findViewById<LinearLayout>(R.id.rowSentiment)
        val tvSentimentLabel = cardView.findViewById<TextView>(R.id.tvSentimentLabel)
        val tvSentimentScore = cardView.findViewById<TextView>(R.id.tvSentimentScore)
        val rowPosition = cardView.findViewById<LinearLayout>(R.id.rowPosition)
        val tvPosition = cardView.findViewById<TextView>(R.id.tvPosition)

        when (item.type) {
            "BULLISH" -> {
                tvTypeIndicator.text = "⬆"
                tvTypeIndicator.setTextColor(Color.parseColor("#00C853"))
                tvAssetName.setTextColor(Color.parseColor("#00C853"))
            }
            "BEARISH" -> {
                tvTypeIndicator.text = "⬇"
                tvTypeIndicator.setTextColor(Color.parseColor("#FF1744"))
                tvAssetName.setTextColor(Color.parseColor("#FF1744"))
            }
            else -> {
                tvTypeIndicator.text = "➡"
                tvTypeIndicator.setTextColor(Color.parseColor("#FADD40"))
                tvAssetName.setTextColor(Color.parseColor("#FADD40"))
            }
        }

        tvAssetName.text = item.asset
        tvConfidence.text = "${item.confidence}%"
        tvAnalysisTitle.text = item.title
        tvPrediction.text = item.prediction

        bindSentiment(rowSentiment, tvSentimentLabel, tvSentimentScore, item)
        bindPosition(rowPosition, tvPosition, item)

        containerReasons.removeAllViews()
        try {
            val reasonsArray = JSONArray(item.reasonsJson)
            for (i in 0 until reasonsArray.length()) {
                val reasonView = TextView(requireContext()).apply {
                    text = "• ${reasonsArray.optString(i)}"
                    setTextColor(Color.parseColor("#A6AAA7"))
                    textSize = 13f
                    setPadding(0, 4, 0, 4)
                }
                containerReasons.addView(reasonView)
            }
        } catch (_: Exception) {
        }

        cardView.setOnClickListener {
            val target = SmartAssetSymbols.resolve(item.asset)
            parentFragmentManager.beginTransaction()
                .add(
                    R.id.fragmentContainer,
                    SymbolAnalysisFragment.newInstance(
                        target?.symbol.orEmpty(),
                        item.asset,
                        target?.market.orEmpty(),
                        item.asset,
                        item
                    )
                )
                .addToBackStack(null)
                .commit()
        }

        binding.containerAnalysis.addView(cardView)
    }

    private fun bindSentiment(
        row: LinearLayout,
        label: TextView,
        scoreTv: TextView,
        item: ir.mjahmadi.bazarban.ai.data.db.entity.SmartAnalysisEntity
    ) {
        if (item.sentimentScore != 0.0 || item.sentimentLabel.isNotBlank()) {
            val score = item.sentimentScore
            var labelText = "خنثی"
            var color = Color.parseColor("#FADD40")
            when (item.sentimentLabel.lowercase()) {
                "bullish" -> {
                    labelText = "صعودی"
                    color = Color.parseColor("#00C853")
                }
                "bearish" -> {
                    labelText = "نزولی"
                    color = Color.parseColor("#FF1744")
                }
            }
            label.text = labelText
            label.setTextColor(color)
            scoreTv.text = sentimentPercent(score)
            scoreTv.setTextColor(color)
            row.visibility = View.VISIBLE
        }
    }

    private fun bindPosition(
        row: LinearLayout,
        tv: TextView,
        item: ir.mjahmadi.bazarban.ai.data.db.entity.SmartAnalysisEntity
    ) {
        if (item.positionJson.isBlank() || item.positionJson == "{}") return
        try {
            val pos = org.json.JSONObject(item.positionJson)
            val entry = pos.optDouble("entry", 0.0)
            val sl = pos.optDouble("stop_loss", 0.0)
            val tp1 = pos.optDouble("tp1", 0.0)
            val tp2 = pos.optDouble("tp2", 0.0)
            val rr = pos.optString("risk_reward", "1:0")
            val size = pos.optDouble("size_pct", 0.0)
            val lev = pos.optInt("leverage", 1)
            if (entry <= 0) return
            val sb = StringBuilder()
            sb.append("ورود ${formatNum(entry)}")
            if (tp1 > 0) sb.append("  •  هدف اول ${formatNum(tp1)}")
            if (tp2 > 0) sb.append("  •  هدف دوم ${formatNum(tp2)}")
            if (sl > 0) sb.append("  •  حد ضرر ${formatNum(sl)}")
            sb.append("\nریسک به ریوارد $rr")
            if (size > 0) sb.append("  •  حجم پیشنهادی $size%")
            if (lev > 1) sb.append("  •  اهرم ${lev}x")
            tv.text = sb.toString()
            row.visibility = View.VISIBLE
        } catch (_: Exception) {
        }
    }

    private fun formatNum(v: Double): String {
        return if (v >= 10_000) {
            String.format("%,.0f", v)
        } else {
            String.format("%,.2f", v)
        }
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }

    companion object {
        /**
         * اگر از این مدت بیشتر گذشته باشد، تحلیل «به‌روز نیست» اعلام می‌شود.
         * تحلیل هر نیمساعت صادر می‌شود؛ ۵ دقیقه ارفاق برای زمان تولید در نظر
         * گرفته شده تا یک تأخیر کوتاه، هشدار کاذب نسازد.
         */
        private const val STALE_MINUTES = 35
    }

}
