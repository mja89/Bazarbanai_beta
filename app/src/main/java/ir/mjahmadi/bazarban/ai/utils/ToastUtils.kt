package ir.mjahmadi.bazarban.ai.utils

import android.content.Context
import android.view.Gravity
import android.view.LayoutInflater
import android.widget.TextView
import android.widget.Toast
import ir.mjahmadi.bazarban.ai.R

object ToastUtils {

    fun show(context: Context, message: UiMessage) {
        when (message.type) {
            MessageType.SUCCESS -> success(context, message.text)
            MessageType.ERROR -> error(context, message.text)
            MessageType.INFO -> info(context, message.text)
        }
    }

    fun success(context: Context, message: String) {
        showStyled(context, message, "✅", R.drawable.bg_toast_success)
    }

    fun error(context: Context, message: String) {
        showStyled(context, message, "❌", R.drawable.bg_toast_error)
    }

    fun info(context: Context, message: String) {
        showStyled(context, message, "ℹ️", R.drawable.bg_toast_info)
    }

    private fun showStyled(context: Context, message: String, icon: String, backgroundRes: Int) {
        val view = LayoutInflater.from(context).inflate(R.layout.toast_message, null, false)
        view.background = context.getDrawable(backgroundRes)
        view.findViewById<TextView>(R.id.tvToastIcon).text = icon
        view.findViewById<TextView>(R.id.tvToastMessage).text = message

        Toast.makeText(context, "", Toast.LENGTH_LONG).apply {
            this.view = view
            setGravity(Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL, 0, 100)
        }.show()
    }
}
