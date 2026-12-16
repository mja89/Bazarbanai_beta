package ir.mjahmadi.bazarban.ai.ui.auth

import android.os.Bundle
import android.os.CountDownTimer
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import ir.mjahmadi.bazarban.ai.MainActivity
import ir.mjahmadi.bazarban.ai.VipGateNav
import ir.mjahmadi.bazarban.ai.data.api.AuthApi
import ir.mjahmadi.bazarban.ai.databinding.FragmentRegisterBinding
import ir.mjahmadi.bazarban.ai.ui.loading.BrandButtonLoading
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingDialog
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingMode
import ir.mjahmadi.bazarban.ai.utils.DeviceInfo
import ir.mjahmadi.bazarban.ai.utils.ErrorMessages
import ir.mjahmadi.bazarban.ai.utils.OtpCooldown
import ir.mjahmadi.bazarban.ai.utils.ToastUtils
import ir.mjahmadi.bazarban.ai.vip.AuthManager
import ir.mjahmadi.bazarban.ai.vip.VipManager
import kotlinx.coroutines.launch

class RegisterFragment : Fragment() {

    private var _binding: FragmentRegisterBinding? = null
    private val binding get() = _binding!!
    private var phone = ""
    private var verifyToken = ""
    private var otpTimer: CountDownTimer? = null

