package ir.mjahmadi.bazarban.ai.ui.signal

data class SignalPreviewData(
    val symbol: String = "BTC/USDT",
    val signalType: String = "BUY",
    val timeframe: String = "15m",
    val leverage: Int = 10,
    val confidence: Int = 87,
    val positionChange: Double = 20.0,
    val status: String = "TP1",
    val currentPrice: Double = 67250.0,
    val entry: Double = 66800.0,
    val tp1: Double = 67500.0,
    val tp2: Double = 68200.0,
    val sl: Double = 65900.0
)
