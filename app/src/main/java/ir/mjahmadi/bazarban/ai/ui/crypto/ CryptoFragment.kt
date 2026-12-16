package ir.mjahmadi.bazarban.ai.ui.crypto

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.recyclerview.widget.LinearLayoutManager
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.databinding.FragmentCryptoBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader
import ir.mjahmadi.bazarban.ai.ui.Refreshable
import ir.mjahmadi.bazarban.ai.ui.analysis.SymbolAnalysisFragment
import ir.mjahmadi.bazarban.ai.utils.Constants
import java.util.Locale

class CryptoFragment : Fragment(), Refreshable {

    private var _binding: FragmentCryptoBinding? = null
    private val binding get() = _binding!!
    private val viewModel: CryptoViewModel by viewModels()
    private lateinit var adapter: CryptoAdapter

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentCryptoBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        PageHeader.setup(this, view, "💰", "ارز دیجیتال")
        setupRecyclerView()
        setupObservers()
    }

    private fun setupRecyclerView() {
        adapter = CryptoAdapter()
        adapter.onItemClick = { item ->
            val raw = item.symbol.trim().uppercase(Locale.US).replace("-", "")
            val base = cleanBase(item.symbol) ?: cleanBase(item.id)
            when {
                raw in STABLECOINS || base in STABLECOINS -> {
                    Toast.makeText(requireContext(), "نمودار این ارز در دسترس نیست", Toast.LENGTH_SHORT).show()
                }
                base == null -> {
                    Toast.makeText(requireContext(), "نماد معتبری برای نمودار یافت نشد", Toast.LENGTH_SHORT).show()
                }
                else -> {
                    openAnalysis("$base-USDT", item.nameFa.ifBlank { item.name })
                }
            }
        }
        binding.recyclerView.layoutManager = LinearLayoutManager(requireContext())
        binding.recyclerView.adapter = adapter
    }

    private fun openAnalysis(symbol: String, nameFa: String) {
        parentFragmentManager.beginTransaction()
            .add(
                R.id.fragmentContainer,
                SymbolAnalysisFragment.newInstance(symbol, nameFa, Constants.MARKET_CRYPTO)
            )
            .addToBackStack(null)
            .commit()
    }

    private fun setupObservers() {
        viewModel.cryptos.observe(viewLifecycleOwner) { cryptos ->
            adapter.submitList(cryptos)
        }
    }

    override fun refresh(onDone: () -> Unit) {
        onDone()
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }

    companion object {
        private val STABLECOINS = setOf("USDT", "USDC", "BUSD", "FDUSD", "TUSD", "DAI")

        private fun cleanBase(value: String?): String? {
            val cleaned = value?.trim().orEmpty().uppercase(Locale.US)
                .replace("-", "")
                .replace("_", "")
                .replace("USDT", "")
                .replace("BUSD", "")
            if (cleaned.isBlank() || cleaned.length !in 2..15) return null
            if (!cleaned.all { it.isLetterOrDigit() }) return null
            return cleaned
        }
    }
}
