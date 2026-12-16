package ir.mjahmadi.bazarban.ai.data.notify

import android.content.Context
import ir.mjahmadi.bazarban.ai.BuildConfig
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase

object SignalAlertChecker {

    private val MARKETS = listOf("crypto", "forex", "tehran")

    private val CLOSED_STATUSES = setOf("TP1_HIT", "TP2_HIT", "SL_HIT", "BREAK_EVEN", "MARKET_CLOSE")

    fun nearThreshold(market: String): Double = when (market) {
        "crypto" -> 0.01
        "forex" -> 0.005
        else -> 0.005
    }

    suspend fun check(context: Context) {
        if (!BuildConfig.VIP_SIGNALS_ENABLED) return
        val app = context.applicationContext
        val prefs = AlertPrefs(app)
        if (!prefs.masterEnabled) return
        val dao = AppDatabase.getInstance(app).dao()

        val vip = try {
            dao.getVipStatus()
        } catch (_: Exception) {
            null
        }
        val vipActive = vip?.isActive == true

        for (market in MARKETS) {
            val current = try {
                dao.getSignals(market)
            } catch (_: Exception) {
                continue
            }
            val ids = current.map { it.id }.toSet()
            val statuses = current.associate { it.id to it.status }

            if (!prefs.hasSnapshot()) {
                prefs.setSeenIds(market, ids)
                prefs.setStatusMap(market, statuses)
                continue
            }

            if (vipActive) {
                val seen = prefs.getSeenIds(market)
                if (prefs.newSignalEnabled(market)) {
                    current.filter { it.id !in seen }.forEach {
                        AlertNotifier.newSignal(app, market, it.symbol, it.nameFa, it.type, prefs)
                    }
                }

                val prevStatus = prefs.getStatusMap(market)
                if (prefs.tpSl) {
                    current.filter {
                        it.id in prevStatus &&
                            prevStatus[it.id] != it.status &&
                            it.status in CLOSED_STATUSES
                    }.forEach {
                        AlertNotifier.tpSl(app, market, it.symbol, it.nameFa, it.status, it.resultPnl, prefs, it.resultPips)
                    }
                }

                if (prefs.nearEntry) {
                    val threshold = nearThreshold(market)
                    current.filter {
                        it.status == "PENDING" &&
                            it.entryPrice > 0 && it.marketPrice > 0 &&
                            !prefs.isNearFired(it.id) &&
                            kotlin.math.abs(it.marketPrice - it.entryPrice) / it.entryPrice <= threshold
                    }.forEach {
                        AlertNotifier.nearEntry(app, market, it.symbol, it.nameFa, prefs)
                        prefs.markNearFired(it.id)
                    }
                    current.filter {
                        it.id in prevStatus &&
                            prevStatus[it.id] == "PENDING" && it.status == "ACTIVE"
                    }.forEach {
                        AlertNotifier.entryTouched(app, market, it.symbol, it.nameFa, prefs)
                    }
                }
            }

            prefs.setSeenIds(market, ids)
            prefs.setStatusMap(market, statuses)
        }

        if (!prefs.hasSnapshot()) prefs.markSnapshotReady()
        prefs.pruneNearFired(dao.runCatching {
            MARKETS.flatMap { getSignals(it).map { s -> s.id } }.toSet()
        }.getOrDefault(emptySet()))

        checkVipExpiry(app, prefs, vip?.expiresAt)
    }

    private fun checkVipExpiry(context: Context, prefs: AlertPrefs, expiresAt: Long?) {
        if (!prefs.vipExpiry) return
        if (expiresAt == null || expiresAt <= 0) return
        if (expiresAt != prefs.getLastVipExpiresAt()) {
            prefs.setLastVipExpiresAt(expiresAt)
            prefs.clearVipWarned()
        }
        val days = (expiresAt - System.currentTimeMillis() + DAY_MS - 1) / DAY_MS
        if (days in 1..3 && !prefs.isVipWarned(days.toInt())) {
            AlertNotifier.vipExpiry(context, days.toInt(), prefs)
            prefs.markVipWarned(days.toInt())
        }
    }

    private const val DAY_MS = 86_400_000L
}
