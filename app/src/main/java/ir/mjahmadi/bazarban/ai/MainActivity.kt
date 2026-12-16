package ir.mjahmadi.bazarban.ai

import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.view.View
import android.widget.TextView
import androidx.activity.addCallback
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.core.view.GravityCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import androidx.drawerlayout.widget.DrawerLayout
import com.google.android.material.navigation.NavigationView
import ir.mjahmadi.bazarban.ai.databinding.ActivityMainBinding
import ir.mjahmadi.bazarban.ai.data.db.AppDatabase
import ir.mjahmadi.bazarban.ai.data.manager.GlobalSyncManager
import ir.mjahmadi.bazarban.ai.data.manager.SyncProgress
import ir.mjahmadi.bazarban.ai.data.notify.AlertNotifier
import ir.mjahmadi.bazarban.ai.data.notify.AlertPrefs
import ir.mjahmadi.bazarban.ai.data.notify.AlertScheduler
import ir.mjahmadi.bazarban.ai.data.notify.SignalAlertChecker
import ir.mjahmadi.bazarban.ai.ui.alert.SmartAlertFragment
import ir.mjahmadi.bazarban.ai.ui.auth.AuthGateFragment
import ir.mjahmadi.bazarban.ai.ui.currency.CurrencyFragment
import ir.mjahmadi.bazarban.ai.ui.gold.GoldFragment
import ir.mjahmadi.bazarban.ai.ui.stock.StockFragment
import ir.mjahmadi.bazarban.ai.ui.Refreshable
import ir.mjahmadi.bazarban.ai.ui.crypto.CryptoFragment
import ir.mjahmadi.bazarban.ai.ui.dashboard.DashboardFragment
import ir.mjahmadi.bazarban.ai.ui.forex.ForexFragment
import ir.mjahmadi.bazarban.ai.ui.iranmarket.IranMarketFragment
import ir.mjahmadi.bazarban.ai.ui.loading.BrandLoadingDialog
import ir.mjahmadi.bazarban.ai.utils.PersianDateUtils
import ir.mjahmadi.bazarban.ai.utils.ToastUtils
import ir.mjahmadi.bazarban.ai.vip.AuthManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Locale

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private var isRefreshing = false
    private var currentTab: MainPageTarget = MainPageTarget.NONE
    private var historyMarket: String = "crypto"
    private var syncingBottomNav = false

    companion object {
        /** برای اینکه ورکر پس‌زمینه وقتی کاربر داخل اپ است با سینک دستی رقابت نکند. */
        @Volatile
        var isForeground = false

        private const val AUTO_SYNC_INTERVAL_MS = 120_000L
        private const val AUTO_SYNC_STALE_MS = 90_000L
    }

    private var autoSyncJob: Job? = null
    private var lastAutoSyncAt: Long = 0L

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        AlertNotifier.ensureChannels(this)
        if (AlertPrefs(this).masterEnabled) {
            AlertScheduler.setupOptimal(this)
        }
        requestNotifPermission()

        setupToolbar()
        setupDrawer()
        setupBottomNavigation()
        setupBackPressHandler()
        refreshLastUpdateLabel()
        loadLastSyncStamp()
        observeSyncProgress()

        if (savedInstanceState == null) {
            performGlobalInit()
        } else {
            handleAlertIntent(intent)
        }
    }

    override fun onStart() {
        super.onStart()
        isForeground = true
        startAutoSync()
    }

    override fun onStop() {
        isForeground = false
        super.onStop()
        autoSyncJob?.cancel()
        autoSyncJob = null
    }

    /**
     * بروزرسانی خودکار و بی‌صدا: همهٔ بخش‌ها (قیمت‌ها، سیگنال‌ها، هوشمند، پیام‌ها، VIP).
     * تا وقتی اپ در حالت foreground است هر [AUTO_SYNC_INTERVAL_MS] یک‌بار اجرا می‌شود
     * و بعد از برگشت به اپ اگر بیش از [AUTO_SYNC_STALE_MS] از آخرین همگام‌سازی گذشته باشد فوراً اجرا می‌شود.
     */
    private fun startAutoSync() {
        autoSyncJob?.cancel()
        autoSyncJob = lifecycleScope.launch {
            val stale = System.currentTimeMillis() - lastAutoSyncAt > AUTO_SYNC_STALE_MS
            if (stale) doAutoSync()
            while (isActive) {
                delay(AUTO_SYNC_INTERVAL_MS)
                doAutoSync()
            }
        }
    }

    private suspend fun doAutoSync() {
        if (isRefreshing) return
        lastAutoSyncAt = System.currentTimeMillis()
        val result = GlobalSyncManager.syncAllQuiet(this@MainActivity)
        if (result.success) {
            refreshLastUpdateLabel()
            runAlertCheck()
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleAlertIntent(intent)
    }

    private fun handleAlertIntent(intent: Intent?) {
        if (!AuthManager(this).isLoggedIn()) return
        val open = intent?.getStringExtra(AlertNotifier.EXTRA_OPEN)
            ?: intent?.getStringExtra("open")
            ?: return
        intent?.removeExtra(AlertNotifier.EXTRA_OPEN)
        intent?.removeExtra("open")
        if (!BuildConfig.VIP_SIGNALS_ENABLED &&
            (open.startsWith("signals:") || open == "vip")
        ) {
            openPage(MainPageTarget.SIGNALS)
            return
        }
        when {
            open.startsWith("signals:") -> {
                val market = open.substringAfter("signals:")
                lifecycleScope.launch(Dispatchers.IO) {
                    GlobalSyncManager.awaitIdle()
                    var result = GlobalSyncManager.syncSignals(applicationContext)
                    if (!result.success) {
                        GlobalSyncManager.awaitIdle()
                        result = GlobalSyncManager.syncSignals(applicationContext)
                    }
                    withContext(Dispatchers.Main) {
                        loadFragment(
                            ir.mjahmadi.bazarban.ai.ui.signal.SignalFragment.newInstance(market)
                        )
                    }
                }
            }
            open == "vip" -> {
                openPage(MainPageTarget.PROFILE)
            }
            open == "alerts" -> {
                openPage(MainPageTarget.ALERT_SETTINGS)
            }
            open == "messages" -> {
                openPage(MainPageTarget.MESSAGES)
            }
        }
    }

    private fun requestNotifPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(
                this, android.Manifest.permission.POST_NOTIFICATIONS
            ) != PackageManager.PERMISSION_GRANTED
        ) {
            ActivityCompat.requestPermissions(
                this, arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 1001
            )
        }
    }

    private fun refreshLastUpdateLabel() {
        lifecycleScope.launch {
            val meta = AppDatabase.getInstance(this@MainActivity).dao()
                .getSyncMeta("iran_market")
            val time = meta?.lastSyncAt ?: 0L
            val header = binding.navigationView.getHeaderView(0)
            val tv = header.findViewById<TextView>(R.id.tvLastUpdate)
            val text = if (time > 0) PersianDateUtils.formatCompactJalali(time) else null
            if (text != null) {
                tv.text = "آخرین بروزرسانی: $text"
                tv.visibility = View.VISIBLE
            } else {
                tv.visibility = View.GONE
            }
        }
    }
    private fun performGlobalInit() {
        if (isRefreshing) return

        // ۱) محتوای کش‌شده در Room فوراً نمایش داده می‌شود و ورود به اپ
        //    منتظر شبکه نمی‌ماند (رفع «بروزرسانی طولانی هنگام ورود»).
        val loggedIn = AuthManager(this).isLoggedIn()
        if (loggedIn) {
            setAuthChromeLocked(false)
            loadFragment(DashboardFragment())
        } else {
            replaceFragment(AuthGateFragment.newInstance())
            setAuthChromeLocked(true)
        }
        handleAlertIntent(intent)

        // ۲) سینک در پس‌زمینه انجام می‌شود و محتوای کش‌شده در دسترس می‌ماند.
        //    لودینگ مرکزی فقط تا پایان دریافت دادهٔ سرور نمایش داده می‌شود.
        isRefreshing = true
        // تا startAutoSync در onStart فوراً یک سینک دوم را موازی شروع نکند
        lastAutoSyncAt = System.currentTimeMillis()

        lifecycleScope.launch {
            if (loggedIn) BrandLoadingDialog.showData(this@MainActivity)

            val syncJob = async(Dispatchers.IO) {
                try {
                    syncAllJoining()
                } catch (e: Exception) {
                    GlobalSyncManager.SyncResult(false, e.message ?: "خطای ناشناخته")
                }
            }

            val result = syncJob.await()
            BrandLoadingDialog.dismissData()
            isRefreshing = false
            lastAutoSyncAt = System.currentTimeMillis()

            if (result.success) {
                refreshLastUpdateLabel()
                runAlertCheck()
                if (result.message.contains("اما")) {
                    ToastUtils.info(this@MainActivity, result.message)
                } else {
                    ToastUtils.success(this@MainActivity, "اطلاعات با موفقیت بروز شد")
                }
            } else {
                ToastUtils.error(
                    this@MainActivity,
                    syncErrorMessage(result) + "؛ اطلاعات ذخیره‌شده نمایش داده می‌شود"
                )
            }
        }
    }

    private fun setupToolbar() {
        binding.btnToolbarMenu.setOnClickListener {
            binding.drawerLayout.openDrawer(GravityCompat.END)
        }

        // هدر کشو باید زیر نوار وضعیت شروع شود
        val header = binding.navigationView.getHeaderView(0)
        header.setPadding(
            header.paddingLeft,
            header.paddingTop + getStatusBarHeight(),
            header.paddingRight,
            header.paddingBottom
        )
        header.findViewById<View>(R.id.cardRefresh).setOnClickListener {
            binding.drawerLayout.closeDrawer(GravityCompat.END)
            requestRefresh()
        }
    }

    private fun getStatusBarHeight(): Int {
        val resId = resources.getIdentifier("status_bar_height", "dimen", "android")
        return if (resId > 0) resources.getDimensionPixelSize(resId) else 0
    }

    private fun setupDrawer() {
        binding.navigationView.setNavigationItemSelectedListener { item ->
            when (item.itemId) {
                R.id.nav_dashboard -> openPage(MainPageTarget.DASHBOARD)
                R.id.nav_iran_market -> openPage(MainPageTarget.IRAN_MARKET)
                R.id.nav_crypto -> openPage(MainPageTarget.CRYPTO)
                R.id.nav_forex -> openPage(MainPageTarget.FOREX)
                R.id.nav_gold -> openPage(MainPageTarget.GOLD)
                R.id.nav_stock -> openPage(MainPageTarget.STOCK)
                R.id.nav_currency -> openPage(MainPageTarget.CURRENCY)
                R.id.nav_signals -> openPage(MainPageTarget.SIGNALS)
                R.id.nav_smart_alert -> openPage(MainPageTarget.SMART_ALERT)
                R.id.nav_messages -> openPage(MainPageTarget.MESSAGES)
                R.id.nav_profile -> openPage(MainPageTarget.PROFILE)
                R.id.nav_alerts -> openPage(MainPageTarget.ALERT_SETTINGS)
                R.id.nav_about -> openPage(MainPageTarget.ABOUT)
                R.id.nav_contact -> openPage(MainPageTarget.CONTACT)
            }
            binding.drawerLayout.closeDrawer(GravityCompat.END)
            true
        }
    }

    fun openSignalHistory(market: String) {
        historyMarket = market
        openPage(MainPageTarget.SIGNAL_HISTORY)
    }

    fun openPage(target: MainPageTarget) {
        syncBottomNav(target)
        // تب فعلی اگر همین صفحه است، چیزی نمی‌کنیم
        if (currentTab == target) return
        currentTab = target
        when (target) {
            MainPageTarget.NONE -> return
            MainPageTarget.DASHBOARD -> replaceFragment(DashboardFragment())
            MainPageTarget.IRAN_MARKET -> replaceFragment(IranMarketFragment())
            MainPageTarget.CRYPTO -> replaceFragment(CryptoFragment())
            MainPageTarget.FOREX -> replaceFragment(ForexFragment())
            MainPageTarget.GOLD -> replaceFragment(GoldFragment())
            MainPageTarget.STOCK -> replaceFragment(StockFragment())
            MainPageTarget.CURRENCY -> replaceFragment(CurrencyFragment())
            MainPageTarget.SIGNALS -> replaceFragment(
                if (BuildConfig.VIP_SIGNALS_ENABLED) {
                    ir.mjahmadi.bazarban.ai.ui.signal.SignalFragment.newInstance()
                } else {
                    ir.mjahmadi.bazarban.ai.ui.signal.VipComingSoonFragment.newInstance()
                }
            )
            MainPageTarget.SMART_ALERT -> replaceFragment(SmartAlertFragment())
            MainPageTarget.MESSAGES -> replaceFragment(ir.mjahmadi.bazarban.ai.ui.message.MessagesFragment())
            MainPageTarget.PROFILE -> replaceFragment(ir.mjahmadi.bazarban.ai.ui.signal.UserProfileFragment.newInstance())
            MainPageTarget.ALERT_SETTINGS -> replaceFragment(ir.mjahmadi.bazarban.ai.ui.signal.AlertSettingsFragment())
            MainPageTarget.ABOUT -> replaceFragment(ir.mjahmadi.bazarban.ai.ui.menu.AboutFragment())
            MainPageTarget.CONTACT -> replaceFragment(ir.mjahmadi.bazarban.ai.ui.menu.ContactFragment())
            MainPageTarget.SIGNAL_HISTORY -> replaceFragment(
                ir.mjahmadi.bazarban.ai.ui.signal.SignalHistoryFragment.newInstance(historyMarket)
            )
        }
    }

    private fun syncBottomNav(target: MainPageTarget) {
        val itemId = when (target) {
            MainPageTarget.DASHBOARD -> R.id.nav_dashboard
            MainPageTarget.IRAN_MARKET -> R.id.nav_iranmarket
            MainPageTarget.CRYPTO -> R.id.nav_crypto
            MainPageTarget.FOREX -> R.id.nav_forex
            else -> R.id.nav_more
        }
        if (binding.bottomNavigation.selectedItemId == itemId) return
        syncingBottomNav = true
        binding.bottomNavigation.selectedItemId = itemId
        binding.bottomNavigation.post { syncingBottomNav = false }
    }

    /** جایگزینی فرگمنت بدون انباشت back stack (جلوگیری از چندباره باز شدن) */
    private fun replaceFragment(fragment: Fragment) {
        if (isFinishing || isDestroyed) return
        supportFragmentManager.popBackStack(null, androidx.fragment.app.FragmentManager.POP_BACK_STACK_INCLUSIVE)
        supportFragmentManager.beginTransaction()
            .replace(R.id.fragmentContainer, fragment)
            .commitAllowingStateLoss()
    }

    fun onAuthDone() {
        currentTab = MainPageTarget.NONE
        setAuthChromeLocked(false)
        openPage(MainPageTarget.DASHBOARD)
    }

    fun onLoggedOut() {
        currentTab = MainPageTarget.NONE
        replaceFragment(AuthGateFragment.newInstance())
        setAuthChromeLocked(true)
    }

    private fun setAuthChromeLocked(locked: Boolean) {
        binding.bottomNavigation.visibility = if (locked) View.GONE else View.VISIBLE
        binding.drawerLayout.setDrawerLockMode(
            if (locked) DrawerLayout.LOCK_MODE_LOCKED_CLOSED else DrawerLayout.LOCK_MODE_UNLOCKED,
            GravityCompat.END
        )
    }

    private fun loadLastSyncStamp() {
        lifecycleScope.launch(Dispatchers.IO) {
            val meta = AppDatabase.getInstance(this@MainActivity).dao().getSyncMeta("iran_market")
            lastAutoSyncAt = meta?.lastSyncAt ?: 0L
        }
    }

    private suspend fun syncAllJoining(): GlobalSyncManager.SyncResult {
        val first = GlobalSyncManager.syncAllQuiet(this)
        if (first.success || first.message != "همگام‌سازی در حال اجراست") return first
        val wasFull = GlobalSyncManager.fullSyncActive
        GlobalSyncManager.awaitIdle()
        return if (wasFull) {
            GlobalSyncManager.SyncResult(true, "اطلاعات با موفقیت بروز شد")
        } else {
            GlobalSyncManager.syncAllQuiet(this)
        }
    }

    private fun refreshAll() {
        if (isRefreshing) {
            ToastUtils.info(this@MainActivity, "بروزرسانی در حال اجراست؛ لطفاً چند لحظه صبر کنید")
            return
        }
        isRefreshing = true

        lifecycleScope.launch {
            BrandLoadingDialog.showData(this@MainActivity)
            val result = try {
                syncAllJoining()
            } catch (e: Exception) {
                GlobalSyncManager.SyncResult(false, e.message ?: "خطای ناشناخته")
            }
            BrandLoadingDialog.dismissData()
            isRefreshing = false
            lastAutoSyncAt = System.currentTimeMillis()

            val current = supportFragmentManager.findFragmentById(R.id.fragmentContainer)
            if (current is Refreshable) {
                current.refresh {}
            }

            when {
                result.message == "همگام‌سازی در حال اجراست" ->
                    ToastUtils.info(this@MainActivity, "همگام‌سازی در حال اجراست؛ چند لحظه بعد دوباره تلاش کنید")
                result.success && result.message.contains("اما") -> {
                    refreshLastUpdateLabel()
                    runAlertCheck()
                    ToastUtils.info(this@MainActivity, result.message)
                }
                result.success -> {
                    refreshLastUpdateLabel()
                    runAlertCheck()
                    ToastUtils.success(this@MainActivity, "اطلاعات با موفقیت بروز شد")
                }
                else -> ToastUtils.error(this@MainActivity, syncErrorMessage(result))
            }
        }
    }

    /** پیام قابل فهم برای شکست سینک؛ اگر خطای فنی خام بود، علت رایج را ترجمه می‌کند. */
    private fun syncErrorMessage(result: GlobalSyncManager.SyncResult): String {
        val raw = result.message.trim()
        val reason = when {
            raw.isBlank() || raw == "پاسخی از سرور دریافت نشد" ->
                "پاسخی از سرور دریافت نشد؛ اتصال اینترنت را بررسی کنید"
            raw.contains("UnknownHost", true) || raw.contains("Unable to resolve", true) ->
                "اتصال اینترنت را بررسی کنید"
            raw.contains("timed out", true) || raw.contains("timeout", true) ->
                "سرور در زمان مقرر پاسخ نداد"
            raw.contains("HTTP 5", true) -> "سرور موقتاً در دسترس نیست"
            raw.contains("HTTP 4", true) -> "درخواست توسط سرور رد شد"
            raw.contains("Connection", true) || raw.contains("connect", true) ->
                "اتصال به سرور برقرار نشد"
            else -> raw
        }
        return "بروزرسانی ناموفق بود: $reason"
    }

    fun requestRefresh() = refreshAll()

    private fun runAlertCheck() {
        // دستگاه‌های دارای FCM، هشدارها را از طریق سرور دریافت می‌کنند؛
        // چک محلی فقط برای دستگاه‌های بدون Play Services (مانند هواوی) لازم است.
        if (AlertScheduler.usesFcm(this)) return
        lifecycleScope.launch(kotlinx.coroutines.Dispatchers.IO) {
            try {
                SignalAlertChecker.check(this@MainActivity)
            } catch (_: Exception) {}
        }
    }

    /** پیشرفت واقعی دانلود را به لودینگ مرکزی بارگذاری اطلاعات می‌دهد. */
    private fun observeSyncProgress() {
        lifecycleScope.launch {
            SyncProgress.state.collectLatest { st -> renderSyncProgress(st) }
        }
    }

    private fun renderSyncProgress(st: SyncProgress.State?) {
        if (st == null) return
        val detail = when {
            st.allBytesDone -> "در حال ذخیره‌سازی و پردازش…"
            st.totalBytes > 0 -> String.format(
                Locale.US,
                "حجم: %.1f/%.1f کیلوبایت",
                st.downloadedKb, st.totalKb
            )
            st.dbNotModified -> "تغییری نیست؛ دریافت سیگنال‌ها…"
            else -> "در حال بررسی تغییرات…"
        }
        BrandLoadingDialog.updateData(st.percent, detail)
    }

    private fun setupBackPressHandler() {
        onBackPressedDispatcher.addCallback(this) {
            // اگر کشو باز است، اول آن را ببند
            if (binding.drawerLayout.isDrawerOpen(GravityCompat.END)) {
                binding.drawerLayout.closeDrawer(GravityCompat.END)
                return@addCallback
            }
            // لایه‌های رویی (مثل نمودار) اول بسته می‌شوند
            if (supportFragmentManager.backStackEntryCount > 0) {
                supportFragmentManager.popBackStack()
                return@addCallback
            }
            when (currentTab) {
                MainPageTarget.DASHBOARD -> showExitConfirmationDialog()
                MainPageTarget.NONE -> showExitConfirmationDialog()
                MainPageTarget.SIGNAL_HISTORY -> {
                    replaceFragment(
                        if (BuildConfig.VIP_SIGNALS_ENABLED) {
                            ir.mjahmadi.bazarban.ai.ui.signal.SignalFragment.newInstance(historyMarket)
                        } else {
                            ir.mjahmadi.bazarban.ai.ui.signal.VipComingSoonFragment.newInstance()
                        }
                    )
                    currentTab = MainPageTarget.SIGNALS
                }
                else -> {
                    // هر صفحه‌ای → داشبورد
                    openPage(MainPageTarget.DASHBOARD)
                    binding.bottomNavigation.selectedItemId = R.id.nav_dashboard
                }
            }
        }
    }

    private fun showExitConfirmationDialog() {
        AlertDialog.Builder(this, R.style.BazarbanDialog)
            .setTitle("خروج از برنامه")
            .setMessage("آیا می‌خواهید خارج شوید؟")
            .setPositiveButton("بله") { _, _ -> finishAffinity() }
            .setNegativeButton("خیر", null)
            .show()
    }

    private fun setupBottomNavigation() {
        binding.bottomNavigation.setOnItemSelectedListener { item ->
            if (syncingBottomNav) return@setOnItemSelectedListener true
            when (item.itemId) {
                R.id.nav_dashboard -> openPage(MainPageTarget.DASHBOARD)
                R.id.nav_iranmarket -> openPage(MainPageTarget.IRAN_MARKET)
                R.id.nav_crypto -> openPage(MainPageTarget.CRYPTO)
                R.id.nav_forex -> openPage(MainPageTarget.FOREX)
                R.id.nav_more -> {
                    binding.drawerLayout.openDrawer(GravityCompat.END)
                    return@setOnItemSelectedListener true
                }
                else -> return@setOnItemSelectedListener false
            }
            true
        }
    }

    private fun loadFragment(fragment: Fragment) {
        if (isFinishing || isDestroyed) return
        supportFragmentManager.beginTransaction()
            .replace(R.id.fragmentContainer, fragment)
            .addToBackStack(null)
            .commitAllowingStateLoss()
    }

    private fun showMoreOptions() {
        val bottomSheet = MoreOptionsBottomSheet()
        bottomSheet.show(supportFragmentManager, "MoreOptions")
    }
}
