package ir.mjahmadi.bazarban.ai.ui.stock

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.StockEntity
import ir.mjahmadi.bazarban.ai.data.model.TehranSTOCK
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import org.json.JSONArray

class StockViewModel(application: Application) : AndroidViewModel(application) {

    private val dao = AppDatabase.getInstance(application).dao()

    private val _allStocks = mutableListOf<TehranSTOCK>()

    private val _stocks = MutableLiveData<List<TehranSTOCK>>()
    val stocks: LiveData<List<TehranSTOCK>> = _stocks

    private val _isLoading = MutableLiveData<Boolean>()
    val isLoading: LiveData<Boolean> = _isLoading

    private val _searchQuery = MutableStateFlow("")
    val searchQuery: StateFlow<String> = _searchQuery

    init {
        dao.observeStock().observeForever { entities ->
            val mapped = entities.map { it.toTehranSTOCK() }
            _allStocks.clear()
            _allStocks.addAll(mapped)
            _stocks.value = mapped
            _isLoading.value = false
        }
    }

    fun setSearchQuery(query: String) {
        _searchQuery.value = query.trim()
        filterStocks(_searchQuery.value)
    }

    private fun filterStocks(query: String) {
        if (query.isEmpty()) {
            _stocks.value = _allStocks
            return
        }

        val lowerQuery = query.lowercase()
        val filtered = _allStocks.filter { stock ->
            stock.symbol.lowercase().contains(lowerQuery) ||
            stock.name.lowercase().contains(lowerQuery) ||
            stock.industry.lowercase().contains(lowerQuery)
        }
        _stocks.value = filtered
    }

    private fun StockEntity.toTehranSTOCK(): TehranSTOCK {
        return TehranSTOCK(
            time = time,
            symbol = symbol,
            name = name,
            isin = isin,
            id = id,
            industry = industry,
            industryId = industryId,
            totalShares = totalShares,
            baseVolume = baseVolume,
            marketValue = marketValue,
            eps = eps,
            pe = pe,
            minAllowed = minAllowed,
            maxAllowed = maxAllowed,
            minPrice = minPrice,
            maxPrice = maxPrice,
            yesterdayPrice = yesterdayPrice,
            firstPrice = firstPrice,
            lastPrice = lastPrice,
            lastPriceChange = lastPriceChange,
            lastPriceChangePercent = lastPriceChangePercent,
            closePrice = closePrice,
            closePriceChange = closePriceChange,
            closePriceChangePercent = closePriceChangePercent,
            tradeCount = tradeCount,
            tradeVolume = tradeVolume,
            tradeValue = tradeValue,
            buyIndividualCount = buyIndividualCount,
            buyInstitutionalCount = buyInstitutionalCount,
            sellIndividualCount = sellIndividualCount,
            sellInstitutionalCount = sellInstitutionalCount,
            buyIndividualVolume = buyIndividualVolume,
            buyInstitutionalVolume = buyInstitutionalVolume,
            sellIndividualVolume = sellIndividualVolume,
            sellInstitutionalVolume = sellInstitutionalVolume,
            buyRows = parseOrderRows(buyRowsJson),
            sellRows = parseOrderRows(sellRowsJson)
        )
    }

    private fun parseOrderRows(json: String): List<TehranSTOCK.OrderRow> {
        return try {
            val arr = JSONArray(json)
            (0 until arr.length()).map { i ->
                val obj = arr.getJSONObject(i)
                TehranSTOCK.OrderRow(
                    count = obj.optInt("count", 0),
                    volume = obj.optLong("volume", 0),
                    price = obj.optDouble("price", 0.0)
                )
            }
        } catch (_: Exception) {
            emptyList()
        }
    }
}
