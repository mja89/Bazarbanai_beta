package ir.mjahmadi.bazarban.ai.data.manager

import android.content.Context
import ir.mjahmadi.bazarban.ai.BuildConfig
import ir.mjahmadi.bazarban.ai.data.api.*
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.AppDao
import ir.mjahmadi.bazarban.ai.data.db.DatabaseImporter
import ir.mjahmadi.bazarban.ai.data.db.entity.*
import ir.mjahmadi.bazarban.ai.data.repository.DataRepository
import ir.mjahmadi.bazarban.ai.data.model.Signal
import ir.mjahmadi.bazarban.ai.utils.DeviceInfo
import ir.mjahmadi.bazarban.ai.vip.VipManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.async
import kotlinx.coroutines.withContext
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.sync.Mutex
import java.util.concurrent.atomic.AtomicBoolean

object GlobalSyncManager {

    data class SyncResult(val success: Boolean, val message: String)

    /** جدول سنگین بورس جدا از سینک معمولی است؛ حداکثر هر این مدت یک‌بار تازه می‌شود. */
    private const val STOCK_STALE_MS = 10 * 60 * 1000L

    private val syncLock = Mutex()
    private val running = AtomicBoolean(false)
    private val stockSyncing = AtomicBoolean(false)

    /** آیا یک سینک کامل (نه فقط سیگنال) در حال اجراست. */
    @Volatile
    var fullSyncActive = false
        private set

    /** منتظر می‌ماند تا هر سینک فعالی (کامل یا سیگنال) تمام شود. */
    suspend fun awaitIdle() = withContext(Dispatchers.IO) {
        syncLock.lock()
        syncLock.unlock()
    }

    /** همگام‌سازی سبک فقط سیگنال‌ها و وضعیت VIP (بدون دانلود دیتابیس کامل). */
    suspend fun syncSignals(context: Context): SyncResult {
        if (!BuildConfig.VIP_SIGNALS_ENABLED) {
            return SyncResult(true, "بخش سیگنال VIP به‌زودی فعال می‌شود")
        }
        if (!syncLock.tryLock()) return SyncResult(false, "همگام‌سازی در حال اجراست")
        if (!running.compareAndSet(false, true)) {
            syncLock.unlock()
            return SyncResult(false, "همگام‌سازی در حال اجراست")
        }
        return try {
            coroutineScope {
                val dao = AppDatabase.getInstance(context).dao()
                val deviceId = DeviceInfo.getDeviceId(context)
                val cryptoDeferred = async { SignalApi.getSignals("crypto", deviceId) }
                val forexDeferred = async { SignalApi.getSignals("forex", deviceId) }
                val tehranDeferred = async { SignalApi.getSignals("tehran", deviceId) }
                val vipDeferred = async { VipStatusApi.getVipStatus(deviceId) }
                val errors = mutableListOf<String>()
                var any = false

                cryptoDeferred.await().fold(
                    onSuccess = { list ->
                        dao.replaceSignals("crypto", list.map { it.toEntity("crypto") })
                        any = true
                    },
                    onFailure = { e -> errors.add("crypto: ${e.message}") }
                )
                forexDeferred.await().fold(
                    onSuccess = { list ->
                        dao.replaceSignals("forex", list.map { it.toEntity("forex") })
                        any = true
                    },
                    onFailure = { e -> errors.add("forex: ${e.message}") }
                )
                tehranDeferred.await().fold(
                    onSuccess = { list ->
                        dao.replaceSignals("tehran", list.map { it.toEntity("tehran") })
                        any = true
                    },
                    onFailure = { e -> errors.add("tehran: ${e.message}") }
                )
                vipDeferred.await().fold(
                    onSuccess = { status ->
                        applyVipStatus(context, dao, status)
                        any = true
                    },
                    onFailure = { e -> errors.add("vip: ${e.message}") }
                )
                dao.insertSyncMeta(SyncMetaEntity("signals", System.currentTimeMillis()))
                if (any) dao.insertSyncMeta(SyncMetaEntity("vip", System.currentTimeMillis()))
                SyncResult(any, if (errors.isEmpty()) "سیگنال‌ها بروز شد" else errors.joinToString(" • "))
            }
        } catch (e: Exception) {
            SyncResult(false, e.message ?: "خطای ناشناخته")
        } finally {
            running.set(false)
            syncLock.unlock()
        }
    }

