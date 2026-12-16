package ir.mjahmadi.bazarban.ai.ui.forex

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.recyclerview.widget.LinearLayoutManager
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.databinding.FragmentForexBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader
import ir.mjahmadi.bazarban.ai.ui.Refreshable
import ir.mjahmadi.bazarban.ai.ui.analysis.SymbolAnalysisFragment
import ir.mjahmadi.bazarban.ai.utils.Constants

class ForexFragment : Fragment(), Refreshable {

    private var _binding: FragmentForexBinding? = null
    private val binding get() = _binding!!
    private val viewModel: ForexViewModel by viewModels()
    private lateinit var adapter: ForexAdapter

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentForexBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        PageHeader.setup(this, view, "💱", "فارکس")
        setupRecyclerView()
        setupObservers()
    }

    private fun setupRecyclerView() {
        adapter = ForexAdapter()
        adapter.onItemClick = { item ->
            if (item.pair.uppercase() in UNSUPPORTED_PAIRS) {
                Toast.makeText(requireContext(), "نمودار این جفت ارز در دسترس نیست", Toast.LENGTH_SHORT).show()
            } else {
                openAnalysis(item.pair, item.nameFa)
            }
        }
        binding.recyclerView.layoutManager = LinearLayoutManager(requireContext())
        binding.recyclerView.adapter = adapter
    }

    private fun openAnalysis(symbol: String, nameFa: String) {
        parentFragmentManager.beginTransaction()
            .add(
                R.id.fragmentContainer,
                SymbolAnalysisFragment.newInstance(symbol, nameFa, Constants.MARKET_FOREX)
            )
            .addToBackStack(null)
            .commit()
    }

    private fun setupObservers() {
        viewModel.forex.observe(viewLifecycleOwner) { list ->
            adapter.submitList(list)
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
        private val UNSUPPORTED_PAIRS = setOf("USD/RUB")
    }
}
