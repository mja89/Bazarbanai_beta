package ir.mjahmadi.bazarban.ai.ui.dashboard

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.LiveData
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.CryptoMarketEntity
import ir.mjahmadi.bazarban.ai.data.db.entity.IranMarketEntity
import ir.mjahmadi.bazarban.ai.data.db.entity.SmartAnalysisEntity

class DashboardViewModel(application: Application) : AndroidViewModel(application) {

    private val dao = AppDatabase.getInstance(application).dao()

    val iranMarketData: LiveData<List<IranMarketEntity>> = dao.observeIranMarket()
    val cryptoMarketData: LiveData<List<CryptoMarketEntity>> = dao.observeCryptoMarket()
    val smartAnalysis: LiveData<List<SmartAnalysisEntity>> = dao.observeSmartAnalysis()
}
