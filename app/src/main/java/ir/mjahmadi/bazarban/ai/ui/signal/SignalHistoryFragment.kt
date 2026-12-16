package ir.mjahmadi.bazarban.ai.ui.signal

import android.graphics.Color
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.SignalEntity
import ir.mjahmadi.bazarban.ai.data.model.Signal
import ir.mjahmadi.bazarban.ai.data.model.SignalType
import ir.mjahmadi.bazarban.ai.data.model.forexPipSize
import ir.mjahmadi.bazarban.ai.databinding.FragmentSignalHistoryBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader
import ir.mjahmadi.bazarban.ai.utils.Constants
import ir.mjahmadi.bazarban.ai.utils.PersianDateUtils
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import java.util.Calendar
import java.util.Locale

class SignalHistoryFragment : Fragment() {

    private var _binding: FragmentSignalHistoryBinding? = null
    private val binding get() = _binding!!

    private lateinit var adapter: SignalAdapter
    private var market = Constants.MARKET_CRYPTO
    private var allSignals: List<Signal> = emptyList()
    private var currentTab = "all"
    private var currentPeriod = "all"

    companion object {
        fun newInstance(market: String): SignalHistoryFragment {
            val fragment = SignalHistoryFragment()
            val args = Bundle()
            args.putString("market", market)
            fragment.arguments = args
            return fragment
        }
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentSignalHistoryBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        market = arguments?.getString("market") ?: Constants.MARKET_CRYPTO
        PageHeader.setup(
            this, view, "🕔",
            when (market) {
                Constants.MARKET_CRYPTO -> "سابقه سیگنال ارز دیجیتال"
                Constants.MARKET_FOREX -> "سابقه سیگنال فارکس"
                else -> "سابقه سیگنال بازار تهران"
            }
        )

        setupRecyclerView()
        setupTabs()
        setupPeriodCards()
        loadHistory()
    }

    private fun setupRecyclerView() {
        adapter = SignalAdapter()
        adapter.onChartClick = { signal -> openChart(signal) }
        adapter.onShareClick = { signal -> showSharePreview(signal) }
        binding.recyclerView.layoutManager = LinearLayoutManager(requireContext())
        binding.recyclerView.adapter = adapter
    }

    private fun setupTabs() {
        binding.btnTabAll.setOnClickListener { selectTab("all") }
        binding.btnTabProfit.setOnClickListener { selectTab("profit") }
        binding.btnTabLoss.setOnClickListener { selectTab("loss") }
        binding.btnTabBreakEven.setOnClickListener { selectTab("breakEven") }
        selectTab("all")
    }

    private fun selectTab(tab: String) {
        currentTab = tab
        val selectedColor = ContextCompat.getColor(requireContext(), R.color.primary)
        val unselectedColor = ContextCompat.getColor(requireContext(), R.color.surface_dark)
        val selectedTextColor = ContextCompat.getColor(requireContext(), R.color.text_on_gold)
        val unselectedTextColor = ContextCompat.getColor(requireContext(), R.color.text_secondary)

        binding.btnTabAll.setBackgroundColor(if (tab == "all") selectedColor else unselectedColor)
        binding.btnTabAll.setTextColor(if (tab == "all") selectedTextColor else unselectedTextColor)
        binding.btnTabProfit.setBackgroundColor(if (tab == "profit") selectedColor else unselectedColor)
        binding.btnTabProfit.setTextColor(if (tab == "profit") selectedTextColor else unselectedTextColor)
        binding.btnTabLoss.setBackgroundColor(if (tab == "loss") selectedColor else unselectedColor)
        binding.btnTabLoss.setTextColor(if (tab == "loss") selectedTextColor else unselectedTextColor)
        binding.btnTabBreakEven.setBackgroundColor(if (tab == "breakEven") selectedColor else unselectedColor)
        binding.btnTabBreakEven.setTextColor(if (tab == "breakEven") selectedTextColor else unselectedTextColor)

        filterSignals()
    }

    private fun setupPeriodCards() {
        binding.cardPeriodToday.setOnClickListener {
            selectPeriod(if (currentPeriod == "day") "all" else "day")
        }
        binding.cardPeriodMonth.setOnClickListener {
            selectPeriod(if (currentPeriod == "month") "all" else "month")
        }
        binding.cardPeriodYear.setOnClickListener {
            selectPeriod(if (currentPeriod == "year") "all" else "year")
        }
        selectPeriod("all")
    }

    private fun selectPeriod(period: String) {
        currentPeriod = period
        val selected = Color.parseColor("#2B2407")
        val unselected = Color.TRANSPARENT
        binding.cardPeriodToday.setBackgroundColor(if (period == "day") selected else unselected)
        binding.cardPeriodMonth.setBackgroundColor(if (period == "month") selected else unselected)
        binding.cardPeriodYear.setBackgroundColor(if (period == "year") selected else unselected)
        filterSignals()
    }