    /**
     * بروزرسانی سبک و مستقل جدول بورس از `/download/stock` (با ETag/304).
     * برخلاف سینک کامل، کل دیتابیس قیمت‌ها را دانلود نمی‌کند. تا وقتی داده
     * تازه باشد ([STOCK_STALE_MS]) درخواست دوباره نمی‌زند مگر [force] باشد.
     */
    suspend fun syncStock(context: Context, force: Boolean = false): SyncResult {
        if (!stockSyncing.compareAndSet(false, true)) {
            return SyncResult(false, "بروزرسانی بورس در حال اجراست")
        }
        return try {
            val dao = AppDatabase.getInstance(context).dao()
            if (!force) {
                val last = dao.getSyncMeta("stock")?.lastSyncAt ?: 0L
                if (last > 0 && System.currentTimeMillis() - last < STOCK_STALE_MS) {
                    return SyncResult(true, "بورس تازه است")
                }
            }
            DatabaseImporter.importStockFromServer(context).fold(
                onSuccess = { count ->
                    dao.insertSyncMeta(SyncMetaEntity("stock", System.currentTimeMillis()))
                    SyncResult(true, if (count > 0) "بورس بروز شد" else "بورس بدون تغییر")
                },
                onFailure = { e -> SyncResult(false, e.message ?: "خطای بورس") }
            )
        } catch (e: Exception) {
            SyncResult(false, e.message ?: "خطای ناشناخته")
        } finally {
            stockSyncing.set(false)
        }
    }

    /** همگام‌سازی کامل؛ همهٔ فراخوانی‌ها (اپ، ورکر، بروزرسانی خودکار) سریال می‌شوند. */
    suspend fun syncAll(context: Context): SyncResult {
        if (!syncLock.tryLock()) return SyncResult(false, "همگام‌سازی در حال اجراست")
        fullSyncActive = true
        return try {
            syncAllInner(context)
        } finally {
            fullSyncActive = false
            syncLock.unlock()
        }
    }

    suspend fun syncAllQuiet(context: Context): SyncResult = syncAll(context)

