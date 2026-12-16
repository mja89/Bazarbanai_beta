package ir.mjahmadi.bazarban.ai.ui.stock

import android.graphics.Color
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.model.TehranSTOCK
import ir.mjahmadi.bazarban.ai.databinding.ItemStockBinding
import ir.mjahmadi.bazarban.ai.databinding.ItemStockDetailBinding
import java.text.DecimalFormat
import java.text.DecimalFormatSymbols
import java.util.Locale

class StockAdapter(
    private val onItemClick: (TehranSTOCK) -> Unit
) : ListAdapter<TehranSTOCK, RecyclerView.ViewHolder>(DiffCallback()) {

    private val expandedPositions = mutableSetOf<Int>()

    companion object {
        private const val VIEW_TYPE_COMPACT = 0
        private const val VIEW_TYPE_EXPANDED = 1
    }

    override fun getItemViewType(position: Int): Int {
        return if (expandedPositions.contains(position)) {
            VIEW_TYPE_EXPANDED
        } else {
            VIEW_TYPE_COMPACT
        }
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): RecyclerView.ViewHolder {
        return when (viewType) {
            VIEW_TYPE_COMPACT -> {
                val binding = ItemStockBinding.inflate(
                    LayoutInflater.from(parent.context), parent, false
                )
                CompactViewHolder(binding, onItemClick) { position ->
                    toggleExpanded(position)
                }
            }
            VIEW_TYPE_EXPANDED -> {
                val binding = ItemStockDetailBinding.inflate(
                    LayoutInflater.from(parent.context), parent, false
                )
                ExpandedViewHolder(binding) { position ->
                    toggleExpanded(position)
                }
            }
            else -> throw IllegalArgumentException("Invalid view type")
        }
    }

    override fun onBindViewHolder(holder: RecyclerView.ViewHolder, position: Int) {
        val item = getItem(position)
        when (holder) {
            is CompactViewHolder -> holder.bind(item, position)
            is ExpandedViewHolder -> holder.bind(item, position)
        }
    }

    private fun toggleExpanded(position: Int) {
        if (expandedPositions.contains(position)) {
            expandedPositions.remove(position)
        } else {
            // بستن سایر آیتم‌های باز
            expandedPositions.clear()
            expandedPositions.add(position)
        }
        notifyDataSetChanged()
    }

    class CompactViewHolder(
        private val binding: ItemStockBinding,
        private val onItemClick: (TehranSTOCK) -> Unit,
        private val onToggle: (Int) -> Unit
    ) : RecyclerView.ViewHolder(binding.root) {

        private val df = DecimalFormat(
            "#,###", DecimalFormatSymbols.getInstance(Locale.US)
        )

        fun bind(item: TehranSTOCK, position: Int) {
            binding.tvSymbol.text = item.symbol
            binding.tvName.text = item.name
            binding.tvPrice.text = df.format(item.closePrice)
            binding.tvYesterday.text = df.format(item.yesterdayPrice)

            val changeColor = if (item.closePriceChangePercent >= 0) {
                Color.parseColor("#00C853")
            } else {
                Color.parseColor("#FF1744")
            }
            binding.tvChangePercent.setTextColor(changeColor)
            val changeText = String.format(Locale.US, "%.2f%%", item.closePriceChangePercent)
            binding.tvChangePercent.text = if (item.closePriceChangePercent >= 0) "+$changeText" else changeText

            // آیکون بر اساس گروه صنعت
            binding.tvIcon.text = getIndustryIcon(item.industry)

            binding.root.setOnClickListener {
                onToggle(position)
                onItemClick(item)
            }
        }

        private fun getIndustryIcon(industry: String): String {
            return when {
                industry.contains("بانک") -> "🏦"
                industry.contains("خودرو") -> "🚗"
                industry.contains("نفتی") -> "🛢️"
                industry.contains("فلزی") -> "🏭"
                industry.contains("سیمان") -> "🏗️"
                industry.contains("دارویی") -> "💊"
                industry.contains("غذایی") -> "🍞"
                industry.contains("صندوق") -> "📊"
                else -> "📈"
            }
        }
    }

    class ExpandedViewHolder(
        private val binding: ItemStockDetailBinding,
        private val onToggle: (Int) -> Unit
    ) : RecyclerView.ViewHolder(binding.root) {

        private val df = DecimalFormat(
            "#,###", DecimalFormatSymbols.getInstance(Locale.US)
        )

        fun bind(item: TehranSTOCK, position: Int) {
            // اطلاعات اصلی
            binding.tvSymbolDetail.text = item.symbol
            binding.tvNameDetail.text = item.name
            binding.tvIndustryDetail.text = item.industry
            binding.tvIsinDetail.text = item.isin
            binding.tvTimeDetail.text = item.time

            // قیمت‌ها
            binding.tvClosePrice.text = df.format(item.closePrice)
            binding.tvYesterdayPrice.text = df.format(item.yesterdayPrice)
            binding.tvFirstPrice.text = df.format(item.firstPrice)
            binding.tvLastPrice.text = df.format(item.lastPrice)
            binding.tvMinPrice.text = df.format(item.minPrice)
            binding.tvMaxPrice.text = df.format(item.maxPrice)

            // تغییرات
            val changeColor = if (item.closePriceChangePercent >= 0) {
                Color.parseColor("#00C853")
            } else {
                Color.parseColor("#FF1744")
            }
            binding.tvChangePercentDetail.setTextColor(changeColor)
            binding.tvChangePercentDetail.text = String.format(Locale.US, "%.2f%%", item.closePriceChangePercent)

            // معاملات
            binding.tvTradeCount.text = df.format(item.tradeCount)
            binding.tvTradeVolume.text = df.format(item.tradeVolume)
            binding.tvTradeValue.text = df.format(item.tradeValue)

            // اطلاعات سهام
            binding.tvTotalShares.text = df.format(item.totalShares)
            binding.tvMarketValue.text = df.format(item.marketValue)
            binding.tvEps.text = String.format(Locale.US, "%.2f", item.eps)
            binding.tvPe.text = String.format(Locale.US, "%.2f", item.pe)

            // خریداران و فروشندگان
            binding.tvBuyIndividual.text = "${df.format(item.buyIndividualCount)} (${df.format(item.buyIndividualVolume)})"
            binding.tvBuyInstitutional.text = "${df.format(item.buyInstitutionalCount)} (${df.format(item.buyInstitutionalVolume)})"
            binding.tvSellIndividual.text = "${df.format(item.sellIndividualCount)} (${df.format(item.sellIndividualVolume)})"
            binding.tvSellInstitutional.text = "${df.format(item.sellInstitutionalCount)} (${df.format(item.sellInstitutionalVolume)})"

            // صف‌های خرید
            binding.tvBuyRow1.text = formatOrderRow(item.buyRows.getOrNull(0))
            binding.tvBuyRow2.text = formatOrderRow(item.buyRows.getOrNull(1))
            binding.tvBuyRow3.text = formatOrderRow(item.buyRows.getOrNull(2))
            binding.tvBuyRow4.text = formatOrderRow(item.buyRows.getOrNull(3))
            binding.tvBuyRow5.text = formatOrderRow(item.buyRows.getOrNull(4))

            // صف‌های فروش
            binding.tvSellRow1.text = formatOrderRow(item.sellRows.getOrNull(0))
            binding.tvSellRow2.text = formatOrderRow(item.sellRows.getOrNull(1))
            binding.tvSellRow3.text = formatOrderRow(item.sellRows.getOrNull(2))
            binding.tvSellRow4.text = formatOrderRow(item.sellRows.getOrNull(3))
            binding.tvSellRow5.text = formatOrderRow(item.sellRows.getOrNull(4))

            binding.btnClose.setOnClickListener {
                onToggle(position)
            }
        }

        private fun formatOrderRow(row: TehranSTOCK.OrderRow?): String {
            return if (row != null && row.price > 0) {
                "${df.format(row.count)} | ${df.format(row.volume)} | ${df.format(row.price)}"
            } else {
                "-"
            }
        }
    }

    class DiffCallback : DiffUtil.ItemCallback<TehranSTOCK>() {
        override fun areItemsTheSame(old: TehranSTOCK, new: TehranSTOCK) = old.id == new.id
        override fun areContentsTheSame(old: TehranSTOCK, new: TehranSTOCK) = old == new
    }
}