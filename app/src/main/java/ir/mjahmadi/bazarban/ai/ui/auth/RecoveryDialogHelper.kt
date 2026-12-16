package ir.mjahmadi.bazarban.ai.ui.auth

import android.os.CountDownTimer
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.api.AuthApi
import ir.mjahmadi.bazarban.ai.ui.loading.BrandButtonLoading
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingDialog
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingMode
import ir.mjahmadi.bazarban.ai.utils.ErrorMessages
import ir.mjahmadi.bazarban.ai.utils.OtpCooldown
import kotlinx.coroutines.launch

object RecoveryDialogHelper {

    fun show(
        fragment: Fragment,
        phone: String,
        purpose: String,
        secretHint: String?,
        actionLabel: String,
        onVerified: (String, String) -> Unit
    ) {
        val context = fragment.requireContext()
        val container = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(56, 32, 56, 24)
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
        }

        val tvInfo = TextView(context).apply {
            text = "کد ۴ رقمی به شماره ثبت شده ارسال میشود: $phone"
            textSize = 13f
            setTextColor(context.getColor(R.color.text_secondary))
        }

        val codeLayout = TextInputLayout(context).apply {
            hint = "کد تایید ۴ رقمی"
            boxBackgroundMode = TextInputLayout.BOX_BACKGROUND_NONE
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = 20 }
        }
        val etCode = TextInputEditText(context).apply {
            inputType = InputType.TYPE_CLASS_NUMBER
            maxLines = 1
        }
        codeLayout.addView(etCode)

        val secretLayout = TextInputLayout(context).apply {
            hint = secretHint.orEmpty()
            boxBackgroundMode = TextInputLayout.BOX_BACKGROUND_NONE
            visibility = if (secretHint == null) View.GONE else View.VISIBLE
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = 12 }
        }
        val etSecret = TextInputEditText(context).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            maxLines = 1
        }
        secretLayout.addView(etSecret)

        val btnSend = MaterialButton(context).apply {
            text = "ارسال کد"
            isAllCaps = false
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = 18 }
        }
        val btnConfirm = MaterialButton(context).apply {
            text = actionLabel
            isAllCaps = false
            isEnabled = false
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = 8 }
        }
        val tvStatus = TextView(context).apply {
            textSize = 12f
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = 12 }
        }

        container.addView(tvInfo)
        container.addView(codeLayout)
        container.addView(secretLayout)
        container.addView(btnSend)
        container.addView(btnConfirm)
        container.addView(tvStatus)

        val updateConfirmState = {
            val codeReady = etCode.text?.length == 4
            val secretReady = secretHint == null || !etSecret.text.isNullOrBlank()
            btnConfirm.isEnabled = codeReady && secretReady
        }
        etCode.addTextChangedListener(simpleTextWatcher(updateConfirmState))
        etSecret.addTextChangedListener(simpleTextWatcher(updateConfirmState))

        val dialog = AlertDialog.Builder(context, R.style.BazarbanDialog)
            .setTitle(if (purpose == "password") "تغییر رمز ورود" else "انتقال اشتراک")
            .setView(container)
            .setNegativeButton("بستن", null)
            .create()

        val sendIdleText = "ارسال کد"
        val cooldownKey = OtpCooldown.key(purpose, phone)
        var otpTimer: CountDownTimer? = null

        btnSend.setOnClickListener {
            val remaining = OtpCooldown.remaining(context, cooldownKey)
            if (remaining > 0L) {
                tvStatus.text = "برای درخواست مجدد ${OtpCooldown.format(remaining)} صبر کنید"
                otpTimer?.cancel()
                otpTimer = OtpCooldown.attach(
                    btnSend, context, cooldownKey, sendIdleText
                )
                return@setOnClickListener
            }
            BrandButtonLoading.start(btnSend)
            val sendLoading = BrandLoadingDialog.show(
                context,
                BrandLoadingMode.OTP_SEND,
                "درحال ارسال کد تایید ..."
            )
            fragment.lifecycleScope.launch {
                AuthApi.requestRecovery(phone, purpose).fold(
                    onSuccess = { result ->
                        BrandLoadingDialog.dismiss(sendLoading)
                        BrandButtonLoading.stop(btnSend)
                        if (result.success) {
                            otpTimer?.cancel()
                            otpTimer = OtpCooldown.begin(
                                btnSend,
                                context,
                                cooldownKey,
                                sendIdleText,
                                result.retryAfter.toLong().takeIf { it > 0 }
                                    ?: OtpCooldown.DEFAULT_SECONDS
                            )
                        } else if (result.retryAfter > 0) {
                            otpTimer?.cancel()
                            OtpCooldown.mark(context, cooldownKey, result.retryAfter.toLong())
                            otpTimer = OtpCooldown.attach(
                                btnSend, context, cooldownKey, sendIdleText
                            )
                        }
                        tvStatus.text = result.message
                    },
                    onFailure = { e ->
                        BrandLoadingDialog.dismiss(sendLoading)
                        BrandButtonLoading.stop(btnSend)
                        tvStatus.text = ErrorMessages.from(e)
                    }
                )
            }
        }
        btnConfirm.setOnClickListener {
            val code = etCode.text.toString().trim()
            val secret = etSecret.text.toString()
            if (code.length != 4 || (secretHint != null && secret.isBlank())) {
                tvStatus.text = "کد ۴ رقمی و مقدار موردنیاز را وارد کنید"
                return@setOnClickListener
            }
            BrandButtonLoading.start(btnConfirm)
            val verifyLoading = BrandLoadingDialog.show(
                context,
                BrandLoadingMode.OTP_VERIFY,
                "درحال اعتبارسنجی ..."
            )
            fragment.lifecycleScope.launch {
                AuthApi.verifyRecovery(phone, code, purpose).fold(
                    onSuccess = { result ->
                        BrandLoadingDialog.dismiss(verifyLoading)
                        BrandButtonLoading.stop(btnConfirm)
                        if (!result.success || result.verifyToken.isBlank()) {
                            updateConfirmState()
                            tvStatus.text = result.message
                            return@fold
                        }
                        dialog.dismiss()
                        onVerified(result.verifyToken, secret)
                    },
                    onFailure = { e ->
                        BrandLoadingDialog.dismiss(verifyLoading)
                        BrandButtonLoading.stop(btnConfirm)
                        updateConfirmState()
                        tvStatus.text = ErrorMessages.from(e)
                    }
                )
            }
        }
        dialog.setOnDismissListener { otpTimer?.cancel() }
        dialog.show()
    }

    private fun simpleTextWatcher(onChanged: () -> Unit): TextWatcher =
        object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = onChanged()
            override fun afterTextChanged(s: Editable?) = Unit
        }
}
