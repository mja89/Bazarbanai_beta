package ir.mjahmadi.bazarban.ai.data.repository

import ir.mjahmadi.bazarban.ai.data.api.CryptoApi
import ir.mjahmadi.bazarban.ai.data.api.CryptoMarketApi
import ir.mjahmadi.bazarban.ai.data.api.RetrofitClient
import ir.mjahmadi.bazarban.ai.data.api.SignalApi
import ir.mjahmadi.bazarban.ai.data.api.TgjuApi
import ir.mjahmadi.bazarban.ai.data.api.VipStatus
import ir.mjahmadi.bazarban.ai.data.api.VipStatusApi
import ir.mjahmadi.bazarban.ai.data.api.VipPurchaseApi
import ir.mjahmadi.bazarban.ai.data.api.StatusResult
import ir.mjahmadi.bazarban.ai.data.model.Crypto
import ir.mjahmadi.bazarban.ai.data.model.CryptoMarketItem
import ir.mjahmadi.bazarban.ai.data.model.Currency
import ir.mjahmadi.bazarban.ai.data.model.Gold
import ir.mjahmadi.bazarban.ai.data.model.IranMarketItem
import ir.mjahmadi.bazarban.ai.data.model.Forex
import ir.mjahmadi.bazarban.ai.data.api.ForexApi
import ir.mjahmadi.bazarban.ai.data.model.Signal
import ir.mjahmadi.bazarban.ai.data.model.TehranSTOCK
import ir.mjahmadi.bazarban.ai.data.api.StockApi
import ir.mjahmadi.bazarban.ai.data.model.PurchaseRequestResult
import ir.mjahmadi.bazarban.ai.data.model.VipPlan

class DataRepository {

    private val currencyApiService = RetrofitClient.currencyApi

    suspend fun getIranMarketData(): Result<List<IranMarketItem>> {
        return TgjuApi.getIranMarketData()
    }

    suspend fun getCryptoMarketData(): Result<List<CryptoMarketItem>> {
        return CryptoMarketApi.getCryptoMarketData()
    }

    suspend fun getGlobalRates(): Result<List<Currency>> {
        return try {
            val response = currencyApiService.getExchangeRates("USD")
            if (response.isSuccessful) {
                val body = response.body()
                val currencies = body?.rates?.map { (code, rate) ->
                    Currency(
                        code = code,
                        nameFa = getCurrencyNameFa(code),
                        rate = rate
                    )
                } ?: emptyList()
                Result.success(currencies)
            } else {
                Result.failure(Exception("API Error: ${response.code()}"))
            }
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun getCryptoMarkets(): Result<List<Crypto>> {
        return CryptoApi.getCryptoMarkets()
    }
	
	suspend fun getForexRates(): Result<List<Forex>> {
        return ForexApi.getForexRates()
    }
	
	suspend fun getStocks(): Result<List<TehranSTOCK>> {
    return StockApi.getStocks()
}

    suspend fun getGoldPrices(): Result<List<Gold>> {
        return try {
            val golds = listOf(
                Gold("18ayar", "طلا ۱۸ عیار", 2850000.0, 1.2, System.currentTimeMillis()),
                Gold("24ayar", "طلا ۲۴ عیار", 3800000.0, 1.5, System.currentTimeMillis()),
                Gold("sekeh", "سکه امامی", 38000000.0, 0.8, System.currentTimeMillis())
            )
            Result.success(golds)
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    /** وضعیت کامل VIP دستگاه از سرور — برای سینک ضد تغییر ساعت و به‌روزرسانی پروفایل */
    suspend fun getVipStatus(deviceId: String): Result<VipStatus> {
        return VipStatusApi.getVipStatus(deviceId)
    }

    suspend fun getVipPlans(): Result<Pair<List<VipPlan>, Pair<String, String>>> {
        return VipPurchaseApi.getPlans()
    }

    suspend fun requestPurchase(deviceId: String, plan: String): Result<PurchaseRequestResult> {
        return VipPurchaseApi.requestPurchase(deviceId, plan)
    }

    suspend fun registerDeposit(
        ref: String,
        deviceId: String,
        depositId: String,
        depositCard: String,
        tracking: String,
        reference: String
    ): Result<Pair<Boolean, String>> {
        return VipPurchaseApi.registerDeposit(
            ref, deviceId, depositId, depositCard, tracking, reference
        )
    }

    suspend fun checkVipStatus(deviceId: String): Result<StatusResult> {
        return VipPurchaseApi.checkStatus(deviceId)
    }

    suspend fun requestTransfer(
        name: String,
        phone: String,
        recoveryCode: String,
        newDeviceId: String,
        oldDeviceId: String = ""
    ): Result<Pair<Boolean, String>> {
        return VipPurchaseApi.requestTransfer(
            name, phone, recoveryCode, newDeviceId, oldDeviceId
        )
    }

    suspend fun getSignals(market: String, deviceId: String): Result<List<Signal>> {
        return SignalApi.getSignals(market, deviceId)
    }

    private fun getCurrencyNameFa(code: String): String {
        return when (code) {
            "USD" -> "دلار آمریکا"
            "EUR" -> "یورو"
            "GBP" -> "پوند انگلیس"
            "JPY" -> "ین ژاپن"
            "CNY" -> "یوان چین"
            "TRY" -> "لیر ترکیه"
            "AED" -> "درهم امارات"
            "IRR" -> "ریال ایران"
            else -> code
        }
    }
}