package ir.mjahmadi.bazarban.ai.ui.analysis

import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.api.AnalysisApi
import ir.mjahmadi.bazarban.ai.data.api.SmartSignalApi
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.SmartAnalysisEntity
import ir.mjahmadi.bazarban.ai.data.model.AnalysisFearGreed
import ir.mjahmadi.bazarban.ai.data.model.AnalysisLevels
import ir.mjahmadi.bazarban.ai.data.model.AnalysisMomentum
import ir.mjahmadi.bazarban.ai.data.model.AnalysisTrend
import ir.mjahmadi.bazarban.ai.data.model.SymbolAnalysis
import ir.mjahmadi.bazarban.ai.databinding.FragmentSymbolAnalysisBinding
import ir.mjahmadi.bazarban.ai.ui.signal.SignalChartFragment
import ir.mjahmadi.bazarban.ai.utils.PersianDateUtils
import ir.mjahmadi.bazarban.ai.utils.PriceFormat
import ir.mjahmadi.bazarban.ai.utils.SmartAssetSymbols
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale

class SymbolAnalysisFragment : Fragment() {

    private var _binding: FragmentSymbolAnalysisBinding? = null
    private val binding get() = _binding!!

    private var symbol = ""
    private var nameFa = ""
    private var market = ""
    private var smartAsset = ""
    private var smartFromArgs: SmartAnalysisEntity? = null

    companion object {
        private const val ARG_SYMBOL = "symbol"
        private const val ARG_NAME = "name_fa"
        private const val ARG_MARKET = "market"
        private const val ARG_SMART_ASSET = "smart_asset"
        private const val ARG_SMART = "smart"

        fun newInstance(
            symbol: String,
            nameFa: String,
            market: String,
            smartAsset: String = "",
            smart: SmartAnalysisEntity? = null
        ): SymbolAnalysisFragment {
            return SymbolAnalysisFragment().apply {
                arguments = Bundle().apply {
                    putString(ARG_SYMBOL, symbol)
                    putString(ARG_NAME, nameFa)
                    putString(ARG_MARKET, market)
                    putString(ARG_SMART_ASSET, smartAsset)
                    smart?.let {
                        putBundle(ARG_SMART, Bundle().apply {
                            putInt("uid", it.uid)
                            putString("type", it.type)
                            putString("asset", it.asset)
                            putString("title", it.title)
                            putString("reasonsJson", it.reasonsJson)
                            putString("prediction", it.prediction)
                            putInt("confidence", it.confidence)
                            putString("updatedAt", it.updatedAt)
                            putDouble("sentimentScore", it.sentimentScore)
                            putString("sentimentLabel", it.sentimentLabel)
                            putString("positionJson", it.positionJson)
                        })
                    }
                }
            }
        }
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentSymbolAnalysisBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        symbol = arguments?.getString(ARG_SYMBOL).orEmpty()
        nameFa = arguments?.getString(ARG_NAME).orEmpty()
        market = arguments?.getString(ARG_MARKET).orEmpty()
        smartAsset = arguments?.getString(ARG_SMART_ASSET).orEmpty()
        smartFromArgs = arguments?.getBundle(ARG_SMART)?.let {
            SmartAnalysisEntity(
                uid = it.getInt("uid"),
                type = it.getString("type").orEmpty(),
                asset = it.getString("asset").orEmpty(),
                title = it.getString("title").orEmpty(),
                reasonsJson = it.getString("reasonsJson") ?: "[]",
                prediction = it.getString("prediction").orEmpty(),
                confidence = it.getInt("confidence"),
                updatedAt = it.getString("updatedAt").orEmpty(),
                sentimentScore = it.getDouble("sentimentScore"),
                sentimentLabel = it.getString("sentimentLabel").orEmpty(),
                positionJson = it.getString("positionJson") ?: "{}"
            )
        }

        binding.tvAnalysisHeader.text = if (nameFa.isNotBlank()) "تحلیل $nameFa" else "تحلیل نماد"
        binding.btnAnalysisClose.setOnClickListener { close() }
        binding.btnUnavailableBack.setOnClickListener { close() }
        binding.btnOpenChart.setOnClickListener { openChart() }

        loadSmartAlert()
        showLoading()
        load()
    }

    private fun close() {
        val manager = parentFragmentManager
        if (manager.backStackEntryCount > 0) manager.popBackStack()
        else requireActivity().onBackPressedDispatcher.onBackPressed()
    }

