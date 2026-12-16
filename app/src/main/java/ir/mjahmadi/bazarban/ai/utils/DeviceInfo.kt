package ir.mjahmadi.bazarban.ai.utils

import android.content.Context
import android.os.Build
import android.provider.Settings
import java.security.MessageDigest

/**
 * ساخت شناسه‌ی یکتای دستگاه برای بستن کد فعال‌سازی VIP به دستگاه.
 *
 * پایه: ANDROID_ID که برای هر دستگاه ثابت است و با حذف/نصب دوباره‌ی اپ
 * تغییر نمی‌کند (فقط با فکتوری‌رست عوض می‌شود).
 *
 * برای حفظ حریم خصوصی، فقط هش SHA-256 (شناسه + سازنده + مدل) به سرور
 * فرستاده می‌شود و هیچ شناسه‌ی واقعی‌ای روی سرور ذخیره نمی‌شود.
 */
object DeviceInfo {

    fun getDeviceId(context: Context): String {
        val androidId = Settings.Secure.getString(
            context.contentResolver,
            Settings.Secure.ANDROID_ID
        ) ?: "unknown"
        val raw = "$androidId|${Build.MANUFACTURER}|${Build.MODEL}"
        return MessageDigest.getInstance("SHA-256")
            .digest(raw.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
    }
}
