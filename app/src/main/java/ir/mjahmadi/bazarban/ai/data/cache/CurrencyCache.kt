package ir.mjahmadi.bazarban.ai.data.cache

import android.content.Context
import ir.mjahmadi.bazarban.ai.data.model.Currency
import org.json.JSONArray
import org.json.JSONObject

object CurrencyCache {

    private const val PREFS_NAME = "currency_cache_prefs"
    private const val KEY_CURRENCIES = "currency_data"

    private var appContext: Context? = null
    private var memoryCache: List<Currency>? = null

    var hasFetchedThisSession: Boolean = false

    fun init(context: Context) {
        if (appContext == null) {
            appContext = context.applicationContext
        }
    }

    var lastCurrencyData: List<Currency>?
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

    private fun loadFromDisk(): List<Currency>? {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return null
        val json = prefs.getString(KEY_CURRENCIES, null) ?: return null
        return try {
            val arr = JSONArray(json)
            val list = mutableListOf<Currency>()
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                list.add(
                    Currency(
                        code = obj.getString("code"),
                        nameFa = obj.getString("nameFa"),
                        rate = obj.getDouble("rate"),
                        changePercent = obj.optDouble("changePercent", 0.0),
                        lastUpdate = obj.optLong("lastUpdate", System.currentTimeMillis())
                    )
                )
            }
            list
        } catch (e: Exception) {
            null
        }
    }

    private fun saveToDisk(items: List<Currency>) {
        val prefs = appContext?.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) ?: return
        val arr = JSONArray()
        items.forEach { item ->
            val obj = JSONObject()
            obj.put("code", item.code)
            obj.put("nameFa", item.nameFa)
            obj.put("rate", item.rate)
            obj.put("changePercent", item.changePercent)
            obj.put("lastUpdate", item.lastUpdate)
            arr.put(obj)
        }
        prefs.edit().putString(KEY_CURRENCIES, arr.toString()).apply()
    }
}