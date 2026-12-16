package ir.mjahmadi.bazarban.ai.data.api

import ir.mjahmadi.bazarban.ai.data.model.TehranSTOCK
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.SocketTimeoutException
import java.net.URL
import java.net.UnknownHostException
import javax.net.ssl.SSLHandshakeException

object StockApi {

    private const val BASE_URL = "https://Api.BrsApi.ir/Tsetmc/AllSymbols.php"
    private const val API_KEY = "BZ769hqj2meLRBYJh8QPAGrk9MBgU7s3"

    private const val USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    suspend fun getStocks(): Result<List<TehranSTOCK>> = withContext(Dispatchers.IO) {
        try {
            val jsonString = fetchData()
            val items = parseData(jsonString)
            if (items.isEmpty()) {
                Result.failure(Exception("داده‌ای یافت نشد"))
            } else {
                Result.success(items)
            }
        } catch (e: UnknownHostException) {
            Result.failure(Exception("❌ اتصال به سرور بورس برقرار نشد.\nلطفاً VPN یا فیلترشکن را خاموش کرده و دوباره تلاش کنید."))
        } catch (e: SocketTimeoutException) {
            Result.failure(Exception("⏱️ زمان پاسخ‌دهی سرور به پایان رسید.\nلطفاً VPN را خاموش کرده و دوباره تلاش کنید."))
        } catch (e: SSLHandshakeException) {
            Result.failure(Exception("🔒 خطای امنیتی در ارتباط با سرور.\nلطفاً VPN را خاموش کرده و دوباره تلاش کنید."))
        } catch (e: Exception) {
            Result.failure(Exception("⚠️ خطا در دریافت اطلاعات بورس: ${e.message}"))
        }
    }

    private fun fetchData(): String {
        val url = URL("$BASE_URL?key=$API_KEY")
        val connection = url.openConnection()
        connection.setRequestProperty("User-Agent", USER_AGENT)
        connection.setRequestProperty("Accept", "application/json, text/plain, */*")
        connection.connectTimeout = 15000
        connection.readTimeout = 15000
        return connection.getInputStream().bufferedReader().use { it.readText() }
    }

    private fun parseData(jsonString: String): List<TehranSTOCK> {
        try {
            val jsonArray = JSONArray(jsonString)
            val list = mutableListOf<TehranSTOCK>()

            for (i in 0 until jsonArray.length()) {
                val obj = jsonArray.getJSONObject(i)
                
                val symbol = obj.optString("l18", "")
                val name = obj.optString("l30", "")
                val closePrice = obj.optDouble("pc", 0.0)

                if (symbol.isNotEmpty() && closePrice > 0) {
                    // ساخت OrderRowها
                    val buyRows = (1..5).map { index ->
                        TehranSTOCK.OrderRow(
                            count = obj.optInt("zd$index", 0),
                            volume = obj.optLong("qd$index", 0),
                            price = obj.optDouble("pd$index", 0.0)
                        )
                    }
                    val sellRows = (1..5).map { index ->
                        TehranSTOCK.OrderRow(
                            count = obj.optInt("zo$index", 0),
                            volume = obj.optLong("qo$index", 0),
                            price = obj.optDouble("po$index", 0.0)
                        )
                    }

                    list.add(
                        TehranSTOCK(
                            time = obj.optString("time", ""),
                            symbol = symbol,
                            name = name,
                            isin = obj.optString("isin", ""),
                            id = obj.optLong("id", 0),
                            industry = obj.optString("cs", ""),
                            industryId = obj.optInt("cs_id", 0),
                            totalShares = obj.optLong("z", 0),
                            baseVolume = obj.optLong("bvol", 0),
                            marketValue = obj.optLong("mv", 0),
                            eps = obj.optDouble("eps", 0.0),
                            pe = obj.optDouble("pe", 0.0),
                            minAllowed = obj.optInt("tmin", 0),
                            maxAllowed = obj.optInt("tmax", 0),
                            minPrice = obj.optDouble("pmin", 0.0),
                            maxPrice = obj.optDouble("pmax", 0.0),
                            yesterdayPrice = obj.optDouble("py", 0.0),
                            firstPrice = obj.optDouble("pf", 0.0),
                            lastPrice = obj.optDouble("pl", 0.0),
                            lastPriceChange = obj.optDouble("plc", 0.0),
                            lastPriceChangePercent = obj.optDouble("plp", 0.0),
                            closePrice = closePrice,
                            closePriceChange = obj.optDouble("pcc", 0.0),
                            closePriceChangePercent = obj.optDouble("pcp", 0.0),
                            tradeCount = obj.optInt("tno", 0),
                            tradeVolume = obj.optLong("tvol", 0),
                            tradeValue = obj.optLong("tval", 0),
                            buyIndividualCount = obj.optInt("Buy_CountI", 0),
                            buyInstitutionalCount = obj.optInt("Buy_CountN", 0),
                            sellIndividualCount = obj.optInt("Sell_CountI", 0),
                            sellInstitutionalCount = obj.optInt("Sell_CountN", 0),
                            buyIndividualVolume = obj.optLong("Buy_I_Volume", 0),
                            buyInstitutionalVolume = obj.optLong("Buy_N_Volume", 0),
                            sellIndividualVolume = obj.optLong("Sell_I_Volume", 0),
                            sellInstitutionalVolume = obj.optLong("Sell_N_Volume", 0),
                            buyRows = buyRows,
                            sellRows = sellRows
                        )
                    )
                }
            }
            return list
        } catch (e: Exception) {
            e.printStackTrace()
            return emptyList()
        }
    }

    fun getMockData(): List<TehranSTOCK> {
        return listOf(
            TehranSTOCK(
                time = "12:30:01",
                symbol = "شتران",
                name = "پالايش نفت تهران",
                isin = "IRO1PTEH0001",
                id = 51617145873056483,
                industry = "فراورده‌های نفتی",
                industryId = 23,
                totalShares = 275000000000,
                baseVolume = 27485112,
                marketValue = 1245475000000000,
                eps = 908.0,
                pe = 4.98,
                minAllowed = 4216,
                maxAllowed = 4658,
                minPrice = 4470.0,
                maxPrice = 4594.0,
                yesterdayPrice = 4437.0,
                firstPrice = 4500.0,
                lastPrice = 4499.0,
                lastPriceChange = 62.0,
                lastPriceChangePercent = 1.4,
                closePrice = 4529.0,
                closePriceChange = 92.0,
                closePriceChangePercent = 2.07,
                tradeCount = 5953,
                tradeVolume = 174743191,
                tradeValue = 791481204551,
                buyIndividualCount = 2068,
                buyInstitutionalCount = 19,
                sellIndividualCount = 1473,
                sellInstitutionalCount = 17,
                buyIndividualVolume = 143033919,
                buyInstitutionalVolume = 31709272,
                sellIndividualVolume = 113322786,
                sellInstitutionalVolume = 61420405,
                buyRows = (1..5).map { 
                    TehranSTOCK.OrderRow(
                        count = 0,
                        volume = 0,
                        price = 0.0
                    )
                },
                sellRows = (1..5).map { 
                    TehranSTOCK.OrderRow(
                        count = 0,
                        volume = 0,
                        price = 0.0
                    )
                }
            )
        )
    }
}