package ir.mjahmadi.bazarban.ai.ui.crypto

import android.graphics.Color
import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import ir.mjahmadi.bazarban.ai.data.db.entity.CryptoEntity
import ir.mjahmadi.bazarban.ai.databinding.ItemCryptoBinding
import ir.mjahmadi.bazarban.ai.utils.PriceFormat
import java.util.Locale

class CryptoAdapter : ListAdapter<CryptoEntity, CryptoAdapter.ViewHolder>(DiffCallback()) {

    var onItemClick: ((CryptoEntity) -> Unit)? = null

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val binding = ItemCryptoBinding.inflate(
            LayoutInflater.from(parent.context), parent, false
        )
        return ViewHolder(binding, onItemClick)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        holder.bind(getItem(position))
    }

    class ViewHolder(
        private val binding: ItemCryptoBinding,
        private val onItemClick: ((CryptoEntity) -> Unit)?
    ) : RecyclerView.ViewHolder(binding.root) {

        fun bind(crypto: CryptoEntity) {
            binding.tvSymbol.text = displaySymbol(crypto)
            binding.tvNameFa.text = crypto.nameFa
            binding.tvPrice.text = formatPrice(crypto.price)
            binding.root.setOnClickListener { onItemClick?.invoke(crypto) }

            val changeColor = if (crypto.changePercent24h >= 0)
                Color.parseColor("#00C853")
            else
                Color.parseColor("#FF1744")
            binding.tvChange.setTextColor(changeColor)

            val changeText = String.format(Locale.US, "%.2f%%", crypto.changePercent24h)
            binding.tvChange.text = if (crypto.changePercent24h >= 0) "+$changeText" else changeText
        }

        private fun displaySymbol(crypto: CryptoEntity): String {
            val cleaned = crypto.symbol.trim().uppercase(Locale.US)
                .replace("-", "")
                .replace("_", "")
                .removeSuffix("USDT")
                .removeSuffix("BUSD")
            if (cleaned.isNotBlank() && cleaned.all { it.isLetterOrDigit() }) return cleaned
            val fallback = crypto.id.trim().uppercase(Locale.US)
            return fallback.ifBlank { "—" }
        }

        private fun formatPrice(price: Double): String {
            return if (price >= 1) {
                "$" + String.format(Locale.US, "%,.2f", price)
            } else {
                "$" + PriceFormat.format(price)
            }
        }
    }

    class DiffCallback : DiffUtil.ItemCallback<CryptoEntity>() {
        override fun areItemsTheSame(old: CryptoEntity, new: CryptoEntity) = old.id == new.id
        override fun areContentsTheSame(old: CryptoEntity, new: CryptoEntity) = old == new
    }
}
