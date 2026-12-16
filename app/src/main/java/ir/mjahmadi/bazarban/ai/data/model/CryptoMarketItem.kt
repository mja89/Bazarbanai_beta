package ir.mjahmadi.bazarban.ai.data.model

data class CryptoMarketItem(
    val symbol: String,
    val name: String,
    val nameEn: String,
    val icon: String,
    val type: String,
    val priceToman: Double,
    val priceUsd: Double,
    val changeToman: Double,
    val changeUsd: Double,
    val volumeIrt: Double,
    val updatedAt: String
)
