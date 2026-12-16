package ir.mjahmadi.bazarban.ai.ui.iranmarket

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.LiveData
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.IranMarketEntity

class IranMarketViewModel(application: Application) : AndroidViewModel(application) {

    private val dao = AppDatabase.getInstance(application).dao()

    val items: LiveData<List<IranMarketEntity>> = dao.observeIranMarket()
}
