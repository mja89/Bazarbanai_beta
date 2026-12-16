package ir.mjahmadi.bazarban.ai.data.cache

import android.content.Context
import ir.mjahmadi.bazarban.ai.data.model.Forex
import org.json.JSONArray
import org.json.JSONObject

object ForexCache {
    private const val PREFS_NAME = "forex_cache_prefs"
    private const val KEY_FOREX = "forex_data"

    private var appContext: Context? = null
    private var memoryCache: List<Forex>? = null

    fun init(context: Context) {
        if (appContext == null) {
            appContext = context.applicationContext
        }
    }

    var lastForexData: List<Forex>?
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

    private fun loadFromDisk(): List<Forex>? {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return null
        val json = prefs.getString(KEY_FOREX, null) ?: return null
        return try {
            val arr = JSONArray(json)
            val list = mutableListOf<Forex>()
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                list.add(
                    Forex(
                        pair = obj.getString("pair"),
                        nameFa = obj.getString("nameFa"),
                        rate = obj.getDouble("rate"),
                        changePercent = obj.getDouble("changePercent"),
                        lastUpdate = obj.optLong("lastUpdate", System.currentTimeMillis())
                    )
                )
            }
            list
        } catch (e: Exception) {
            null
        }
    }

    private fun saveToDisk(items: List<Forex>) {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return
        val arr = JSONArray()
        items.forEach { item ->
            val obj = JSONObject()
            obj.put("pair", item.pair)
            obj.put("nameFa", item.nameFa)
            obj.put("rate", item.rate)
            obj.put("changePercent", item.changePercent)
            obj.put("lastUpdate", item.lastUpdate)
            arr.put(obj)
        }
        prefs.edit().putString(KEY_FOREX, arr.toString()).apply()
    }
}