package ir.mjahmadi.bazarban.ai.ui.signal

import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.ActivityInfo
import android.graphics.Color
import android.os.Bundle
import android.util.TypedValue
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.webkit.JavascriptInterface
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.LinearLayout
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.core.widget.TextViewCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.google.android.material.chip.Chip
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.api.KlineApi
import ir.mjahmadi.bazarban.ai.data.api.KlineResponse
import ir.mjahmadi.bazarban.ai.data.model.Candle
import ir.mjahmadi.bazarban.ai.data.model.Signal
import ir.mjahmadi.bazarban.ai.data.model.SignalType
import ir.mjahmadi.bazarban.ai.databinding.FragmentSignalChartBinding
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingDialog
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingMode
import ir.mjahmadi.bazarban.ai.utils.Constants
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale

class SignalChartFragment : Fragment() {

    private var _binding: FragmentSignalChartBinding? = null
    private val binding get() = _binding!!
    private var refreshJob: Job? = null
    private var moreJob: Job? = null
    private var currentInterval = "1h"
    private var symbol = ""
    private var nameFa = ""
    private var market = Constants.MARKET_CRYPTO
    private var signalType = SignalType.BUY
    private var status = ""
    private var entryPrice = 0.0
    private var stopLoss = 0.0
    private var target1 = 0.0
    private var target2 = 0.0
    private var signalTimestamp = 0L
    private var signalClosedAt = 0L
    private var isMarketChart = false
    private var hasLoaded = false
    private var webReady = false
    private var pendingInit: String? = null
    private var pendingInitJson: String? = null
    private var loadingMore = false
    private var lastResponse: KlineResponse? = null
    private var candleCount = 250
    private var loadLabel = "در حال دریافت..."
    private var isFullscreen = false
    private var mainBarsHidden = false
    private var toolbarVisibility = View.VISIBLE
    private var bottomVisibility = View.VISIBLE
    private var signalStatusVisibility = View.GONE

    companion object {
        private const val ARG_SYMBOL = "symbol"
        private const val ARG_NAME = "name_fa"
        private const val ARG_TYPE = "type"
        private const val ARG_STATUS = "status"
        private const val ARG_ENTRY = "entry"
        private const val ARG_SL = "stop_loss"
        private const val ARG_TP1 = "target1"
        private const val ARG_TP2 = "target2"
        private const val ARG_TIMESTAMP = "timestamp"
        private const val ARG_CLOSED_AT = "closed_at"
        private const val ARG_MARKET = "market"
        private const val ARG_IS_MARKET = "is_market"
        private const val ARG_TIMEFRAME = "timeframe"
        private const val PREFS_NAME = "chart_prefs"
        private const val MIN_BEFORE_MS = 315532800000L

        fun newInstance(signal: Signal): SignalChartFragment {
            return SignalChartFragment().apply {
                arguments = Bundle().apply {
                    putString(ARG_SYMBOL, signal.symbol)
                    putString(ARG_NAME, signal.nameFa)
                    putString(ARG_TYPE, signal.type.name)
                    putString(ARG_STATUS, signal.status)
                    putDouble(ARG_ENTRY, signal.entryPrice)
                    putDouble(ARG_SL, signal.stopLoss)
                    putDouble(ARG_TP1, signal.target1)
                    putDouble(ARG_TP2, signal.target2)
                    putLong(ARG_TIMESTAMP, signal.timestamp)
                    putLong(ARG_CLOSED_AT, signal.closedAt)
                    putString(ARG_MARKET, signal.marketType ?: "")
                    putBoolean(ARG_IS_MARKET, false)
                    putString(ARG_TIMEFRAME, signal.timeframe)
                }
            }
        }

        fun newInstanceForMarket(
            symbol: String,
            nameFa: String,
            market: String,
            timeframe: String = "1h"
        ): SignalChartFragment {
            return SignalChartFragment().apply {
                arguments = Bundle().apply {
                    putString(ARG_SYMBOL, symbol)
                    putString(ARG_NAME, nameFa)
                    putBoolean(ARG_IS_MARKET, true)
                    putString(ARG_MARKET, market)
                    putString(ARG_TIMEFRAME, timeframe)
                }
            }
        }
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentSignalChartBinding.inflate(inflater, container, false)
        return binding.root
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        val args = requireArguments()
        symbol = args.getString(ARG_SYMBOL)?.trim().orEmpty()
        nameFa = args.getString(ARG_NAME) ?: ""
        isMarketChart = args.getBoolean(ARG_IS_MARKET, false)
        market = normalizeMarket(args.getString(ARG_MARKET) ?: "", symbol)
        signalType = runCatching { SignalType.valueOf(args.getString(ARG_TYPE) ?: "BUY") }
            .getOrDefault(SignalType.BUY)
        status = args.getString(ARG_STATUS) ?: ""
        entryPrice = args.getDouble(ARG_ENTRY)
        stopLoss = args.getDouble(ARG_SL)
        target1 = args.getDouble(ARG_TP1)
        target2 = args.getDouble(ARG_TP2)
        signalTimestamp = args.getLong(ARG_TIMESTAMP)
        signalClosedAt = args.getLong(ARG_CLOSED_AT)
        val requestedTf = args.getString(ARG_TIMEFRAME) ?: ""
        currentInterval = requestedTf
        if (currentInterval !in timeframes()) currentInterval = "1h"

        requireActivity().findViewById<View>(R.id.toolbar)?.let { toolbarVisibility = it.visibility }
        requireActivity().findViewById<View>(R.id.bottomNavigation)?.let { bottomVisibility = it.visibility }

        setupTitle()
        setupClose()
        setupControls()
        buildTimeframeRow()
        setupBackHandling()
        setupWebView()
        updateStatusLine()
        binding.root.post { applyFullscreenLayout() }
    }

