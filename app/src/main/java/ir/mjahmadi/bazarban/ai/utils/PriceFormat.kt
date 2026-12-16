package ir.mjahmadi.bazarban.ai.utils

import java.math.BigDecimal
import java.math.RoundingMode
import java.util.Locale

object PriceFormat {

    fun format(price: Double): String {
        if (price.isNaN() || price.isInfinite()) return "—"
        if (price == 0.0) return "0"
        val abs = kotlin.math.abs(price)
        return when {
            abs >= 1_000_000_000 -> trim(BigDecimal.valueOf(price / 1_000_000_000.0)
                .setScale(2, RoundingMode.HALF_UP).toPlainString()) + "B"
            abs >= 1_000_000 -> trim(BigDecimal.valueOf(price / 1_000_000.0)
                .setScale(2, RoundingMode.HALF_UP).toPlainString()) + "M"
            abs >= 1_000 -> String.format(Locale.US, "%,.0f", price)
            abs >= 1 -> String.format(Locale.US, "%,.3f", price)
            abs >= 0.001 -> String.format(Locale.US, "%.6f", price)
            else -> {
                val bd = BigDecimal.valueOf(price).setScale(14, RoundingMode.HALF_UP)
                    .stripTrailingZeros()
                if (bd.precision() > 8) {
                    bd.setScale(8, RoundingMode.HALF_UP).stripTrailingZeros().toPlainString()
                } else {
                    bd.toPlainString()
                }
            }
        }
    }

    fun formatUsd(price: Double): String = format(price)

    fun formatCompact(price: Double): String {
        if (price.isNaN() || price.isInfinite()) return "—"
        if (price == 0.0) return "0"
        val abs = kotlin.math.abs(price)
        return when {
            abs >= 1_000_000_000 -> trim(BigDecimal.valueOf(price / 1_000_000_000.0)
                .setScale(2, RoundingMode.HALF_UP).toPlainString()) + "B"
            abs >= 1_000_000 -> trim(BigDecimal.valueOf(price / 1_000_000.0)
                .setScale(2, RoundingMode.HALF_UP).toPlainString()) + "M"
            abs >= 1_000 -> String.format(Locale.US, "%,.0f", price)
            abs >= 1 -> String.format(Locale.US, "%,.2f", price)
            abs >= 0.001 -> String.format(Locale.US, "%.5f", price)
            else -> withSigFig(price, 2)
        }
    }

    private fun withSigFig(v: Double, sig: Int): String {
        if (v == 0.0) return "0"
        val bd = BigDecimal.valueOf(v)
        val absBd = bd.abs()
        if (absBd.precision() <= sig) return bd.stripTrailingZeros().toPlainString()
        val newScale = absBd.scale() - absBd.precision() + sig
        return bd.setScale(newScale.coerceAtLeast(0), RoundingMode.HALF_UP)
            .stripTrailingZeros().toPlainString()
    }

    private fun trim(s: String): String {
        return if (s.contains('.')) s.trimEnd('0').trimEnd('.') else s
    }
}