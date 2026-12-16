package ir.mjahmadi.bazarban.ai.ui.signal

import android.app.Dialog
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.LayoutInflater
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.fragment.app.DialogFragment
import ir.mjahmadi.bazarban.ai.R

/**
 * پیش‌نمایش کارت اشتراک سیگنال.
 * فقط آدرس فایل PNG به این دیالوگ داده می‌شود (نه Bitmap سنگین روی Bundle)؛
 * تصویر با حجم سبک از فایل خوانده می‌شود و اشتراک بدون کار سنگین روی ترد اصلی انجام می‌شود.
 */
class SignalShareDialog : DialogFragment() {

    companion object {
        private const val ARG_SYMBOL = "symbol"
        private const val ARG_URI = "uri"

        fun newInstance(symbol: String, pngUri: Uri): SignalShareDialog {
            return SignalShareDialog().apply {
                arguments = Bundle().apply {
                    putString(ARG_SYMBOL, symbol)
                    putString(ARG_URI, pngUri.toString())
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setStyle(STYLE_NORMAL, android.R.style.Theme_Material_Dialog_Alert)
        isCancelable = true
    }

    override fun onCreateDialog(savedInstanceState: Bundle?): Dialog {
        val a = requireArguments()
        val symbol = a.getString(ARG_SYMBOL) ?: ""
        val uri = Uri.parse(a.getString(ARG_URI) ?: "")

        val root = LinearLayout(requireContext()).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(ContextCompat.getColor(requireContext(), R.color.background_dark))
        }

        val title = TextView(requireContext()).apply {
            text = "نمای سیگنال $symbol"
            setTextColor(Color.WHITE)
            textSize = 16f
            gravity = Gravity.CENTER
            setPadding(0, dp(16), 0, dp(10))
        }
        root.addView(title)

        val image = ImageView(requireContext()).apply {
            adjustViewBounds = true
            scaleType = ImageView.ScaleType.FIT_CENTER
            setImageBitmap(loadPreview(uri))
        }
        root.addView(
            image,
            ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
        )

        val btnShare = makeButton(
            "اشتراک گذاری", R.color.primary, R.color.text_on_gold, dp(16)
        ) { share(symbol, uri) }
        root.addView(btnShare)

        val btnClose = makeButton(
            "بستن", R.color.surface_light, R.color.text_secondary, dp(6)
        ) { dismiss() }
        root.addView(btnClose)

        val dialog = Dialog(requireContext(), android.R.style.Theme_Material_Dialog_Alert)
        dialog.setContentView(root)
        return dialog
    }

    /** خواندن نسخهٔ سبک تصویر (محدود به عرض ~۹۰۰) تا حافظه زیاد مصرف نشود. */
    private fun loadPreview(uri: Uri): android.graphics.Bitmap? {
        return try {
            val bounds = BitmapFactory.Options()
            bounds.inJustDecodeBounds = true
            requireContext().contentResolver.openInputStream(uri)?.use {
                BitmapFactory.decodeStream(it, null, bounds)
            }
            var sample = 1
            while (bounds.outWidth / (sample * 2) >= 900) {
                sample *= 2
            }
            val opts = BitmapFactory.Options()
            opts.inSampleSize = sample
            requireContext().contentResolver.openInputStream(uri)?.use {
                BitmapFactory.decodeStream(it, null, opts)
            }
        } catch (e: Exception) {
            null
        }
    }

    private fun share(symbol: String, uri: Uri) {
        try {
            val intent = Intent.createChooser(
                SignalShareCard.shareIntent(requireContext(), uri, symbol),
                "انتشار کارت سیگنال"
            )
            startActivity(intent)
        } catch (e: Exception) {
            val fallback = Intent(Intent.ACTION_SEND).apply {
                type = "text/plain"
                putExtra(Intent.EXTRA_TEXT, "سیگنال $symbol از بازاربان")
            }
            startActivity(Intent.createChooser(fallback, "انتشار کارت سیگنال"))
        }
    }

    private fun makeButton(
        text: String,
        bgColor: Int,
        fgColor: Int,
        topMargin: Int,
        onClick: () -> Unit
    ): TextView {
        return TextView(requireContext()).apply {
            this.text = text
            setTextColor(ContextCompat.getColor(requireContext(), fgColor))
            setBackgroundColor(ContextCompat.getColor(requireContext(), bgColor))
            textSize = 15f
            gravity = Gravity.CENTER
            setPadding(0, dp(13), 0, dp(13))
            setOnClickListener { onClick() }
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { this.topMargin = topMargin }
        }
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()
}