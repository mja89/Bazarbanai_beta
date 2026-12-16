package ir.mjahmadi.bazarban.ai.ui.gold

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.LiveData
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.IranMarketEntity

class GoldViewModel(application: Application) : AndroidViewModel(application) {

    private val dao = AppDatabase.getInstance(application).dao()

    val goldItems: LiveData<List<IranMarketEntity>> = dao.observeIranMarket()
}
