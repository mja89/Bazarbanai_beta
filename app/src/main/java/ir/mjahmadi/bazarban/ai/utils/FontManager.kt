package ir.mjahmadi.bazarban.ai.utils

import android.content.Context
import android.graphics.Typeface
import androidx.core.content.res.ResourcesCompat

object FontManager {

    private var secondHeaderFont: Typeface? = null
    private var titleFont: Typeface? = null
    private var secondTitleFont: Typeface? = null
    private var defaultFont: Typeface? = null

    fun init(context: Context) {
        secondHeaderFont = ResourcesCompat.getFont(context, ir.mjahmadi.bazarban.ai.R.font.secondheaderfont)
        titleFont = ResourcesCompat.getFont(context, ir.mjahmadi.bazarban.ai.R.font.titlefont)
        secondTitleFont = ResourcesCompat.getFont(context, ir.mjahmadi.bazarban.ai.R.font.secondtitlefont)
        defaultFont = ResourcesCompat.getFont(context, ir.mjahmadi.bazarban.ai.R.font.defaultfont)
    }

    fun getSecondHeaderFont(): Typeface = secondHeaderFont ?: Typeface.DEFAULT
    fun getTitleFont(): Typeface = titleFont ?: Typeface.DEFAULT_BOLD
    fun getSecondTitleFont(): Typeface = secondTitleFont ?: Typeface.DEFAULT
    fun getDefaultFont(): Typeface = defaultFont ?: Typeface.DEFAULT
}
