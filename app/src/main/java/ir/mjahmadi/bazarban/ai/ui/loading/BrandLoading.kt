package ir.mjahmadi.bazarban.ai.ui.loading

import android.app.Dialog
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.view.Gravity
import android.view.WindowManager
import android.widget.FrameLayout
import androidx.core.content.ContextCompat
import com.google.android.material.button.MaterialButton
import ir.mjahmadi.bazarban.ai.R

enum class BrandLoadingMode {
    AUTH_INITIAL,
    AUTH_RETURNING,
    ANALYSIS,
    PASSWORD_UPDATE,
    DEVICE_SYNC,
    DATA_LOAD,
    OTP_SEND,
    OTP_VERIFY,
    CHART,
    PROFILE_UPDATE
}

object BrandLoadingDialog {

    private var dataDialog: Dialog? = null
    private var dataView: BrandLoadingView? = null

    fun show(
        context: Context,
        mode: BrandLoadingMode,
        message: String? = null
    ): Dialog {
        val (dialog, _) = build(context, mode, message)
        return dialog
    }

    fun showData(context: Context): Dialog {
        dismissData()
        val (dialog, view) = build(context, BrandLoadingMode.DATA_LOAD, "درحال بارگذاری اطلاعات ...")
        dataDialog = dialog
        dataView = view
        dialog.setOnDismissListener {
            view.stop()
            if (dataDialog === dialog) {
                dataDialog = null
                dataView = null
            }
        }
        return dialog
    }

    fun updateData(percent: Int, detail: String?) {
        dataView?.setDataProgress(percent, detail)
    }

    fun dismissData() {
        dataDialog?.dismiss()
        dataDialog = null
        dataView = null
    }

    fun dismiss(dialog: Dialog?) {
        dialog?.dismiss()
    }

    private fun build(
        context: Context,
        mode: BrandLoadingMode,
        message: String?
    ): Pair<Dialog, BrandLoadingView> {
        val view = BrandLoadingView(context).apply {
            setMode(mode, message)
            layoutParams = FrameLayout.LayoutParams(
                dp(context, 300),
                FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER
            )
        }
        val container = FrameLayout(context).apply {
            addView(view)
        }
        val dialog = Dialog(context).apply {
            requestWindowFeature(android.view.Window.FEATURE_NO_TITLE)
            setContentView(container)
            setCancelable(false)
            window?.setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
        }
        dialog.setOnDismissListener { view.stop() }
        dialog.show()
        dialog.window?.apply {
            setLayout(
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.MATCH_PARENT
            )
            setDimAmount(0.30f)
            setGravity(Gravity.CENTER)
        }
        view.start()
        return dialog to view
    }

    private fun dp(context: Context, value: Int): Int =
        (value * context.resources.displayMetrics.density).toInt()
}

object BrandButtonLoading {

    private data class SavedState(
        val text: CharSequence,
        val enabled: Boolean,
        val icon: android.graphics.drawable.Drawable?,
        val iconGravity: Int,
        val iconPadding: Int
    )

    fun start(button: MaterialButton) {
        if (button.tag is SavedState) return
        button.tag = SavedState(
            text = button.text,
            enabled = button.isEnabled,
            icon = button.icon,
            iconGravity = button.iconGravity,
            iconPadding = button.iconPadding
        )
        button.isEnabled = false
        button.text = " "
        button.icon = ContextCompat.getDrawable(button.context, R.drawable.brand_spinner_gold)
        button.iconGravity = MaterialButton.ICON_GRAVITY_TEXT_START
        button.iconPadding = 0
        button.gravity = Gravity.CENTER
    }

    fun stop(button: MaterialButton) {
        val saved = button.tag as? SavedState ?: return
        button.text = saved.text
        button.isEnabled = saved.enabled
        button.icon = saved.icon
        button.iconGravity = saved.iconGravity
        button.iconPadding = saved.iconPadding
        button.tag = null
    }
}
