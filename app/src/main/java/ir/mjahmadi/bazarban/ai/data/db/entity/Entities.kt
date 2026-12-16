package ir.mjahmadi.bazarban.ai.data.db.entity

import androidx.room.Entity
import androidx.room.PrimaryKey

@Entity(tableName = "iran_market")
data class IranMarketEntity(
    @PrimaryKey val id: String,
    val name: String,
    val icon: String,
    val price: Double,
    val changePercent: Double,
    val updateTime: String
)

@Entity(tableName = "crypto_market")
data class CryptoMarketEntity(
    @PrimaryKey val symbol: String,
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

@Entity(tableName = "crypto")
data class CryptoEntity(
    @PrimaryKey val id: String,
    val symbol: String,
    val name: String,
    val nameFa: String,
    val price: Double,
    val changePercent24h: Double,
    val marketCap: Double,
    val volume24h: Double,
    val lastUpdate: Long
)

@Entity(tableName = "forex")
data class ForexEntity(
    @PrimaryKey val pair: String,
    val nameFa: String,
    val rate: Double,
    val changePercent: Double,
    val lastUpdate: Long
)

@Entity(tableName = "currency")
data class CurrencyEntity(
    @PrimaryKey val code: String,
    val nameFa: String,
    val rate: Double,
    val changePercent: Double,
    val lastUpdate: Long
)

@Entity(tableName = "stock")
data class StockEntity(
    @PrimaryKey val symbol: String,
    val name: String,
    val isin: String,
    val id: Long,
    val industry: String,
    val industryId: Int,
    val totalShares: Long,
    val baseVolume: Long,
    val marketValue: Long,
    val eps: Double,
    val pe: Double,
    val minAllowed: Int,
    val maxAllowed: Int,
    val minPrice: Double,
    val maxPrice: Double,
    val yesterdayPrice: Double,
    val firstPrice: Double,
    val lastPrice: Double,
    val lastPriceChange: Double,
    val lastPriceChangePercent: Double,
    val closePrice: Double,
    val closePriceChange: Double,
    val closePriceChangePercent: Double,
    val tradeCount: Int,
    val tradeVolume: Long,
    val tradeValue: Long,
    val buyIndividualCount: Int,
    val buyInstitutionalCount: Int,
    val sellIndividualCount: Int,
    val sellInstitutionalCount: Int,
    val buyIndividualVolume: Long,
    val buyInstitutionalVolume: Long,
    val sellIndividualVolume: Long,
    val sellInstitutionalVolume: Long,
    val buyRowsJson: String = "[]",
    val sellRowsJson: String = "[]",
    val time: String = ""
)

@Entity(tableName = "signal")
data class SignalEntity(
    @PrimaryKey val id: String,
    val signalId: String,
    val symbol: String,
    val nameFa: String,
    val type: String,
    val entryPrice: Double,
    val stopLoss: Double,
    val target1: Double,
    val target2: Double,
    val filtersJson: String = "[]",
    val confidence: Int,
    val timestamp: Long,
    val expiresAt: Long,
    val marketType: String = "",
    val leverage: Int = 1,
    val profitTarget1: Double = 0.0,
    val profitTarget2: Double = 0.0,
    val profitTarget1Lev: Double = 0.0,
    val profitTarget2Lev: Double = 0.0,
    val isVip: Boolean = true,
    val issuedCount: Int = 1,
    val status: String = "ACTIVE",
    val market: String = "",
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

@Entity(tableName = "smart_analysis")
data class SmartAnalysisEntity(
    @PrimaryKey(autoGenerate = true) val uid: Int = 0,
    val type: String,
    val asset: String,
    val title: String,
    val reasonsJson: String = "[]",
    val prediction: String,
    val confidence: Int,
    val updatedAt: String = "",
    val sentimentScore: Double = 0.0,
    val sentimentLabel: String = "",
    val positionJson: String = "{}"
)

@Entity(tableName = "vip_status")
data class VipStatusEntity(
    @PrimaryKey val id: String = "current",
    val isActive: Boolean,
    val expiresAt: Long?
)

@Entity(tableName = "sync_meta")
data class SyncMetaEntity(
    @PrimaryKey val section: String,
    val lastSyncAt: Long
)

@Entity(tableName = "app_message")
data class MessageEntity(
    @PrimaryKey val id: Int,
    val scope: String,
    val title: String,
    val body: String,
    val createdAt: Long,
    val repliesJson: String = "[]"
)
