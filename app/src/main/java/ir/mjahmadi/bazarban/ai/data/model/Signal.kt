package ir.mjahmadi.bazarban.ai.data.model

data class Signal(
    val id: String,
    val signalId: String = "",
    val symbol: String,
    val nameFa: String,
    val type: SignalType, // BUY or SELL
    val entryPrice: Double,
    val stopLoss: Double,
    val target1: Double,
    val target2: Double,
    val filters: List<String>,
    val confidence: Int, // 0-100
    val timestamp: Long,
    val expiresAt: Long = 0L,
    val marketType: String? = null,
    val leverage: Int = 1,
    val profitTarget1: Double = 0.0,
    val profitTarget2: Double = 0.0,
    val profitTarget1Lev: Double = 0.0,
    val profitTarget2Lev: Double = 0.0,
    val isVip: Boolean = true,
    val issuedCount: Int = 1,
    val status: String = "ACTIVE",
    val activatedAt: Long = 0L,
    val enteredAt: Long = 0L,
    val emergencyAt: Long = 0L,
    val tp1HitAt: Long = 0L,
    val closedAt: Long = 0L,
    val closedPrice: Double = 0.0,
    val resultPnl: Double? = null,
    val timeframe: String = "",
    val marketPrice: Double = 0.0,
    val sizePct: Double = 5.0,
    val rearms: Int = 0,
    val hardExpiresAt: Long = 0L,
    val resultPips: Double? = null
)

enum class SignalType {
    BUY, SELL, NEUTRAL
}

enum class SignalStatus {
    PENDING, ACTIVE, EMERGENCY, TP1_HIT, TP2_HIT, SL_HIT, BREAK_EVEN, MARKET_CLOSE, EXPIRED, CANCELLED
}

internal fun forexPipSize(symbol: String): Double {
    val s = symbol.uppercase()
    return when {
        s.contains("XAU") || s.contains("GOLD") -> 0.1
        s.contains("JPY") -> 0.01
        else -> 0.0001
    }
}
