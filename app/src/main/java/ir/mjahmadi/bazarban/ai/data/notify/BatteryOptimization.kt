package ir.mjahmadi.bazarban.ai.data.notify

import android.app.Activity
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings

/**
 * باز کردن صفحه بهینه‌سازی باتری / شارژ مصرفی برای اپ فعلی.
 * بر اساس سازنده گوشی مسیر اختصاصی می‌زند و در صورت نبودن intent امن،
 * به صفحه عمومی تنظیمات اپ می‌رود.
 */
object BatteryOptimization {

    /**
     * آیا اپ از بهینه‌سازی باتری مستثنی شده است؟
     */
    fun isIgnoringOptimizations(context: Context): Boolean {
        return try {
            val pm = context.getSystemService(Context.POWER_SERVICE) as android.os.PowerManager
            pm.isIgnoringBatteryOptimizations(context.packageName)
        } catch (_: Exception) {
            true
        }
    }

    /**
     * باز کردن صفحه مربوطه. برمی‌گرداند که آیا موفق بود یا خیر.
     */
    fun requestIgnoreOptimizations(activity: Activity): Boolean {
        // ۱. ابتدا intent استاندارد اندروید (API ۲۳+)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            try {
                val intent = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).apply {
                    data = Uri.parse("package:${activity.packageName}")
                }
                activity.startActivity(intent)
                return true
            } catch (_: Exception) {
            }
        }

        // ۲. مسیرهای اختصاصی سازنده‌ها
        val manufacturer = Build.MANUFACTURER?.lowercase() ?: ""
        val brandIntent = when {
            manufacturer.contains("xiaomi") || manufacturer.contains("redmi") -> xiaomiIntent(activity)
            manufacturer.contains("huawei") || manufacturer.contains("honor") -> huaweiIntent(activity)
            manufacturer.contains("samsung") -> samsungIntent(activity)
            manufacturer.contains("oppo") || manufacturer.contains("realme") || manufacturer.contains("oneplus") -> oppoIntent(activity)
            manufacturer.contains("vivo") -> vivoIntent(activity)
            manufacturer.contains("meizu") -> meizuIntent(activity)
            manufacturer.contains("letv") -> letvIntent(activity)
            manufacturer.contains("asus") -> asusIntent(activity)
            else -> null
        }
        if (brandIntent != null) {
            try {
                intentResolveAndStart(activity, brandIntent)
                return true
            } catch (_: Exception) {
            }
        }

        // ۳. fallback: صفحه عمومی تنظیمات اپ
        return try {
            activity.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                data = Uri.parse("package:${activity.packageName}")
            })
            true
        } catch (_: Exception) {
            false
        }
    }

    private fun intentResolveAndStart(context: Context, intent: Intent) {
        if (intent.resolveActivity(context.packageManager) != null) {
            context.startActivity(intent)
        } else {
            // لاUNCHER activities sometimes need explicit component
            if (intent.component != null) {
                try {
                    context.packageManager.getActivityInfo(intent.component!!, 0)
                    context.startActivity(intent)
                } catch (_: Exception) {
                    throw java.lang.Exception("not found")
                }
            } else {
                throw java.lang.Exception("not found")
            }
        }
    }

    private fun xiaomiIntent(context: Context): Intent? {
        // MIUI: Security → Battery → app battery saver
        for (pkg in listOf(
            "com.miui.securitycenter",
            "com.miui.powerkeeper"
        )) {
            for (cls in listOf(
                "$pkg/com.miui.permcenter.autostart.AutoStartManagementActivity",
                "$pkg/com.miui.powerkeeper.ui.HiddenAppsConfigActivity",
                "$pkg/com.miui.powerkeeper.ui.HiddenAppsContainerManagementActivity"
            )) {
                val intent = Intent().apply {
                    component = ComponentName.unflattenFromString(cls)
                    putExtra("package_name", context.packageName)
                    putExtra("package_label", "بازاربان")
                }
                if (intent.resolveActivity(context.packageManager) != null) return intent
            }
        }
        return null
    }

    private fun huaweiIntent(context: Context): Intent? {
        for (pkg in listOf("com.huawei.systemmanager", "com.huawei.systemmanageroptimize")) {
            for (cls in listOf(
                "$pkg/.optimize.process.ProtectActivity",
                "$pkg/.appmanager.ThirdAppPermManagerActivity",
                "$pkg/.power.ui.HwPowerManagerActivity"
            )) {
                val intent = Intent().apply {
                    component = ComponentName.unflattenFromString(cls)
                }
                if (intent.resolveActivity(context.packageManager) != null) return intent
            }
        }
        return null
    }

    private fun samsungIntent(context: Context): Intent? {
        val intent = Intent().apply {
            component = ComponentName.unflattenFromString(
                "com.samsung.android.lool/com.android.settings.smartslice.SmartSliceProvider"
            )
        }
        return if (intent.resolveActivity(context.packageManager) != null) intent else null
    }

    private fun oppoIntent(context: Context): Intent? {
        for (pkg in listOf("com.coloros.safecenter", "com.coloros.oppoguardelf", "com.oppo.safe")) {
            for (cls in listOf(
                "$pkg/.permission.startup.StartupAppListActivity",
                "$pkg/.permission.safe.PermissionSafeActivity",
                "$pkg/com.coloros.permissionmanager.permission.PermissionActivity"
            )) {
                val intent = Intent().apply {
                    component = ComponentName.unflattenFromString(cls)
                }
                if (intent.resolveActivity(context.packageManager) != null) return intent
            }
        }
        return null
    }

    private fun vivoIntent(context: Context): Intent? {
        for (pkg in listOf("com.vivo.permissionmanager", "com.iqoo.secure")) {
            for (cls in listOf(
                "$pkg/.activity.BgStartUpManagerActivity",
                "$pkg/.activity.PermissionsActivity"
            )) {
                val intent = Intent().apply {
                    component = ComponentName.unflattenFromString(cls)
                }
                if (intent.resolveActivity(context.packageManager) != null) return intent
            }
        }
        return null
    }

    private fun meizuIntent(context: Context): Intent? {
        val intent = Intent().apply {
            component = ComponentName.unflattenFromString(
                "com.meizu.safe/.permission.SmartBGActivity"
            )
            putExtra("package_name", context.packageName)
        }
        return if (intent.resolveActivity(context.packageManager) != null) intent else null
    }

    private fun letvIntent(context: Context): Intent? {
        val intent = Intent().apply {
            component = ComponentName.unflattenFromString(
                "com.letv.android.letvsafe/.Activity_AutoBootManage"
            )
        }
        return if (intent.resolveActivity(context.packageManager) != null) intent else null
    }

    private fun asusIntent(context: Context): Intent? {
        val intent = Intent().apply {
            component = ComponentName.unflattenFromString(
                "com.asus.mobilemanager/.MainActivity"
            )
            putExtra("showFragment", "com.asus.mobilemanager.autostart.AutoStartActivity")
        }
        return if (intent.resolveActivity(context.packageManager) != null) intent else null
    }

    /**
     * باز کردن صفحه تنظیمات اعلان‌های اپ (دسترسی POST_NOTIFICATIONS).
     */
    fun openNotificationSettings(context: Context): Boolean {
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).apply {
                    putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                }
                context.startActivity(intent)
            } else {
                val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                    data = Uri.parse("package:${context.packageName}")
                }
                context.startActivity(intent)
            }
            true
        } catch (_: Exception) {
            false
        }
    }

    /**
     * آیا دسترسی نوتیفیکیشن داده شده است؟
     */
    fun hasNotificationPermission(context: Context): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            context.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) ==
                android.content.pm.PackageManager.PERMISSION_GRANTED
        } else {
            androidx.core.app.NotificationManagerCompat.from(context).areNotificationsEnabled()
        }
    }
}