    private val sendOtpIdleText = "دریافت کد تایید"

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentRegisterBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        binding.btnSendOtp.setOnClickListener { requestOtp() }
        binding.btnVerifyOtp.setOnClickListener { verifyOtp() }
        binding.btnFinishRegister.setOnClickListener { finishRegister() }
        binding.btnGoLogin.setOnClickListener {
            val gate = parentFragment as? AuthGateFragment
            if (gate != null) {
                gate.selectLoginTab()
            } else {
                VipGateNav.goToLogin(requireActivity().supportFragmentManager)
            }
        }
    }

    private fun requestOtp() {
        phone = binding.etAuthPhone.text.toString().trim()
        if (phone.isEmpty()) {
            showStatus("شماره همراه را وارد کنید", true)
            return
        }
        val context = requireContext()
        val cooldownKey = OtpCooldown.key("register", phone)
        val remaining = OtpCooldown.remaining(context, cooldownKey)
        if (remaining > 0L) {
            showStatus(
                "برای درخواست مجدد ${OtpCooldown.format(remaining)} صبر کنید",
                true
            )
            otpTimer?.cancel()
            otpTimer = OtpCooldown.attach(
                binding.btnSendOtp, context, cooldownKey, sendOtpIdleText
            )
            return
        }
        BrandButtonLoading.start(binding.btnSendOtp)
        val otpLoading = BrandLoadingDialog.show(
            requireContext(),
            BrandLoadingMode.OTP_SEND,
            "درحال ارسال کد تایید ..."
        )
        lifecycleScope.launch {
            AuthApi.requestOtp(phone).fold(
                onSuccess = { result ->
                    BrandLoadingDialog.dismiss(otpLoading)
                    BrandButtonLoading.stop(binding.btnSendOtp)
                    if (!result.success) {
                        if (result.retryAfter > 0) {
                            otpTimer?.cancel()
                            OtpCooldown.mark(context, cooldownKey, result.retryAfter.toLong())
                            otpTimer = OtpCooldown.attach(
                                binding.btnSendOtp, context, cooldownKey, sendOtpIdleText
                            )
                        }
                        showStatus(result.message, true)
                        return@fold
                    }
                    otpTimer?.cancel()
                    otpTimer = OtpCooldown.begin(
                        binding.btnSendOtp,
                        context,
                        cooldownKey,
                        sendOtpIdleText,
                        result.retryAfter.toLong().takeIf { it > 0 }
                            ?: OtpCooldown.DEFAULT_SECONDS
                    )
                    binding.llOtpArea.visibility = View.VISIBLE
                    val mockNote = if (result.mock && result.devCode.isNotBlank()) {
                        "\nکد تست: ${result.devCode}"
                    } else ""
                    showStatus(result.message + mockNote, false)
                },
                onFailure = { e ->
                    BrandLoadingDialog.dismiss(otpLoading)
                    BrandButtonLoading.stop(binding.btnSendOtp)
                    showStatus(ErrorMessages.from(e), true)
                }
            )
        }
    }

    private fun verifyOtp() {
        val code = binding.etAuthOtp.text.toString().trim()
        if (code.length != 4) {
            showStatus("کد تایید باید ۴ رقم باشد", true)
            return
        }
        BrandButtonLoading.start(binding.btnVerifyOtp)
        val verifyLoading = BrandLoadingDialog.show(
            requireContext(),
            BrandLoadingMode.OTP_VERIFY,
            "درحال اعتبارسنجی ..."
        )
        lifecycleScope.launch {
            AuthApi.verifyOtp(phone, code).fold(
                onSuccess = { result ->
                    BrandLoadingDialog.dismiss(verifyLoading)
                    BrandButtonLoading.stop(binding.btnVerifyOtp)
                    if (!result.success || result.verifyToken.isBlank()) {
                        showStatus(result.message, true)
                        return@fold
                    }
                    verifyToken = result.verifyToken
                    binding.llProfileArea.visibility = View.VISIBLE
                    showStatus(result.message, false)
                },
                onFailure = { e ->
                    BrandLoadingDialog.dismiss(verifyLoading)
                    BrandButtonLoading.stop(binding.btnVerifyOtp)
                    showStatus(ErrorMessages.from(e), true)
                }
            )
        }
    }

    private fun finishRegister() {
        val fullName = binding.etAuthFullName.text.toString().trim()
        val email = binding.etAuthEmail.text.toString().trim()
        val password = binding.etAuthPassword.text.toString()
        if (fullName.isEmpty()) {
            showStatus("نام و نام خانوادگی را وارد کنید", true)
            return
        }
        if (password.length < 8) {
            showStatus("رمز عبور باید حداقل ۸ کاراکتر باشد", true)
            return
        }
        BrandButtonLoading.start(binding.btnFinishRegister)
        val loading = BrandLoadingDialog.show(
            requireContext(),
            BrandLoadingMode.AUTH_INITIAL,
            "در حال ایجاد فضای کاری و احراز هویت..."
        )
        lifecycleScope.launch {
            val deviceId = DeviceInfo.getDeviceId(requireContext())
            AuthApi.register(verifyToken, fullName, email, password, deviceId).fold(
                onSuccess = { user ->
                    BrandLoadingDialog.dismiss(loading)
                    BrandButtonLoading.stop(binding.btnFinishRegister)
                    val authManager = AuthManager(requireContext())
                    authManager.save(user)
                    authManager.markLoggedIn()
                    val vipManager = VipManager(requireContext())
                    vipManager.clearLogout()
                    if (user.subscribed) {
                        vipManager.activateFromServer(true, user.expiresAt?.times(1000L))
                    } else {
                        vipManager.deactivateVip()
                    }
                    ToastUtils.success(requireContext(), "ثبت نام با موفقیت انجام شد")
                    val callback = parentFragment as? AuthGateFragment.AuthCallback
                    if (callback != null) {
                        callback.onAuthSuccess(user)
                    } else {
                        (activity as? MainActivity)?.onAuthDone()
                    }
                },
                onFailure = { e ->
                    BrandLoadingDialog.dismiss(loading)
                    BrandButtonLoading.stop(binding.btnFinishRegister)
                    showStatus(ErrorMessages.from(e), true)
                }
            )
        }
    }

    private fun showStatus(message: String, isError: Boolean) {
        if (_binding == null) return
        binding.tvAuthStatus.text = message
        binding.tvAuthStatus.setTextColor(
            requireContext().getColor(
                if (isError) android.R.color.holo_red_light
                else android.R.color.holo_green_light
            )
        )
    }

    override fun onDestroyView() {
        otpTimer?.cancel()
        otpTimer = null
        super.onDestroyView()
        _binding = null
    }

    companion object {
        fun newInstance(): RegisterFragment = RegisterFragment()
    }
}
