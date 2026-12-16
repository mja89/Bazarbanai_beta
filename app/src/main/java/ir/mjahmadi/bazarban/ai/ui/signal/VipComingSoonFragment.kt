package ir.mjahmadi.bazarban.ai.ui.signal

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.fragment.app.Fragment
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.databinding.FragmentVipComingSoonBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader

class VipComingSoonFragment : Fragment() {

    private var _binding: FragmentVipComingSoonBinding? = null
    private val binding get() = _binding!!

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentVipComingSoonBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        PageHeader.setup(this, view, "", getString(R.string.vip_signals))
        binding.tvComingSoonBadge.text = getString(R.string.vip_coming_soon)
        binding.tvComingSoonMessage.text = getString(R.string.vip_coming_soon_message)
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }

    companion object {
        fun newInstance(): VipComingSoonFragment = VipComingSoonFragment()
    }
}