    override fun onResume() {
        super.onResume()
        if (!hasLoaded) loadInitial(currentInterval) else refreshLatest()
        refreshJob = viewLifecycleOwner.lifecycleScope.launch {
            while (isActive) {
                delay(60_000)
                refreshLatest()
            }
        }
    }

    override fun onPause() {
        super.onPause()
        refreshJob?.cancel()
        refreshJob = null
        moreJob?.cancel()
        moreJob = null
    }

    private fun timeframes(): List<String> = if (market == Constants.MARKET_TEHRAN) {
        listOf("5m", "15m", "1h", "4h", "1d", "1w")
    } else {
        KlineApi.TIMEFRAMES
    }

    private fun timeframeRows(): List<LinearLayout> = listOf(binding.timeframeRow, binding.fsTimeframeRow)

    private fun normalizeMarket(raw: String, symbol: String): String {
        val value = raw.lowercase(Locale.US)
        return when {
            value.startsWith("crypto") || symbol.contains("USDT", true) -> Constants.MARKET_CRYPTO
            value == Constants.MARKET_FOREX || symbol.contains("/") -> Constants.MARKET_FOREX
            value == Constants.MARKET_TEHRAN || symbol.startsWith("TEHRAN_", true) -> Constants.MARKET_TEHRAN
            marketFromSymbol(symbol).isNotEmpty() -> marketFromSymbol(symbol)
            else -> Constants.MARKET_CRYPTO
        }
    }

    private fun marketFromSymbol(value: String): String = when {
        value.startsWith("TEHRAN_", true) -> Constants.MARKET_TEHRAN
        value.contains("USDT", true) || value.contains("BUSD", true) -> Constants.MARKET_CRYPTO
        value.contains("/") -> Constants.MARKET_FOREX
        else -> ""
    }

    private fun marketLabel(): String = when (market) {
        Constants.MARKET_TEHRAN -> "تهران"
        Constants.MARKET_FOREX -> "فارکس"
        else -> "کریپتو"
    }