    private fun loadHistory() {
        val settled = setOf("TP2_HIT", "SL_HIT", "BREAK_EVEN", "MARKET_CLOSE", "EXPIRED")
        AppDatabase.getInstance(requireContext()).dao().observeSignals(market)
            .observe(viewLifecycleOwner) { entities ->
                allSignals = entities.map { it.toSignal() }
                    .filter { it.closedAt > 0 || it.status in settled }
                    .sortedByDescending { it.closedAt.takeIf { t -> t > 0 } ?: it.timestamp }
                filterSignals()
                calculateStats()
            }
    }

    private fun filterSignals() {
        val filtered = allSignals.filter { signal ->
            val statusOk = when (currentTab) {
                "profit" -> signal.status == "TP1_HIT" || signal.status == "TP2_HIT"
                "loss" -> signal.status == "SL_HIT" || signal.status == "MARKET_CLOSE"
                "breakEven" -> signal.status == "BREAK_EVEN"
                else -> true
            }
            statusOk && inPeriod(signal)
        }
        adapter.submitList(filtered)
        binding.tvEmpty.visibility = if (filtered.isEmpty()) View.VISIBLE else View.GONE
    }

    private fun inPeriod(signal: Signal): Boolean {
        if (currentPeriod == "all") return true
        val time = signal.closedAt.takeIf { it > 0 } ?: signal.timestamp
        if (time <= 0) return false
        val now = Calendar.getInstance(PersianDateUtils.TEHRAN)
        val (jy, jm, jd) = jalaliOf(now.timeInMillis)
        val start = when (currentPeriod) {
            "day" -> jalaliStartMillis(jy, jm, jd)
            "month" -> jalaliStartMillis(jy, jm, 1)
            "year" -> jalaliStartMillis(jy, 1, 1)
            else -> 0L
        }
        return time >= start
    }

    private fun openChart(signal: Signal) {
        parentFragmentManager.beginTransaction()
            .add(R.id.fragmentContainer, SignalChartFragment.newInstance(signal))
            .addToBackStack(null)
            .commit()
    }

