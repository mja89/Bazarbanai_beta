package ir.mjahmadi.bazarban.ai.vip

import android.content.Context
import android.content.SharedPreferences

/**
 * مدیریت وضعیت VIP
 *
 * قوانین:
 *  1) فعال‌سازی بعد از تأیید کد روی سرور صورت می‌گیرد و همراه با زمان پایان
 *     اشتراک (expires_at) در SharedPreferences ذخیره می‌شود.
 *  2) جلوگیری از سوءاستفاده فقط روی سرور انجام می‌شود: هر کد به اولین دستگاهی که
 *     از آن استفاده کرده بسته می‌شود؛ دستگاه دیگر نمی‌تواند همان کد را استفاده کند.
 *     نصب دوباره روی همان دستگاه (حذف و نصب مجدد اپ) با همان کد دوباره فعال می‌شود.
 *  3) زمان توسط سرور تعیین می‌شود (ضد عقب کشیدن ساعت گوشی): متد syncFromServer
 *     وضعیت و زمان پایان را از سرور دریافت و ذخیره می‌کند.
 */
class VipManager(context: Context) {

    private val appContext = context.applicationContext
    private val prefs: SharedPreferences =
        appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    /**
     * آیا کاربر VIP است؟
     * فقط اگر قبلاً فعال‌سازی شده باشد و اشتراک منقضی نشده باشد.
     */
    fun isVip(): Boolean {
        if (!prefs.getBoolean(KEY_IS_VIP, false)) return false
        val expiresAt = getExpiresAt()
        return expiresAt == UNLIMITED || expiresAt > System.currentTimeMillis()
    }

    /** آیا کاربر دکمه‌ی خروج را زده است؟
     * تا وقتی خروج فعال باشد، سینک خودکار نباید دوباره VIP را برگرداند؛ فقط
     * «بررسی اشتراک» یا خرید/تأیید جدید می‌تواند خروج را بردارد.
     */
    fun isLoggedOut(): Boolean = prefs.getBoolean(KEY_LOGGED_OUT, false)

    /** سینک وضعیت از سرور — ضد عقب کشیدن ساعت گوشی.
     * اگر سرور بگوید VIP نیست (مثلاً اشتراک تمام شده)، محلی هم غیرفعال می‌شود.
     * اگر کاربر خروج زده باشد، سینک اجازه‌ی بازفعال‌سازی خودکار ندارد.
     */
    fun syncFromServer(vip: Boolean, expiresAt: Long?) {
        if (!vip) {
            deactivateVip()
            return
        }
        if (isLoggedOut()) return
        prefs.edit()
            .putBoolean(KEY_IS_VIP, true)
            .putLong(KEY_EXPIRES_AT, expiresAt ?: UNLIMITED)
            .apply()
    }

    /** فعال‌سازی صریح از سرور (بررسی اشتراک یا تأیید خرید): خروج را برمی‌دارد */
    fun activateFromServer(vip: Boolean, expiresAt: Long?) {
        if (!vip) {
            deactivateVip()
            return
        }
        prefs.edit()
            .putBoolean(KEY_LOGGED_OUT, false)
            .putBoolean(KEY_IS_VIP, true)
            .putLong(KEY_EXPIRES_AT, expiresAt ?: UNLIMITED)
            .apply()
    }

    /** زمان پایان اشتراک (میلی‌ثانیه epoch)؛ UNLIMITED یعنی اشتراک دائمی */
    fun getExpiresAt(): Long = prefs.getLong(KEY_EXPIRES_AT, UNLIMITED)

    /** روزهای باقی‌مانده؛ -1 یعنی اشتراک دائمی/نامحدود */
    fun daysLeft(): Long {
        val expiresAt = getExpiresAt()
        if (expiresAt == UNLIMITED) return -1
        return maxOf(0L, (expiresAt - System.currentTimeMillis() + DAY_MS - 1) / DAY_MS)
    }

    /** متن وضعیت اشتراک فعال — دقیقاً یکسان در داشبورد و صفحه سیگنال */
    fun vipStatusText(): String {
        val days = daysLeft()
        return if (days < 0) {
            "اشتراک VIP فعال است"
        } else {
            "اشتراک VIP فعال - $days روز باقی مانده"
        }
    }

    /** آیا اشتراک منقضی شده است؟ */
    fun isExpired(): Boolean {
        val expiresAt = getExpiresAt()
        return expiresAt != UNLIMITED && expiresAt <= System.currentTimeMillis()
    }

    fun deactivateVip() {
        prefs.edit().putBoolean(KEY_IS_VIP, false).apply()
    }

    /** آیا قبلاً اشتراکی (حتی منقضی‌شده) ثبت شده است؟ برای نمایش دکمه خروج */
    fun hasSubscription(): Boolean = prefs.contains(KEY_EXPIRES_AT)

    /** خروج کامل: پاک کردن وضعیت محلی تا کاربر بتواند دوباره فعال‌سازی کند.
     * حالت «خروج» ثبت می‌شود تا سینک خودکار دوباره VIP را برنگرداند.
     */
    fun clearLogout() {
        prefs.edit().putBoolean(KEY_LOGGED_OUT, false).apply()
    }

    fun logout() {
        prefs.edit()
            .putBoolean(KEY_IS_VIP, false)
            .putBoolean(KEY_LOGGED_OUT, true)
            .remove(KEY_EXPIRES_AT)
            .remove(KEY_NAME)
            .remove(KEY_PHONE)
            .remove(KEY_RECOVERY)
            .apply()
    }

    /** ذخیره مشخصات اشتراک (نام/تلفن/کد بازیابی) — بعد از تأیید یا بررسی اشتراک */
    fun saveSubscriptionInfo(name: String, phone: String, recoveryCode: String) {
        prefs.edit()
            .putString(KEY_NAME, name)
            .putString(KEY_PHONE, phone)
            .putString(KEY_RECOVERY, recoveryCode)
            .apply()
    }

    fun getSubscriptionName(): String = prefs.getString(KEY_NAME, "") ?: ""
    fun getSubscriptionPhone(): String = prefs.getString(KEY_PHONE, "") ?: ""
    fun getRecoveryCode(): String = prefs.getString(KEY_RECOVERY, "") ?: ""

    companion object {
        private const val PREFS_NAME = "bazarban_vip"
        private const val KEY_IS_VIP = "is_vip"
        private const val KEY_EXPIRES_AT = "expires_at"
        private const val KEY_NAME = "sub_name"
        private const val KEY_PHONE = "sub_phone"
        private const val KEY_RECOVERY = "sub_recovery"
        private const val KEY_LOGGED_OUT = "logged_out"

        /** مقدار نامحدود — اشتراک‌های دائمی/قدیمی (بدون تاریخ پایان) */
        const val UNLIMITED = -1L
        private const val DAY_MS = 86_400_000L
    }
}