    private suspend fun syncAllInner(context: Context): SyncResult = coroutineScope {
        SyncProgress.begin()
        try {
        val db = AppDatabase.getInstance(context)
        val dao = db.dao()
        val deviceId = DeviceInfo.getDeviceId(context)

        // سیگنال‌ها و وضعیت VIP در نسخهٔ عمومی غیرفعال‌اند؛ نتیجهٔ خالی
        // باعث پاک‌شدن سیگنال‌های قدیمی Room هم می‌شود.
        val signalsCryptoDeferred: Deferred<Result<List<Signal>>> =
            if (BuildConfig.VIP_SIGNALS_ENABLED) async { SignalApi.getSignals("crypto", deviceId) }
            else CompletableDeferred(Result.success(emptyList<Signal>()))
        val signalsForexDeferred: Deferred<Result<List<Signal>>> =
            if (BuildConfig.VIP_SIGNALS_ENABLED) async { SignalApi.getSignals("forex", deviceId) }
            else CompletableDeferred(Result.success(emptyList<Signal>()))
        val signalsTehranDeferred: Deferred<Result<List<Signal>>> =
            if (BuildConfig.VIP_SIGNALS_ENABLED) async { SignalApi.getSignals("tehran", deviceId) }
            else CompletableDeferred(Result.success(emptyList<Signal>()))
        val vipDeferred: Deferred<Result<VipStatus>> =
            if (BuildConfig.VIP_SIGNALS_ENABLED) async { VipStatusApi.getVipStatus(deviceId) }
            else CompletableDeferred(
                Result.success(VipStatus(false, null, null, "", "", "", false))
            )
        val messagesDeferred = async { MessageApi.fetch(deviceId) }

        val importResult = DatabaseImporter.importFromServer(context)
        if (importResult.isSuccess) {
            val errors = mutableListOf<String>()
            var anySuccess = false
            storeSignalsAndVip(
                context, dao, signalsCryptoDeferred, signalsForexDeferred,
                signalsTehranDeferred, vipDeferred
            ) { ok, err ->
                if (ok) anySuccess = true else errors.add(err)
            }
            messagesDeferred.await().onSuccess { storeMessages(dao, it) }
            val now = System.currentTimeMillis()
            // «stock» عمداً اینجا نیست: جدول بورس بخشی از این دانلود سبک نیست
            // و توسط syncStock() (endpoint جدا) مدیریت می‌شود.
            listOf(
                "iran_market", "crypto_market", "crypto", "forex", "smart_analysis",
                "currency", "signals", "vip", "messages"
            ).forEach {
                dao.insertSyncMeta(SyncMetaEntity(it, now))
            }
            // دانلود DB (۲۰۰ یا ۳۰۴) موفق بوده؛ خطای یکی از APIهای جانبی
            // نباید کل سینک را «خطای ارتباط با سرور» نشان دهد. هشدار بخش‌های
            // ناموفق جداگانه در پیام می‌آید.
            return@coroutineScope SyncResult(
                importResult.isSuccess,
                if (errors.isEmpty()) "اطلاعات با موفقیت بروز شد"
                else "اطلاعات بروز شد؛ اما این بخش‌ها ناموفق بودند: " +
                    errors.joinToString(" • ")
            )
        }

        val iranMarketDeferred = async { TgjuApi.getIranMarketData() }
        val cryptoMarketDeferred = async { CryptoMarketApi.getCryptoMarketData() }
        val cryptoDeferred = async { CryptoApi.getCryptoMarkets() }
        val forexDeferred = async { ForexApi.getForexRates() }
        val stockDeferred = async { StockApi.getStocks() }
        val currencyDeferred = async { DataRepository().getGlobalRates() }
        val smartDeferred = async { SmartSignalApi.getSmartAnalysis() }

        var anySuccess = false
        val errors = mutableListOf<String>()

        iranMarketDeferred.await().fold(
            onSuccess = { list ->
                if (list.isNotEmpty()) {
                    dao.clearIranMarket()
                    dao.insertIranMarket(list.map {
                        IranMarketEntity(it.id, it.name, it.icon, it.price, it.changePercent, it.updateTime)
                    })
                    anySuccess = true
                }
            },
            onFailure = { e -> errors.add("بازار ایران: ${e.message}") }
        )

        cryptoMarketDeferred.await().fold(
            onSuccess = { list ->
                if (list.isNotEmpty()) {
                    dao.clearCryptoMarket()
                    dao.insertCryptoMarket(list.map {
                        CryptoMarketEntity(it.symbol, it.name, it.nameEn, it.icon, it.type, it.priceToman, it.priceUsd, it.changeToman, it.changeUsd, it.volumeIrt, it.updatedAt)
                    })
                    anySuccess = true
                }
            },
            onFailure = { e -> errors.add("بازار کریپتو: ${e.message}") }
        )

        cryptoDeferred.await().fold(
            onSuccess = { list ->
                if (list.isNotEmpty()) {
                    dao.clearCrypto()
                    dao.insertCrypto(list.map {
                        CryptoEntity(it.id, it.symbol, it.name, it.nameFa, it.price, it.changePercent24h, it.marketCap, it.volume24h, it.lastUpdate)
                    })
                    anySuccess = true
                }
            },
            onFailure = { e -> errors.add("کریپتو: ${e.message}") }
        )

        forexDeferred.await().fold(
            onSuccess = { list ->
                if (list.isNotEmpty()) {
                    dao.clearForex()
                    dao.insertForex(list.map {
                        ForexEntity(it.pair, it.nameFa, it.rate, it.changePercent, it.lastUpdate)
                    })
                    anySuccess = true
                }
            },
            onFailure = { e -> errors.add("فارکس: ${e.message}") }
        )

        stockDeferred.await().fold(
            onSuccess = { list ->
                if (list.isNotEmpty()) {
                    dao.clearStock()
                    dao.insertStock(list.map {
                        StockEntity(
                            symbol = it.symbol, name = it.name, isin = it.isin, id = it.id,
                            industry = it.industry, industryId = it.industryId,
                            totalShares = it.totalShares, baseVolume = it.baseVolume,
                            marketValue = it.marketValue, eps = it.eps, pe = it.pe,
                            minAllowed = it.minAllowed, maxAllowed = it.maxAllowed,
                            minPrice = it.minPrice, maxPrice = it.maxPrice,
                            yesterdayPrice = it.yesterdayPrice, firstPrice = it.firstPrice,
                            lastPrice = it.lastPrice, lastPriceChange = it.lastPriceChange,
                            lastPriceChangePercent = it.lastPriceChangePercent,
                            closePrice = it.closePrice, closePriceChange = it.closePriceChange,
                            closePriceChangePercent = it.closePriceChangePercent,
                            tradeCount = it.tradeCount, tradeVolume = it.tradeVolume,
                            tradeValue = it.tradeValue,
                            buyIndividualCount = it.buyIndividualCount,
                            buyInstitutionalCount = it.buyInstitutionalCount,
                            sellIndividualCount = it.sellIndividualCount,
                            sellInstitutionalCount = it.sellInstitutionalCount,
                            buyIndividualVolume = it.buyIndividualVolume,
                            buyInstitutionalVolume = it.buyInstitutionalVolume,
                            sellIndividualVolume = it.sellIndividualVolume,
                            sellInstitutionalVolume = it.sellInstitutionalVolume,
                            time = it.time
                        )
                    })
                    anySuccess = true
                }
            },
            onFailure = { e -> errors.add("بورس: ${e.message}") }
        )

        currencyDeferred.await().fold(
            onSuccess = { list ->
                if (list.isNotEmpty()) {
                    dao.clearCurrency()
                    dao.insertCurrency(list.map { currency ->
                        CurrencyEntity(currency.code, currency.nameFa, currency.rate, currency.changePercent, currency.lastUpdate)
                    })
                    anySuccess = true
                }
            },
            onFailure = { e -> errors.add("ارز: ${e.message}") }
        )

        smartDeferred.await().fold(
            onSuccess = { response ->
                if (response.signals.isNotEmpty() || response.overview.isNotBlank()) {
                    dao.clearSmartAnalysis()
                    // «تحلیل کلی» جدا از آیتم‌ها و فقط با یک رشته در پاسخ می‌آید؛ اگر
                    // ذخیره نشود کارت تحلیل کلان در صفحهٔ هشدار هوشمند برای همیشه ناپدید
                    // می‌شود، پس به‌صورت یک ردیف با نوع OVERVIEW هم ذخیره می‌شود.
                    val overviewRow = if (response.overview.isNotBlank()) listOf(
                        SmartAnalysisEntity(
                            type = "OVERVIEW", asset = "چشم‌انداز کلان بازار",
                            title = "چشم‌انداز کلان", reasonsJson = "[]",
                            prediction = response.overview, confidence = 100,
                            updatedAt = response.updatedAt,
                            sentimentScore = 0.0, sentimentLabel = "", positionJson = "{}"
                        )
                    ) else emptyList()
                    dao.insertSmartAnalysis(overviewRow + response.signals.map {
                        SmartAnalysisEntity(
                            type = it.type, asset = it.asset, title = it.title,
                            reasonsJson = org.json.JSONArray(it.reasons).toString(),
                            prediction = it.prediction, confidence = it.confidence,
                            updatedAt = response.updatedAt,
                            sentimentScore = it.sentimentScore,
                            sentimentLabel = it.sentimentLabel,
                            positionJson = it.position?.let { pos ->
                                org.json.JSONObject()
                                    .put("entry", pos.entry)
                                    .put("stop_loss", pos.stopLoss)
                                    .put("tp1", pos.tp1)
                                    .put("tp2", pos.tp2)
                                    .put("risk_reward", pos.riskReward)
                                    .put("size_pct", pos.sizePct)
                                    .put("leverage", pos.leverage)
                                    .toString()
                            } ?: "{}"
                        )
                    })
                    anySuccess = true
                }
            },
            onFailure = { e -> errors.add("تحلیل: ${e.message}") }
        )

        signalsCryptoDeferred.await().fold(
            onSuccess = { list ->
                dao.replaceSignals("crypto", list.map { it.toEntity("crypto") })
                if (BuildConfig.VIP_SIGNALS_ENABLED) anySuccess = true
            },
            onFailure = { e -> errors.add("سیگنال کریپتو: ${e.message}") }
        )

        signalsForexDeferred.await().fold(
            onSuccess = { list ->
                dao.replaceSignals("forex", list.map { it.toEntity("forex") })
                if (BuildConfig.VIP_SIGNALS_ENABLED) anySuccess = true
            },
            onFailure = { e -> errors.add("سیگنال فارکس: ${e.message}") }
        )

        signalsTehranDeferred.await().fold(
            onSuccess = { list ->
                dao.replaceSignals("tehran", list.map { it.toEntity("tehran") })
                if (BuildConfig.VIP_SIGNALS_ENABLED) anySuccess = true
            },
            onFailure = { e -> errors.add("سیگنال تهران: ${e.message}") }
        )

        vipDeferred.await().fold(
            onSuccess = { status ->
                applyVipStatus(context, dao, status)
                if (BuildConfig.VIP_SIGNALS_ENABLED) anySuccess = true
            },
            onFailure = { e -> errors.add("VIP: ${e.message}") }
        )

        messagesDeferred.await().onSuccess {
            storeMessages(dao, it)
            anySuccess = true
        }.onFailure { e -> errors.add("پیام‌ها: ${e.message}") }

        val now = System.currentTimeMillis()
        listOf("iran_market", "crypto_market", "crypto", "forex", "stock", "currency", "smart_analysis", "signals", "vip", "messages").forEach {
            dao.insertSyncMeta(SyncMetaEntity(it, now))
        }

        when {
            anySuccess -> SyncResult(true, "اطلاعات با موفقیت بروز شد")
            errors.isNotEmpty() -> SyncResult(false, errors.joinToString(" • "))
            else -> SyncResult(false, "پاسخی از سرور دریافت نشد")
        }
        } finally {
            SyncProgress.finish()
        }
    }