    private fun openChart() {
        if (symbol.isBlank()) return
        parentFragmentManager.beginTransaction()
            .add(
                R.id.fragmentContainer,
                SignalChartFragment.newInstanceForMarket(
                    symbol,
                    nameFa.ifBlank { symbol },
                    market
                )
            )
            .addToBackStack(null)
            .commit()
    }

    private fun showLoading() {
        binding.loadingBox.llLoading.visibility = View.VISIBLE
        binding.analysisScroll.visibility = View.GONE
        binding.unavailableBox.visibility = View.GONE
    }

    private fun load() {
        if (symbol.isBlank()) {
            showUnavailable("تحلیل این نماد فعلاً در دسترس نیست")
            return
        }
        viewLifecycleOwner.lifecycleScope.launch {
            AnalysisApi.getAnalysis(symbol).fold(
                onSuccess = { response ->
                    if (_binding == null) return@fold
                    binding.loadingBox.llLoading.visibility = View.GONE
                    if (response.available) bind(response)
                    else showUnavailable(
                        response.message?.takeIf { it.isNotBlank() }
                            ?: "تحلیل این نماد فعلاً در دسترس نیست"
                    )
                },
                onFailure = {
                    if (_binding == null) return@fold
                    showUnavailable("تحلیل این نماد فعلاً در دسترس نیست")
                }
            )
        }
    }

    private fun loadSmartAlert() {
        smartFromArgs?.let {
            bindSmartAlert(it)
            return
        }
        viewLifecycleOwner.lifecycleScope.launch {
            val items = runCatching {
                AppDatabase.getInstance(requireContext()).dao().getSmartAnalysis()
            }.getOrElse { emptyList() }
            val exact = smartAsset.takeIf { it.isNotBlank() }?.let { asset ->
                items.firstOrNull { it.asset == asset }
            }
            val item = exact
                ?: items.firstOrNull {
                    smartAsset.isNotBlank() &&
                        SmartAssetSymbols.key(it.asset) == SmartAssetSymbols.key(smartAsset)
                }
                ?: items.firstOrNull {
                    symbol.isNotBlank() && SmartAssetSymbols.matches(
                        SmartAssetSymbols.resolve(it.asset)?.symbol.orEmpty(), symbol
                    )
                }
            if (_binding == null) return@launch
            if (item != null) {
                bindSmartAlert(item)
                return@launch
            }
            if (!SmartAssetSymbols.hasSymbol(symbol)) return@launch
            val remote = SmartSignalApi.getSmartAnalysis().getOrNull() ?: return@launch
            val remoteItem = remote.signals.firstOrNull {
                SmartAssetSymbols.matches(
                    SmartAssetSymbols.resolve(it.asset)?.symbol.orEmpty(), symbol
                )
            } ?: return@launch
            if (_binding != null) bindSmartAlert(remoteItem.toEntity(remote.updatedAt))
        }
    }

    private fun SmartSignalApi.AnalysisItem.toEntity(updatedAt: String): SmartAnalysisEntity {
        val positionJson = position?.let {
            JSONObject()
                .put("entry", it.entry)
                .put("stop_loss", it.stopLoss)
                .put("tp1", it.tp1)
                .put("tp2", it.tp2)
                .put("risk_reward", it.riskReward)
                .put("size_pct", it.sizePct)
                .put("leverage", it.leverage)
                .toString()
        } ?: "{}"
        return SmartAnalysisEntity(
            type = type,
            asset = asset,
            title = title,
            reasonsJson = JSONArray(reasons).toString(),
            prediction = prediction,
            confidence = confidence,
            updatedAt = updatedAt,
            sentimentScore = sentimentScore,
            sentimentLabel = sentimentLabel,
            positionJson = positionJson
        )
    }

