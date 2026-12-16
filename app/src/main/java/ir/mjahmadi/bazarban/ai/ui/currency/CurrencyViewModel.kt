package ir.mjahmadi.bazarban.ai.ui.currency

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.CurrencyEntity
import ir.mjahmadi.bazarban.ai.data.model.Currency

class CurrencyViewModel(application: Application) : AndroidViewModel(application) {

    private val dao = AppDatabase.getInstance(application).dao()

    private val _currencies = MutableLiveData<List<Currency>>()
    val currencies: LiveData<List<Currency>> = _currencies

    private val _isLoading = MutableLiveData<Boolean>()
    val isLoading: LiveData<Boolean> = _isLoading

    init {
        dao.observeCurrency().observeForever { entities ->
            _currencies.value = entities.map { it.toCurrency() }
            _isLoading.value = false
        }
    }

    private fun CurrencyEntity.toCurrency(): Currency {
        return Currency(
            code = code,
            nameFa = nameFa,
            rate = rate,
            changePercent = changePercent,
            lastUpdate = lastUpdate
        )
    }
}
