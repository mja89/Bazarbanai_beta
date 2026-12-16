package ir.mjahmadi.bazarban.ai.ui.message

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.LiveData
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.api.MessageApi
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.MessageEntity
import ir.mjahmadi.bazarban.ai.databinding.FragmentMessagesBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader
import ir.mjahmadi.bazarban.ai.utils.DeviceInfo
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

class MessagesFragment : Fragment() {

    private var _binding: FragmentMessagesBinding? = null
    private val binding get() = _binding!!

    private var adapter: MessageAdapter? = null
    private var messagesLiveData: LiveData<List<MessageEntity>>? = null
    private var sending = false

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentMessagesBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        PageHeader.setup(this, view, "✉️", "صندوق پیام")

        adapter = MessageAdapter { msg, text -> sendReply(msg, text) }
        binding.recyclerView.layoutManager = LinearLayoutManager(requireContext())
        binding.recyclerView.adapter = adapter

        binding.btnTabPublic.setOnClickListener { selectScope("public") }
        binding.btnTabPrivate.setOnClickListener { selectScope("private") }

        selectScope("public")
    }

    private fun selectScope(scope: String) {
        val primary = ContextCompat.getColorStateList(requireContext(), R.color.primary)
        val surface = ContextCompat.getColorStateList(requireContext(), R.color.surface_dark)
        binding.btnTabPublic.backgroundTintList = if (scope == "public") primary else surface
        binding.btnTabPrivate.backgroundTintList = if (scope == "private") primary else surface

        messagesLiveData?.removeObservers(viewLifecycleOwner)
        val live = AppDatabase.getInstance(requireContext()).dao().observeMessages(scope)
        messagesLiveData = live
        live.observe(viewLifecycleOwner) { list ->
            adapter?.submitList(list)
            binding.tvEmpty.visibility = if (list.isEmpty()) View.VISIBLE else View.GONE
        }
    }

    private fun sendReply(msg: MessageEntity, text: String) {
        val ctx = context ?: return
        if (sending) return
        sending = true
        viewLifecycleOwner.lifecycleScope.launch {
            val result = MessageApi.sendReply(DeviceInfo.getDeviceId(ctx), msg.id, text)
            sending = false
            result.fold(
                onSuccess = {
                    val dao = AppDatabase.getInstance(ctx).dao()
                    val current = dao.getMessage(msg.id) ?: return@fold
                    try {
                        val arr = JSONArray(current.repliesJson)
                        arr.put(
                            JSONObject().apply {
                                put("id", it)
                                put("body", text)
                                put("created_at", System.currentTimeMillis())
                            }
                        )
                        dao.updateMessageReplies(msg.id, arr.toString())
                    } catch (_: Exception) {
                    }
                },
                onFailure = {
                    Toast.makeText(ctx, "ارسال پاسخ ناموفق بود", Toast.LENGTH_SHORT).show()
                }
            )
        }
    }

    override fun onDestroyView() {
        messagesLiveData = null
        adapter = null
        _binding = null
        super.onDestroyView()
    }
}
