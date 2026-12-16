package ir.mjahmadi.bazarban.ai.utils

import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale
import java.util.SimpleTimeZone
import java.util.TimeZone

object PersianDateUtils {

    /**
     * منطقهٔ زمانی تهران با آفست **ثابت** ۳:۳۰.
     *
     * چرا `TimeZone.getTimeZone("Asia/Tehran")` نه؟ چون بعضی نسخه‌های tzdata
     * اندروید هنوز قوانین ساعت تابستانی پیش از ۱۴۰۱ ایران را دارند و در آن
     * تابستان ۳:۳۰ را ۴:۳۰ نشان می‌دهند (یعنی ۱ ساعت اختلاف). ایران از
     * ۱۴۰۱ ساعت تابستانی ندارد، پس آفست ثابت تنها جواب درست است. همچنین
     * هر زمان بازار باید مستقل از منطقهٔ زمانی دستگاه باشد.
     */
    val TEHRAN: TimeZone = SimpleTimeZone(3 * 3600 * 1000 + 30 * 60 * 1000, "Asia/Tehran")

    /** قالب تاریخِ پیش‌ساخته با منطقهٔ زمانی تهران (نه منطقهٔ زمانی دستگاه). */
    fun tehranFormat(pattern: String): SimpleDateFormat =
        SimpleDateFormat(pattern, Locale.US).apply { timeZone = TEHRAN }

    /** میلی‌ثانیه → رشتهٔ زمان تهران با الگوی دلخواه. */
    fun tehranStamp(epochMillis: Long, pattern: String): String =
        tehranFormat(pattern).format(java.util.Date(epochMillis))

    private val monthNames = arrayOf(
        "", "فروردین", "اردیبهشت", "خرداد", "تیر",
        "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"
    )

    fun gregorianToJalali(gy: Int, gm: Int, gd: Int): Triple<Int, Int, Int> {
        val g_d_m = intArrayOf(0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
        val gy2 = if (gm > 2) gy + 1 else gy
        var days = 355666 + (365 * gy) + ((gy2 + 3) / 4) - ((gy2 + 99) / 100) +
                ((gy2 + 399) / 400) + gd + g_d_m[gm - 1]

        var jy = -1595 + 33 * (days / 12053)
        days %= 12053
        jy += 4 * (days / 1461)
        days %= 1461
        if (days > 365) {
            jy += (days - 1) / 365
            days = (days - 1) % 365
        }

        val jm: Int
        val jd: Int
        if (days < 186) {
            jm = 1 + days / 31
            jd = 1 + days % 31
        } else {
            jm = 7 + (days - 186) / 30
            jd = 1 + (days - 186) % 30
        }

        return Triple(jy, jm, jd)
    }

    fun toPersianDigits(num: Int): String {
        val persianDigits = charArrayOf('۰', '۱', '۲', '۳', '۴', '۵', '۶', '۷', '۸', '۹')
        return num.toString().map { persianDigits[it - '0'] }.joinToString("")
    }

    fun toPersianDigits(num: String): String {
        val persianDigits = charArrayOf('۰', '۱', '۲', '۳', '۴', '۵', '۶', '۷', '۸', '۹')
        return num.map { if (it in '0'..'9') persianDigits[it - '0'] else it }.joinToString("")
    }

    /** فرمت فشرده تاریخ شمسی + زمان تهران: 1405/06/18-05:35 (ارقام فارسی) */
    fun formatCompactJalali(epochMillis: Long): String? {
        return try {
            val cal = Calendar.getInstance(TEHRAN)
            cal.timeInMillis = epochMillis
            val (jy, jm, jd) = gregorianToJalali(
                cal.get(Calendar.YEAR), cal.get(Calendar.MONTH) + 1, cal.get(Calendar.DAY_OF_MONTH)
            )
            val hh = toPersianDigits(pad2(cal.get(Calendar.HOUR_OF_DAY)))
            val mm = toPersianDigits(pad2(cal.get(Calendar.MINUTE)))
            "${toPersianDigits(jy)}/${toPersianDigits(pad2(jm))}/${toPersianDigits(pad2(jd))}-$hh:$mm"
        } catch (e: Exception) {
            null
        }
    }

    /** تاریخ شمسی + زمان تهران با نام ماه: ۱۸ شهریور ۱۴۰۵ — ۰۵:۳۵ */
    fun formatJalaliDateTime(epochMillis: Long): String? {
        return try {
            val cal = Calendar.getInstance(TEHRAN)
            cal.timeInMillis = epochMillis
            val (jy, jm, jd) = gregorianToJalali(
                cal.get(Calendar.YEAR), cal.get(Calendar.MONTH) + 1, cal.get(Calendar.DAY_OF_MONTH)
            )
            val hh = toPersianDigits(pad2(cal.get(Calendar.HOUR_OF_DAY)))
            val mm = toPersianDigits(pad2(cal.get(Calendar.MINUTE)))
            "${toPersianDigits(jd)} ${monthNames[jm]} ${toPersianDigits(jy)} - $hh:$mm"
        } catch (e: Exception) {
            null
        }
    }

    private fun pad2(n: Int): String = String.format(Locale.US, "%02d", n.coerceIn(0, 99))

    fun formatTehranDateTime(utcDateTimeStr: String): String {
        return try {
            val inputFormat = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US)
            inputFormat.timeZone = TimeZone.getTimeZone("UTC")
            val date = inputFormat.parse(utcDateTimeStr) ?: return utcDateTimeStr

            val cal = Calendar.getInstance(TEHRAN)
            cal.time = date

            val year = cal.get(Calendar.YEAR)
            val month = cal.get(Calendar.MONTH) + 1
            val day = cal.get(Calendar.DAY_OF_MONTH)
            val hour = cal.get(Calendar.HOUR_OF_DAY)
            val minute = cal.get(Calendar.MINUTE)

            val (jy, jm, jd) = gregorianToJalali(year, month, day)

            val hourFa = toPersianDigits(hour)
            val minuteFa = toPersianDigits(minute)
            val timeStr = if (minute < 10) "$hourFa:۰$minuteFa" else "$hourFa:$minuteFa"

            "${toPersianDigits(jd)} ${monthNames[jm]} ${toPersianDigits(jy)} — $timeStr"
        } catch (e: Exception) {
            utcDateTimeStr
        }
    }
}