    private fun showSharePreview(signal: Signal) {
        viewLifecycleOwner.lifecycleScope.launch {
            try {
                val uri = withContext(Dispatchers.IO) {
                    SignalShareCard.saveContextBitmap(requireContext(), signal)
                }
                if (uri != null && isAdded) {
                    SignalShareDialog.newInstance(Constants.displaySymbol(signal.symbol), uri)
                        .show(parentFragmentManager, "signal_share")
                } else if (isAdded) {
                    Toast.makeText(requireContext(), "ساخت تصویر با خطا مواجه شد", Toast.LENGTH_SHORT).show()
                }
            } catch (e: Exception) {
                if (isAdded) {
                    Toast.makeText(requireContext(), "ساخت تصویر با خطا مواجه شد", Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun calculateStats() {
        binding.tvTodayPnl.text = formatValue(periodValue("day"))
        binding.tvMonthPnl.text = formatValue(periodValue("month"))
        binding.tvYearPnl.text = formatValue(periodValue("year"))
        listOf(binding.tvTodayPnl, binding.tvMonthPnl, binding.tvYearPnl).forEach { view ->
            val value = when (view.id) {
                R.id.tvTodayPnl -> periodValue("day")
                R.id.tvMonthPnl -> periodValue("month")
                else -> periodValue("year")
            }
            view.setTextColor(getPnlColor(value))
        }
        binding.tvTodayMeta.text = periodMeta("day")
        binding.tvMonthMeta.text = periodMeta("month")
        binding.tvYearMeta.text = periodMeta("year")
    }

    private fun periodSignals(period: String): List<Signal> {
        val now = Calendar.getInstance(PersianDateUtils.TEHRAN)
        val (jy, jm, jd) = jalaliOf(now.timeInMillis)
        val start = when (period) {
            "day" -> jalaliStartMillis(jy, jm, jd)
            "month" -> jalaliStartMillis(jy, jm, 1)
            else -> jalaliStartMillis(jy, 1, 1)
        }
        return allSignals.filter {
            val time = it.closedAt.takeIf { t -> t > 0 } ?: it.timestamp
            time >= start
        }
    }

    private fun periodValue(period: String): Double =
        periodSignals(period).sumOf { calculateSignalValue(it) }

    private fun periodMeta(period: String): String {
        val signals = periodSignals(period)
        val wins = signals.count { calculateSignalValue(it) > 0 }
        val rate = if (signals.isEmpty()) 0.0 else wins * 100.0 / signals.size
        return "تعداد: ${signals.size} · برد: ${String.format(Locale.US, "%.0f", rate)}٪"
    }

    private fun isForexSignal(signal: Signal): Boolean =
        market == Constants.MARKET_FOREX || signal.marketType == "forex"

    private fun calculateSignalValue(signal: Signal): Double {
        if (isForexSignal(signal)) {
            signal.resultPips?.let { return it }
            val entry = signal.entryPrice
            if (entry <= 0) return 0.0
            val pip = forexPipSize(signal.symbol)
            val dir = if (signal.type == SignalType.SELL) -1.0 else 1.0
            val exit = when (signal.status) {
                "TP1_HIT" -> signal.target1
                "TP2_HIT" -> signal.target2
                "SL_HIT", "BREAK_EVEN" -> signal.stopLoss
                else -> signal.closedPrice
            }
            return if (exit > 0) dir * (exit - entry) / pip else 0.0
        }
        signal.resultPnl?.let { return it }
        if (signal.status == "EXPIRED" || signal.status == "CANCELLED") return 0.0
        val leverage = if (signal.leverage > 1) signal.leverage.toDouble() else 1.0
        val cp = signal.closedPrice
        val ep = signal.entryPrice
        if (cp > 0 && ep > 0) {
            val direction = if (signal.type == SignalType.SELL) -1.0 else 1.0
            return (cp - ep) / ep * direction * leverage
        }
        return when (signal.status) {
            "TP1_HIT" -> signal.profitTarget1 * 0.5 * leverage
            "TP2_HIT" -> (signal.profitTarget1 * 0.5 + signal.profitTarget2 * 0.5) * leverage
            "BREAK_EVEN" -> signal.profitTarget1 * 0.5 * leverage
            else -> 0.0
        }
    }

    private fun formatValue(value: Double): String {
        val sign = if (value >= 0) "+" else "-"
        val unit = if (market == Constants.MARKET_FOREX) " پیپ" else "٪"
        return sign + String.format(Locale.US, "%.1f", kotlin.math.abs(value)) + unit
    }

    private fun getPnlColor(value: Double): Int =
        if (value >= 0) Color.parseColor("#00C853") else Color.parseColor("#FF1744")

    private fun jalaliOf(millis: Long): Triple<Int, Int, Int> {
        val cal = Calendar.getInstance(PersianDateUtils.TEHRAN)
        cal.timeInMillis = millis
        return PersianDateUtils.gregorianToJalali(
            cal.get(Calendar.YEAR), cal.get(Calendar.MONTH) + 1, cal.get(Calendar.DAY_OF_MONTH)
        )
    }

    private fun jalaliStartMillis(jy: Int, jm: Int, jd: Int): Long {
        val target = Triple(jy, jm, jd)
        var lo = 0L
        var hi = 4102444800000L
        while (lo < hi) {
            val mid = lo + (hi - lo) / 2
            val current = jalaliOf(mid)
            val cmp = compareValuesBy(current, target, { it.first }, { it.second }, { it.third })
            if (cmp >= 0) hi = mid else lo = mid + 1
        }
        val cal = Calendar.getInstance(PersianDateUtils.TEHRAN)
        cal.timeInMillis = lo
        cal.set(Calendar.HOUR_OF_DAY, 0)
        cal.set(Calendar.MINUTE, 0)
        cal.set(Calendar.SECOND, 0)
        cal.set(Calendar.MILLISECOND, 0)
        return cal.timeInMillis
    }

    private fun SignalEntity.toSignal(): Signal {
        val signalType = when (type) {
            "SELL" -> SignalType.SELL
            "BUY" -> SignalType.BUY
            else -> SignalType.NEUTRAL
        }
        val parsedFilters = try {
            val arr = JSONArray(filtersJson)
            (0 until arr.length()).map { arr.optString(it) }
        } catch (e: Exception) {
            emptyList()
        }
        return Signal(
            id = id, signalId = signalId, symbol = symbol, nameFa = nameFa,
            type = signalType, entryPrice = entryPrice, stopLoss = stopLoss,
            target1 = target1, target2 = target2, filters = parsedFilters,
            confidence = confidence, timestamp = timestamp, expiresAt = expiresAt,
            marketType = marketType.ifEmpty { null }, leverage = leverage,
            profitTarget1 = profitTarget1, profitTarget2 = profitTarget2,
            profitTarget1Lev = profitTarget1Lev, profitTarget2Lev = profitTarget2Lev,
            isVip = isVip, issuedCount = issuedCount, status = status,
            activatedAt = activatedAt,
            enteredAt = enteredAt.takeIf { it > 0L } ?: activatedAt,
            emergencyAt = emergencyAt, tp1HitAt = tp1HitAt, closedAt = closedAt,
            closedPrice = closedPrice, resultPnl = resultPnl,
            timeframe = timeframe, marketPrice = marketPrice,
            sizePct = sizePct, rearms = rearms,
            hardExpiresAt = hardExpiresAt, resultPips = resultPips
        )
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }
}
