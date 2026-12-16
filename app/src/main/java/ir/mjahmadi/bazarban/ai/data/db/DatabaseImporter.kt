package ir.mjahmadi.bazarban.ai.data.db

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import androidx.room.withTransaction
import ir.mjahmadi.bazarban.ai.data.db.entity.*
import ir.mjahmadi.bazarban.ai.data.manager.SyncProgress
import ir.mjahmadi.bazarban.ai.utils.Constants
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.FilterInputStream
import java.io.InputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.zip.GZIPInputStream

object DatabaseImporter {

    private const val TAG = "DatabaseImporter"
    private const val PREF_ETAG = "db_etag"
    private const val PREF_STOCK_ETAG = "stock_etag"

    /** نتیجهٔ مرحلهٔ دانلود: بدنهٔ تغییریافته، ۳۰۴، یا خطا. */
    private sealed class Download {
        data class Ok(val file: File) : Download()
        object NotModified : Download()
        data class Failed(val error: Exception) : Download()
    }

    /** شمارندهٔ بایت خام (قبل از gzip) تا پیشرفت واقعی دانلود را گزارش کند. */
    private class CountingInputStream(
        delegate: InputStream,
        private val onBytes: (Long) -> Unit
    ) : FilterInputStream(delegate) {
        override fun read(): Int {
            val b = super.read()
            if (b >= 0) onBytes(1L)
            return b
        }

        override fun read(b: ByteArray, off: Int, len: Int): Int {
            val n = super.read(b, off, len)
            if (n > 0) onBytes(n.toLong())
            return n
        }
    }

    /** دانلود یک فایل DB با gzip + ETag/304. فایل موقت فقط در حالت [Download.Ok] معتبر است. */
    private fun download(
        context: Context,
        endpoint: String,
        prefKey: String,
        fileName: String,
        reportProgress: Boolean = false
    ): Download {
        val prefs = context.getSharedPreferences("sync_meta", Context.MODE_PRIVATE)
        val prevEtag = prefs.getString(prefKey, null)
        val tempFile = File(context.cacheDir, fileName)
        var lastError: Exception? = null
        // یک تلاش دوم برای خطاهای گذرا (پرش IPv6/پاسخ 5xx) تا کاربر پیام
        // «خطای ارتباط» نبیند در حالی که اینترنت و سرور سالم‌اند.
        for (attempt in 1..2) {
            var conn: HttpURLConnection? = null
            try {
                if (reportProgress && attempt > 1) SyncProgress.resetDb()
                conn = URL("${Constants.BASE_URL}$endpoint").openConnection() as HttpURLConnection
                // مهلت کوتاه تا اگر یک خانوادهٔ آدرس (مثلاً IPv6) در دسترس نبود،
                // بارگذاری ۳۰ ثانیه معطل نماند و سریع به مسیر سالم بعدی برود.
                conn.connectTimeout = 8000
                conn.readTimeout = 30000
                conn.setRequestProperty("Accept-Encoding", "gzip")
                if (prevEtag != null) conn.setRequestProperty("If-None-Match", prevEtag)
                conn.connect()

                val code = conn.responseCode
                if (code == 304) {
                    if (reportProgress) SyncProgress.markDbNotModified()
                    return Download.NotModified
                }
                if (code !in 200..299) {
                    val err = Exception("HTTP $code")
                    if (code in 500..599 && attempt == 1) {
                        lastError = err
                        Thread.sleep(700)
                        continue
                    }
                    return Download.Failed(err)
                }

                val contentLength = conn.contentLengthLong
                if (reportProgress) SyncProgress.setDbTotal(if (contentLength > 0) contentLength else 0L)
                val encoding = conn.getHeaderField("Content-Encoding")
                val raw = if (reportProgress) {
                    CountingInputStream(conn.inputStream) { SyncProgress.addDbBytes(it) }
                } else {
                    conn.inputStream
                }
                tempFile.outputStream().use { out ->
                    val input = if (encoding?.contains("gzip") == true) {
                        GZIPInputStream(raw)
                    } else {
                        raw
                    }
                    input.use { it.copyTo(out) }
                }
                conn.getHeaderField("ETag")?.let {
                    prefs.edit().putString(prefKey, it.trim('"')).apply()
                }
                return Download.Ok(tempFile)
            } catch (e: Exception) {
                lastError = e
                if (attempt == 1) Thread.sleep(700)
            } finally {
                conn?.disconnect()
            }
        }
        return Download.Failed(lastError ?: Exception("خطای نامشخص"))
    }

