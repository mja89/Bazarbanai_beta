package ir.mjahmadi.bazarban.ai.ui.forex

import android.graphics.Color
import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import ir.mjahmadi.bazarban.ai.data.db.entity.ForexEntity
import ir.mjahmadi.bazarban.ai.databinding.ItemForexBinding
import java.util.Locale

class ForexAdapter : ListAdapter<ForexEntity, ForexAdapter.ViewHolder>(DiffCallback()) {

    var onItemClick: ((ForexEntity) -> Unit)? = null

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val binding = ItemForexBinding.inflate(
            LayoutInflater.from(parent.context), parent, false
        )
        return ViewHolder(binding, onItemClick)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        holder.bind(getItem(position))
    }

    class ViewHolder(
        private val binding: ItemForexBinding,
        private val onItemClick: ((ForexEntity) -> Unit)?
    ) : RecyclerView.ViewHolder(binding.root) {

        fun bind(forex: ForexEntity) {
            binding.tvPair.text = forex.pair
            binding.tvNameFa.text = forex.nameFa
            binding.tvRate.text = String.format(Locale.US, "%,.2f", forex.rate)
            binding.root.setOnClickListener { onItemClick?.invoke(forex) }

            val changeColor = if (forex.changePercent >= 0)
                Color.parseColor("#00C853")
            else
                Color.parseColor("#FF1744")
            binding.tvChange.setTextColor(changeColor)
            val changeText = String.format(Locale.US, "%.2f%%", forex.changePercent)
            binding.tvChange.text = if (forex.changePercent >= 0) "+$changeText" else changeText
        }
    }

    class DiffCallback : DiffUtil.ItemCallback<ForexEntity>() {
        override fun areItemsTheSame(old: ForexEntity, new: ForexEntity) = old.pair == new.pair
        override fun areContentsTheSame(old: ForexEntity, new: ForexEntity) = old == new
    }
}
