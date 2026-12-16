package ir.mjahmadi.bazarban.ai.ui.dashboard

import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.fragment.app.Fragment
import java.util.Locale
import androidx.fragment.app.viewModels
import ir.mjahmadi.bazarban.ai.data.db.entity.CryptoMarketEntity
import ir.mjahmadi.bazarban.ai.data.db.entity.IranMarketEntity
import ir.mjahmadi.bazarban.ai.BuildConfig
import ir.mjahmadi.bazarban.ai.MainActivity
import ir.mjahmadi.bazarban.ai.MainPageTarget
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.databinding.FragmentDashboardBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader
import ir.mjahmadi.bazarban.ai.ui.Refreshable
import ir.mjahmadi.bazarban.ai.ui.analysis.SymbolDetailsNavigator
import ir.mjahmadi.bazarban.ai.ui.widget.AutoFitTextView
import ir.mjahmadi.bazarban.ai.utils.FontManager
import ir.mjahmadi.bazarban.ai.vip.VipManager

class DashboardFragment : Fragment(), Refreshable {

    private var _binding: FragmentDashboardBinding? = null
    private val binding get() = _binding!!
    private val viewModel: DashboardViewModel by viewModels()

    private val PREVIEW_IDS = listOf(
        "price_dollar_rl",
        "geram18",
        "sekee",
        "price_eur",
        "price_aed",
        "ons"
    )

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentDashboardBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        PageHeader.setup(this, view, "🏠", "داشبورد")
        updateVipBanner()
        setupObservers()
        setupSmartAlert()
    }

    override fun refresh(onDone: () -> Unit) {
        onDone()
    }

    private fun setupSmartAlert() {
        binding.btnViewFullAnalysis.setOnClickListener {
            (requireActivity() as? MainActivity)?.openPage(MainPageTarget.SMART_ALERT)
        }
    }

    private fun setupObservers() {
        viewModel.iranMarketData.observe(viewLifecycleOwner) { items ->
            if (items.isNotEmpty()) {
                binding.cardIranMarket.visibility = View.VISIBLE
                binding.progressMarket.visibility = View.GONE
                val byId = items.associateBy { it.id }
                val importantItems = PREVIEW_IDS.mapNotNull { byId[it] }
                if (importantItems.isNotEmpty()) {
                    bindSixItems(importantItems)
                }
            }
        }

        viewModel.cryptoMarketData.observe(viewLifecycleOwner) { items ->
            if (items.isNotEmpty()) {
                updateCryptoItems(items)
            }
        }

        viewModel.smartAnalysis.observe(viewLifecycleOwner) { items ->
            if (items.isNotEmpty()) {
                binding.progressSmartAlert.visibility = View.GONE
                val summary = buildSummaryFromEntities(items)
                binding.tvAlertPreview.text = summary
                binding.btnViewFullAnalysis.visibility = View.VISIBLE
            } else {
                binding.progressSmartAlert.visibility = View.GONE
                binding.tvAlertPreview.text = "تحلیلی موجود نیست"
            }
        }
    }

    private fun buildSummaryFromEntities(items: List<ir.mjahmadi.bazarban.ai.data.db.entity.SmartAnalysisEntity>): String {
        val sb = StringBuilder()
        for ((index, item) in items.take(3).withIndex()) {
            val icon = when (item.type) {
                "BULLISH" -> "📈"
                "BEARISH" -> "📉"
                else -> "⚖️"
            }
            sb.append("$icon ${item.asset}: ${item.title}")
            if (index < 2 && index < items.size - 1) {
                sb.append("\n")
            }
        }
        return sb.toString()
    }

    private fun bindSixItems(items: List<IranMarketEntity>) {
        items.getOrNull(0)?.let { updateItemView(binding.tvIcon, binding.tvName, binding.tvPrice, binding.tvChange, it) }
        items.getOrNull(1)?.let { updateItemView(binding.tvIcon2, binding.tvName2, binding.tvPrice2, binding.tvChange2, it) }
        items.getOrNull(2)?.let { updateItemView(binding.tvIcon3, binding.tvName3, binding.tvPrice3, binding.tvChange3, it) }
        items.getOrNull(3)?.let { updateItemView(binding.tvIcon4, binding.tvName4, binding.tvPrice4, binding.tvChange4, it) }
        items.getOrNull(4)?.let { updateItemView(binding.tvIcon5, binding.tvName5, binding.tvPrice5, binding.tvChange5, it) }
        items.getOrNull(5)?.let { updateItemView(binding.tvIcon6, binding.tvName6, binding.tvPrice6, binding.tvChange6, it) }
    }

    private fun updateItemView(
        iconView: TextView,
        nameView: TextView,
        priceView: TextView,
        changeView: TextView,
        item: IranMarketEntity
    ) {
        iconView.text = item.icon
        nameView.text = item.name
            .replace(Regex("/\\s*750"), "")
            .replace(Regex("/\\s*۷۵۰"), "")
            .replace(Regex("\\s+/\\s*$"), "")
            .trim()
        priceView.text = if (item.id == "ons") {
            String.format(Locale.US, "%,.0f", item.price) + " دلار"
        } else {
            formatPrice(item.price)
        }
        priceView.setTextColor(Color.WHITE)

        val changeText = String.format(Locale.US, "%.2f%%", item.changePercent)
        changeView.text = if (item.changePercent >= 0) "+$changeText" else changeText
        changeView.setTextColor(
            if (item.changePercent >= 0) Color.parseColor("#00C853") else Color.parseColor("#FF1744")
        )
        changeView.visibility = View.VISIBLE
    }

    private fun formatPrice(price: Double): String {
        return formatTomanUnified(price)
    }

    private fun updateCryptoItems(items: List<CryptoMarketEntity>) {
        val ordered = orderCryptoItems(items)
        for ((index, item) in ordered.withIndex()) {
            val i = index + 1
            val iconView = getIconView(i) ?: continue
            val nameView = getNameView(i) ?: continue
            nameView.text = item.name
            applyCryptoIcon(iconView, item.symbol)
            bindCryptoItemClicks(item, i)

            if (item.type == "stablecoin") {
                val tomanView = getTomanView(i) ?: continue
                val tomanChgView = getTomanChgView(i) ?: continue

                tomanView.text = formatCryptoToman(item.priceToman)
                tomanView.setTextColor(Color.WHITE)
                val chg = String.format(Locale.US, "%.2f%%", item.changeToman)
                tomanChgView.text = if (item.changeToman >= 0) "+$chg" else chg
                tomanChgView.setTextColor(
                    if (item.changeToman >= 0) Color.parseColor("#00C853") else Color.parseColor("#FF1744")
                )
                tomanChgView.visibility = View.VISIBLE
            } else {
                val usdView = getUsdView(i)
                val usdChgView = getUsdChgView(i)
                val tomanView = getTomanView(i) ?: continue
                val tomanChgView = getTomanChgView(i) ?: continue

                if (usdView != null && usdChgView != null) {
                    usdView.text = "$" + formatUsd(item.priceUsd)
                    usdView.setTextColor(Color.WHITE)
                    val usdChg = String.format(Locale.US, "%.2f%%", item.changeUsd)
                    usdChgView.text = if (item.changeUsd >= 0) "+$usdChg" else usdChg
                    usdChgView.setTextColor(
                        if (item.changeUsd >= 0) Color.parseColor("#00C853") else Color.parseColor("#FF1744")
                    )
                    usdChgView.visibility = View.VISIBLE
                }

                tomanView.text = formatCryptoToman(item.priceToman)
                tomanView.setTextColor(Color.WHITE)
                val tomanChg = String.format(Locale.US, "%.2f%%", item.changeToman)
                tomanChgView.text = if (item.changeToman >= 0) "+$tomanChg" else tomanChg
                tomanChgView.setTextColor(
                    if (item.changeToman >= 0) Color.parseColor("#00C853") else Color.parseColor("#FF1744")
                )
                tomanChgView.visibility = View.VISIBLE
            }
        }
        renderExtraCrypto(ordered.drop(12))
    }

    private fun orderCryptoItems(items: List<CryptoMarketEntity>): List<CryptoMarketEntity> {
        val primary = listOf(
            "USDT", "USDC", "USDS",
            "BTC", "ETH", "BNB",
            "SOL", "TRX", "GRAM",
            "DOGE", "SHIB", "PEPE"
        )
        val bySymbol = items.associateBy { it.symbol.trim().uppercase(Locale.US) }
        val used = mutableSetOf<String>()
        val ordered = mutableListOf<CryptoMarketEntity>()
        fun add(symbol: String) {
            val item = bySymbol[symbol] ?: return
            if (used.add(symbol)) ordered.add(item)
        }
        primary.forEach { add(it) }
        items.filterNot { it.symbol.trim().uppercase(Locale.US) in primary }
            .sortedBy { it.symbol }
            .forEach { add(it.symbol.trim().uppercase(Locale.US)) }
        items.forEach { add(it.symbol.trim().uppercase(Locale.US)) }
        return ordered
    }

    private fun applyCryptoIcon(view: ImageView?, symbol: String) {
        val id = resources.getIdentifier(symbol.lowercase(Locale.ROOT), "drawable", requireContext().packageName)
        view?.setImageResource(if (id != 0) id else R.drawable.ic_crypto)
    }

    private fun renderExtraCrypto(items: List<CryptoMarketEntity>) {
        val container = binding.cryptoExtraGrid
        container.removeAllViews()
        if (items.isEmpty()) return

        val title = TextView(requireContext()).apply {
            text = "سایر نمادهای نوسان"
            textSize = 12f
            setTextColor(Color.parseColor("#B9C2CC"))
            gravity = Gravity.CENTER
            setPadding(0, dp(10), 0, dp(6))
        }
        container.addView(title)

        for (chunk in items.chunked(3)) {
            val row = LinearLayout(requireContext()).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
            }
            for (item in chunk) {
                val cell = LinearLayout(requireContext()).apply {
                    orientation = LinearLayout.VERTICAL
                    gravity = Gravity.CENTER
                    setPadding(dp(10), dp(6), dp(10), dp(6))
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.WRAP_CONTENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    )
                }
                cell.setOnClickListener {
                    SymbolDetailsNavigator.openCrypto(this, item.symbol, item.name)
                }
                cell.addView(TextView(requireContext()).apply {
                    text = item.name
                    textSize = 11f
                    setTextColor(Color.parseColor("#B9C2CC"))
                    gravity = Gravity.CENTER
                })
                if (item.type != "stablecoin") {
                    cell.addView(TextView(requireContext()).apply {
                        text = "$" + formatUsd(item.priceUsd)
                        textSize = 10f
                        setTextColor(Color.WHITE)
                        gravity = Gravity.CENTER
                    })
                    cell.addView(changeView(item.changeUsd, 9f))
                }
                cell.addView(TextView(requireContext()).apply {
                    text = formatCryptoToman(item.priceToman)
                    textSize = 11f
                    setTextColor(Color.WHITE)
                    gravity = Gravity.CENTER
                })
                cell.addView(changeView(item.changeToman, 9f))
                row.addView(cell)
            }
            container.addView(row)
        }
    }

    private fun changeView(value: Double, size: Float): TextView {
        val text = String.format(Locale.US, "%.2f%%", value)
        return TextView(requireContext()).apply {
            this.text = if (value >= 0) "+$text" else text
            textSize = size
            setTextColor(if (value >= 0) Color.parseColor("#00C853") else Color.parseColor("#FF1744"))
            gravity = Gravity.CENTER
        }
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun bindCryptoItemClicks(item: CryptoMarketEntity, i: Int) {
        val action = View.OnClickListener {
            SymbolDetailsNavigator.openCrypto(this, item.symbol, item.name)
        }
        getIconView(i)?.setOnClickListener(action)
        getNameView(i)?.setOnClickListener(action)
        getUsdView(i)?.setOnClickListener(action)
        getUsdChgView(i)?.setOnClickListener(action)
        getTomanView(i)?.setOnClickListener(action)
        getTomanChgView(i)?.setOnClickListener(action)
    }

    private fun getIconView(i: Int): ImageView? = when (i) {
        1 -> binding.tvCrIcon1; 2 -> binding.tvCrIcon2; 3 -> binding.tvCrIcon3; 4 -> binding.tvCrIcon4
        5 -> binding.tvCrIcon5; 6 -> binding.tvCrIcon6; 7 -> binding.tvCrIcon7; 8 -> binding.tvCrIcon8
        9 -> binding.tvCrIcon9; 10 -> binding.tvCrIcon10; 11 -> binding.tvCrIcon11; 12 -> binding.tvCrIcon12
        else -> null
    }

    private fun getNameView(i: Int): TextView? = when (i) {
        1 -> binding.tvCrName1; 2 -> binding.tvCrName2; 3 -> binding.tvCrName3; 4 -> binding.tvCrName4
        5 -> binding.tvCrName5; 6 -> binding.tvCrName6; 7 -> binding.tvCrName7; 8 -> binding.tvCrName8
        9 -> binding.tvCrName9; 10 -> binding.tvCrName10; 11 -> binding.tvCrName11; 12 -> binding.tvCrName12
        else -> null
    }

    private fun getUsdView(i: Int): TextView? = when (i) {
        4 -> binding.tvCrUsd4; 5 -> binding.tvCrUsd5; 6 -> binding.tvCrUsd6; 7 -> binding.tvCrUsd7
        8 -> binding.tvCrUsd8; 9 -> binding.tvCrUsd9; 10 -> binding.tvCrUsd10; 11 -> binding.tvCrUsd11; 12 -> binding.tvCrUsd12
        else -> null
    }

    private fun getUsdChgView(i: Int): TextView? = when (i) {
        4 -> binding.tvCrUsdChg4; 5 -> binding.tvCrUsdChg5; 6 -> binding.tvCrUsdChg6; 7 -> binding.tvCrUsdChg7
        8 -> binding.tvCrUsdChg8; 9 -> binding.tvCrUsdChg9; 10 -> binding.tvCrUsdChg10; 11 -> binding.tvCrUsdChg11; 12 -> binding.tvCrUsdChg12
        else -> null
    }

    private fun getTomanView(i: Int): TextView? = when (i) {
        1 -> binding.tvCrToman1; 2 -> binding.tvCrToman2; 3 -> binding.tvCrToman3; 4 -> binding.tvCrToman4
        5 -> binding.tvCrToman5; 6 -> binding.tvCrToman6; 7 -> binding.tvCrToman7; 8 -> binding.tvCrToman8
        9 -> binding.tvCrToman9; 10 -> binding.tvCrToman10; 11 -> binding.tvCrToman11; 12 -> binding.tvCrToman12
        else -> null
    }

    private fun getTomanChgView(i: Int): TextView? = when (i) {
        1 -> binding.tvCrTomanChg1; 2 -> binding.tvCrTomanChg2; 3 -> binding.tvCrTomanChg3; 4 -> binding.tvCrTomanChg4
        5 -> binding.tvCrTomanChg5; 6 -> binding.tvCrTomanChg6; 7 -> binding.tvCrTomanChg7; 8 -> binding.tvCrTomanChg8
        9 -> binding.tvCrTomanChg9; 10 -> binding.tvCrTomanChg10; 11 -> binding.tvCrTomanChg11; 12 -> binding.tvCrTomanChg12
        else -> null
    }

    private fun formatCryptoToman(price: Double): String {
        return formatTomanUnified(price)
    }

    private fun formatTomanUnified(price: Double): String {
        if (price < 0) return "-" + formatTomanUnified(-price)
        return when {
            price >= 1_000_000 -> {
                val v = Math.round(price).toLong()
                String.format(Locale.US, "%,d", v) + " ت"
            }
            price >= 1000 -> {
                val v = Math.round(price).toLong()
                String.format(Locale.US, "%,d", v) + " تومان"
            }
            price >= 1 -> {
                val v = Math.round(price * 1000.0) / 1000.0
                String.format(Locale.US, "%.3f", v) + " تومان"
            }
            else -> truncateSubOne(price) + " تومان"
        }
    }

    private fun formatUsd(price: Double): String {
        return formatPriceSmart(price)
    }

    private fun formatPriceSmart(price: Double): String {
        if (price < 0) return "-" + formatPriceSmart(-price)
        return when {
            price >= 1000 -> {
                val v = Math.round(price).toDouble()
                String.format(Locale.US, "%,.0f", v)
            }
            price >= 100 -> {
                val v = Math.round(price * 100.0) / 100.0
                String.format(Locale.US, "%.2f", v)
            }
            price >= 10 -> {
                val v = Math.round(price * 1000.0) / 1000.0
                String.format(Locale.US, "%.3f", v)
            }
            price >= 1 -> {
                val v = Math.round(price * 10000.0) / 10000.0
                String.format(Locale.US, "%.4f", v)
            }
            else -> truncateSubOne(price)
        }
    }

    private fun truncateSubOne(price: Double): String {
        val decimals = when {
            price >= 0.1 -> 4
            price >= 0.01 -> 5
            price >= 0.001 -> 6
            price >= 0.0001 -> 7
            price >= 0.00001 -> 8
            price >= 0.000001 -> 9
            else -> 10
        }
        val s = String.format(Locale.US, "%.10f", price)
        val dot = s.indexOf('.')
        if (dot < 0) return s
        val end = (dot + 1 + decimals).coerceAtMost(s.length)
        var result = s.substring(0, end)
        while (result.endsWith('0') && result.lastIndex > dot) {
            result = result.dropLast(1)
        }
        if (result.endsWith('.')) result = result.dropLast(1)
        return result
    }

    private fun setupVipBanner() {
        if (!BuildConfig.VIP_SIGNALS_ENABLED) {
            binding.btnActivateVip.visibility = View.GONE
            binding.tvVipRemaining.visibility = View.GONE
            binding.tvVipDescription.text = getString(R.string.vip_normal_user_message)
            binding.cardVipBanner.setOnClickListener {
                (requireActivity() as? ir.mjahmadi.bazarban.ai.MainActivity)
                    ?.openPage(ir.mjahmadi.bazarban.ai.MainPageTarget.SIGNALS)
            }
            binding.tvVipSignalsTitle.setOnClickListener {
                (requireActivity() as? ir.mjahmadi.bazarban.ai.MainActivity)
                    ?.openPage(ir.mjahmadi.bazarban.ai.MainPageTarget.SIGNALS)
            }
            return
        }
        binding.btnActivateVip.setOnClickListener {
            requireActivity().supportFragmentManager.beginTransaction()
                .replace(
                    ir.mjahmadi.bazarban.ai.R.id.fragmentContainer,
                    ir.mjahmadi.bazarban.ai.ui.signal.VipGateFragment.newInstance()
                )
                .addToBackStack(null)
                .commit()
        }
        binding.tvVipSignalsTitle.setOnClickListener {
            (requireActivity() as? ir.mjahmadi.bazarban.ai.MainActivity)
                ?.openPage(ir.mjahmadi.bazarban.ai.MainPageTarget.SIGNALS)
        }
        binding.tvVipRemaining.setOnClickListener {
            (requireActivity() as? ir.mjahmadi.bazarban.ai.MainActivity)
                ?.openPage(ir.mjahmadi.bazarban.ai.MainPageTarget.PROFILE)
        }
    }

    private fun updateVipBanner() {
        setupVipBanner()
        if (!BuildConfig.VIP_SIGNALS_ENABLED) return
        val vipManager = VipManager(requireContext())
        if (vipManager.isVip()) {
            binding.btnActivateVip.visibility = View.GONE
            binding.tvVipRemaining.visibility = View.VISIBLE
            binding.tvVipRemaining.text = vipManager.vipStatusText()
        } else {
            binding.btnActivateVip.visibility = View.VISIBLE
            binding.tvVipRemaining.visibility = View.GONE
        }
    }

    override fun onResume() {
        super.onResume()
        updateVipBanner()
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }
}