    /** ثبت وضعیت VIP در Room و همگام‌کردن SharedPreferences (نام/تلفن/انقضا).
     *  قبلاً فقط Room نوشته می‌شد و پروفایل تا بازکردن «بررسی اشتراک» تاریخ
     *  تمدید را نشان نمی‌داد. */
    private suspend fun applyVipStatus(context: Context, dao: AppDao, status: VipStatus) {
        dao.insertVipStatus(
            VipStatusEntity(isActive = status.vip, expiresAt = status.expiresAt)
        )
        val vipManager = VipManager(context)
        vipManager.syncFromServer(status.vip, status.expiresAt)
        if (status.vip && !vipManager.isLoggedOut() &&
            (status.name.isNotBlank() || status.phone.isNotBlank() ||
                status.recoveryCode.isNotBlank())
        ) {
            vipManager.saveSubscriptionInfo(
                status.name, status.phone, status.recoveryCode
            )
        }
    }

    /** ذخیره صندوق پیام در Room — جایگزینی کامل هر دو بخش عمومی/خصوصی */
    private suspend fun storeMessages(dao: AppDao, bundle: MessageApi.MessagesBundle) {
        dao.clearMessages("public")
        dao.insertMessages(bundle.publicMsgs)
        dao.clearMessages("private")
        dao.insertMessages(bundle.privateMsgs)
    }

