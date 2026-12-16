package ir.mjahmadi.bazarban.ai.ui.auth

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.fragment.app.Fragment
import com.google.android.material.tabs.TabLayout
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.api.AuthUser
import ir.mjahmadi.bazarban.ai.databinding.FragmentAuthGateBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader

class AuthGateFragment : Fragment() {

    private var _binding: FragmentAuthGateBinding? = null
    private val binding get() = _binding!!

    interface AuthCallback {
        fun onAuthSuccess(user: AuthUser)
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentAuthGateBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        PageHeader.setup(this, view, "🔐", "خوش آمدید")
        view.findViewById<android.widget.TextView>(R.id.tvHeaderSubtitle).apply {
            text = "برای ادامه، وارد شوید یا ثبت نام کنید"
            visibility = View.VISIBLE
        }
        if (binding.authTabs.tabCount == 0) {
            binding.authTabs.addTab(binding.authTabs.newTab().setText("ثبت نام"))
            binding.authTabs.addTab(binding.authTabs.newTab().setText("ورود"))
        }
        binding.authTabs.addOnTabSelectedListener(object : TabLayout.OnTabSelectedListener {
            override fun onTabSelected(tab: TabLayout.Tab) {
                showTab(tab.position)
            }
            override fun onTabUnselected(tab: TabLayout.Tab) = Unit
            override fun onTabReselected(tab: TabLayout.Tab) = Unit
        })
        if (savedInstanceState == null) {
            showTab(0)
        }
    }

    fun selectRegisterTab() {
        binding.authTabs.getTabAt(0)?.select()
    }

    fun selectLoginTab() {
        binding.authTabs.getTabAt(1)?.select()
    }

    private fun showTab(position: Int) {
        val fragment = if (position == 0) RegisterFragment.newInstance() else LoginFragment.newInstance()
        childFragmentManager.beginTransaction()
            .replace(R.id.authTabContainer, fragment)
            .commitAllowingStateLoss()
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }

    companion object {
        fun newInstance(): AuthGateFragment = AuthGateFragment()
    }
}