    /** دانلود دیتابیس سبک (قیمت‌ها/کریپتو/فارکس/تحلیل/ارز) با gzip + ETag/304.
     *  خروجی ۰ = آپدیتی لازم نبود (۳۰۴). جدول سنگین بورس اینجا نیست؛ از
     *  [importStockFromServer] گرفته می‌شود. */
    suspend fun importFromServer(context: Context): Result<Int> = withContext(Dispatchers.IO) {
        try {
            val db = AppDatabase.getInstance(context)
            val dao = db.dao()
            when (val dl = download(
                context, "/download/db", PREF_ETAG, "bazarban_download.db",
                reportProgress = true
            )) {
                is Download.NotModified -> return@withContext Result.success(0)
                is Download.Failed -> return@withContext Result.failure(dl.error)
                is Download.Ok -> {
                    val serverDb = SQLiteDatabase.openDatabase(
                        dl.file.absolutePath, null, SQLiteDatabase.OPEN_READONLY
                    )
                    var count = 0
                    db.withTransaction {
                        count += importIranMarket(serverDb, dao)
                        count += importCrypto(serverDb, dao)
                        count += importCryptoMarket(serverDb, dao)
                        count += importForex(serverDb, dao)
                        count += importSmartAnalysis(serverDb, dao)
                        count += importCurrency(serverDb, dao)
                    }
                    serverDb.close()
                    dl.file.delete()
                    if (count == 0) {
                        Result.failure(Exception("داده‌ای یافت نشد"))
                    } else {
                        Result.success(count)
                    }
                }
            }
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    /** دانلود سبک جدول بورس (بدون سفارش‌بوک) با gzip + ETag/304.
     *  خروجی ۰ = آپدیتی لازم نبود (۳۰۴). جدا از sync معمولی است تا هر
     *  بروزرسانی قیمت، کل بورس را دوباره دانلود نکند. */
    suspend fun importStockFromServer(context: Context): Result<Int> = withContext(Dispatchers.IO) {
        try {
            val db = AppDatabase.getInstance(context)
            val dao = db.dao()
            when (val dl = download(context, "/download/stock", PREF_STOCK_ETAG, "bazarban_stock.db")) {
                is Download.NotModified -> return@withContext Result.success(0)
                is Download.Failed -> return@withContext Result.failure(dl.error)
                is Download.Ok -> {
                    val serverDb = SQLiteDatabase.openDatabase(
                        dl.file.absolutePath, null, SQLiteDatabase.OPEN_READONLY
                    )
                    val count = db.withTransaction { importStock(serverDb, dao) }
                    serverDb.close()
                    dl.file.delete()
                    Result.success(count)
                }
            }
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    private suspend fun importIranMarket(serverDb: SQLiteDatabase, dao: AppDao): Int {
        return try {
            val cursor = serverDb.rawQuery("SELECT id, name, icon, price, changePercent, updateTime FROM iran_market", null)
            val items = mutableListOf<IranMarketEntity>()
            while (cursor.moveToNext()) {
                items.add(
                    IranMarketEntity(
                        id = cursor.getString(0) ?: "",
                        name = cursor.getString(1) ?: "",
                        icon = cursor.getString(2) ?: "💰",
                        price = cursor.getDouble(3),
                        changePercent = cursor.getDouble(4),
                        updateTime = cursor.getString(5) ?: ""
                    )
                )
            }
            cursor.close()
            if (items.isNotEmpty()) {
                dao.clearIranMarket()
                dao.insertIranMarket(items)
            }
            items.size
        } catch (e: Exception) {
            0
        }
    }

    private suspend fun importCrypto(serverDb: SQLiteDatabase, dao: AppDao): Int {
        return try {
            val cursor = serverDb.rawQuery(
                "SELECT id, symbol, name, nameFa, price, changePercent24h, marketCap, volume24h, lastUpdate FROM crypto", null
            )
            val items = mutableListOf<CryptoEntity>()
            while (cursor.moveToNext()) {
                items.add(
                    CryptoEntity(
                        id = cursor.getString(0) ?: "",
                        symbol = cursor.getString(1) ?: "",
                        name = cursor.getString(2) ?: "",
                        nameFa = cursor.getString(3) ?: "",
                        price = cursor.getDouble(4),
                        changePercent24h = cursor.getDouble(5),
                        marketCap = cursor.getDouble(6),
                        volume24h = cursor.getDouble(7),
                        lastUpdate = cursor.getLong(8)
                    )
                )
            }
            cursor.close()
            if (items.isNotEmpty()) {
                dao.clearCrypto()
                dao.insertCrypto(items)
            }
            items.size
        } catch (e: Exception) {
            0
        }
    }

    private suspend fun importCryptoMarket(serverDb: SQLiteDatabase, dao: AppDao): Int {
        return try {
            val cursor = serverDb.rawQuery(
                "SELECT symbol, name, nameEn, icon, type, priceToman, priceUsd, changeToman, changeUsd, volumeIrt, updatedAt FROM crypto_market", null
            )
            val items = mutableListOf<CryptoMarketEntity>()
            while (cursor.moveToNext()) {
                items.add(
                    CryptoMarketEntity(
                        symbol = cursor.getString(0) ?: "",
                        name = cursor.getString(1) ?: "",
                        nameEn = cursor.getString(2) ?: "",
                        icon = cursor.getString(3) ?: "",
                        type = cursor.getString(4) ?: "crypto",
                        priceToman = cursor.getDouble(5),
                        priceUsd = cursor.getDouble(6),
                        changeToman = cursor.getDouble(7),
                        changeUsd = cursor.getDouble(8),
                        volumeIrt = cursor.getDouble(9),
                        updatedAt = cursor.getString(10) ?: ""
                    )
                )
            }
            cursor.close()
            if (items.isNotEmpty()) {
                dao.clearCryptoMarket()
                dao.insertCryptoMarket(items)
            }
            items.size
        } catch (e: Exception) {
            0
        }
    }

    private suspend fun importForex(serverDb: SQLiteDatabase, dao: AppDao): Int {
        return try {
            val cursor = serverDb.rawQuery(
                "SELECT pair, nameFa, rate, changePercent, lastUpdate FROM forex", null
            )
            val items = mutableListOf<ForexEntity>()
            while (cursor.moveToNext()) {
                items.add(
                    ForexEntity(
                        pair = cursor.getString(0) ?: "",
                        nameFa = cursor.getString(1) ?: "",
                        rate = cursor.getDouble(2),
                        changePercent = cursor.getDouble(3),
                        lastUpdate = cursor.getLong(4)
                    )
                )
            }
            cursor.close()
            if (items.isNotEmpty()) {
                dao.clearForex()
                dao.insertForex(items)
            }
            items.size
        } catch (e: Exception) {
            0
        }
    }

    private suspend fun importSmartAnalysis(serverDb: SQLiteDatabase, dao: AppDao): Int {
        return try {
            val cursor = serverDb.rawQuery(
                "SELECT type, asset, title, reasonsJson, prediction, confidence, updatedAt, sentimentScore, sentimentLabel, positionJson FROM smart_analysis", null
            )
            val items = mutableListOf<SmartAnalysisEntity>()
            while (cursor.moveToNext()) {
                items.add(
                    SmartAnalysisEntity(
                        type = cursor.getString(0) ?: "",
                        asset = cursor.getString(1) ?: "",
                        title = cursor.getString(2) ?: "",
                        reasonsJson = cursor.getString(3) ?: "[]",
                        prediction = cursor.getString(4) ?: "",
                        confidence = cursor.getInt(5),
                        updatedAt = cursor.getString(6) ?: "",
                        sentimentScore = cursor.getDouble(7),
                        sentimentLabel = cursor.getString(8) ?: "",
                        positionJson = cursor.getString(9) ?: "{}"
                    )
                )
            }
            cursor.close()
            if (items.isNotEmpty()) {
                dao.clearSmartAnalysis()
                dao.insertSmartAnalysis(items)
            }
            items.size
        } catch (e: Exception) {
            0
        }
    }

    private suspend fun importStock(serverDb: SQLiteDatabase, dao: AppDao): Int {
        return try {
            val cursor = serverDb.rawQuery(
                """SELECT symbol, name, isin, id, industry, industryId,
                    totalShares, baseVolume, marketValue, eps, pe,
                    minAllowed, maxAllowed, minPrice, maxPrice,
                    yesterdayPrice, firstPrice, lastPrice, lastPriceChange, lastPriceChangePercent,
                    closePrice, closePriceChange, closePriceChangePercent,
                    tradeCount, tradeVolume, tradeValue,
                    buyIndividualCount, buyInstitutionalCount, sellIndividualCount, sellInstitutionalCount,
                    buyIndividualVolume, buyInstitutionalVolume, sellIndividualVolume, sellInstitutionalVolume,
                    buyRowsJson, sellRowsJson, time FROM stock""", null
            )
            val items = mutableListOf<StockEntity>()
            while (cursor.moveToNext()) {
                items.add(
                    StockEntity(
                        symbol = cursor.getString(0) ?: "",
                        name = cursor.getString(1) ?: "",
                        isin = cursor.getString(2) ?: "",
                        id = cursor.getLong(3),
                        industry = cursor.getString(4) ?: "",
                        industryId = cursor.getInt(5),
                        totalShares = cursor.getLong(6),
                        baseVolume = cursor.getLong(7),
                        marketValue = cursor.getLong(8),
                        eps = cursor.getDouble(9),
                        pe = cursor.getDouble(10),
                        minAllowed = cursor.getInt(11),
                        maxAllowed = cursor.getInt(12),
                        minPrice = cursor.getDouble(13),
                        maxPrice = cursor.getDouble(14),
                        yesterdayPrice = cursor.getDouble(15),
                        firstPrice = cursor.getDouble(16),
                        lastPrice = cursor.getDouble(17),
                        lastPriceChange = cursor.getDouble(18),
                        lastPriceChangePercent = cursor.getDouble(19),
                        closePrice = cursor.getDouble(20),
                        closePriceChange = cursor.getDouble(21),
                        closePriceChangePercent = cursor.getDouble(22),
                        tradeCount = cursor.getInt(23),
                        tradeVolume = cursor.getLong(24),
                        tradeValue = cursor.getLong(25),
                        buyIndividualCount = cursor.getInt(26),
                        buyInstitutionalCount = cursor.getInt(27),
                        sellIndividualCount = cursor.getInt(28),
                        sellInstitutionalCount = cursor.getInt(29),
                        buyIndividualVolume = cursor.getLong(30),
                        buyInstitutionalVolume = cursor.getLong(31),
                        sellIndividualVolume = cursor.getLong(32),
                        sellInstitutionalVolume = cursor.getLong(33),
                        buyRowsJson = cursor.getString(34) ?: "[]",
                        sellRowsJson = cursor.getString(35) ?: "[]",
                        time = cursor.getString(36) ?: ""
                    )
                )
            }
            cursor.close()
            if (items.isNotEmpty()) {
                dao.clearStock()
                dao.insertStock(items)
            }
            items.size
        } catch (e: Exception) {
            0
        }
    }

    private suspend fun importCurrency(serverDb: SQLiteDatabase, dao: AppDao): Int {
        return try {
            val cursor = serverDb.rawQuery(
                "SELECT code, nameFa, rate, changePercent, lastUpdate FROM currency", null
            )
            val items = mutableListOf<CurrencyEntity>()
            while (cursor.moveToNext()) {
                items.add(
                    CurrencyEntity(
                        code = cursor.getString(0) ?: "",
                        nameFa = cursor.getString(1) ?: "",
                        rate = cursor.getDouble(2),
                        changePercent = cursor.getDouble(3),
                        lastUpdate = cursor.getLong(4)
                    )
                )
            }
            cursor.close()
            if (items.isNotEmpty()) {
                dao.clearCurrency()
                dao.insertCurrency(items)
            }
            items.size
        } catch (e: Exception) {
            0
        }
    }
}
