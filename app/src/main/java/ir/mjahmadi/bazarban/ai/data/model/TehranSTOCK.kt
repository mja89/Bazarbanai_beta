package ir.mjahmadi.bazarban.ai.data.model

data class TehranSTOCK(
    val time: String,              // زمان آخرین اطلاعات
    val symbol: String,            // l18 - نماد
    val name: String,              // l30 - نام شرکت
    val isin: String,              // شناسه بین‌المللی
    val id: Long,                  // شناسه داخلی
    val industry: String,          // cs - گروه صنعت
    val industryId: Int,           // cs_id
    val totalShares: Long,         // z - تعداد سهام
    val baseVolume: Long,          // bvol - حجم مبنا
    val marketValue: Long,         // mv - ارزش بازار
    val eps: Double,               // eps
    val pe: Double,                // pe - p/e
    val minAllowed: Int,           // tmin - آستانه مجاز پایین
    val maxAllowed: Int,           // tmax - آستانه مجاز بالا
    val minPrice: Double,          // pmin - کمترین قیمت
    val maxPrice: Double,          // pmax - بیشترین قیمت
    val yesterdayPrice: Double,    // py - قیمت پایانی دیروز
    val firstPrice: Double,        // pf - اولین قیمت
    val lastPrice: Double,         // pl - آخرین قیمت
    val lastPriceChange: Double,   // plc - تغییر آخرین قیمت
    val lastPriceChangePercent: Double, // plp - درصد تغییر آخرین قیمت
    val closePrice: Double,        // pc - قیمت پایانی
    val closePriceChange: Double,  // pcc - تغییر قیمت پایانی
    val closePriceChangePercent: Double, // pcp - درصد تغییر قیمت پایانی
    val tradeCount: Int,           // tno - تعداد معاملات
    val tradeVolume: Long,         // tvol - حجم معاملات
    val tradeValue: Long,          // tval - ارزش معاملات
    val buyIndividualCount: Int,   // Buy_CountI
    val buyInstitutionalCount: Int,// Buy_CountN
    val sellIndividualCount: Int,  // Sell_CountI
    val sellInstitutionalCount: Int, // Sell_CountN
    val buyIndividualVolume: Long, // Buy_I_Volume
    val buyInstitutionalVolume: Long, // Buy_N_Volume
    val sellIndividualVolume: Long, // Sell_I_Volume
    val sellInstitutionalVolume: Long, // Sell_N_Volume
    // صف‌های خرید (۵ سطر)
    val buyRows: List<OrderRow>,
    // صف‌های فروش (۵ سطر)
    val sellRows: List<OrderRow>
) {
    data class OrderRow(
        val count: Int,      // تعداد خریدار/فروشنده (zd/zo)
        val volume: Long,    // حجم (qd/qo)
        val price: Double    // قیمت (pd/po)
    )
}