package ir.mjahmadi.bazarban.ai.data.model

/** اطلاعات پرداخت برای یک پلن درخواست‌شده */
data class PurchaseRequestResult(
    val success: Boolean,
    val message: String,
    val cardNumber: String = "",
    val cardHolder: String = "",
    val amount: Long = 0L,
    val days: Int = 0,
    val plan: String = "",
    val label: String = "",
    val ref: String = "",
    val recoveryCode: String = "",
    val renew: Boolean = false,
    val prevName: String = "",
    val prevPhone: String = ""
)