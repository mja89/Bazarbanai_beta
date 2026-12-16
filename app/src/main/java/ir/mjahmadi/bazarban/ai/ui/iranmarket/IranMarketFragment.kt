package ir.mjahmadi.bazarban.ai.ui.iranmarket

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.recyclerview.widget.LinearLayoutManager
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.databinding.FragmentIranMarketBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader
import ir.mjahmadi.bazarban.ai.ui.Refreshable
import ir.mjahmadi.bazarban.ai.ui.analysis.SymbolAnalysisFragment
import ir.mjahmadi.bazarban.ai.utils.Constants

class IranMarketFragment : Fragment(), Refreshable {

    private var _binding: FragmentIranMarketBinding? = null
    private val binding get() = _binding!!
    private val viewModel: IranMarketViewModel by viewModels()
    private lateinit var adapter: IranMarketAdapter

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentIranMarketBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        PageHeader.setup(this, view, "🏦", "بازار آزاد تهران")
        setupRecyclerView()
        setupObservers()
    }

    private fun setupRecyclerView() {
        adapter = IranMarketAdapter()
        adapter.onItemClick = { item ->
            if (item.id in UNSUPPORTED_IDS) {
                Toast.makeText(requireContext(), "نمودار این نماد در دسترس نیست", Toast.LENGTH_SHORT).show()
            } else {
                openAnalysis(item)
            }
        }
        binding.recyclerView.layoutManager = LinearLayoutManager(requireContext())
        binding.recyclerView.adapter = adapter
    }

    private fun openAnalysis(item: ir.mjahmadi.bazarban.ai.data.db.entity.IranMarketEntity) {
        val symbol = if (item.id == "ons") "XAU/USD" else "TEHRAN_${item.id}"
        val market = if (item.id == "ons") Constants.MARKET_FOREX else Constants.MARKET_TEHRAN
        parentFragmentManager.beginTransaction()
            .add(
                R.id.fragmentContainer,
                SymbolAnalysisFragment.newInstance(symbol, item.name, market)
            )
            .addToBackStack(null)
            .commit()
    }

    private fun setupObservers() {
        viewModel.items.observe(viewLifecycleOwner) { items ->
            adapter.submitList(items)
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
        private val UNSUPPORTED_IDS = setOf("oil", "oil_brent")
    }
}