    private fun setupTitle() {
        binding.tvChartTitle.text = "${Constants.displaySymbol(symbol)} — نمودار کندلی"
        binding.tvChartSubtitle.text = "در حال دریافت... / ${KlineApi.timeframeLabel(currentInterval)} / ${faDigits(candleCount.toString())} کندل"
        binding.tvChartSignalStatus.visibility = if (isMarketChart) View.GONE else View.VISIBLE
        signalStatusVisibility = binding.tvChartSignalStatus.visibility
        if (!isMarketChart) binding.tvChartSignalStatus.text = signalStatusText()
        updateFullscreenHeader()
    }

    private fun signalStatusText(): String {
        val typeText = if (signalType == SignalType.BUY) "خرید" else if (signalType == SignalType.SELL) "فروش" else "خنثی"
        val statusFa = when (status) {
            "PENDING" -> "در انتظار نقطه ورود"
            "ACTIVE" -> "سیگنال فعال"
            "EMERGENCY" -> "اضطراری"
            "TP1_HIT" -> "فعال - هدف ۱ رسیده"
            "TP2_HIT" -> "هدف ۲ رسیده"
            "SL_HIT" -> "حد ضرر خورده"
            "BREAK_EVEN" -> "سر به سر"
            "EXPIRED" -> "منقضی"
            else -> status.ifEmpty { "سیگنال" }
        }
        return "سیگنال $typeText — $statusFa — ${KlineApi.timeframeLabel(currentInterval)}"
    }

    private fun setupClose() {
        binding.btnChartClose.setOnClickListener {
            exitFullscreen()
            requireActivity().supportFragmentManager.popBackStack()
        }
    }

