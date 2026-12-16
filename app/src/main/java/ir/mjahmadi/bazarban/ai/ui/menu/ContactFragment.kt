package ir.mjahmadi.bazarban.ai.ui.menu

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.fragment.app.Fragment
import ir.mjahmadi.bazarban.ai.databinding.FragmentContactBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader

class ContactFragment : Fragment() {

    private var _binding: FragmentContactBinding? = null
    private val binding get() = _binding!!

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentContactBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        PageHeader.setup(this, view, "📞", "تماس با ما")

        binding.tvTelegram.text = TELEGRAM
        binding.tvEmail.text = EMAIL
        binding.tvSite.text = SITE

        binding.cardTelegram.setOnClickListener { openLink("https://t.me/$TELEGRAM") }
        binding.cardEmail.setOnClickListener { openLink("mailto:$EMAIL") }
        binding.cardSite.setOnClickListener { openLink(SITE) }
    }

    private fun openLink(url: String) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        } catch (_: Exception) {
            if (isAdded) Toast.makeText(requireContext(), "برنامه‌ای برای باز کردن پیدا نشد", Toast.LENGTH_SHORT).show()
        }
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }

    companion object {
        private const val TELEGRAM = "mjahmadi"
        private const val EMAIL = "redacted@example.com"
        private const val SITE = "https://mjahmadi.ir"
    }
}
