package ir.mjahmadi.bazarban.ai.ui.gold

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.recyclerview.widget.LinearLayoutManager
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.databinding.FragmentGoldBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader
import ir.mjahmadi.bazarban.ai.ui.signal.SignalChartFragment
import ir.mjahmadi.bazarban.ai.utils.Constants

class GoldFragment : Fragment() {

    private var _binding: FragmentGoldBinding? = null
    private val binding get() = _binding!!
    private val viewModel: GoldViewModel by viewModels()
    private lateinit var adapter: GoldAdapter

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentGoldBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        PageHeader.setup(this, view, "🥇", "طلا و سکه")
        setupRecyclerView()
        setupObservers()
    }

    private fun setupRecyclerView() {
        adapter = GoldAdapter()
        adapter.onItemClick = { item -> openChart(item) }
        binding.recyclerView.layoutManager = LinearLayoutManager(requireContext())
        binding.recyclerView.adapter = adapter
    }

    private fun openChart(item: ir.mjahmadi.bazarban.ai.data.db.entity.IranMarketEntity) {
        val symbol = if (item.id == "ons") "XAU/USD" else "TEHRAN_${item.id}"
        val market = if (item.id == "ons") Constants.MARKET_FOREX else Constants.MARKET_TEHRAN
        parentFragmentManager.beginTransaction()
            .add(R.id.fragmentContainer, SignalChartFragment.newInstanceForMarket(symbol, item.name, market))
            .addToBackStack(null)
            .commit()
    }

    private fun setupObservers() {
        viewModel.goldItems.observe(viewLifecycleOwner) { items ->
            val goldIds = listOf("geram18", "geram24", "sekee", "sekeb", "mesghal", "nim", "rob", "gerami", "ons")
            val filtered = items.filter { it.id in goldIds }
            if (filtered.isNotEmpty()) {
                adapter.submitList(filtered)
            }
        }
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }
}
