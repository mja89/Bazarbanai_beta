package ir.mjahmadi.bazarban.ai.ui.signal

import android.os.Bundle
import android.util.Log
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.viewModelScope
import androidx.recyclerview.widget.LinearLayoutManager
import ir.mjahmadi.bazarban.ai.MainActivity
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.VipGateNav
import ir.mjahmadi.bazarban.ai.data.api.AuthApi
import ir.mjahmadi.bazarban.ai.data.manager.GlobalSyncManager
import ir.mjahmadi.bazarban.ai.data.repository.DataRepository
import ir.mjahmadi.bazarban.ai.data.model.Signal
import ir.mjahmadi.bazarban.ai.databinding.FragmentSignalBinding
import ir.mjahmadi.bazarban.ai.ui.PageHeader
import ir.mjahmadi.bazarban.ai.utils.Constants
import ir.mjahmadi.bazarban.ai.utils.DeviceInfo
import ir.mjahmadi.bazarban.ai.vip.AuthManager
import ir.mjahmadi.bazarban.ai.vip.VipManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class SignalFragment : Fragment() {

    private var _binding: FragmentSignalBinding? = null
    private val binding get() = _binding!!
    private val viewModel: SignalViewModel by viewModels()

    private lateinit var adapter: SignalAdapter
    private var selectedMarket = ""
    /** فیلتر بازار کریپتو: all | spot | futures */
    private var cryptoFilter = "all"
    private var tickerJob: Job? = null
    private var shownSignals: List<Signal> = emptyList()
    private var accessGranted = false

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentSignalBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        checkVipAccess {
            setupRecyclerView()
            setupTabs()
            setupCryptoFilter()
            setupStatusTabs()
            setupObservers()
            PageHeader.setup(this, view, "📡", "سیگنال‌های معاملاتی")
            setupGuideButton()
            selectMarket(arguments?.getString(ARG_MARKET) ?: Constants.MARKET_CRYPTO)
        }
    }

    override fun onResume() {
        super.onResume()
        if (!accessGranted) return
        syncVipStatus()
        startTicker()
    }

    override fun onPause() {
        super.onPause()
        stopTicker()
    }

    /** دسترسی سیگنالها فقط از جدول users (/auth/me) خوانده میشود؛ در غیر اینصورت صفحه خرید. */
    private fun checkVipAccess(onAllowed: () -> Unit) {
        if (!AuthManager(requireContext()).isLoggedIn()) {
            (activity as? MainActivity)?.onLoggedOut()
            return
        }
        lifecycleScope.launch {
            val deviceId = DeviceInfo.getDeviceId(requireContext())
            val user = AuthApi.getMe(deviceId).getOrNull()
            if (user == null) {
                accessGranted = false
                if (isAdded && _binding != null) {
                    VipGateNav.goToGate(requireActivity().supportFragmentManager)
                }
                return@launch
            }
            AuthManager(requireContext()).save(user)
            if (!user.subscribed) {
                accessGranted = false
                if (isAdded && _binding != null) {
                    VipGateNav.goToGate(requireActivity().supportFragmentManager)
                }
                return@launch
            }
            VipManager(requireContext()).activateFromServer(true, user.expiresAt?.times(1000L))
            accessGranted = true
            if (isAdded && _binding != null) onAllowed()
        }
    }

    private fun setupRecyclerView() {
        adapter = SignalAdapter()
        adapter.onShareClick = { signal -> showSharePreview(signal) }
        adapter.onChartClick = { signal -> openChart(signal) }
        binding.recyclerView.layoutManager = LinearLayoutManager(requireContext())
        binding.recyclerView.adapter = adapter
    }

    /** باز کردن نمودار کندل سیگنال. */
    private fun openChart(signal: Signal) {
        requireActivity().supportFragmentManager.beginTransaction()
            .add(R.id.fragmentContainer, SignalChartFragment.newInstance(signal))
            .addToBackStack(null)
            .commit()
    }

    /** ساخت و ذخیره کارت اشتراک در پس‌زمینه، سپس نمایش پیش‌نمایش. */
    private fun showSharePreview(signal: Signal) {
        viewLifecycleOwner.lifecycleScope.launch {
            try {
                val uri = withContext(Dispatchers.IO) {
                    SignalShareCard.saveContextBitmap(requireContext(), signal)
                }
                if (uri != null && isAdded) {
                    SignalShareDialog.newInstance(Constants.displaySymbol(signal.symbol), uri)
                        .show(requireActivity().supportFragmentManager, "signal_share")
                } else if (isAdded) {
                    Toast.makeText(requireContext(), "ساخت تصویر با خطا مواجه شد", Toast.LENGTH_SHORT).show()
                }
            } catch (e: Exception) {
                if (isAdded) {
                    Toast.makeText(requireContext(), "ساخت تصویر با خطا مواجه شد", Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun setupTabs() {
        binding.btnTabCrypto.setOnClickListener {
            selectMarket(Constants.MARKET_CRYPTO)
        }
        binding.btnTabForex.setOnClickListener {
            selectMarket(Constants.MARKET_FOREX)
        }
        binding.btnTabTehran.setOnClickListener {
            selectMarket(Constants.MARKET_TEHRAN)
        }
    }

    private fun selectMarket(market: String) {
        selectedMarket = market
        applyMarketVisuals()
        viewModel.setMarket(market)
        viewModel.refreshFromStore()
    }

    /** دکمهٔ راهنما داخل باکس عنوان صفحهٔ سیگنال (در سایر صفحات پنهان است) */
    private fun setupGuideButton() {
        binding.pageHeader.btnHeaderInfo.apply {
            visibility = View.VISIBLE
            setOnClickListener { SignalGuideDialog.show(requireContext()) }
        }
    }

    private fun applyMarketVisuals() {
        val selected = ContextCompat.getColor(requireContext(), R.color.primary)
        val unselectedBg = ContextCompat.getColor(requireContext(), R.color.surface_dark)
        val unselectedText = ContextCompat.getColor(requireContext(), R.color.text_secondary)
        val selectedText = ContextCompat.getColor(requireContext(), R.color.text_on_gold)

        binding.btnTabCrypto.setBackgroundColor(if (selectedMarket == Constants.MARKET_CRYPTO) selected else unselectedBg)
        binding.btnTabCrypto.setTextColor(if (selectedMarket == Constants.MARKET_CRYPTO) selectedText else unselectedText)
        binding.btnTabForex.setBackgroundColor(if (selectedMarket == Constants.MARKET_FOREX) selected else unselectedBg)
        binding.btnTabForex.setTextColor(if (selectedMarket == Constants.MARKET_FOREX) selectedText else unselectedText)
        binding.btnTabTehran.setBackgroundColor(if (selectedMarket == Constants.MARKET_TEHRAN) selected else unselectedBg)
        binding.btnTabTehran.setTextColor(if (selectedMarket == Constants.MARKET_TEHRAN) selectedText else unselectedText)

        val isCrypto = selectedMarket == Constants.MARKET_CRYPTO
        binding.cryptoFilterRow.visibility = if (isCrypto) View.VISIBLE else View.GONE
        applyFilterVisuals()

        val title = view?.findViewById<android.widget.TextView>(R.id.tvHeaderTitle)
        val subtitle = view?.findViewById<android.widget.TextView>(R.id.tvHeaderSubtitle)
        when (selectedMarket) {
            Constants.MARKET_CRYPTO -> {
                title?.text = "سیگنال ارزهای دیجیتال"
                subtitle?.text = "تایم‌فریم‌ها: ۱۵ دقیقه، ۱ و ۴ ساعته"
            }
            Constants.MARKET_FOREX -> {
                title?.text = "سیگنال فارکس"
                subtitle?.text = "تایم‌فریم‌ها: ۱۵ دقیقه، ۱ و ۴ ساعته"
            }
            Constants.MARKET_TEHRAN -> {
                title?.text = "سیگنال بازار تهران"
                subtitle?.text = "تایم‌فریم: ۱ ساعته — طلا، دلار، سکه، تتر"
            }
        }
        subtitle?.visibility = View.VISIBLE
    }

    /** فیلتر اسپات/فیوچرز — چون بازار کریپتو دو سبد مستقل دارد. */
    private fun setupCryptoFilter() {
        binding.btnFilterAll.setOnClickListener { setCryptoFilter("all") }
        binding.btnFilterSpot.setOnClickListener { setCryptoFilter("spot") }
        binding.btnFilterFutures.setOnClickListener { setCryptoFilter("futures") }
    }

    private fun setCryptoFilter(value: String) {
        cryptoFilter = value
        applyFilterVisuals()
        applyFilter()
    }

    private fun applyFilterVisuals() {
        val selected = ContextCompat.getColor(requireContext(), R.color.primary)
        val unselectedBg = ContextCompat.getColor(requireContext(), R.color.surface_dark)
        val selectedText = ContextCompat.getColor(requireContext(), R.color.text_on_gold)
        val unselectedText = ContextCompat.getColor(requireContext(), R.color.text_secondary)
        listOf(
            binding.btnFilterAll to "all",
            binding.btnFilterSpot to "spot",
            binding.btnFilterFutures to "futures"
        ).forEach { (btn, key) ->
            val on = cryptoFilter == key
            btn.setBackgroundColor(if (on) selected else unselectedBg)
            btn.setTextColor(if (on) selectedText else unselectedText)
        }
    }

    private fun applyFilter() {
        val all = shownSignals
        val filtered = if (selectedMarket == Constants.MARKET_CRYPTO && cryptoFilter != "all") {
            all.filter { (it.marketType ?: "futures") == cryptoFilter }
        } else {
            all
        }
        adapter.submitList(filtered)
        updateEmptyView()
    }

    private fun setupStatusTabs() {
        binding.btnTabActive.setOnClickListener {
            binding.btnTabActive.setBackgroundColor(ContextCompat.getColor(requireContext(), R.color.primary))
            binding.btnTabActive.setTextColor(ContextCompat.getColor(requireContext(), R.color.text_on_gold))
            binding.btnTabHistory.setBackgroundColor(ContextCompat.getColor(requireContext(), R.color.surface_dark))
            binding.btnTabHistory.setTextColor(ContextCompat.getColor(requireContext(), R.color.text_secondary))
            viewModel.setShowActive(true)
            updateEmptyView()
        }

        binding.btnTabHistory.setOnClickListener {
            (requireActivity() as? ir.mjahmadi.bazarban.ai.MainActivity)
                ?.openSignalHistory(selectedMarket)
        }

        binding.btnTabActive.performClick()
    }

    private fun setupObservers() {
        viewModel.signals.observe(viewLifecycleOwner) { signals ->
            shownSignals = signals
            applyFilter()
        }
    }

    private fun updateEmptyView() {
        val isEmpty = shownSignals.isEmpty()
        binding.tvEmpty.visibility = if (isEmpty) View.VISIBLE else View.GONE
        if (isEmpty) {
            binding.tvEmpty.text = "سیگنال فعالی وجود ندارد"
        }
    }

    private fun syncVipStatus() {
        val deviceId = DeviceInfo.getDeviceId(requireContext())
        val vipManager = VipManager(requireContext())
        viewModel.viewModelScope.launch {
            DataRepository().getVipStatus(deviceId).fold(
                onSuccess = { status ->
                    vipManager.syncFromServer(status.vip, status.expiresAt)
                    if (status.vip && !vipManager.isLoggedOut() &&
                        (status.name.isNotBlank() || status.phone.isNotBlank() ||
                            status.recoveryCode.isNotBlank())
                    ) {
                        vipManager.saveSubscriptionInfo(
                            status.name, status.phone, status.recoveryCode
                        )
                    }
                },
                onFailure = { e -> Log.w("SignalFragment", "vip status sync failed: ${e.message}") }
            )
        }
    }

    /**
     * هر ۶۰ ثانیه سیگنال‌ها را از سرور می‌گیرد (نه فقط از Room) تا ورود/حدضرر/هدف و
     * بسته‌شدن سیگنال‌ها بدون نیاز به بروزرسانی دستی در صفحه دیده شود.
     */
    private fun startTicker() {
        stopTicker()
        tickerJob = viewLifecycleOwner.lifecycleScope.launch {
            while (isActive) {
                delay(60_000)
                if (!isAdded) continue
                withContext(Dispatchers.IO) {
                    GlobalSyncManager.syncSignals(requireContext().applicationContext)
                }
                viewModel.refreshFromStore()
            }
        }
    }

    private fun stopTicker() {
        tickerJob?.cancel()
        tickerJob = null
    }

    override fun onDestroyView() {
        super.onDestroyView()
        stopTicker()
        _binding = null
    }

    companion object {
        private const val ARG_MARKET = "market"

        fun newInstance(market: String = Constants.MARKET_CRYPTO): SignalFragment {
            return SignalFragment().apply {
                arguments = Bundle().apply { putString(ARG_MARKET, market) }
            }
        }
    }
}