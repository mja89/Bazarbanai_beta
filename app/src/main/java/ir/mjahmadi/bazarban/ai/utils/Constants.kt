package ir.mjahmadi.bazarban.ai.utils

object Constants {
    
    // سرور یکپارچه (پورت 9000)
    const val BASE_URL = "http://api.example.com:9000"
    
    // Auth
    const val AUTH_OTP_REQUEST_URL = "$BASE_URL/auth/otp/request"
    const val AUTH_OTP_VERIFY_URL = "$BASE_URL/auth/otp/verify"
    const val AUTH_REGISTER_URL = "$BASE_URL/auth/register"
    const val AUTH_LOGIN_URL = "$BASE_URL/auth/login"
    const val AUTH_LOGOUT_URL = "$BASE_URL/auth/logout"
    const val AUTH_ME_URL = "$BASE_URL/auth/me"
    const val AUTH_RECOVERY_REQUEST_URL = "$BASE_URL/auth/recovery/request"
    const val AUTH_RECOVERY_VERIFY_URL = "$BASE_URL/auth/recovery/verify"
    const val AUTH_DEVICE_TRANSFER_URL = "$BASE_URL/auth/device/transfer"
    const val AUTH_PASSWORD_RESET_URL = "$BASE_URL/auth/password/reset"
    const val AUTH_PROFILE_UPDATE_URL = "$BASE_URL/auth/profile/update"

    // VIP Purchase (خرید اشتراک VIP)
    const val VIP_STATUS_URL = "$BASE_URL/vip_status"
    const val VIP_PLANS_URL = "$BASE_URL/vip/plans"
    const val VIP_PURCHASE_REQUEST_URL = "$BASE_URL/vip/purchase/request"
    const val VIP_PURCHASE_REGISTER_URL = "$BASE_URL/vip/purchase/register"
    const val VIP_TRANSFER_REQUEST_URL = "$BASE_URL/vip/transfer/request"

    // Signal Engine
    const val SIGNAL_API_URL = "$BASE_URL/signals"
    const val MARKET_CRYPTO = "crypto"
    const val MARKET_FOREX = "forex"
    const val MARKET_TEHRAN = "tehran"

    // Smart Signal
    const val SMART_SIGNAL_URL = BASE_URL
    
    // Legacy (حذف شده — فقط برای سازگاری)
    const val BASE_URL_CURRENCY = "https://api.exchangerate-api.com/v4/latest/"
    const val BASE_URL_CRYPTO = "https://api.coingecko.com/api/v3/"
    const val INIT_API_URL = BASE_URL
    
    // Cache
    const val CACHE_DURATION_MINUTES = 5
    
    // Signal Filters
    const val RSI_PERIOD = 14
    const val MA_SHORT_PERIOD = 50
    const val MA_LONG_PERIOD = 200
    const val BOLLINGER_PERIOD = 20
    const val BOLLINGER_DEVIATION = 2.0
    
    // Alert Thresholds
    const val PRICE_CHANGE_THRESHOLD = 2.0 // 2%
    const val VOLUME_SPIKE_THRESHOLD = 1.5 // 1.5x average

    // نام نمایشی نمادهای بازار تهران (سرور همین کدها را برمی‌گرداند؛ این نگاشت
    // برای سطرهای قدیمی که با کلید داخلی ذخیره شده‌اند لازم است)
    private val TEHRAN_DISPLAY = mapOf(
        "TEHRAN_PRICE_DOLLAR_RL" to "USD/IRT",
        "TEHRAN_PRICE_TETHER" to "USDT/IRT",
        "TEHRAN_PRICE_AED" to "AED/IRT",
        "TEHRAN_PRICE_EUR" to "EUR/IRT",
        "TEHRAN_PRICE_TRY" to "TRY/IRT",
        "TEHRAN_GERAM18" to "K18/IRT",
        "TEHRAN_SEKEE" to "SEK/IRT",
        "TEHRAN_NIMSEKEE" to "NIMSEK/IRT",
        "TEHRAN_ROBSEKEE" to "ROBSEK/IRT"
    )

    fun displaySymbol(symbol: String): String {
        if (symbol.isEmpty() || !symbol.startsWith("TEHRAN_", ignoreCase = true)) return symbol
        return TEHRAN_DISPLAY[symbol.uppercase()] ?: symbol
    }
}