    private fun bindSmartAlert(item: SmartAnalysisEntity) {
        val b = _binding ?: return
        b.cardSmartAlert.visibility = View.VISIBLE
        if (b.unavailableBox.visibility == View.VISIBLE) {
            b.tvSmartAlertUnavailable.visibility = View.VISIBLE
            b.analysisScroll.visibility = View.VISIBLE
            b.unavailableBox.visibility = View.GONE
        }

        val typeLabel = when (item.type) {
            "BULLISH" -> "صعودی"
            "BEARISH" -> "نزولی"
            else -> "خنثی"
        }
        val typeColor = when (item.type) {
            "BULLISH" -> R.color.up_green
            "BEARISH" -> R.color.down_red
            else -> R.color.primary
        }
        b.tvSmartAlertMeta.text = buildString {
            append(item.asset)
            append(" · ")
            append(typeLabel)
            if (item.confidence > 0) append(" · اعتماد ${faNum(item.confidence)}٪")
        }
        b.tvSmartAlertMeta.setTextColor(ContextCompat.getColor(requireContext(), typeColor))
        b.tvSmartAlertPrediction.text = item.prediction.ifBlank { item.title }

        val reasons = runCatching { JSONArray(item.reasonsJson) }.getOrNull()
        val reasonText = reasons?.let { arr ->
            (0 until arr.length()).mapNotNull { i ->
                arr.optString(i).takeIf { it.isNotBlank() }
            }.joinToString("\n") { "• $it" }
        }.orEmpty()
        b.tvSmartAlertReasons.text = reasonText
        b.tvSmartAlertReasons.visibility = if (reasonText.isBlank()) View.GONE else View.VISIBLE

        val position = runCatching { JSONObject(item.positionJson) }.getOrNull()
        fun pos(key: String): Double? =
            position?.optDouble(key, 0.0)?.takeIf { it > 0.0 }
        val positionParts = mutableListOf<String>()
        pos("entry")?.let { positionParts.add("ورود: ${PriceFormat.format(it)}") }
        pos("stop_loss")?.let { positionParts.add("حد ضرر: ${PriceFormat.format(it)}") }
        pos("tp1")?.let { positionParts.add("هدف ۱: ${PriceFormat.format(it)}") }
        pos("tp2")?.let { positionParts.add("هدف ۲: ${PriceFormat.format(it)}") }
        pos("risk_reward")?.let { positionParts.add("R/R: ${faNum(String.format(Locale.US, "%.1f", it))}") }
        pos("size_pct")?.let { positionParts.add("حجم: ${formatPct(it)}٪") }
        pos("leverage")?.let { positionParts.add("اهرم: ${faNum(it.toInt())}x") }
        b.tvSmartAlertPosition.text = positionParts.joinToString("  ·  ")
        b.tvSmartAlertPosition.visibility =
            if (positionParts.isEmpty()) View.GONE else View.VISIBLE

        val sentimentLabel = when (item.sentimentLabel.lowercase()) {
            "bullish" -> "صعودی"
            "bearish" -> "نزولی"
            else -> "خنثی"
        }
        val score = if (item.sentimentScore != 0.0) {
            val pct = Math.round(item.sentimentScore * 100).toInt()
            val sign = if (pct > 0) "+" else ""
            " ($sign${faNum(pct)}٪)"
        } else ""
        val updated = item.updatedAt.takeIf { it.isNotBlank() }?.let {
            " · آخرین تحلیل: ${PersianDateUtils.formatTehranDateTime(it)}"
        }.orEmpty()
        b.tvSmartAlertSentiment.text = "سنتیمنت: $sentimentLabel$score$updated"
    }

    private fun setTechnicalCardsVisible(visible: Boolean) {
        val parent = binding.cardSmartAlert.parent as? ViewGroup ?: return
        for (i in 0 until parent.childCount) {
            val child = parent.getChildAt(i)
            if (child === binding.cardSmartAlert) continue
            child.visibility = if (visible) View.VISIBLE else View.GONE
        }
    }

    private fun showUnavailable(message: String) {
        binding.loadingBox.llLoading.visibility = View.GONE
        if (binding.cardSmartAlert.visibility == View.VISIBLE) {
            binding.tvSmartAlertUnavailable.visibility = View.VISIBLE
            binding.analysisScroll.visibility = View.VISIBLE
            binding.unavailableBox.visibility = View.GONE
            setTechnicalCardsVisible(false)
            return
        }
        binding.analysisScroll.visibility = View.GONE
        binding.unavailableBox.visibility = View.VISIBLE
        val label = nameFa.ifBlank { symbol }
        binding.tvUnavailable.text = "تحلیل نماد $label فعلاً در دسترس نیست\n$message"
            .trim()
    }

    private fun bind(data: SymbolAnalysis) {
        binding.analysisScroll.visibility = View.VISIBLE
        binding.unavailableBox.visibility = View.GONE
        binding.tvSmartAlertUnavailable.visibility = View.GONE
        setTechnicalCardsVisible(true)

        val title = (data.name?.takeIf { it.isNotBlank() } ?: nameFa.ifBlank { symbol })
        binding.tvAnalysisTitle.text = title
        val marketLabel = when (data.market) {
            "crypto" -> "کریپتو"
            "forex" -> "فارکس"
            "tehran" -> "بازار تهران"
            else -> data.market.orEmpty()
        }
        val price = data.trend?.price
        binding.tvAnalysisPrice.text = buildString {
            append(if (price != null) PriceFormat.format(price) else "—")
            if (marketLabel.isNotBlank()) append("  ·  $marketLabel")
            if (data.candle_count > 0) append("  ·  ${faNum(data.candle_count)} کندل")
        }

        bindTrend(data.trend)
        bindFearGreed(data.fearGreed)
        bindLevels(data.levels)
        bindVolatility(data)
        bindReturns(data)
    }

