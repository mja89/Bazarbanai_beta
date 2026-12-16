package ir.mjahmadi.bazarban.ai.ui.signal

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.appcompat.app.AlertDialog
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import ir.mjahmadi.bazarban.ai.BuildConfig
import ir.mjahmadi.bazarban.ai.MainActivity
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.api.AuthApi
import ir.mjahmadi.bazarban.ai.databinding.FragmentUserProfileBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader
import ir.mjahmadi.bazarban.ai.ui.auth.RecoveryDialogHelper
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingDialog
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingMode
import ir.mjahmadi.bazarban.ai.utils.DeviceInfo
import ir.mjahmadi.bazarban.ai.utils.ErrorMessages
import ir.mjahmadi.bazarban.ai.utils.PersianDateUtils
import ir.mjahmadi.bazarban.ai.utils.ToastUtils
import ir.mjahmadi.bazarban.ai.vip.AuthManager
import ir.mjahmadi.bazarban.ai.vip.VipManager
import kotlinx.coroutines.launch

class UserProfileFragment : Fragment() {

    private var _binding: FragmentUserProfileBinding? = null
    private val binding get() = _binding!!
    private val vipManager by lazy { VipManager(requireContext()) }
    private var loggingOut = false

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentUserProfileBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        PageHeader.setup(this, view, "👤", "پروفایل کاربر")
        setupButtons()
        bindProfile()
        refreshFromServer()
    }

    override fun onResume() {
        super.onResume()
        if (_binding != null) refreshFromServer()
    }

    private fun setupButtons() {
        if (!BuildConfig.VIP_SIGNALS_ENABLED) {
            binding.btnRenew.visibility = View.GONE
            binding.btnTransferDevice.visibility = View.GONE
            binding.tvProfileExpiryLabel.visibility = View.GONE
            binding.tvProfileExpiry.visibility = View.GONE
        }
        binding.btnEditName.setOnClickListener { editName() }
        binding.btnEditEmail.setOnClickListener { editEmail() }
        binding.btnChangePassword.setOnClickListener { showChangePassword() }
        binding.btnTransferDevice.setOnClickListener { showTransferDevice() }
        binding.btnRenew.setOnClickListener {
            requireActivity().supportFragmentManager.beginTransaction()
                .replace(R.id.fragmentContainer, VipGateFragment.newInstance(allowVip = true))
                .addToBackStack(null)
                .commit()
        }
        binding.btnLogout.setOnClickListener { confirmLogout() }
    }

    private fun bindProfile() {
        val authManager = AuthManager(requireContext())
        val name = vipManager.getSubscriptionName().ifBlank { authManager.fullName() }
        val phone = vipManager.getSubscriptionPhone().ifBlank { authManager.phone() }
        binding.tvProfileName.text = name.ifBlank { "—" }
        binding.tvProfileEmail.text = authManager.email().ifBlank { "—" }
        binding.tvProfilePhone.text = phone.ifBlank { "—" }

        val expiresAt = vipManager.getExpiresAt()
        binding.tvProfileExpiry.text = if (expiresAt == VipManager.UNLIMITED) {
            "اشتراک دائمی"
        } else {
            PersianDateUtils.formatJalaliDateTime(expiresAt) ?: "—"
        }
    }

    private fun refreshFromServer() {
        lifecycleScope.launch {
            val deviceId = DeviceInfo.getDeviceId(requireContext())
            val user = AuthApi.getMe(deviceId).getOrNull() ?: return@launch
            AuthManager(requireContext()).save(user)
            vipManager.syncFromServer(user.subscribed, user.expiresAt?.times(1000L))
            if (user.fullName.isNotBlank() || user.phone.isNotBlank()) {
                vipManager.saveSubscriptionInfo(user.fullName, user.phone, "")
            }
            bindProfile()
        }
    }

    private fun editName() {
        val current = binding.tvProfileName.text.toString().takeUnless { it == "—" }.orEmpty()
        showEditDialog("ویرایش نام و نام خانوادگی", "نام و نام خانوادگی", current) { value ->
            saveProfile(value, AuthManager(requireContext()).email())
        }
    }

    private fun editEmail() {
        val current = binding.tvProfileEmail.text.toString().takeUnless { it == "—" }.orEmpty()
        showEditDialog("ویرایش ایمیل", "ایمیل", current) { value ->
            saveProfile(AuthManager(requireContext()).fullName(), value)
        }
    }

    private fun showEditDialog(
        title: String,
        hint: String,
        current: String,
        onSave: (String) -> Unit
    ) {
        val input = TextInputEditText(requireContext()).apply {
            setText(current)
            setSelection(text?.length ?: 0)
        }
        val inputLayout = TextInputLayout(requireContext()).apply {
            this.hint = hint
            boxBackgroundMode = TextInputLayout.BOX_BACKGROUND_OUTLINE
            addView(input)
        }
        val container = FrameLayout(requireContext()).apply {
            setPadding(dp(20), dp(8), dp(20), 0)
            addView(inputLayout)
        }
        AlertDialog.Builder(requireContext(), R.style.BazarbanDialog)
            .setTitle(title)
            .setView(container)
            .setPositiveButton("ذخیره") { _, _ ->
                onSave(input.text?.toString()?.trim().orEmpty())
            }
            .setNegativeButton("انصراف", null)
            .show()
    }

    private fun saveProfile(fullName: String, email: String) {
        if (fullName.isBlank()) {
            ToastUtils.error(requireContext(), "نام و نام خانوادگی را وارد کنید")
            return
        }
        val loading = BrandLoadingDialog.show(
            requireContext(),
            BrandLoadingMode.PROFILE_UPDATE,
            "در حال ذخیره اطلاعات کاربری..."
        )
        lifecycleScope.launch {
            val deviceId = DeviceInfo.getDeviceId(requireContext())
            AuthApi.updateProfile(deviceId, fullName, email).fold(
                onSuccess = { user ->
                    BrandLoadingDialog.dismiss(loading)
                    AuthManager(requireContext()).save(user)
                    vipManager.saveSubscriptionInfo(
                        user.fullName,
                        user.phone,
                        vipManager.getRecoveryCode()
                    )
                    bindProfile()
                    ToastUtils.success(requireContext(), "اطلاعات پروفایل ذخیره شد")
                },
                onFailure = { e ->
                    BrandLoadingDialog.dismiss(loading)
                    ToastUtils.error(requireContext(), ErrorMessages.from(e))
                }
            )
        }
    }

    private fun dp(value: Int): Int =
        (value * resources.displayMetrics.density).toInt()

    private fun showChangePassword() {
        val phone = AuthManager(requireContext()).phone()
        if (phone.isBlank()) {
            ToastUtils.info(requireContext(), "شماره ثبت شده یافت نشد؛ دوباره وارد شوید")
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
                AuthApi.resetPassword(phone, token, newPassword).fold(
                    onSuccess = { result ->
                        if (result.success) {
                            ToastUtils.success(requireContext(), result.message)
                        } else {
                            ToastUtils.error(requireContext(), result.message)
                        }
                    },
                    onFailure = { e -> ToastUtils.error(requireContext(), ErrorMessages.from(e)) }
                )
            }
        }
    }

    private fun showTransferDevice() {
        val phone = AuthManager(requireContext()).phone()
        if (phone.isBlank()) {
            ToastUtils.info(requireContext(), "شماره ثبت شده یافت نشد؛ دوباره وارد شوید")
            return
        }
        RecoveryDialogHelper.show(
            fragment = this,
            phone = phone,
            purpose = "transfer",
            secretHint = null,
            actionLabel = "تایید و انتقال"
        ) { token, _ ->
            lifecycleScope.launch {
                val deviceId = DeviceInfo.getDeviceId(requireContext())
                AuthApi.transferDevice(phone, token, deviceId).fold(
                    onSuccess = { result ->
                        if (!result.success) {
                            ToastUtils.error(requireContext(), result.message)
                            return@fold
                        }
                        val user = AuthApi.getMe(deviceId).getOrNull()
                        if (user != null) {
                            AuthManager(requireContext()).save(user)
                            vipManager.syncFromServer(user.subscribed, user.expiresAt?.times(1000L))
                        }
                        bindProfile()
                        ToastUtils.success(requireContext(), result.message)
                        ToastUtils.info(requireContext(), "لطفاً مجدداً وارد شوید")
                    },
                    onFailure = { e -> ToastUtils.error(requireContext(), ErrorMessages.from(e)) }
                )
            }
        }
    }

    private fun confirmLogout() {
        AlertDialog.Builder(requireContext(), R.style.BazarbanDialog)
            .setTitle("خروج از حساب کاربری")
            .setMessage("آیا از حساب کاربری خارج میشوید؟")
            .setPositiveButton("بله") { _, _ ->
                if (loggingOut) return@setPositiveButton
                loggingOut = true
                binding.btnLogout.isEnabled = false
                val deviceId = DeviceInfo.getDeviceId(requireContext())
                lifecycleScope.launch { runCatching { AuthApi.logout(deviceId) } }
                vipManager.logout()
                AuthManager(requireContext()).clear()
                ToastUtils.info(requireContext(), "از حساب کاربری خارج شدید")
                (activity as? MainActivity)?.onLoggedOut()
            }
            .setNegativeButton("خیر", null)
            .show()
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }

    companion object {
        fun newInstance(): UserProfileFragment = UserProfileFragment()
    }
}
