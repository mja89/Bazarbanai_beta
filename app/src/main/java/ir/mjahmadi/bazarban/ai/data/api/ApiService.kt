package ir.mjahmadi.bazarban.ai.data.api

import retrofit2.Response
import retrofit2.http.GET
import retrofit2.http.Path

interface ApiService {

    // Exchange Rate API - رایگان
    @GET("v4/latest/{base}")
    suspend fun getExchangeRates(
        @Path("base") baseCurrency: String = "USD"
    ): Response<ExchangeRateResponse>
}

// Response models
data class ExchangeRateResponse(
    val base: String,
    val date: String,
    val rates: Map<String, Double>
)