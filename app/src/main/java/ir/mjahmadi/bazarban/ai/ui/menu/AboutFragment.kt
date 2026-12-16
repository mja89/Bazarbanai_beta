package ir.mjahmadi.bazarban.ai.ui.menu

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.fragment.app.Fragment
import ir.mjahmadi.bazarban.ai.BuildConfig
import ir.mjahmadi.bazarban.ai.databinding.FragmentAboutBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader

class AboutFragment : Fragment() {

    private var _binding: FragmentAboutBinding? = null
    private val binding get() = _binding!!

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentAboutBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        PageHeader.setup(this, view, "ℹ️", "درباره ما")

        binding.tvAboutBody.text = "بازاربان هوشمند، دستیار هوشمند تحلیل بازارهای مالی ایران و جهان است. " +
            "این اپ سیگنال‌های معاملاتی، تحلیل هوشمند بازار و قیمت‌های لحظه‌ای طلا، دلار، کریپتو و بورس را ارائه می‌دهد.\n\n" +
            "سیگنال‌ها صرفاً تحلیلی و بر پایه داده‌های تکنیکال هستند و تضمینی برای سود نیستند. " +
            "مسئولیت هرگونه معامله بر عهده کاربر است."
        binding.tvVersion.text = "نسخه ${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})"
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }
}