    private fun bindTrend(trend: AnalysisTrend?) {
        if (trend == null) {
            binding.tvTrendSummary.text = "داده‌ای برای روند موجود نیست"
            binding.tvCross.text = ""
            return
        }
        binding.tvTrendSummary.text = buildString {
            append("روند کوتاه‌مدت: ${trend.short ?: "خنثی"}")
            append("\nروند میان‌مدت: ${trend.mid ?: "خنثی"}")
            append("\nروند بلندمدت: ${trend.long ?: "خنثی"}")
            val sma20 = trend.sma20
            val sma50 = trend.sma50
            val sma200 = trend.sma200
            if (sma20 != null || sma50 != null || sma200 != null) {
                append("\nSMA20: ${sma20?.let { PriceFormat.format(it) } ?: "—"}")
                append("  |  SMA50: ${sma50?.let { PriceFormat.format(it) } ?: "—"}")
                append("  |  SMA200: ${sma200?.let { PriceFormat.format(it) } ?: "—"}")
            }
        }
        val cross = trend.cross
        binding.tvCross.text = when (cross) {
            "golden" -> if (trend.crossRecent == true)
                "تقاطع طلایی (Golden Cross) به‌تازگی رخ داده است" else "روند بلندمدت در وضعیت طلایی است"
            "death" -> if (trend.crossRecent == true)
                "تقاطع مرگ (Death Cross) به‌تازگی رخ داده است" else "روند بلندمدت در وضعیت مرگ است"
            else -> "تقاطع طلایی/مرگ مشخص نیست"
        }
        binding.tvCross.setTextColor(
            ContextCompat.getColor(
                requireContext(),
                if (cross == "golden") R.color.up_green else if (cross == "death") R.color.down_red
                else R.color.text_secondary
            )
        )
    }

    private fun bindFearGreed(fg: AnalysisFearGreed?) {
        val value = fg?.value
        if (value == null) {
            binding.tvFearValue.text = "—"
            binding.pbFear.progress = 0
            binding.tvFearLabel.text = "شاخص ترس و طمع در دسترس نیست"
            binding.tvFearComponents.text = ""
            return
        }
        binding.tvFearValue.text = "${faNum(value.toInt())} / ۱۰۰"
        binding.pbFear.progress = value.toInt().coerceIn(0, 100)
        binding.tvFearLabel.text = fg.label ?: ""
        binding.tvFearLabel.setTextColor(fearColor(value))
        binding.pbFear.progressTintList = android.content.res.ColorStateList.valueOf(fearColor(value))
        val c = fg.components
        binding.tvFearComponents.text = if (c == null) "" else buildString {
            append("RSI: ${c.rsi?.let { faNum(it.toInt()) } ?: "—"}")
            append("  ·  آرامش بازار: ${c.volatility?.let { faNum(it.toInt()) } ?: "—"}")
            append("\nفاصله از میانگین ۱۲۵: ${c.distanceSma125?.let { faNum(it.toInt()) } ?: "—"}")
            append("  ·  نزدیکی به سقف دوره: ${c.periodPosition?.let { faNum(it.toInt()) } ?: "—"}")
        }
    }

    private fun fearColor(value: Double): Int {
        return when {
            value < 25 -> ContextCompat.getColor(requireContext(), R.color.down_red)
            value < 45 -> Color.parseColor("#FF8A65")
            value <= 55 -> ContextCompat.getColor(requireContext(), R.color.text_secondary)
            value <= 75 -> Color.parseColor("#9CCC65")
            else -> ContextCompat.getColor(requireContext(), R.color.up_green)
        }
    }

    private fun bindLevels(levels: AnalysisLevels?) {
        binding.levelsContainer.removeAllViews()
        if (levels == null) {
            addInfoRow(binding.levelsContainer, "سطوح کلیدی در دسترس نیست", R.color.text_secondary)
            return
        }
        val resistance = levels.resistance.orEmpty()
        val support = levels.support.orEmpty()
        if (resistance.isEmpty() && support.isEmpty()) {
            addInfoRow(binding.levelsContainer, "سطح معتبری یافت نشد", R.color.text_secondary)
            return
        }
        resistance.forEachIndexed { index, level ->
            addLevelRow(
                binding.levelsContainer,
                "مقاومت ${faNum(index + 1)}",
                level.price,
                level.distancePct,
                R.color.down_red
            )
        }
        support.forEachIndexed { index, level ->
            addLevelRow(
                binding.levelsContainer,
                "حمایت ${faNum(index + 1)}",
                level.price,
                level.distancePct,
                R.color.up_green
            )
        }
        if (levels.periodHigh != null || levels.periodLow != null) {
            addInfoRow(
                binding.levelsContainer,
                "سقف دوره: ${levels.periodHigh?.let { PriceFormat.format(it) } ?: "—"}" +
                    "   |   کف دوره: ${levels.periodLow?.let { PriceFormat.format(it) } ?: "—"}",
                R.color.text_secondary
            )
        }
    }

