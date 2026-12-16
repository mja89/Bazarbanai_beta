package ir.mjahmadi.bazarban.ai.data.cache

import android.content.Context
import ir.mjahmadi.bazarban.ai.data.model.TehranSTOCK
import org.json.JSONArray
import org.json.JSONObject

object StockCache {

    private const val PREFS_NAME = "stock_cache_prefs"
    private const val KEY_STOCKS = "stock_data"

    private var appContext: Context? = null
    private var memoryCache: List<TehranSTOCK>? = null
    var hasFetchedThisSession: Boolean = false

    fun init(context: Context) {
        if (appContext == null) {
            appContext = context.applicationContext
        }
    }

    var lastStockData: List<TehranSTOCK>?
        get() {
            if (memoryCache == null) {
                memoryCache = loadFromDisk()
            }
            return memoryCache
        }
        set(value) {
            memoryCache = value
            if (value != null) {
                saveToDisk(value)
            }
        }

    private fun loadFromDisk(): List<TehranSTOCK>? {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return null
        val json = prefs.getString(KEY_STOCKS, null) ?: return null
        return try {
            val arr = JSONArray(json)
            val list = mutableListOf<TehranSTOCK>()
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                // برای سادگی، فقط فیلدهای اصلی را ذخیره می‌کنیم
                // در نسخه کامل، باید همه فیلدها را ذخیره کنی
                list.add(
                    TehranSTOCK(
                        time = obj.getString("time"),
                        symbol = obj.getString("symbol"),
                        name = obj.getString("name"),
                        isin = obj.getString("isin"),
                        id = obj.getLong("id"),
                        industry = obj.getString("industry"),
                        industryId = obj.getInt("industryId"),
                        totalShares = obj.getLong("totalShares"),
                        baseVolume = obj.getLong("baseVolume"),
                        marketValue = obj.getLong("marketValue"),
                        eps = obj.getDouble("eps"),
                        pe = obj.getDouble("pe"),
                        minAllowed = obj.getInt("minAllowed"),
                        maxAllowed = obj.getInt("maxAllowed"),
                        minPrice = obj.getDouble("minPrice"),
                        maxPrice = obj.getDouble("maxPrice"),
                        yesterdayPrice = obj.getDouble("yesterdayPrice"),
                        firstPrice = obj.getDouble("firstPrice"),
                        lastPrice = obj.getDouble("lastPrice"),
                        lastPriceChange = obj.getDouble("lastPriceChange"),
                        lastPriceChangePercent = obj.getDouble("lastPriceChangePercent"),
                        closePrice = obj.getDouble("closePrice"),
                        closePriceChange = obj.getDouble("closePriceChange"),
                        closePriceChangePercent = obj.getDouble("closePriceChangePercent"),
                        tradeCount = obj.getInt("tradeCount"),
                        tradeVolume = obj.getLong("tradeVolume"),
                        tradeValue = obj.getLong("tradeValue"),
                        buyIndividualCount = obj.getInt("buyIndividualCount"),
                        buyInstitutionalCount = obj.getInt("buyInstitutionalCount"),
                        sellIndividualCount = obj.getInt("sellIndividualCount"),
                        sellInstitutionalCount = obj.getInt("sellInstitutionalCount"),
                        buyIndividualVolume = obj.getLong("buyIndividualVolume"),
                        buyInstitutionalVolume = obj.getLong("buyInstitutionalVolume"),
                        sellIndividualVolume = obj.getLong("sellIndividualVolume"),
                        sellInstitutionalVolume = obj.getLong("sellInstitutionalVolume"),
                        buyRows = emptyList(),
                        sellRows = emptyList()
                    )
                )
            }
            list
        } catch (e: Exception) {
            null
        }
    }

    private fun saveToDisk(items: List<TehranSTOCK>) {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return
        val arr = JSONArray()
        items.forEach { item ->
            val obj = JSONObject()
            obj.put("time", item.time)
            obj.put("symbol", item.symbol)
            obj.put("name", item.name)
            obj.put("isin", item.isin)
            obj.put("id", item.id)
            obj.put("industry", item.industry)
            obj.put("industryId", item.industryId)
            obj.put("totalShares", item.totalShares)
            obj.put("baseVolume", item.baseVolume)
            obj.put("marketValue", item.marketValue)
            obj.put("eps", item.eps)
            obj.put("pe", item.pe)
            obj.put("minAllowed", item.minAllowed)
            obj.put("maxAllowed", item.maxAllowed)
            obj.put("minPrice", item.minPrice)
            obj.put("maxPrice", item.maxPrice)
            obj.put("yesterdayPrice", item.yesterdayPrice)
            obj.put("firstPrice", item.firstPrice)
            obj.put("lastPrice", item.lastPrice)
            obj.put("lastPriceChange", item.lastPriceChange)
            obj.put("lastPriceChangePercent", item.lastPriceChangePercent)
            obj.put("closePrice", item.closePrice)
            obj.put("closePriceChange", item.closePriceChange)
            obj.put("closePriceChangePercent", item.closePriceChangePercent)
            obj.put("tradeCount", item.tradeCount)
            obj.put("tradeVolume", item.tradeVolume)
            obj.put("tradeValue", item.tradeValue)
            obj.put("buyIndividualCount", item.buyIndividualCount)
            obj.put("buyInstitutionalCount", item.buyInstitutionalCount)
            obj.put("sellIndividualCount", item.sellIndividualCount)
            obj.put("sellInstitutionalCount", item.sellInstitutionalCount)
            obj.put("buyIndividualVolume", item.buyIndividualVolume)
            obj.put("buyInstitutionalVolume", item.buyInstitutionalVolume)
            obj.put("sellIndividualVolume", item.sellIndividualVolume)
            obj.put("sellInstitutionalVolume", item.sellInstitutionalVolume)
            arr.put(obj)
        }
        prefs.edit().putString(KEY_STOCKS, arr.toString()).apply()
    }
}