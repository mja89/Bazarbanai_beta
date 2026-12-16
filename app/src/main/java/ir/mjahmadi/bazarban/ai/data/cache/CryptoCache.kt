package ir.mjahmadi.bazarban.ai.data.cache

import android.content.Context
import ir.mjahmadi.bazarban.ai.data.model.Crypto
import org.json.JSONArray
import org.json.JSONObject

object CryptoCache {

    private const val PREFS_NAME = "crypto_cache_prefs"
    private const val KEY_CRYPTO = "crypto_data"

    private var appContext: Context? = null
    private var memoryCache: List<Crypto>? = null

    fun init(context: Context) {
        if (appContext == null) {
            appContext = context.applicationContext
        }
    }

    var lastCryptoData: List<Crypto>?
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

    private fun loadFromDisk(): List<Crypto>? {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return null
        val json = prefs.getString(KEY_CRYPTO, null) ?: return null
        return try {
            val arr = JSONArray(json)
            val list = mutableListOf<Crypto>()
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                list.add(
                    Crypto(
                        id = obj.getString("id"),
                        symbol = obj.getString("symbol"),
                        name = obj.getString("name"),
                        nameFa = obj.getString("nameFa"),
                        price = obj.getDouble("price"),
                        changePercent24h = obj.getDouble("changePercent24h"),
                        marketCap = obj.optDouble("marketCap", 0.0),
                        volume24h = obj.optDouble("volume24h", 0.0),
                        lastUpdate = obj.optLong("lastUpdate", System.currentTimeMillis())
                    )
                )
            }
            list
        } catch (e: Exception) {
            null
        }
    }

    private fun saveToDisk(items: List<Crypto>) {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return
        val arr = JSONArray()
        items.forEach { item ->
            val obj = JSONObject()
            obj.put("id", item.id)
            obj.put("symbol", item.symbol)
            obj.put("name", item.name)
            obj.put("nameFa", item.nameFa)
            obj.put("price", item.price)
            obj.put("changePercent24h", item.changePercent24h)
            obj.put("marketCap", item.marketCap)
            obj.put("volume24h", item.volume24h)
            obj.put("lastUpdate", item.lastUpdate)
            arr.put(obj)
        }
        prefs.edit().putString(KEY_CRYPTO, arr.toString()).apply()
    }
}