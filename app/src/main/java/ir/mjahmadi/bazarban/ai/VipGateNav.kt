package ir.mjahmadi.bazarban.ai

import androidx.fragment.app.FragmentManager
import ir.mjahmadi.bazarban.ai.ui.auth.LoginFragment
import ir.mjahmadi.bazarban.ai.ui.auth.RegisterFragment
import ir.mjahmadi.bazarban.ai.ui.signal.SignalFragment
import ir.mjahmadi.bazarban.ai.ui.signal.VipGateFragment

/**
 * ناوبری بین دو صفحه‌ی مجزای VIP: سیگنال (وضعیت ۱) و خرید/فعال‌سازی (وضعیت ۰).
 * هر دو تعویض بدون back stack انجام می‌شوند تا بین این دو صفحه حلقه ایجاد نشود.
 */
object VipGateNav {

    fun goToSignals(manager: FragmentManager) {
        manager.beginTransaction()
            .replace(R.id.fragmentContainer, SignalFragment())
            .commit()
    }

    fun goToGate(manager: FragmentManager) {
        manager.beginTransaction()
            .replace(R.id.fragmentContainer, VipGateFragment.newInstance())
            .commit()
    }

    fun goToRegister(manager: FragmentManager) {
        manager.beginTransaction()
            .replace(R.id.fragmentContainer, RegisterFragment.newInstance())
            .addToBackStack(null)
            .commit()
    }

    fun goToLogin(manager: FragmentManager) {
        manager.beginTransaction()
            .replace(R.id.fragmentContainer, LoginFragment.newInstance())
            .addToBackStack(null)
            .commit()
    }
}
