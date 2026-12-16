package ir.mjahmadi.bazarban.ai.ui.signal

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.LiveData
import androidx.lifecycle.MediatorLiveData
import androidx.lifecycle.MutableLiveData
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.SignalEntity
import ir.mjahmadi.bazarban.ai.data.model.Signal
import ir.mjahmadi.bazarban.ai.data.model.SignalType
import ir.mjahmadi.bazarban.ai.utils.Constants
import org.json.JSONArray

class SignalViewModel(application: Application) : AndroidViewModel(application) {

    private val dao = AppDatabase.getInstance(application).dao()

    private val currentMarket = MutableLiveData(Constants.MARKET_CRYPTO)
    private val showValid = MutableLiveData(true)
    private val ticker = MutableLiveData(0)

    // سیگنال‌های بازار فعال از Room — نه درخواست HTTP جداگانه
    private var roomSource: LiveData<List<SignalEntity>>? = null

    val signals = MediatorLiveData<List<Signal>>().apply {
        addSource(currentMarket) { market ->
            roomSource?.let { removeSource(it) }
            val newSource = dao.observeSignals(market)
            roomSource = newSource
            addSource(newSource) { rows -> emitFiltered(rows) }
        }
        addSource(showValid) { emitFiltered(roomSource?.value) }
        addSource(ticker) { emitFiltered(roomSource?.value) }
    }

    private fun emitFiltered(rows: List<SignalEntity>?) {
        val active = showValid.value ?: true
        val now = System.currentTimeMillis()
        val all = (rows ?: emptyList()).map { it.toSignal() }
            .sortedWith(compareByDescending<Signal> { it.timestamp })
        val opens = setOf("PENDING", "ACTIVE", "EMERGENCY", "TP1_HIT")
        // قانون تایمر جدید: سیگنالِ واردشده تا وقتی بسته نشده (closedAt=0) **باز**
        // است و expiresAt دیگر ملاک نیست — قبل از حد سود ۱ صفر است و بعد از آن
        // ۲۰/۲۵ روز جلوتر می‌افتد. فقط «در انتظار ورود» به پنجرهٔ انقضا وابسته است.
        val isOpen: (Signal) -> Boolean = { s ->
            s.status in opens && s.closedAt == 0L && (
                if (s.status == "PENDING") s.expiresAt == 0L || s.expiresAt > now else true
            )
        }
        signals.value = if (active) {
            all.filter(isOpen)
        } else {
            all.filter { !isOpen(it) }
        }
    }

    fun setShowActive(active: Boolean) {
        showValid.value = active
    }

    fun setMarket(market: String) {
        currentMarket.value = market
    }

    /** بازنمایی لیست — مثلاً برای شمارنده دوره‌ای انقضا */
    fun refreshFromStore() {
        ticker.value = (ticker.value ?: 0) + 1
    }

    private fun SignalEntity.toSignal(): Signal {
        val signalType = when (type) {
            "SELL" -> SignalType.SELL
            "BUY" -> SignalType.BUY
            else -> SignalType.NEUTRAL
        }
        val parsedFilters = try {
            val arr = JSONArray(filtersJson)
            (0 until arr.length()).map { arr.optString(it) }
        } catch (e: Exception) {
            emptyList()
        }
        return Signal(
            id = id, signalId = signalId, symbol = symbol, nameFa = nameFa,
            type = signalType, entryPrice = entryPrice, stopLoss = stopLoss,
            target1 = target1, target2 = target2, filters = parsedFilters,
            confidence = confidence, timestamp = timestamp, expiresAt = expiresAt,
            marketType = marketType.ifEmpty { null }, leverage = leverage,
            profitTarget1 = profitTarget1, profitTarget2 = profitTarget2,
            profitTarget1Lev = profitTarget1Lev, profitTarget2Lev = profitTarget2Lev,
            isVip = isVip, issuedCount = issuedCount, status = status,
            activatedAt = activatedAt,
            enteredAt = enteredAt.takeIf { it > 0L } ?: activatedAt,
            emergencyAt = emergencyAt, tp1HitAt = tp1HitAt, closedAt = closedAt,
            closedPrice = closedPrice, resultPnl = resultPnl,
            timeframe = timeframe, marketPrice = marketPrice,
            sizePct = sizePct, rearms = rearms,
            hardExpiresAt = hardExpiresAt, resultPips = resultPips
        )
    }
}