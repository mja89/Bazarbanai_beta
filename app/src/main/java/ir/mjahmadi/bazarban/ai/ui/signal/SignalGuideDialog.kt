package ir.mjahmadi.bazarban.ai.ui.signal

import android.app.Dialog
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.view.LayoutInflater
import android.view.Window
import android.view.WindowManager
import ir.mjahmadi.bazarban.ai.R

/**
 * راهنمای اجرای سیگنال.
 *
 * قوانینی که رعایتشان باعث می‌شود نتیجهٔ ثبت‌شده در سابقه دقیقاً برابر با
 * سود و ضرر واقعی کاربر باشد (به‌ویژه قانون خروج اصل سرمایه در حد سود ۱ و
 * فرمول سودِ «باقی‌مانده» که در SignalAdapter هم پیاده شده است).
 */
object SignalGuideDialog {

    fun show(context: Context) {
        val dialog = Dialog(context)
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE)
        dialog.setContentView(LayoutInflater.from(context).inflate(R.layout.dialog_signal_guide, null))
        dialog.findViewById<android.view.View>(R.id.btnClose).setOnClickListener { dialog.dismiss() }

        dialog.window?.apply {
            setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
            setLayout(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.WRAP_CONTENT)
            setGravity(android.view.Gravity.CENTER)
        }
        dialog.show()
        dialog.window?.setLayout(
            (context.resources.displayMetrics.widthPixels * 0.94f).toInt(),
            (context.resources.displayMetrics.heightPixels * 0.88f).toInt()
        )
    }
}
