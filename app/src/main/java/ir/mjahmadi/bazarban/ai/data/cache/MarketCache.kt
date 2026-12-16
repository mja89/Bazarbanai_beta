package ir.mjahmadi.bazarban.ai.data.cache

import android.content.Context
import ir.mjahmadi.bazarban.ai.data.model.CryptoMarketItem
import ir.mjahmadi.bazarban.ai.data.model.IranMarketItem
import org.json.JSONArray
import org.json.JSONObject

object MarketCache {

    private const val PREFS_NAME = "market_cache_prefs"
    private const val KEY_IRAN_MARKET = "iran_market_data"
    private const val KEY_CRYPTO_MARKET = "crypto_market_data"

    private var appContext: Context? = null
    private var memoryCache: List<IranMarketItem>? = null
    private var memoryCryptoCache: List<CryptoMarketItem>? = null

    fun init(context: Context) {
        if (appContext == null) {
            appContext = context.applicationContext
        }
    }

    var lastIranMarketData: List<IranMarketItem>?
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

    var lastCryptoMarketData: List<CryptoMarketItem>?
        get() {
            if (memoryCryptoCache == null) {
                memoryCryptoCache = loadCryptoFromDisk()
            }
            return memoryCryptoCache
        }
        set(value) {
            memoryCryptoCache = value
            if (value != null) {
                saveCryptoToDisk(value)
            }
        }

    private fun loadFromDisk(): List<IranMarketItem>? {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return null
        val json = prefs.getString(KEY_IRAN_MARKET, null) ?: return null
        return try {
            val arr = JSONArray(json)
            val list = mutableListOf<IranMarketItem>()
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                list.add(
                    IranMarketItem(
                        id = obj.getString("id"),
                        name = obj.getString("name"),
                        icon = obj.getString("icon"),
                        price = obj.getDouble("price"),
                        changePercent = obj.getDouble("changePercent"),
                        updateTime = obj.optString("updateTime", "")
                    )
                )
            }
            list
        } catch (e: Exception) {
            null
        }
    }

    private fun saveToDisk(items: List<IranMarketItem>) {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return
        val arr = JSONArray()
        items.forEach { item ->
            val obj = JSONObject()
            obj.put("id", item.id)
            obj.put("name", item.name)
            obj.put("icon", item.icon)
            obj.put("price", item.price)
            obj.put("changePercent", item.changePercent)
            obj.put("updateTime", item.updateTime)
            arr.put(obj)
        }
        prefs.edit().putString(KEY_IRAN_MARKET, arr.toString()).apply()
    }

    private fun loadCryptoFromDisk(): List<CryptoMarketItem>? {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return null
        val json = prefs.getString(KEY_CRYPTO_MARKET, null) ?: return null
        return try {
            val arr = JSONArray(json)
            val list = mutableListOf<CryptoMarketItem>()
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                list.add(
                    CryptoMarketItem(
                        symbol = obj.getString("symbol"),
                        name = obj.getString("name"),
                        nameEn = obj.optString("nameEn", ""),
                        icon = obj.optString("icon", ""),
                        type = obj.optString("type", "crypto"),
                        priceToman = obj.getDouble("priceToman"),
                        priceUsd = obj.getDouble("priceUsd"),
                        changeToman = obj.getDouble("changeToman"),
                        changeUsd = obj.getDouble("changeUsd"),
                        volumeIrt = obj.optDouble("volumeIrt", 0.0),
                        updatedAt = obj.optString("updatedAt", "")
                    )
                )
            }
            list
        } catch (e: Exception) {
            null
        }
    }

    private fun saveCryptoToDisk(items: List<CryptoMarketItem>) {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return
        val arr = JSONArray()
        items.forEach { item ->
            val obj = JSONObject()
            obj.put("symbol", item.symbol)
            obj.put("name", item.name)
            obj.put("nameEn", item.nameEn)
            obj.put("icon", item.icon)
            obj.put("type", item.type)
            obj.put("priceToman", item.priceToman)
            obj.put("priceUsd", item.priceUsd)
            obj.put("changeToman", item.changeToman)
            obj.put("changeUsd", item.changeUsd)
            obj.put("volumeIrt", item.volumeIrt)
            obj.put("updatedAt", item.updatedAt)
            arr.put(obj)
        }
        prefs.edit().putString(KEY_CRYPTO_MARKET, arr.toString()).apply()
    }
}
