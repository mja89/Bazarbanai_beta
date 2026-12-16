package ir.mjahmadi.bazarban.ai.ui.stock

import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import ir.mjahmadi.bazarban.ai.data.manager.GlobalSyncManager
import ir.mjahmadi.bazarban.ai.databinding.FragmentStockBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader
import kotlinx.coroutines.launch

class StockFragment : Fragment() {

    private var _binding: FragmentStockBinding? = null
    private val binding get() = _binding!!
    private val viewModel: StockViewModel by viewModels()
    private lateinit var adapter: StockAdapter

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentStockBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        PageHeader.setup(this, view, "📈", "بورس تهران")
        setupRecyclerView()
        setupObservers()
        setupSearch()

        // جدول بورس دیگر داخل دانلود سبک نیست؛ هنگام باز شدن این صفحه (اگر
        // داده کهنه/خالی باشد) از endpoint سبک و جداگانه تازه می‌شود.
        viewLifecycleOwner.lifecycleScope.launch {
            GlobalSyncManager.syncStock(requireContext().applicationContext)
        }
    }

    private fun setupRecyclerView() {
        adapter = StockAdapter { stock ->
            // وقتی روی آیتم کلیک می‌شود، جزئیات باز می‌شود
        }
        binding.recyclerView.layoutManager = LinearLayoutManager(requireContext())
        binding.recyclerView.adapter = adapter
    }

    private fun setupObservers() {
        viewModel.stocks.observe(viewLifecycleOwner) { list ->
            adapter.submitList(list)
        }
    }

    private fun setupSearch() {
        binding.searchEditText.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
            override fun afterTextChanged(s: Editable?) {
                viewModel.setSearchQuery(s?.toString() ?: "")
            }
        })

        binding.searchLayout.setEndIconOnClickListener {
            binding.searchEditText.setText("")
            viewModel.setSearchQuery("")
        }
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }
}
