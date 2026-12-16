package ir.mjahmadi.bazarban.ai.ui.auth

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.appcompat.app.AlertDialog
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import ir.mjahmadi.bazarban.ai.MainActivity
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.VipGateNav
import ir.mjahmadi.bazarban.ai.data.api.AuthApi
import ir.mjahmadi.bazarban.ai.data.api.LoginDeviceMismatchException
import ir.mjahmadi.bazarban.ai.databinding.FragmentLoginBinding
import ir.mjahmadi.bazarban.ai.ui.loading.BrandButtonLoading
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingDialog
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingMode
import ir.mjahmadi.bazarban.ai.utils.DeviceInfo
import ir.mjahmadi.bazarban.ai.utils.ErrorMessages
import ir.mjahmadi.bazarban.ai.utils.ToastUtils
import ir.mjahmadi.bazarban.ai.vip.AuthManager
import ir.mjahmadi.bazarban.ai.vip.VipManager
import kotlinx.coroutines.launch

class LoginFragment : Fragment() {

    private var _binding: FragmentLoginBinding? = null
    private val binding get() = _binding!!

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentLoginBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        binding.btnLoginGoRegister.setOnClickListener {
            val gate = parentFragment as? AuthGateFragment
            if (gate != null) {
                gate.selectRegisterTab()
            } else {
                VipGateNav.goToRegister(requireActivity().supportFragmentManager)
            }
        }
        binding.btnLoginSubmit.setOnClickListener { login() }
        binding.btnLoginChangePassword.setOnClickListener { showChangePassword() }
    }

    private fun login() {
        val phone = binding.etLoginPhone.text.toString().trim()
        val password = binding.etLoginPassword.text.toString()
        if (phone.isEmpty() || password.isEmpty()) {
            showStatus("شماره همراه و رمز عبور را وارد کنید", true)
            return
        }
        BrandButtonLoading.start(binding.btnLoginSubmit)
        val loading = BrandLoadingDialog.show(
            requireContext(),
            BrandLoadingMode.AUTH_RETURNING,
            "درحال ورود به حساب کاربری ..."
        )
        lifecycleScope.launch {
            val deviceId = DeviceInfo.getDeviceId(requireContext())
            AuthApi.login(phone, password, deviceId).fold(
                onSuccess = { user ->
                    BrandLoadingDialog.dismiss(loading)
                    BrandButtonLoading.stop(binding.btnLoginSubmit)
                    val authManager = AuthManager(requireContext())
                    val vipManager = VipManager(requireContext())
                    authManager.save(user)
                    authManager.markLoggedIn()
                    vipManager.clearLogout()
                    if (user.subscribed) {
                        vipManager.activateFromServer(true, user.expiresAt?.times(1000L))
                    } else {
                        vipManager.deactivateVip()
                    }
                    if (user.fullName.isNotBlank() || user.phone.isNotBlank()) {
                        vipManager.saveSubscriptionInfo(user.fullName, user.phone, "")
                    }
                    ToastUtils.success(requireContext(), "ورود با موفقیت انجام شد")
                    val callback = parentFragment as? AuthGateFragment.AuthCallback
                    if (callback != null) {
                        callback.onAuthSuccess(user)
                    } else {
                        (activity as? MainActivity)?.onAuthDone()
                    }
                },
                onFailure = { e ->
                    BrandLoadingDialog.dismiss(loading)
                    BrandButtonLoading.stop(binding.btnLoginSubmit)
                    if (e is LoginDeviceMismatchException) {
                        showDeviceMismatchDialog(phone)
                    } else {
                        showStatus(ErrorMessages.from(e), true)
                    }
                }
            )
        }
    }

    private fun showChangePassword() {
        val phone = binding.etLoginPhone.text.toString().trim()
        if (phone.isBlank()) {
            showStatus("ابتدا شماره همراه ثبت شده را وارد کنید", true)
            return
        }
        RecoveryDialogHelper.show(
            fragment = this,
            phone = phone,
            purpose = "password",
            secretHint = "رمز عبور جدید",
            actionLabel = "تغییر رمز"
        ) { token, newPassword ->
            lifecycleScope.launch {
                val loading = BrandLoadingDialog.show(
                    requireContext(),
                    BrandLoadingMode.PASSWORD_UPDATE,
                    "در حال به‌روزرسانی و ایمن‌سازی رمز ورود..."
                )
                AuthApi.resetPassword(phone, token, newPassword).fold(
                    onSuccess = { result ->
                        BrandLoadingDialog.dismiss(loading)
                        showStatus(result.message, !result.success)
                        if (result.success) ToastUtils.success(requireContext(), result.message)
                    },
                    onFailure = { e ->
                        BrandLoadingDialog.dismiss(loading)
                        showStatus(ErrorMessages.from(e), true)
                    }
                )
            }
        }
    }

    private fun showDeviceMismatchDialog(phone: String) {
        if (!isAdded || _binding == null) return
        AlertDialog.Builder(requireContext(), R.style.BazarbanDialog)
            .setTitle("عدم تطابق دستگاه")
            .setMessage(
                "شناسه دستگاه با شناسه ثبت شده مطابقت ندارد ، " +
                    "آیا میخواهید حساب کاربری به این دستگاه منتقل شود؟"
            )
            .setPositiveButton("بله") { _, _ -> showTransferDevice(phone) }
            .setNegativeButton("خیر", null)
            .show()
    }

    private fun showTransferDevice(phone: String) {
        RecoveryDialogHelper.show(
            fragment = this,
            phone = phone,
            purpose = "transfer",
            secretHint = null,
            actionLabel = "تایید و انتقال"
        ) { token, _ ->
            lifecycleScope.launch {
                val deviceId = DeviceInfo.getDeviceId(requireContext())
                val loading = BrandLoadingDialog.show(
                    requireContext(),
                    BrandLoadingMode.DEVICE_SYNC,
                    "در حال ثبت و همگام‌سازی شناسه دستگاه جدید..."
                )
                AuthApi.transferDevice(phone, token, deviceId).fold(
                    onSuccess = { result ->
                        BrandLoadingDialog.dismiss(loading)
                        showStatus(result.message, !result.success)
                        if (result.success) {
                            ToastUtils.info(requireContext(), "لطفاً مجدداً وارد شوید")
                        }
                    },
                    onFailure = { e ->
                        BrandLoadingDialog.dismiss(loading)
                        showStatus(ErrorMessages.from(e), true)
                    }
                )
            }
        }
    }

    private fun showStatus(message: String, isError: Boolean) {
        if (_binding == null) return
        binding.tvLoginStatus.text = message
        binding.tvLoginStatus.setTextColor(
            requireContext().getColor(
                if (isError) android.R.color.holo_red_light
                else android.R.color.holo_green_light
            )
        )
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }

    companion object {
        fun newInstance(): LoginFragment = LoginFragment()
    }
}
