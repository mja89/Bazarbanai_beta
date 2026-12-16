package ir.mjahmadi.bazarban.ai.ui

import android.view.View
import android.widget.TextView
import androidx.fragment.app.Fragment
import ir.mjahmadi.bazarban.ai.MainActivity
import ir.mjahmadi.bazarban.ai.R

object PageHeader {

    fun setup(fragment: Fragment, rootView: View, icon: String, title: String) {
        apply(rootView, icon, title)
    }

    fun setup(activity: android.app.Activity, rootView: View, icon: String, title: String) {
        apply(rootView, icon, title)
    }

    private fun apply(rootView: View, icon: String, title: String) {
        rootView.findViewById<TextView>(R.id.tvHeaderIcon).text = icon
        rootView.findViewById<TextView>(R.id.tvHeaderTitle).text = title
    }
}
