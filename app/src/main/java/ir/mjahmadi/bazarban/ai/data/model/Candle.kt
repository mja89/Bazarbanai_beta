package ir.mjahmadi.bazarban.ai.data.model

/**
 * یک شمع نمودار (OHLCV).
 * بازه‌های میلی‌ثانیه، قیمت‌ها عدد شناور، حجم.
 */
data class Candle(
    val timestamp: Long,
    val open: Double,
    val high: Double,
    val low: Double,
    val close: Double,
    val volume: Double
)