    private fun setupBackHandling() {
        requireActivity().onBackPressedDispatcher.addCallback(viewLifecycleOwner, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (isFullscreen) {
                    exitFullscreen()
                } else {
                    requireActivity().supportFragmentManager.popBackStack()
                }
            }
        })
    }

    private fun setupControls() {
        binding.btnChartRotate.setOnClickListener { toggleFullscreen(true) }
        binding.btnFullscreenClose.setOnClickListener { exitFullscreen() }
        binding.btnChartIndicators.setOnClickListener { evaluateJs("bbToggleIndicatorPanel()") }
        binding.btnChartTools.setOnClickListener { evaluateJs("bbToggleDrawingPanel()") }
        binding.btnFsIndicators.setOnClickListener { evaluateJs("bbToggleIndicatorPanel()") }
        binding.btnFsTools.setOnClickListener { evaluateJs("bbToggleDrawingPanel()") }
        binding.btnFsToolTrend.setOnClickListener { evaluateJs("bbSelectTool('straightLine')") }
        binding.btnFsToolHorizontal.setOnClickListener { evaluateJs("bbSelectTool('horizontalStraightLine')") }
        binding.btnFsToolVertical.setOnClickListener { evaluateJs("bbSelectTool('verticalStraightLine')") }
        binding.btnFsToolFib.setOnClickListener { evaluateJs("bbSelectTool('fibonacciLine')") }
    }

    private fun toggleFullscreen(enter: Boolean) {
        if (isFullscreen == enter) return
        isFullscreen = enter
        activity?.requestedOrientation = if (enter) {
            ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE
        } else {
            ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
        }
        applyFullscreenLayout()
    }

    private fun exitFullscreen() {
        if (!isFullscreen) return
        toggleFullscreen(false)
    }

    private fun applyFullscreenLayout() {
        if (_binding == null) return
        binding.chartHeaderScroll.visibility = if (isFullscreen) View.GONE else View.VISIBLE
        binding.fullscreenBar.visibility = if (isFullscreen) View.VISIBLE else View.GONE
        binding.fullscreenTools.visibility = if (isFullscreen) View.VISIBLE else View.GONE
        binding.tvChartSignalStatus.visibility = if (isFullscreen) View.GONE else signalStatusVisibility
        if (isFullscreen) {
            val activity = activity ?: return
            activity.findViewById<View>(R.id.toolbar)?.visibility = View.GONE
            activity.findViewById<View>(R.id.bottomNavigation)?.visibility = View.GONE
            mainBarsHidden = true
        } else {
            restoreChrome()
        }
        binding.btnChartRotate.text = "تمام صفحه"
        updateFullscreenHeader()
        binding.root.post { evaluateJs("bbResize()") }
    }

    private fun updateFullscreenHeader() {
        if (_binding == null) return
        binding.tvFsSymbol.text = "${Constants.displaySymbol(symbol)} · ${marketLabel()}"
        binding.tvFsPrice.text = binding.tvChartPrice.text
        binding.tvFsChange.text = binding.tvChartChange.text
        binding.tvFsPrice.setTextColor(binding.tvChartPrice.currentTextColor)
        binding.tvFsChange.setTextColor(binding.tvChartChange.currentTextColor)
    }

    private fun restoreChrome() {
        val activity = activity ?: return
        if (mainBarsHidden) {
            activity.findViewById<View>(R.id.toolbar)?.visibility = toolbarVisibility
            activity.findViewById<View>(R.id.bottomNavigation)?.visibility = bottomVisibility
            mainBarsHidden = false
        }
    }

    private fun forceRestoreChrome() {
        val activity = activity ?: return
        activity.findViewById<View>(R.id.toolbar)?.visibility = View.VISIBLE
        activity.findViewById<View>(R.id.bottomNavigation)?.visibility = View.VISIBLE
        mainBarsHidden = false
    }

    private fun buildTimeframeRow() {
        timeframeRows().forEach { row -> row.removeAllViews() }
        val density = resources.displayMetrics.density
        timeframeRows().forEach { row ->
            timeframes().forEach { tf ->
                val chip = Chip(requireContext()).apply {
                    text = KlineApi.timeframeLabel(tf)
                    isCheckable = true
                    isCheckedIconVisible = false
                    chipMinHeight = (28f * density).toInt().toFloat()
                    chipCornerRadius = (14f * density).toInt().toFloat()
                    chipStrokeWidth = density
                    gravity = Gravity.CENTER
                    textAlignment = View.TEXT_ALIGNMENT_CENTER
                    isSingleLine = true
                    TextViewCompat.setAutoSizeTextTypeUniformWithConfiguration(
                        this,
                        8,
                        12,
                        1,
                        TypedValue.COMPLEX_UNIT_SP
                    )
                    setOnClickListener {
                        if (tf == currentInterval) return@setOnClickListener
                        currentInterval = tf
                        restyleChips()
                        updateStatusLine()
                        loadInitial(tf)
                    }
                }
                row.addView(
                    chip,
                    LinearLayout.LayoutParams(
                        ViewGroup.LayoutParams.WRAP_CONTENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT
                    ).apply { marginEnd = (4f * density).toInt() }
                )
            }
        }
        restyleChips()
    }

    private fun restyleChips() {
        val selected = ContextCompatColor(R.color.primary)
        val idle = ContextCompatColor(R.color.surface_light)
        val selectedText = ContextCompatColor(R.color.text_on_gold)
        val idleText = ContextCompatColor(R.color.text_secondary)
        timeframeRows().forEach { row ->
            for (i in 0 until row.childCount) {
                val chip = row.getChildAt(i) as? Chip ?: continue
                val active = timeframes().getOrNull(i) == currentInterval
                chip.chipBackgroundColor = android.content.res.ColorStateList.valueOf(if (active) selected else idle)
                chip.chipStrokeColor = android.content.res.ColorStateList.valueOf(if (active) selected else idle)
                chip.setTextColor(if (active) selectedText else idleText)
                chip.isChecked = active
            }
        }
    }

    private fun ContextCompatColor(resId: Int): Int =
        androidx.core.content.ContextCompat.getColor(requireContext(), resId)

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView() {
        val webView = binding.webView
        webReady = false
        pendingInit = null
        webView.setBackgroundColor(Color.parseColor("#131722"))
        webView.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView?, url: String?) {
                webReady = true
                pendingInit?.let { script ->
                    pendingInit = null
                    evaluateJs(script)
                }
                binding.root.post { evaluateJs("bbResize()") }
            }

            override fun onReceivedError(view: WebView?, request: android.webkit.WebResourceRequest?, error: android.webkit.WebResourceError?) {
                val message = error?.errorCode?.toString() ?: "خطای بارگذاری نمودار"
                showChartError(message)
            }
        }
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = true
            cacheMode = WebSettings.LOAD_NO_CACHE
            builtInZoomControls = false
            displayZoomControls = false
            useWideViewPort = true
            loadWithOverviewMode = true
        }
        webView.addJavascriptInterface(ChartBridge(), "AndroidBridge")
        webView.loadUrl("file:///android_asset/chart/index.html")
    }

    private inner class ChartBridge {
        @JavascriptInterface
        fun getPendingInitJson(): String = pendingInitJson ?: "{}"

        @JavascriptInterface
        fun requestMore(timestamp: String) {
            activity?.runOnUiThread { loadMore(timestamp.toLongOrNull()) }
        }

        @JavascriptInterface
        fun saveDrawings(symbol: String, json: String) {
            activity?.runOnUiThread {
                if (!isAdded) return@runOnUiThread
                runCatching {
                    val key = symbol.ifBlank { this@SignalChartFragment.symbol }.ifBlank { "unknown" }
                    val value = json.takeIf { it.isNotBlank() } ?: "[]"
                    requireContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                        .edit()
                        .putString(drawingKey(key), value)
                        .apply()
                }
            }
        }

        @JavascriptInterface
        fun showToast(message: String) {
            activity?.runOnUiThread {
                if (isAdded) Toast.makeText(requireContext(), message, Toast.LENGTH_SHORT).show()
            }
        }

        @JavascriptInterface
        fun onChartError(message: String) {
            activity?.runOnUiThread { showChartError(message) }
        }

        @JavascriptInterface
        fun onChartReady() {
            activity?.runOnUiThread { }
        }

        @JavascriptInterface
        fun onDataUpdated() {
            activity?.runOnUiThread {
                if (_binding == null) return@runOnUiThread
                loadLabel = "بهروز"
                updateStatusLine()
            }
        }

        @JavascriptInterface
        fun loadMoreStopped() {
            activity?.runOnUiThread { evaluateJs("bbStopLoadingMore()") }
        }
    }

    private fun showChartError(message: String) {
        if (_binding == null) return
        loadLabel = "خطای نمودار"
        updateStatusLine()
        Toast.makeText(requireContext(), "خطای نمودار: $message", Toast.LENGTH_SHORT).show()
    }

    private fun drawingKey(value: String): String = "chart_drawings_$value"

    private fun loadDrawings(value: String): JSONArray {
        val raw = requireContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(drawingKey(value), "[]")
        return runCatching { JSONArray(raw?.takeIf { it.isNotBlank() } ?: "[]") }
            .getOrDefault(JSONArray())
    }

    private fun updateStatusLine() {
        binding.tvChartSubtitle.text = "$loadLabel / ${KlineApi.timeframeLabel(currentInterval)} / ${faDigits(candleCount.toString())} کندل"
    }

    private fun candleLimitFor(interval: String): Int = when (interval) {
        "4h" -> 400
        "1d" -> 1000
        "1w" -> 600
        else -> 250
    }

    private fun loadInitial(interval: String) {
        hasLoaded = false
        loadLabel = "در حال دریافت..."
        val initialLimit = candleLimitFor(interval)
        candleCount = initialLimit
        updateStatusLine()
        val loading = BrandLoadingDialog.show(
            requireContext(),
            BrandLoadingMode.CHART,
            "در حال بارگذاری نمودار..."
        )
        viewLifecycleOwner.lifecycleScope.launch {
            KlineApi.getKlines(symbol, interval, initialLimit).fold(
                onSuccess = { response ->
                    BrandLoadingDialog.dismiss(loading)
                    if (!isAdded || interval != currentInterval) return@fold
                    lastResponse = response
                    hasLoaded = true
                    candleCount = response.candles.size
                    loadLabel = "بهروز"
                    updateStatusLine()
                    updatePrice(response.candles)
                    pendingInitJson = JSONObject()
                        .put("config", JSONObject(configJson(response, interval)))
                        .put("candles", JSONArray(candlesJson(response.candles)))
                        .put("drawings", loadDrawings(symbol))
                        .toString()
                    evaluateJs("bbInitFromBridge()")
                },
                onFailure = { error ->
                    BrandLoadingDialog.dismiss(loading)
                    val message = error.message?.takeIf { it.isNotBlank() } ?: "خطای نامشخص"
                    loadLabel = "خطا"
                    updateStatusLine()
                    Toast.makeText(requireContext(), "دریافت نمودار ناموفق — $message", Toast.LENGTH_SHORT).show()
                }
            )
        }
    }

    private fun refreshLatest() {
        if (!hasLoaded || _binding == null) return
        val requestedInterval = currentInterval
        viewLifecycleOwner.lifecycleScope.launch {
            KlineApi.getKlines(symbol, requestedInterval, 5).fold(
                onSuccess = { response ->
                    if (!isAdded || requestedInterval != currentInterval) return@fold
                    val candles = response.candles
                    if (candles.isEmpty()) return@fold
                    lastResponse = response
                    loadLabel = "بهروز"
                    updateStatusLine()
                    updatePrice(candles)
                    evaluateJs("bbUpdateLiveCandle(${JSONObject.quote(candlesJson(candles))})")
                },
                onFailure = {}
            )
        }
    }

    private fun loadMore(before: Long?) {
        val normalizedBefore = normalizeBefore(before)
        if (normalizedBefore == null) {
            evaluateJs("bbStopLoadingMore()")
            return
        }
        if (loadingMore || !hasLoaded) return
        loadingMore = true
        val requestedInterval = currentInterval
        moreJob = viewLifecycleOwner.lifecycleScope.launch {
            KlineApi.getKlines(symbol, requestedInterval, 250, normalizedBefore).fold(
                onSuccess = { response ->
                    if (!isAdded || requestedInterval != currentInterval) return@fold
                    val candles = response.candles
                    if (candles.isEmpty() || candles.first().timestamp >= normalizedBefore) {
                        evaluateJs("bbStopLoadingMore()")
                        return@fold
                    }
                    candleCount += candles.size
                    updateStatusLine()
                    evaluateJs(
                        "bbAppendMore(${JSONObject.quote(candlesJson(candles))}, ${response.hasMore})"
                    )
                    if (!response.hasMore) evaluateJs("bbStopLoadingMore()")
                },
                onFailure = { evaluateJs("bbStopLoadingMore()") }
            )
            loadingMore = false
        }
    }

    private fun normalizeBefore(value: Long?): Long? {
        val timestamp = value ?: return null
        val normalized = if (timestamp < 100_000_000_000L) timestamp * 1000 else timestamp
        return normalized.takeIf {
            it >= MIN_BEFORE_MS && it <= System.currentTimeMillis() + 60_000L
        }
    }

    private fun updatePrice(candles: List<Candle>) {
        val last = candles.lastOrNull() ?: return
        val previous = candles.getOrNull(candles.size - 2)?.close ?: last.open
        val change = if (previous > 0) ((last.close - previous) / previous) * 100.0 else 0.0
        val color = ContextCompatColor(if (change >= 0) R.color.up_green else R.color.down_red)
        binding.tvChartPrice.text = fmtPrice(last.close)
        binding.tvChartPrice.setTextColor(color)
        binding.tvChartChange.text = fmtPct(change)
        binding.tvChartChange.setTextColor(color)
        updateFullscreenHeader()
    }

    private fun configJson(response: KlineResponse, interval: String): String {
        val levels = JSONArray()
        if (!isMarketChart) {
            levels.put(levelJson("ورود", entryPrice, "#FFFFFF"))
            levels.put(levelJson("حد ضرر", stopLoss, "#FF1744"))
            levels.put(levelJson("حد سود ۱", target1, "#69F0AE"))
            levels.put(levelJson("حد سود ۲", target2, "#00C853"))
        }
        val upperStatus = status.uppercase(Locale.US)
        val stillOpen = upperStatus in setOf("PENDING", "ACTIVE", "EMERGENCY", "TP1_HIT")
        val endTimestamp = if (!stillOpen && signalClosedAt > 0L) signalClosedAt else 0L
        val signalJson = JSONObject()
            .put("timestamp", signalTimestamp)
            .put("closedAt", endTimestamp)
            .put("type", signalType.name)
            .put("status", status)
            .put("entry", entryPrice)
            .put("stopLoss", stopLoss)
            .put("target1", target1)
            .put("target2", target2)
        return JSONObject()
            .put("symbol", symbol)
            .put("market", market)
            .put("timeframe", interval)
            .put("hasVolume", response.hasVolume)
            .put("hasMore", response.hasMore)
            .put("signalLevels", levels)
            .put("signal", signalJson)
            .toString()
    }

    private fun levelJson(label: String, value: Double, color: String): JSONObject =
        JSONObject().put("label", label).put("value", value).put("color", color)

    private fun candlesJson(candles: List<Candle>): String {
        val array = JSONArray()
        candles.forEach { candle ->
            array.put(
                JSONObject()
                    .put("timestamp", candle.timestamp)
                    .put("open", candle.open)
                    .put("high", candle.high)
                    .put("low", candle.low)
                    .put("close", candle.close)
                    .put("volume", candle.volume)
            )
        }
        return array.toString()
    }

    private fun evaluateJs(script: String) {
        if (_binding == null) return
        if (!webReady) {
            if (script.startsWith("bbInit")) pendingInit = script
            return
        }
        binding.webView.evaluateJavascript(script, null)
    }

    private fun fmtPrice(value: Double): String {
        val abs = kotlin.math.abs(value)
        val digits = when {
            market == Constants.MARKET_TEHRAN -> 0
            market == Constants.MARKET_FOREX && symbol.contains("JPY", true) -> 3
            market == Constants.MARKET_FOREX &&
                (symbol.contains("XAU", true) || symbol.contains("XAG", true)) -> 2
            market == Constants.MARKET_FOREX -> 5
            abs >= 1000 -> 2
            abs >= 1 -> 4
            abs >= 0.001 -> 6
            else -> 8
        }
        return faDigits(String.format(Locale.US, "%,.${digits}f", value))
    }

    private fun fmtPct(value: Double): String =
        faDigits(String.format(Locale.US, "%+.2f%%", value))

    private fun faDigits(value: String): String {
        val output = StringBuilder()
        for (char in value) {
            when (char) {
                in '0'..'9' -> output.append('۰' + (char - '0'))
                ',' -> output.append('٬')
                else -> output.append(char)
            }
        }
        return output.toString()
    }

    override fun onDestroyView() {
        exitFullscreen()
        forceRestoreChrome()
        super.onDestroyView()
        refreshJob?.cancel()
        moreJob?.cancel()
        refreshJob = null
        moreJob = null
        activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
        pendingInitJson = null
        pendingInit = null
        runCatching { binding.webView.removeAllViewsInLayout() }
        runCatching { binding.webView.destroy() }
        _binding = null
    }
}
