package ir.mjahmadi.bazarban.ai.data.model

/** یک پلن اشتراک VIP */
data class VipPlan(
    val plan: String,
    val label: String,
    val days: Int,
    val amount: Long
)