    /** ذخیره سیگنال‌های کریپتو/فارکس و وضعیت VIP در Room — مشترک بین دو مسیر sync */
    private suspend fun storeSignalsAndVip(
        context: Context,
        dao: AppDao,
        cryptoDeferred: Deferred<Result<List<Signal>>>,
        forexDeferred: Deferred<Result<List<Signal>>>,
        tehranDeferred: Deferred<Result<List<Signal>>>,
        vipDeferred: Deferred<Result<VipStatus>>,
        report: (Boolean, String) -> Unit
    ) {
        cryptoDeferred.await().fold(
            onSuccess = { list ->
                dao.replaceSignals("crypto", list.map { it.toEntity("crypto") })
                report(true, "")
            },
            onFailure = { e -> report(false, "سیگنال کریپتو: ${e.message}") }
        )
        forexDeferred.await().fold(
            onSuccess = { list ->
                dao.replaceSignals("forex", list.map { it.toEntity("forex") })
                report(true, "")
            },
            onFailure = { e -> report(false, "سیگنال فارکس: ${e.message}") }
        )
        tehranDeferred.await().fold(
            onSuccess = { list ->
                dao.replaceSignals("tehran", list.map { it.toEntity("tehran") })
                report(true, "")
            },
            onFailure = { e -> report(false, "سیگنال تهران: ${e.message}") }
        )
        vipDeferred.await().fold(
            onSuccess = { status ->
                applyVipStatus(context, dao, status)
                report(true, "")
            },
            onFailure = { e -> report(false, "VIP: ${e.message}") }
        )
    }

    private fun Signal.toEntity(market: String): SignalEntity = SignalEntity(
        id = id, signalId = signalId, symbol = symbol,
        nameFa = nameFa, type = type.name,
        entryPrice = entryPrice, stopLoss = stopLoss,
        target1 = target1, target2 = target2,
        filtersJson = org.json.JSONArray(filters).toString(),
        confidence = confidence, timestamp = timestamp,
        expiresAt = expiresAt, marketType = marketType ?: "",
        leverage = leverage, profitTarget1 = profitTarget1,
        profitTarget2 = profitTarget2, profitTarget1Lev = profitTarget1Lev,
        profitTarget2Lev = profitTarget2Lev, isVip = isVip,
        issuedCount = issuedCount, status = status, market = market,
        activatedAt = activatedAt, enteredAt = enteredAt,
        emergencyAt = emergencyAt, tp1HitAt = tp1HitAt, closedAt = closedAt,
        closedPrice = closedPrice, resultPnl = resultPnl,
        timeframe = timeframe, marketPrice = marketPrice,
        sizePct = sizePct, rearms = rearms,
        hardExpiresAt = hardExpiresAt, resultPips = resultPips
    )

    suspend fun syncSection(context: String, vararg sections: String) {
        // reserved for future per-section sync
    }
}
