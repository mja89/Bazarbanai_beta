package ir.mjahmadi.bazarban.ai.ui.forex

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.LiveData
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.ForexEntity

class ForexViewModel(application: Application) : AndroidViewModel(application) {

    private val dao = AppDatabase.getInstance(application).dao()

    val forex: LiveData<List<ForexEntity>> = dao.observeForex()

}
