package ir.mjahmadi.bazarban.ai.ui.gold

import android.graphics.Color
import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import ir.mjahmadi.bazarban.ai.data.db.entity.IranMarketEntity
import ir.mjahmadi.bazarban.ai.databinding.ItemIranMarketBinding
import java.util.Locale

class GoldAdapter : ListAdapter<IranMarketEntity, GoldAdapter.ViewHolder>(DiffCallback()) {

    var onItemClick: ((IranMarketEntity) -> Unit)? = null

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val binding = ItemIranMarketBinding.inflate(
            LayoutInflater.from(parent.context), parent, false
        )
        return ViewHolder(binding, onItemClick)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        holder.bind(getItem(position))
    }

    class ViewHolder(
        private val binding: ItemIranMarketBinding,
        private val onItemClick: ((IranMarketEntity) -> Unit)?
    ) : RecyclerView.ViewHolder(binding.root) {

        fun bind(item: IranMarketEntity) {
            binding.tvIcon.text = item.icon
            binding.tvName.text = item.name
            binding.root.setOnClickListener { onItemClick?.invoke(item) }

            val priceText = if (item.id == "ons") {
                "$${String.format(Locale.US, "%,.2f", item.price)}"
            } else {
                String.format(Locale.US, "%,.0f تومان", item.price)
            }
            binding.tvPrice.text = priceText

            val changeColor = if (item.changePercent >= 0)
                Color.parseColor("#00C853")
            else
                Color.parseColor("#FF1744")
            binding.tvChange.setTextColor(changeColor)
            val changeText = String.format(Locale.US, "%.2f%%", item.changePercent)
            binding.tvChange.text = if (item.changePercent >= 0) "+$changeText" else changeText
        }
    }

    class DiffCallback : DiffUtil.ItemCallback<IranMarketEntity>() {
        override fun areItemsTheSame(old: IranMarketEntity, new: IranMarketEntity) = old.id == new.id
        override fun areContentsTheSame(old: IranMarketEntity, new: IranMarketEntity) = old == new
    }
}
