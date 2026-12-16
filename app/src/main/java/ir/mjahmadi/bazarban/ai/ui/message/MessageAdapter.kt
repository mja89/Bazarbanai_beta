package ir.mjahmadi.bazarban.ai.ui.message

import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.db.entity.MessageEntity
import ir.mjahmadi.bazarban.ai.utils.PersianDateUtils
import org.json.JSONArray

class MessageAdapter(
    private val onSendReply: (MessageEntity, String) -> Unit
) : ListAdapter<MessageEntity, MessageAdapter.ViewHolder>(DiffCallback()) {

    class ViewHolder(view: View) : RecyclerView.ViewHolder(view) {
        val tvScope: TextView = view.findViewById(R.id.tvScope)
        val tvDate: TextView = view.findViewById(R.id.tvDate)
        val tvTitle: TextView = view.findViewById(R.id.tvTitle)
        val tvBody: TextView = view.findViewById(R.id.tvBody)
        val tvReplies: TextView = view.findViewById(R.id.tvReplies)
        val llReplyBox: LinearLayout = view.findViewById(R.id.llReplyBox)
        val etReply: EditText = view.findViewById(R.id.etReply)
        val btnSendReply: MaterialButton = view.findViewById(R.id.btnSendReply)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val view = LayoutInflater.from(parent.context).inflate(R.layout.item_message, parent, false)
        return ViewHolder(view)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        val msg = getItem(position)
        val ctx = holder.itemView.context
        if (msg.scope == "public") {
            holder.tvScope.text = "عمومی"
            holder.tvScope.setTextColor(ContextCompat.getColor(ctx, R.color.up_green))
        } else {
            holder.tvScope.text = "خصوصی"
            holder.tvScope.setTextColor(ContextCompat.getColor(ctx, R.color.alert_yellow))
        }
        holder.tvDate.text = PersianDateUtils.formatJalaliDateTime(msg.createdAt) ?: ""
        holder.tvTitle.text = msg.title
        holder.tvBody.text = msg.body

        val replies = parseReplies(msg.repliesJson)
        if (replies.isEmpty()) {
            holder.tvReplies.visibility = View.GONE
        } else {
            holder.tvReplies.visibility = View.VISIBLE
            holder.tvReplies.text = replies.joinToString("\n\n") { "شما: ${it.second}\n${it.first}" }
        }

        if (msg.scope == "private") {
            holder.llReplyBox.visibility = View.VISIBLE
            holder.btnSendReply.setOnClickListener {
                val text = holder.etReply.text.toString().trim()
                if (text.isNotEmpty()) {
                    onSendReply(msg, text)
                    holder.etReply.setText("")
                }
            }
        } else {
            holder.llReplyBox.visibility = View.GONE
            holder.etReply.setText("")
            holder.btnSendReply.setOnClickListener(null)
        }
    }

    private fun parseReplies(json: String): List<Pair<String, String>> {
        return try {
            val arr = JSONArray(json)
            (0 until arr.length()).mapNotNull { i ->
                val o = arr.optJSONObject(i) ?: return@mapNotNull null
                val date = PersianDateUtils.formatJalaliDateTime(o.optLong("created_at", 0)) ?: ""
                date to o.optString("body", "")
            }
        } catch (e: Exception) {
            emptyList()
        }
    }

    class DiffCallback : DiffUtil.ItemCallback<MessageEntity>() {
        override fun areItemsTheSame(oldItem: MessageEntity, newItem: MessageEntity): Boolean =
            oldItem.id == newItem.id

        override fun areContentsTheSame(oldItem: MessageEntity, newItem: MessageEntity): Boolean =
            oldItem == newItem
    }
}
