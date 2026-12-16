package ir.mjahmadi.bazarban.ai.vip

import android.content.Context
import android.content.SharedPreferences
import ir.mjahmadi.bazarban.ai.data.api.AuthUser

class AuthManager(context: Context) {

    private val appContext = context.applicationContext
    private val prefs: SharedPreferences =
        appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun save(user: AuthUser) {
        prefs.edit()
            .putBoolean(KEY_REGISTERED, user.registered)
            .putString(KEY_PHONE, user.phone)
            .putString(KEY_FULL_NAME, user.fullName)
            .putString(KEY_EMAIL, user.email)
            .putBoolean(KEY_SUBSCRIBED, user.subscribed)
            .putString(KEY_SUBSCRIPTION_TYPE, user.subscriptionType)
            .putLong(KEY_EXPIRES_AT, user.expiresAt ?: 0L)
            .putString(KEY_RECOVERY_CODE, user.recoveryCode)
            .apply()
    }

    fun markLoggedIn() {
        prefs.edit().putBoolean(KEY_LOGGED_IN, true).apply()
    }

    fun isLoggedIn(): Boolean = prefs.getBoolean(KEY_LOGGED_IN, false)

    fun isRegistered(): Boolean = prefs.getBoolean(KEY_REGISTERED, false)

    fun phone(): String = prefs.getString(KEY_PHONE, "") ?: ""

    fun fullName(): String = prefs.getString(KEY_FULL_NAME, "") ?: ""

    fun email(): String = prefs.getString(KEY_EMAIL, "") ?: ""

    fun subscribed(): Boolean = prefs.getBoolean(KEY_SUBSCRIBED, false)

    fun expiresAt(): Long = prefs.getLong(KEY_EXPIRES_AT, 0L)

    fun recoveryCode(): String = prefs.getString(KEY_RECOVERY_CODE, "") ?: ""

    fun clear() {
        prefs.edit().clear().apply()
    }

    companion object {
        private const val PREFS_NAME = "bazarban_auth"
        private const val KEY_LOGGED_IN = "logged_in"
        private const val KEY_REGISTERED = "registered"
        private const val KEY_PHONE = "phone"
        private const val KEY_FULL_NAME = "full_name"
        private const val KEY_EMAIL = "email"
        private const val KEY_SUBSCRIBED = "subscribed"
        private const val KEY_SUBSCRIPTION_TYPE = "subscription_type"
        private const val KEY_EXPIRES_AT = "expires_at"
        private const val KEY_RECOVERY_CODE = "recovery_code"
    }
}
