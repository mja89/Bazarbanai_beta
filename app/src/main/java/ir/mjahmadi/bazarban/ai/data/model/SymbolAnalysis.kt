package ir.mjahmadi.bazarban.ai.data.model

import com.google.gson.annotations.SerializedName

data class SymbolAnalysis(
    val success: Boolean = false,
    val available: Boolean = false,
    val symbol: String? = null,
    val name: String? = null,
    val market: String? = null,
    val message: String? = null,
    val candle_count: Int = 0,
    val trend: AnalysisTrend? = null,
    val momentum: AnalysisMomentum? = null,
    val levels: AnalysisLevels? = null,
    val volatility: AnalysisVolatility? = null,
    @SerializedName("fear_greed") val fearGreed: AnalysisFearGreed? = null,
    val returns: AnalysisReturns? = null,
    @SerializedName("monthly_returns") val monthlyReturns: List<AnalysisMonthlyReturn>? = null
)

data class AnalysisTrend(
    val short: String? = null,
    val mid: String? = null,
    val long: String? = null,
    val price: Double? = null,
    val sma20: Double? = null,
    val sma50: Double? = null,
    @SerializedName("sma125") val sma125: Double? = null,
    @SerializedName("sma200") val sma200: Double? = null,
    val cross: String? = null,
    @SerializedName("cross_ago") val crossAgo: Int? = null,
    @SerializedName("cross_recent") val crossRecent: Boolean? = null
)

data class AnalysisMomentum(
    val rsi: Double? = null,
    @SerializedName("rsi_state") val rsiState: String? = null,
    val macd: Double? = null,
    @SerializedName("macd_signal") val macdSignal: Double? = null,
    @SerializedName("macd_hist") val macdHist: Double? = null,
    @SerializedName("macd_state") val macdState: String? = null,
    @SerializedName("bollinger_mid") val bollingerMid: Double? = null,
    @SerializedName("bollinger_upper") val bollingerUpper: Double? = null,
    @SerializedName("bollinger_lower") val bollingerLower: Double? = null,
    @SerializedName("bollinger_position") val bollingerPosition: Double? = null,
    @SerializedName("bollinger_state") val bollingerState: String? = null
)

data class AnalysisPriceLevel(
    val price: Double? = null,
    @SerializedName("distance_pct") val distancePct: Double? = null
)

data class AnalysisLevels(
    val resistance: List<AnalysisPriceLevel>? = null,
    val support: List<AnalysisPriceLevel>? = null,
    @SerializedName("period_high") val periodHigh: Double? = null,
    @SerializedName("period_low") val periodLow: Double? = null
)

data class AnalysisVolatility(
    val atr: Double? = null,
    @SerializedName("atr_pct") val atrPct: Double? = null,
    @SerializedName("max_gain_pct") val maxGainPct: Double? = null,
    @SerializedName("max_loss_pct") val maxLossPct: Double? = null,
    @SerializedName("suggested_sl_pct") val suggestedSlPct: Double? = null
)

data class AnalysisFearGreed(
    val value: Double? = null,
    val label: String? = null,
    val components: AnalysisFearComponents? = null
)

data class AnalysisFearComponents(
    val rsi: Double? = null,
    val volatility: Double? = null,
    @SerializedName("distance_sma125") val distanceSma125: Double? = null,
    @SerializedName("period_position") val periodPosition: Double? = null
)

data class AnalysisReturns(
    val d7: Double? = null,
    val d30: Double? = null,
    val d90: Double? = null
)

data class AnalysisMonthlyReturn(
    val label: String? = null,
    val pct: Double? = null
)