    private fun addLevelRow(
        container: LinearLayout,
        label: String,
        price: Double?,
        distancePct: Double?,
        colorRes: Int
    ) {
        val row = LinearLayout(requireContext()).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(6) }
        }
        val nameView = TextView(requireContext()).apply {
            text = label
            setTextColor(ContextCompat.getColor(requireContext(), colorRes))
            textSize = 13f
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        val valueView = TextView(requireContext()).apply {
            text = buildString {
                append(price?.let { PriceFormat.format(it) } ?: "—")
                if (distancePct != null) {
                    val sign = if (distancePct >= 0) "+" else ""
                    append("  ($sign${formatPct(distancePct)}٪)")
                }
            }
            setTextColor(ContextCompat.getColor(requireContext(), R.color.white))
            textSize = 13f
            gravity = Gravity.END
        }
        row.addView(nameView)
        row.addView(valueView)
        container.addView(row)
    }

    private fun addInfoRow(container: LinearLayout, text: String, colorRes: Int) {
        val tv = TextView(requireContext()).apply {
            this.text = text
            setTextColor(ContextCompat.getColor(requireContext(), colorRes))
            textSize = 12f
            setPadding(0, dp(6), 0, 0)
        }
        container.addView(tv)
    }

    private fun bindVolatility(data: SymbolAnalysis) {
        val v = data.volatility
        if (v == null) {
            binding.tvVolatility.text = "داده نوسان در دسترس نیست"
            binding.tvSlHint.text = ""
            return
        }
        binding.tvVolatility.text = buildString {
            append("ATR (14): ${v.atr?.let { PriceFormat.format(it) } ?: "—"}")
            append("  (${v.atrPct?.let { formatPct(it) } ?: "—"}٪)")
            append("\nبیشترین رشد ثبت‌شده: ${v.maxGainPct?.let { "+${formatPct(it)}٪" } ?: "—"}")
            append("\nبیشترین ریزش ثبت‌شده: ${v.maxLossPct?.let { "${formatPct(it)}٪" } ?: "—"}")
        }
        val sl = v.suggestedSlPct
        binding.tvSlHint.text = if (sl != null && sl > 0)
            "حد ضرر منطقی پیشنهادی: حدود ${formatPct(sl)}٪ پایین‌تر/بالاتر از قیمت ورود"
        else "برای تعیین حد ضرر، نوسان نماد را در نظر بگیرید"
    }

    private fun bindReturns(data: SymbolAnalysis) {
        val r = data.returns
        binding.tvReturns.text = buildString {
            append("۷ روز: ${returnText(r?.d7)}")
            append("    ·    ۳۰ روز: ${returnText(r?.d30)}")
            append("\n۹۰ روز: ${returnText(r?.d90)}")
        }
        binding.monthlyContainer.removeAllViews()
        val monthly = data.monthlyReturns.orEmpty()
        if (monthly.isEmpty()) {
            addInfoRow(binding.monthlyContainer, "بازدهی ماهانه در دسترس نیست", R.color.text_secondary)
            return
        }
        monthly.reversed().forEach { item ->
            addLevelRow(
                binding.monthlyContainer,
                item.label ?: "—",
                null,
                item.pct,
                if ((item.pct ?: 0.0) >= 0) R.color.up_green else R.color.down_red
            )
        }
    }

    private fun returnText(value: Double?): String {
        if (value == null) return "—"
        val sign = if (value >= 0) "+" else ""
        return "$sign${formatPct(value)}٪"
    }

    private fun formatPct(value: Double): String {
        val rounded = String.format(Locale.US, "%.2f", value)
        return faNum(rounded)
    }

    private fun faNum(value: Number): String = faNum(value.toString())

    private fun faNum(text: String): String {
        return text.map { ch ->
            if (ch in '0'..'9') '۰' + (ch - '0') else ch
        }.joinToString("")
    }

    private fun dp(value: Int): Int =
        (value * resources.displayMetrics.density).toInt()

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }
}
