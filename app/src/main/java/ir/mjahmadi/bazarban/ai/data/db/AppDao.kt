package ir.mjahmadi.bazarban.ai.data.db

import androidx.lifecycle.LiveData
import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction
import ir.mjahmadi.bazarban.ai.data.db.entity.*

@Dao
interface AppDao {

    // ===== Iran Market =====
    @Query("SELECT * FROM iran_market")
    fun observeIranMarket(): LiveData<List<IranMarketEntity>>

    @Query("SELECT * FROM iran_market")
    suspend fun getIranMarket(): List<IranMarketEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertIranMarket(items: List<IranMarketEntity>)

    @Query("DELETE FROM iran_market")
    suspend fun clearIranMarket()

    // ===== Crypto Market (Dashboard) =====
    @Query("SELECT * FROM crypto_market")
    fun observeCryptoMarket(): LiveData<List<CryptoMarketEntity>>

    @Query("SELECT * FROM crypto_market")
    suspend fun getCryptoMarket(): List<CryptoMarketEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertCryptoMarket(items: List<CryptoMarketEntity>)

    @Query("DELETE FROM crypto_market")
    suspend fun clearCryptoMarket()

    // ===== Crypto (Full) =====
    @Query("SELECT * FROM crypto")
    fun observeCrypto(): LiveData<List<CryptoEntity>>

    @Query("SELECT * FROM crypto")
    suspend fun getCrypto(): List<CryptoEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertCrypto(items: List<CryptoEntity>)

    @Query("DELETE FROM crypto")
    suspend fun clearCrypto()

    // ===== Forex =====
    @Query("SELECT * FROM forex")
    fun observeForex(): LiveData<List<ForexEntity>>

    @Query("SELECT * FROM forex")
    suspend fun getForex(): List<ForexEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertForex(items: List<ForexEntity>)

    @Query("DELETE FROM forex")
    suspend fun clearForex()

    // ===== Currency =====
    @Query("SELECT * FROM currency")
    fun observeCurrency(): LiveData<List<CurrencyEntity>>

    @Query("SELECT * FROM currency")
    suspend fun getCurrency(): List<CurrencyEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertCurrency(items: List<CurrencyEntity>)

    @Query("DELETE FROM currency")
    suspend fun clearCurrency()

    // ===== Stock =====
    @Query("SELECT * FROM stock")
    fun observeStock(): LiveData<List<StockEntity>>

    @Query("SELECT * FROM stock")
    suspend fun getStock(): List<StockEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertStock(items: List<StockEntity>)

    @Query("DELETE FROM stock")
    suspend fun clearStock()

    // ===== Signals =====
    @Query("SELECT * FROM signal WHERE market = :market ORDER BY timestamp DESC")
    fun observeSignals(market: String): LiveData<List<SignalEntity>>

    @Query("SELECT * FROM signal WHERE market = :market ORDER BY timestamp DESC")
    suspend fun getSignals(market: String): List<SignalEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertSignals(items: List<SignalEntity>)

    @Query("DELETE FROM signal WHERE market = :market")
    suspend fun clearSignals(market: String)

    @Transaction
    suspend fun replaceSignals(market: String, items: List<SignalEntity>) {
        if (items.isEmpty()) return
        clearSignals(market)
        insertSignals(items)
    }

    // ===== Smart Analysis =====
    @Query("SELECT * FROM smart_analysis")
    fun observeSmartAnalysis(): LiveData<List<SmartAnalysisEntity>>

    @Query("SELECT * FROM smart_analysis")
    suspend fun getSmartAnalysis(): List<SmartAnalysisEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertSmartAnalysis(items: List<SmartAnalysisEntity>)

    @Query("DELETE FROM smart_analysis")
    suspend fun clearSmartAnalysis()

    // ===== VIP Status =====
    @Query("SELECT * FROM vip_status WHERE id = 'current'")
    fun observeVipStatus(): LiveData<VipStatusEntity?>

    @Query("SELECT * FROM vip_status WHERE id = 'current'")
    suspend fun getVipStatus(): VipStatusEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertVipStatus(item: VipStatusEntity)

    // ===== Sync Meta =====
    @Query("SELECT * FROM sync_meta WHERE section = :section")
    suspend fun getSyncMeta(section: String): SyncMetaEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertSyncMeta(item: SyncMetaEntity)

    // ===== Messages =====
    @Query("SELECT * FROM app_message WHERE scope = :scope ORDER BY createdAt DESC, id DESC")
    fun observeMessages(scope: String): LiveData<List<MessageEntity>>

    @Query("SELECT * FROM app_message WHERE scope = :scope ORDER BY createdAt DESC, id DESC")
    suspend fun getMessages(scope: String): List<MessageEntity>

    @Query("SELECT * FROM app_message WHERE id = :id")
    suspend fun getMessage(id: Int): MessageEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertMessages(items: List<MessageEntity>)

    @Query("DELETE FROM app_message WHERE scope = :scope")
    suspend fun clearMessages(scope: String)

    @Query("UPDATE app_message SET repliesJson = :json WHERE id = :id")
    suspend fun updateMessageReplies(id: Int, json: String)
}
