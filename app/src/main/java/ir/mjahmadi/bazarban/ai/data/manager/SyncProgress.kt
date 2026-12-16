package ir.mjahmadi.bazarban.ai.data.manager

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * پیشرفت واقعی یک بروزرسانی: بایت‌های دانلودشده از دیتابیس سبک + پاسخ‌های JSON.
 * UI فقط وقتی مقدار غیر null باشد نوار را نشان می‌دهد.
 */
object SyncProgress {

    data class State(
        val dbDownloadedBytes: Long = 0L,
        val dbTotalBytes: Long = 0L,
        val apiBytes: Long = 0L,
        val dbNotModified: Boolean = false
    ) {
        val downloadedBytes: Long get() = dbDownloadedBytes + apiBytes
        val totalBytes: Long get() = maxOf(dbTotalBytes, dbDownloadedBytes) + apiBytes
        val downloadedKb: Double get() = downloadedBytes / 1024.0
        val totalKb: Double get() = totalBytes / 1024.0

        /** دانلود دیتابیس تمام شده (۲۰۰ کامل یا ۳۰۴). */
        val dbDone: Boolean
            get() = dbNotModified ||
                (dbTotalBytes > 0L && dbDownloadedBytes >= dbTotalBytes)

        /** همهٔ بایت‌های شناخته‌شده دریافت شده‌اند؛ فقط ذخیره‌سازی/پاسخ‌های باقی‌مانده مانده. */
        val allBytesDone: Boolean
            get() = dbDone && totalBytes > 0L && downloadedBytes >= totalBytes

        val percent: Int
            get() = when {
                totalBytes <= 0L -> 0
                allBytesDone -> 100
                else -> ((downloadedBytes * 100L) / totalBytes).toInt().coerceIn(0, 99)
            }
    }

    private val _state = MutableStateFlow<State?>(null)
    val state: StateFlow<State?> = _state.asStateFlow()

    @Volatile
    private var active = false
    private var depth = 0

    @Synchronized
    fun begin() {
        if (depth == 0) _state.value = State()
        depth++
        active = true
    }

    @Synchronized
    fun setDbTotal(bytes: Long) {
        if (!active) return
        val cur = _state.value ?: return
        _state.value = cur.copy(dbTotalBytes = bytes.coerceAtLeast(0L))
    }

    @Synchronized
    fun addDbBytes(bytes: Long) {
        if (!active || bytes <= 0L) return
        val cur = _state.value ?: return
        _state.value = cur.copy(dbDownloadedBytes = cur.dbDownloadedBytes + bytes)
    }

    @Synchronized
    fun resetDb() {
        if (!active) return
        val cur = _state.value ?: return
        _state.value = cur.copy(dbDownloadedBytes = 0L, dbTotalBytes = 0L)
    }

    @Synchronized
    fun markDbNotModified() {
        if (!active) return
        val cur = _state.value ?: return
        _state.value = cur.copy(dbNotModified = true)
    }

    @Synchronized
    fun addApiBytes(bytes: Long) {
        if (!active || bytes <= 0L) return
        val cur = _state.value ?: return
        _state.value = cur.copy(apiBytes = cur.apiBytes + bytes)
    }

    @Synchronized
    fun finish() {
        if (depth > 0) depth--
        if (depth == 0) {
            active = false
            _state.value = null
        }
    }
}
