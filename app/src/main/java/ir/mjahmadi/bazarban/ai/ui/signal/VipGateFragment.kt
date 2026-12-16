package ir.mjahmadi.bazarban.ai.ui.signal

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.RadioButton
import androidx.appcompat.app.AlertDialog
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import ir.mjahmadi.bazarban.ai.R
import ir.mjahmadi.bazarban.ai.VipGateNav
import ir.mjahmadi.bazarban.ai.data.model.PurchaseRequestResult
import ir.mjahmadi.bazarban.ai.data.model.VipPlan
import ir.mjahmadi.bazarban.ai.data.repository.DataRepository
import ir.mjahmadi.bazarban.ai.databinding.FragmentVipGateBinding
import ir.mjahmadi.bazarban.ai.ui.loading.BrandButtonLoading
import ir.mjahmadi.bazarban.ai.utils.DeviceInfo
import ir.mjahmadi.bazarban.ai.utils.ErrorMessages
import ir.mjahmadi.bazarban.ai.utils.ToastUtils
import ir.mjahmadi.bazarban.ai.vip.AuthManager
import ir.mjahmadi.bazarban.ai.vip.VipManager
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

class VipGateFragment : Fragment() {

    private var _binding: FragmentVipGateBinding? = null
    private val binding get() = _binding!!
    private val vipManager by lazy { VipManager(requireContext()) }
    private val repository = DataRepository()

