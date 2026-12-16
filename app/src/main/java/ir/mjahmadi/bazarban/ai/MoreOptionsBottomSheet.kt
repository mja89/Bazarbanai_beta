package ir.mjahmadi.bazarban.ai

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.fragment.app.Fragment
import com.google.android.material.bottomsheet.BottomSheetDialogFragment
import ir.mjahmadi.bazarban.ai.BuildConfig
import ir.mjahmadi.bazarban.ai.databinding.BottomSheetMoreOptionsBinding
import ir.mjahmadi.bazarban.ai.ui.alert.SmartAlertFragment
import ir.mjahmadi.bazarban.ai.ui.currency.CurrencyFragment
import ir.mjahmadi.bazarban.ai.ui.gold.GoldFragment
import ir.mjahmadi.bazarban.ai.ui.signal.AlertSettingsFragment
import ir.mjahmadi.bazarban.ai.ui.signal.SignalFragment
import ir.mjahmadi.bazarban.ai.ui.signal.SignalPreviewFragment
import ir.mjahmadi.bazarban.ai.ui.stock.StockFragment

class MoreOptionsBottomSheet : BottomSheetDialogFragment() {

    private var _binding: BottomSheetMoreOptionsBinding? = null
    private val binding get() = _binding!!

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = BottomSheetMoreOptionsBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        binding.btnCurrency.setOnClickListener {
            navigateTo(CurrencyFragment())
        }

        binding.btnGold.setOnClickListener {
            navigateTo(GoldFragment())
        }

        binding.btnStock.setOnClickListener {
            navigateTo(StockFragment())
        }

        binding.btnSignal.setOnClickListener {
            navigateTo(
                if (BuildConfig.VIP_SIGNALS_ENABLED) SignalFragment()
                else ir.mjahmadi.bazarban.ai.ui.signal.VipComingSoonFragment()
            )
        }

        binding.btnSmartAlert.setOnClickListener {
            navigateTo(SmartAlertFragment())
        }

        binding.btnPreview.setOnClickListener {
            navigateTo(SignalPreviewFragment())
        }

        binding.btnAlerts.setOnClickListener {
            navigateTo(AlertSettingsFragment())
        }
    }

    private fun navigateTo(fragment: Fragment) {
        dismiss()
        (activity as? MainActivity)?.let {
            it.supportFragmentManager.beginTransaction()
                .replace(R.id.fragmentContainer, fragment)
                .addToBackStack(null)
                .commit()
        }
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }
}