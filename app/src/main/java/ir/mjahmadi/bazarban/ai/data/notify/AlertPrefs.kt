package ir.mjahmadi.bazarban.ai.data.notify

import android.content.Context
import android.content.SharedPreferences

class AlertPrefs(context: Context) {

    private val prefs: SharedPreferences =
        context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    var masterEnabled: Boolean
        get() = prefs.getBoolean(KEY_MASTER, true)
        set(v) = prefs.edit().putBoolean(KEY_MASTER, v).apply()

    var newSignalCrypto: Boolean
        get() = prefs.getBoolean(KEY_NEW_CRYPTO, true)
        set(v) = prefs.edit().putBoolean(KEY_NEW_CRYPTO, v).apply()

    var newSignalForex: Boolean
        get() = prefs.getBoolean(KEY_NEW_FOREX, true)
        set(v) = prefs.edit().putBoolean(KEY_NEW_FOREX, v).apply()

    var newSignalTehran: Boolean
        get() = prefs.getBoolean(KEY_NEW_TEHRAN, true)
        set(v) = prefs.edit().putBoolean(KEY_NEW_TEHRAN, v).apply()

    var nearEntry: Boolean
        get() = prefs.getBoolean(KEY_NEAR_ENTRY, true)
        set(v) = prefs.edit().putBoolean(KEY_NEAR_ENTRY, v).apply()

    var tpSl: Boolean
        get() = prefs.getBoolean(KEY_TP_SL, true)
        set(v) = prefs.edit().putBoolean(KEY_TP_SL, v).apply()

    var vipExpiry: Boolean
        get() = prefs.getBoolean(KEY_VIP_EXPIRY, true)
        set(v) = prefs.edit().putBoolean(KEY_VIP_EXPIRY, v).apply()

    fun newSignalEnabled(market: String): Boolean = when (market) {
        "crypto" -> newSignalCrypto
        "forex" -> newSignalForex
        "tehran" -> newSignalTehran
        else -> true
    }

    fun hasSnapshot(): Boolean = prefs.getBoolean(KEY_SNAPSHOT_READY, false)

    fun markSnapshotReady() {
        prefs.edit().putBoolean(KEY_SNAPSHOT_READY, true).apply()
    }

    fun getSeenIds(market: String): Set<String> =
        prefs.getStringSet(KEY_SEEN_PREFIX + market, emptySet()) ?: emptySet()

    fun setSeenIds(market: String, ids: Set<String>) {
        prefs.edit().putStringSet(KEY_SEEN_PREFIX + market, ids.toList().takeLast(MAX_SEEN).toSet()).apply()
    }

    fun getStatusMap(market: String): Map<String, String> =
        prefs.getStringSet(KEY_STATUS_PREFIX + market, emptySet())
            ?.mapNotNull {
                val i = it.indexOf('=')
                if (i > 0) it.substring(0, i) to it.substring(i + 1) else null
            }?.toMap() ?: emptyMap()

    fun setStatusMap(market: String, map: Map<String, String>) {
        val entries = map.entries.toList()
        val capped = if (entries.size > MAX_SEEN) entries.takeLast(MAX_SEEN) else entries
        prefs.edit().putStringSet(
            KEY_STATUS_PREFIX + market,
            capped.map { "${it.key}=${it.value}" }.toSet()
        ).apply()
    }

    fun isNearFired(signalId: String): Boolean =
        prefs.getStringSet(KEY_NEAR_FIRED, emptySet())?.contains(signalId) == true

    fun markNearFired(signalId: String) {
        val cur = prefs.getStringSet(KEY_NEAR_FIRED, emptySet()) ?: emptySet()
        prefs.edit().putStringSet(KEY_NEAR_FIRED, (cur + signalId).toList().takeLast(MAX_SEEN).toSet()).apply()
    }

    fun pruneNearFired(validIds: Set<String>) {
        val cur = prefs.getStringSet(KEY_NEAR_FIRED, emptySet()) ?: emptySet()
        prefs.edit().putStringSet(KEY_NEAR_FIRED, cur.intersect(validIds)).apply()
    }

    fun isVipWarned(days: Int): Boolean =
        prefs.getStringSet(KEY_VIP_WARNED, emptySet())?.contains(days.toString()) == true

    fun markVipWarned(days: Int) {
        val cur = prefs.getStringSet(KEY_VIP_WARNED, emptySet()) ?: emptySet()
        prefs.edit().putStringSet(KEY_VIP_WARNED, cur + days.toString()).apply()
    }

    fun getLastVipExpiresAt(): Long = prefs.getLong(KEY_LAST_VIP_EXP, 0L)

    fun setLastVipExpiresAt(v: Long) {
        prefs.edit().putLong(KEY_LAST_VIP_EXP, v).apply()
    }

    fun clearVipWarned() {
        prefs.edit().remove(KEY_VIP_WARNED).apply()
    }

    fun nextNotifId(): Int {
        val v = prefs.getInt(KEY_NOTIF_SEQ, 1)
        prefs.edit().putInt(KEY_NOTIF_SEQ, if (v >= 900_000) 1 else v + 1).apply()
        return v
    }

    companion object {
        private const val PREFS_NAME = "bazarban_alerts"
        private const val KEY_MASTER = "master"
        private const val KEY_NEW_CRYPTO = "new_crypto"
        private const val KEY_NEW_FOREX = "new_forex"
        private const val KEY_NEW_TEHRAN = "new_tehran"
        private const val KEY_NEAR_ENTRY = "near_entry"
        private const val KEY_TP_SL = "tp_sl"
        private const val KEY_VIP_EXPIRY = "vip_expiry"
        private const val KEY_SNAPSHOT_READY = "snapshot_ready"
        private const val KEY_SEEN_PREFIX = "seen_"
        private const val KEY_STATUS_PREFIX = "status_"
        private const val KEY_NEAR_FIRED = "near_fired"
        private const val KEY_VIP_WARNED = "vip_warned"
        private const val KEY_LAST_VIP_EXP = "last_vip_exp"
        private const val KEY_NOTIF_SEQ = "notif_seq"
        private const val MAX_SEEN = 200
    }
}
