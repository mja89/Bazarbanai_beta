package ir.mjahmadi.bazarban.ai.ui.signal

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.fragment.app.Fragment
import ir.mjahmadi.bazarban.ai.BuildConfig
import ir.mjahmadi.bazarban.ai.data.notify.AlertPrefs
import ir.mjahmadi.bazarban.ai.data.notify.AlertScheduler
import ir.mjahmadi.bazarban.ai.databinding.FragmentAlertSettingsBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader

class AlertSettingsFragment : Fragment() {

    private var _binding: FragmentAlertSettingsBinding? = null
    private val binding get() = _binding!!
    private lateinit var prefs: AlertPrefs

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentAlertSettingsBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        prefs = AlertPrefs(requireContext())
        PageHeader.setup(this, view, "🔔", "تنظیمات هشدار")

        if (!BuildConfig.VIP_SIGNALS_ENABLED) {
            binding.cardSignalAlerts.visibility = View.GONE
            binding.cardTradeAlerts.visibility = View.GONE
            binding.cardVipAlerts.visibility = View.GONE
            binding.tvAlertFooter.visibility = View.GONE
        }

        binding.swMaster.isChecked = prefs.masterEnabled
        binding.swNewCrypto.isChecked = prefs.newSignalCrypto
        binding.swNewForex.isChecked = prefs.newSignalForex
        binding.swNewTehran.isChecked = prefs.newSignalTehran
        binding.swNearEntry.isChecked = prefs.nearEntry
        binding.swTpSl.isChecked = prefs.tpSl
        binding.swVipExpiry.isChecked = prefs.vipExpiry
        applyMasterState()

        binding.swMaster.setOnCheckedChangeListener { _, on ->
            prefs.masterEnabled = on
            if (on) AlertScheduler.setupOptimal(requireContext())
            else AlertScheduler.cancel(requireContext())
            applyMasterState()
        }
        binding.swNewCrypto.setOnCheckedChangeListener { _, on -> prefs.newSignalCrypto = on }
        binding.swNewForex.setOnCheckedChangeListener { _, on -> prefs.newSignalForex = on }
        binding.swNewTehran.setOnCheckedChangeListener { _, on -> prefs.newSignalTehran = on }
        binding.swNearEntry.setOnCheckedChangeListener { _, on -> prefs.nearEntry = on }
        binding.swTpSl.setOnCheckedChangeListener { _, on -> prefs.tpSl = on }
        binding.swVipExpiry.setOnCheckedChangeListener { _, on -> prefs.vipExpiry = on }
    }

    private fun applyMasterState() {
        val on = binding.swMaster.isChecked
        binding.swNewCrypto.isEnabled = on
        binding.swNewForex.isEnabled = on
        binding.swNewTehran.isEnabled = on
        binding.swNearEntry.isEnabled = on
        binding.swTpSl.isEnabled = on
        binding.swVipExpiry.isEnabled = on
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }
}