    private val plans = mutableListOf<VipPlan>()
    private var cardNumber = ""
    private var cardHolder = ""
    private var currentPurchase: PurchaseRequestResult? = null
    private var pollJob: Job? = null
    private val allowVip: Boolean
        get() = arguments?.getBoolean(ARG_ALLOW_VIP, false) == true

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentVipGateBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        setupButtons()
        loadPlans()
    }

    override fun onResume() {
        super.onResume()
    }

    override fun onDestroyView() {
        super.onDestroyView()
        pollJob?.cancel()
        _binding = null
    }

    private fun setupButtons() {
        binding.btnBack.setOnClickListener {
            pollJob?.cancel()
            requireActivity().onBackPressedDispatcher.onBackPressed()
        }

        binding.btnBuyMain.setOnClickListener {
            binding.llBuyDrawer.visibility = View.VISIBLE
            binding.llPayInfoArea.visibility = View.VISIBLE
            binding.tvPayInfoChevron.text = "▲"
        }

        binding.btnPayInfoHeader.setOnClickListener {
            toggleVisibility(binding.llPayInfoArea, binding.tvPayInfoChevron)
        }

        binding.btnDepositHeader.setOnClickListener {
            toggleVisibility(binding.llDepositArea, binding.tvDepositChevron)
        }

        binding.btnTransfer.setOnClickListener {
            toggleVisibility(binding.llTransferDrawer, null)
        }

        binding.btnGetPayment.setOnClickListener { requestPayment() }
        binding.btnCopyCard.setOnClickListener { copyCard() }
        binding.btnCopyRecovery.setOnClickListener { copyRecovery() }
        binding.btnClosePayInfo.setOnClickListener { closePayInfo() }
        binding.btnGuide.setOnClickListener {
            showStatus("کارت و مبلغ را از «دریافت اطلاعات خرید» بردارید، واریز کنید و شماره پیگیری را ثبت کنید.", isError = false)
        }
        binding.btnRegisterDeposit.setOnClickListener { registerDeposit() }
        binding.btnCloseDeposit.setOnClickListener {
            toggleVisibility(binding.llDepositArea, binding.tvDepositChevron)
        }
        binding.btnCheckStatus.setOnClickListener { checkStatus() }
        binding.btnTransferSubmit.setOnClickListener { submitTransferRequest() }
        binding.btnCloseTransfer.setOnClickListener {
            toggleVisibility(binding.llTransferDrawer, null)
        }
    }

    private fun toggleVisibility(target: View, chevron: android.widget.TextView?) {
        val show = target.visibility != View.VISIBLE
        target.visibility = if (show) View.VISIBLE else View.GONE
        chevron?.text = if (show) "▲" else "▼"
    }

    private fun loadPlans() {
        lifecycleScope.launch {
            repository.getVipPlans().fold(
                onSuccess = { (list, card) ->
                    plans.clear()
                    plans.addAll(list)
                    cardNumber = card.first
                    cardHolder = card.second
                    binding.rgPlans.removeAllViews()
                    list.forEachIndexed { index, plan ->
                        val rb = RadioButton(requireContext())
                        rb.id = View.generateViewId()
                        rb.text = "${plan.label} — ${formatAmount(plan.amount)} تومان"
                        rb.setTextColor(requireContext().getColor(android.R.color.white))
                        rb.textSize = 15f
                        binding.rgPlans.addView(rb)
                        if (index == 0) rb.isChecked = true
                    }
                },
                onFailure = { e ->
                    showStatus(ErrorMessages.from(e), isError = true)
                }
            )
        }
    }

    private fun selectedPlan(): VipPlan? {
        val checkedId = binding.rgPlans.checkedRadioButtonId
        if (checkedId == View.NO_ID) return null
        var index = -1
        for (i in 0 until binding.rgPlans.childCount) {
            if (binding.rgPlans.getChildAt(i).id == checkedId) {
                index = i
                break
            }
        }
        return if (index in plans.indices) plans[index] else null
    }

    private fun requestPayment() {
        val plan = selectedPlan() ?: run {
            showStatus("ابتدا یک پلن انتخاب کنید", isError = true)
            return
        }
        BrandButtonLoading.start(binding.btnGetPayment)
        lifecycleScope.launch {
            val deviceId = DeviceInfo.getDeviceId(requireContext())
            repository.requestPurchase(deviceId, plan.plan).fold(
                onSuccess = { result ->
                    BrandButtonLoading.stop(binding.btnGetPayment)
                    if (result.success) {
                        currentPurchase = result
                        if (result.renew) {
                            showRenewDialog(result)
                        } else {
                            showPaymentPanel(result)
                        }
                    } else {
                        showStatus(result.message, isError = true)
                    }
                },
                onFailure = { e ->
                    BrandButtonLoading.stop(binding.btnGetPayment)
                    showStatus(ErrorMessages.from(e), isError = true)
                }
            )
        }
    }

    private fun showRenewDialog(result: PurchaseRequestResult) {
        val prev = buildList {
            if (result.prevName.isNotBlank()) add("نام: ${result.prevName}")
            if (result.prevPhone.isNotBlank()) add("تلفن: ${result.prevPhone}")
        }.joinToString("، ")
        AlertDialog.Builder(requireContext(), R.style.BazarbanDialog)
            .setTitle("شما قبلاً اشتراک VIP داشته‌اید")
            .setMessage(
                "می‌خواهید با همین مشخصات تمدید کنید؟\n\n$prev\n\n" +
                    "با انتخاب «تمدید»، نام و نام خانوادگی و شماره همراه به‌صورت خودکار ثبت می‌شود." +
                    "\n\nاگر اکنون نمی‌خواهید، «خیر» را بزنید."
            )
            .setPositiveButton("تمدید") { _, _ ->
                showPaymentPanel(result)
            }
            .setNegativeButton("خیر") { _, _ ->
                closePurchase()
            }
            .show()
    }

    private fun showPaymentPanel(result: PurchaseRequestResult) {
        binding.tvPayCardNumber.text = "کارت:" + " \u200E" + formatCard(result.cardNumber)
        binding.tvPayCardHolder.text = "به نام: ${result.cardHolder}"
        binding.tvPayAmount.text = "مبلغ: ${formatAmount(result.amount)} تومان"
        binding.tvPayRecovery.text = "کد بازیابی:" + " \u200E" + result.recoveryCode
        binding.tvDepositDeviceId.text = "شناسه دستگاه:" + " \u200E" + DeviceInfo.getDeviceId(requireContext())
        binding.btnCopyCard.visibility = View.VISIBLE
        binding.btnCopyRecovery.visibility = View.VISIBLE
        binding.dividerCopy.visibility = View.VISIBLE
        binding.llPayInfoArea.visibility = View.VISIBLE
        binding.tvPayInfoChevron.text = "▲"
        showStatus(
            "مبلغ را به کارت بالا واریز کنید، سپس مشخصات و شماره پیگیری را در بخش «ثبت اطلاعات واریزی» وارد کنید",
            isError = false
        )
    }

    private fun copyCard() {
        val card = currentPurchase?.cardNumber?.takeIf { it.isNotBlank() } ?: cardNumber
        if (card.isBlank()) {
            showStatus("شماره کارت در دسترس نیست", isError = true)
            return
        }
        val clipboard =
            requireContext().getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        clipboard.setPrimaryClip(ClipData.newPlainText("card", card.replace(" ", "")))
        ToastUtils.success(requireContext(), "شماره کارت کپی شد")
    }

    private fun copyRecovery() {
        val code = currentPurchase?.recoveryCode?.takeIf { it.isNotBlank() } ?: run {
            showStatus("کد بازیابی در دسترس نیست", isError = true)
            return
        }
        val clipboard =
            requireContext().getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        clipboard.setPrimaryClip(ClipData.newPlainText("recovery", code))
        ToastUtils.success(requireContext(), "کد بازیابی کپی شد")
    }

    private fun closePurchase() {
        currentPurchase = null
        binding.llBuyDrawer.visibility = View.GONE
        binding.llPayInfoArea.visibility = View.GONE
    }

    private fun closePayInfo() {
        binding.btnCopyCard.visibility = View.GONE
        binding.btnCopyRecovery.visibility = View.GONE
        binding.dividerCopy.visibility = View.GONE
        toggleVisibility(binding.llPayInfoArea, binding.tvPayInfoChevron)
    }

    private fun registerDeposit() {
        val purchase = currentPurchase ?: run {
            showStatus("ابتدا «دریافت اطلاعات خرید» را باز کرده و اطلاعات پرداخت را دریافت کنید", isError = true)
            return
        }
        val depositCard = binding.etDepositCard.text.toString().trim()
        val tracking = binding.etTracking.text.toString().trim()
        val referenceStr = binding.etReference.text.toString().trim()

        if (depositCard.isEmpty()) {
            showStatus("شماره کارت واریز را وارد کنید", isError = true)
            return
        }
        if (tracking.isEmpty()) {
            showStatus("شماره پیگیری را وارد کنید", isError = true)
            return
        }
        if (referenceStr.isEmpty()) {
            showStatus("شماره ارجاع را وارد کنید", isError = true)
            return
        }

        BrandButtonLoading.start(binding.btnRegisterDeposit)
        lifecycleScope.launch {
            val deviceId = DeviceInfo.getDeviceId(requireContext())
            repository.registerDeposit(
                purchase.ref, deviceId, purchase.ref,
                depositCard, tracking, referenceStr
            ).fold(
                onSuccess = { (ok, message) ->
                    BrandButtonLoading.stop(binding.btnRegisterDeposit)
                    if (ok) {
                        val authManager = AuthManager(requireContext())
                        vipManager.saveSubscriptionInfo(
                            authManager.fullName(), authManager.phone(), purchase.recoveryCode
                        )
                        showStatus(message, isError = false)
                        ToastUtils.success(requireContext(), "اطلاعات واریز ثبت شد")
                        startPolling()
                    } else {
                        showStatus(message, isError = true)
                    }
                },
                onFailure = { e ->
                    BrandButtonLoading.stop(binding.btnRegisterDeposit)
                    showStatus(ErrorMessages.from(e), isError = true)
                }
            )
        }
    }

    private fun startPolling() {
        pollJob?.cancel()
        pollJob = viewLifecycleOwner.lifecycleScope.launch {
            var attempts = 0
            while (isActive && attempts < 12) {
                delay(10_000)
                attempts++
                val deviceId = DeviceInfo.getDeviceId(requireContext())
                val status = repository.checkVipStatus(deviceId).getOrNull() ?: continue
                if (status.vip) {
                    vipManager.activateFromServer(true, status.expiresAt)
                    if (status.name.isNotBlank() || status.phone.isNotBlank() || status.recoveryCode.isNotBlank()) {
                        vipManager.saveSubscriptionInfo(status.name, status.phone, status.recoveryCode)
                    }
                    ToastUtils.success(requireContext(), "VIP فعال شد")
                    VipGateNav.goToSignals(requireActivity().supportFragmentManager)
                    return@launch
                }
            }
        }
    }

    private fun checkStatus() {
        showStatus("در حال بررسی اشتراک…", isError = false)
        lifecycleScope.launch {
            val deviceId = DeviceInfo.getDeviceId(requireContext())
            repository.checkVipStatus(deviceId).fold(
                onSuccess = { status ->
                    if (status.vip) {
                        vipManager.activateFromServer(true, status.expiresAt)
                        if (status.name.isNotBlank() || status.phone.isNotBlank() || status.recoveryCode.isNotBlank()) {
                            vipManager.saveSubscriptionInfo(status.name, status.phone, status.recoveryCode)
                        }
                        val days = vipManager.daysLeft()
                        val extra = if (days < 0) "" else " — $days روز باقیمانده"
                        ToastUtils.success(requireContext(), "VIP فعال شد$extra")
                        VipGateNav.goToSignals(requireActivity().supportFragmentManager)
                    } else if (status.pending) {
                        showStatus(
                            "پرداخت شما در انتظار تأیید ادمین است. لطفاً بعداً دوباره «بررسی اشتراک» را بزنید (تا ۴ ساعت کاری).",
                            isError = false
                        )
                    } else {
                        showStatus("اشتراک VIP برای این دستگاه پیدا نشد", isError = true)
                    }
                },
                onFailure = { e ->
                    showStatus(ErrorMessages.from(e), isError = true)
                }
            )
        }
    }

    private fun submitTransferRequest() {
        val name = binding.etTransferName.text.toString().trim()
        val phone = binding.etTransferPhone.text.toString().trim()
        val recovery = binding.etTransferRecovery.text.toString().trim()

        if (name.isEmpty()) {
            showStatus("نام و نام خانوادگی را وارد کنید", isError = true)
            return
        }
        if (phone.isEmpty()) {
            showStatus("شماره همراه را وارد کنید", isError = true)
            return
        }
        if (recovery.isEmpty()) {
            showStatus("کد بازیابی را وارد کنید", isError = true)
            return
        }

        BrandButtonLoading.start(binding.btnTransferSubmit)
        lifecycleScope.launch {
            val newDeviceId = DeviceInfo.getDeviceId(requireContext())
            repository.requestTransfer(name, phone, recovery, newDeviceId).fold(
                onSuccess = { (ok, message) ->
                    BrandButtonLoading.stop(binding.btnTransferSubmit)
                    if (ok) {
                        showStatus(message, isError = false)
                        ToastUtils.success(requireContext(), message)
                        binding.etTransferName.text?.clear()
                        binding.etTransferPhone.text?.clear()
                        binding.etTransferRecovery.text?.clear()
                        toggleVisibility(binding.llTransferDrawer, null)
                    } else {
                        showStatus(message, isError = true)
                    }
                },
                onFailure = { e ->
                    BrandButtonLoading.stop(binding.btnTransferSubmit)
                    showStatus(ErrorMessages.from(e), isError = true)
                }
            )
        }
    }

    private fun showStatus(message: String, isError: Boolean) {
        if (_binding == null) return
        binding.tvStatus.text = message
        binding.tvStatus.setTextColor(
            requireContext().getColor(
                if (isError) android.R.color.holo_red_light
                else android.R.color.holo_green_light
            )
        )
    }

    private fun formatCard(number: String): String {
        val cleaned = number.replace(" ", "")
        return cleaned.chunked(4).joinToString(" ")
    }

    private fun formatAmount(value: Long): String {
        val reversed = value.toString().reversed()
        val grouped = reversed.chunked(3).joinToString(",").reversed()
        return grouped
            .replace('0', '۰').replace('1', '۱').replace('2', '۲').replace('3', '۳')
            .replace('4', '۴').replace('5', '۵').replace('6', '۶').replace('7', '۷')
            .replace('8', '۸').replace('9', '۹').replace(',', '٬')
    }

    companion object {
        private const val ARG_ALLOW_VIP = "allow_vip"

        fun newInstance(allowVip: Boolean = false): VipGateFragment {
            val fragment = VipGateFragment()
            val args = Bundle()
            args.putBoolean(ARG_ALLOW_VIP, allowVip)
            fragment.arguments = args
            return fragment
        }
    }
}