package ir.mjahmadi.bazarban.ai.ui.analysis

import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.data.api.AnalysisApi
import ir.mjahmadi.bazarban.ai.data.api.KlineApi
import ir.mjahmadi.bazarban.ai.ui.signal.SignalChartFragment
import ir.mjahmadi.bazarban.ai.utils.Constants
import ir.mjahmadi.bazarban.ai.utils.ToastUtils
import kotlinx.coroutines.launch

object SymbolDetailsNavigator {

    fun openCrypto(fragment: Fragment, symbol: String, nameFa: String) {
        val base = symbol.trim().uppercase()
            .replace("_", "")
            .replace("-", "")
            .removeSuffix("USDT")
        if (base.isBlank()) {
            ToastUtils.info(fragment.requireContext(), "جزییات در دسترس نیست")
            return
        }
        open(fragment, "$base-USDT", nameFa, Constants.MARKET_CRYPTO)
    }

    fun open(fragment: Fragment, symbol: String, nameFa: String, market: String) {
        if (!fragment.isAdded) return
        fragment.viewLifecycleOwner.lifecycleScope.launch {
            val analysis = AnalysisApi.getAnalysis(symbol).getOrNull()
            if (!fragment.isAdded) return@launch
            if (analysis?.available == true) {
                openAnalysis(fragment, symbol, nameFa, market)
                return@launch
            }

            val chart = KlineApi.getKlines(symbol, "1h", 5)
            if (!fragment.isAdded) return@launch
            if (chart.isSuccess && !chart.getOrNull()?.candles.isNullOrEmpty()) {
                openChart(fragment, symbol, nameFa, market)
            } else {
                ToastUtils.info(fragment.requireContext(), "جزییات در دسترس نیست")
            }
        }
    }

    private fun openAnalysis(fragment: Fragment, symbol: String, nameFa: String, market: String) {
        fragment.parentFragmentManager.beginTransaction()
            .add(
                R.id.fragmentContainer,
                SymbolAnalysisFragment.newInstance(symbol, nameFa, market)
            )
            .addToBackStack(null)
            .commit()
    }

    private fun openChart(fragment: Fragment, symbol: String, nameFa: String, market: String) {
        fragment.parentFragmentManager.beginTransaction()
            .add(
                R.id.fragmentContainer,
                SignalChartFragment.newInstanceForMarket(symbol, nameFa, market)
            )
            .addToBackStack(null)
            .commit()
    }
}
