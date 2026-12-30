package com.payguard.android.ui.state

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.payguard.android.crypto.CanonicalJson
import com.payguard.android.crypto.EvidenceVerifier
import com.payguard.android.crypto.Pg2Protocol
import com.payguard.android.data.LocalSandboxRepository
import com.payguard.android.data.PayGuardApiException
import com.payguard.android.data.PayGuardRepository
import com.payguard.android.data.RemotePayGuardRepository
import com.payguard.android.hardware.AttachedUsbBridge
import com.payguard.android.hardware.UsbHardwareMonitor
import com.payguard.android.model.AgentOfferReview
import com.payguard.android.model.AgentReviewRequest
import com.payguard.android.model.CapIncreaseRequest
import com.payguard.android.model.DashboardSnapshot
import com.payguard.android.model.MonitorDemoResult
import com.payguard.android.model.MonitorStatus
import com.payguard.android.model.PermissionCreateRequest
import com.payguard.android.model.PolicyUpdateRequest
import com.payguard.android.model.PromptParser
import com.payguard.android.model.RiskRulesUpdateRequest
import com.payguard.android.model.RuntimeModeUpdateRequest
import com.payguard.android.model.SerialPortInfo
import com.payguard.android.model.TaskDraft
import com.payguard.android.model.TransactionRecord
import com.payguard.android.model.VerifyReport
import com.payguard.android.security.ConnectionMode
import com.payguard.android.security.SavedConnectionConfig
import com.payguard.android.security.SecureTokenStore
import com.payguard.android.ui.components.PayGuardTab
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject

enum class ConsentPreset { UNDER_800, UP_TO_800, EXACT_TICKET }

enum class SafetyLabSection(val label: String) {
    DEFENSES("Test Defenses"),
    DEVICE("My Key & Device"),
    VERIFY("Verify Receipt"),
    RULES("Spending Rules"),
}

data class PayGuardUiState(
    val selectedTab: PayGuardTab = PayGuardTab.HOME,
    val safetySection: SafetyLabSection = SafetyLabSection.DEFENSES,
    val homeStep: Int = 1, // 1=Ask, 2=Approve, 3=Pick Ticket, 4=Result
    val promptText: String = "Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹800.",
    val consentPreset: ConsentPreset = ConsentPreset.UNDER_800,
    val currentDraft: TaskDraft? = null,
    val offerReview: AgentOfferReview? = null,
    val reviewBusy: Boolean = false,
    val capInputRupees: String = "",
    val raisePolicyCap: Boolean = false,
    val capDismissed: Boolean = false,
    val capIncreasePendingAmountPaise: Long? = null,
    val selectedPermissionId: String? = null,
    val reSearchBanner: String? = null,
    val lastResultTx: TransactionRecord? = null,
    val snapshot: DashboardSnapshot? = null,
    val monitorStatus: MonitorStatus? = null,
    val lastMonitorDemo: MonitorDemoResult? = null,
    val serialPorts: List<SerialPortInfo> = emptyList(),
    val usbDevices: List<AttachedUsbBridge> = emptyList(),
    val scenarioResults: Map<String, JsonObject> = emptyMap(),
    val runningScenarioId: String? = null,
    val lastBalanceDeltaPaise: Long? = null,
    val searchQuery: String = "",
    val filteredTransactions: List<TransactionRecord>? = null,
    val isLoading: Boolean = true,
    val isBusy: Boolean = false,
    val errorBanner: String? = null,
    val snackbarMessage: String? = null,
    // Proof modal
    val proofTx: TransactionRecord? = null,
    val proofEvidenceJson: String? = null,
    val proofVerifyReport: VerifyReport? = null,
    val isVerifyingProof: Boolean = false,
    // Safety Lab standalone Verify tab
    val labSelectedTxId: String? = null,
    val labVerifyReport: VerifyReport? = null,
    val labEvidencePreview: String? = null,
    // Connection modal
    val showConnectionSheet: Boolean = false,
    val connectionConfig: SavedConnectionConfig = SavedConnectionConfig(),
    val connectedRole: String = "owner",
    val epochSecondsNow: Long = System.currentTimeMillis() / 1000L,
    val serverClockOffsetSec: Long = 0L,
) {
    val serverNowSec: Long get() = epochSecondsNow + serverClockOffsetSec
}

class PayGuardViewModel(application: Application) : AndroidViewModel(application) {
    private val tokenStore = SecureTokenStore(application)
    private val usbMonitor = UsbHardwareMonitor(application)
    private val prettyJson = Json { prettyPrint = true; ignoreUnknownKeys = true }

    private var repo: PayGuardRepository = LocalSandboxRepository()
    private var liveEventsJob: Job? = null
    private var clockJob: Job? = null
    private var lastKnownBalance: Long? = null

    private val _uiState = MutableStateFlow(
        PayGuardUiState(
            connectionConfig = tokenStore.load(),
            usbDevices = usbMonitor.listAttachedEsp32Devices(),
        )
    )
    val uiState: StateFlow<PayGuardUiState> = _uiState.asStateFlow()

    init {
        startClockTicker()
        val saved = tokenStore.load()
        if (saved.mode == ConnectionMode.REMOTE && saved.bearerToken.isNotBlank()) {
            attachRepository(RemotePayGuardRepository(saved.baseUrl, saved.bearerToken), saved)
        } else {
            attachRepository(LocalSandboxRepository(), saved.copy(mode = ConnectionMode.SANDBOX))
        }
    }

    private fun startClockTicker() {
        clockJob?.cancel()
        clockJob = viewModelScope.launch {
            while (true) {
                delay(1000L)
                _uiState.update { it.copy(epochSecondsNow = System.currentTimeMillis() / 1000L) }
            }
        }
    }

    private fun attachRepository(newRepo: PayGuardRepository, config: SavedConnectionConfig) {
        liveEventsJob?.cancel()
        repo.close()
        repo = newRepo
        lastKnownBalance = null
        _uiState.update {
            it.copy(
                connectionConfig = config,
                isLoading = true,
                errorBanner = null,
                homeStep = 1,
                lastResultTx = null,
                scenarioResults = emptyMap(),
                filteredTransactions = null,
            )
        }
        viewModelScope.launch {
            try {
                val me = repo.me()
                _uiState.update { it.copy(connectedRole = me.role) }
                refreshAll()
                subscribeLiveEvents()
            } catch (e: Exception) {
                handleError(e, prefix = "Connection failed")
                _uiState.update { it.copy(isLoading = false) }
            }
        }
    }

    private fun subscribeLiveEvents() {
        liveEventsJob?.cancel()
        liveEventsJob = viewModelScope.launch {
            repo.liveEvents().collect {
                runCatching { refreshAll() }
            }
        }
    }

    fun refreshAll() {
        viewModelScope.launch {
            try {
                val snap = repo.snapshot()
                val mon = runCatching { repo.monitorStatus() }.getOrNull()
                val ports = runCatching { repo.hardwarePorts().ports }.getOrDefault(emptyList())
                val prevBal = lastKnownBalance
                val delta = if (prevBal != null && prevBal != snap.policy.balancePaise) {
                    snap.policy.balancePaise - prevBal
                } else null
                lastKnownBalance = snap.policy.balancePaise

                _uiState.update { state ->
                    val movedToStep3 =
                        state.homeStep == 2 &&
                        snap.device.pending == null &&
                        snap.permissions.any { p -> p.status == "ACTIVE" }
                    val nextStep = if (movedToStep3) 3 else state.homeStep
                    val newestActive = snap.permissions.firstOrNull { p -> p.status == "ACTIVE" && p.remainingUses > 0 }
                    val effectivePermId = if (movedToStep3) newestActive?.permissionId else state.selectedPermissionId

                    state.copy(
                        snapshot = snap,
                        monitorStatus = mon ?: state.monitorStatus,
                        serialPorts = ports,
                        usbDevices = usbMonitor.listAttachedEsp32Devices(),
                        isLoading = false,
                        errorBanner = null,
                        lastBalanceDeltaPaise = delta ?: state.lastBalanceDeltaPaise,
                        homeStep = nextStep,
                        selectedPermissionId = effectivePermId,
                        labSelectedTxId = state.labSelectedTxId ?: snap.transactions.firstOrNull()?.txId,
                        serverClockOffsetSec = snap.serverTime - (System.currentTimeMillis() / 1000L),
                    )
                }
                val cur = _uiState.value
                if (cur.homeStep == 3 && cur.consentPreset != ConsentPreset.EXACT_TICKET && cur.currentDraft != null) {
                    val activePerm = cur.selectedPermissionId
                        ?.let { id -> snap.permissions.firstOrNull { it.permissionId == id && it.status == "ACTIVE" && it.remainingUses > 0 } }
                        ?: snap.permissions.firstOrNull { it.status == "ACTIVE" && it.remainingUses > 0 }
                    val needsReview = cur.offerReview == null || cur.offerReview.permissionId != activePerm?.permissionId || cur.capIncreasePendingAmountPaise != null
                    if (needsReview && !cur.reviewBusy) {
                        reviewOffersForActivePermission(
                            permIdOverride = activePerm?.permissionId,
                            showCapBanner = cur.capIncreasePendingAmountPaise != null,
                        )
                    }
                }
                if (delta != null && delta != 0L) {
                    delay(2800L)
                    _uiState.update { it.copy(lastBalanceDeltaPaise = null) }
                }
            } catch (e: Exception) {
                handleError(e)
                _uiState.update { it.copy(isLoading = false) }
            }
        }
    }

    fun selectTab(tab: PayGuardTab) {
        _uiState.update { it.copy(selectedTab = tab) }
        if (tab == PayGuardTab.SAFETY_LAB) {
            refreshUsbDevices()
        }
    }

    fun selectSafetySection(section: SafetyLabSection) {
        _uiState.update { it.copy(safetySection = section) }
    }

    fun setPromptText(text: String) {
        _uiState.update { state ->
            val parsed = PromptParser.parse(text, inclusiveFallback = state.consentPreset == ConsentPreset.UP_TO_800)
            val nextPreset = when {
                state.consentPreset == ConsentPreset.EXACT_TICKET -> ConsentPreset.EXACT_TICKET
                parsed.hasExplicitRule && parsed.inclusive -> ConsentPreset.UP_TO_800
                parsed.hasExplicitRule && !parsed.inclusive -> ConsentPreset.UNDER_800
                else -> state.consentPreset
            }
            state.copy(promptText = text, consentPreset = nextPreset)
        }
    }

    fun setConsentPreset(preset: ConsentPreset) {
        _uiState.update { state ->
            val parsed = PromptParser.parse(state.promptText, inclusiveFallback = preset == ConsentPreset.UP_TO_800)
            val nextPrompt = when (preset) {
                ConsentPreset.UNDER_800 -> PromptParser.replaceRule(state.promptText, nextInclusive = false, basePaise = parsed.basePaise)
                ConsentPreset.UP_TO_800 -> PromptParser.replaceRule(state.promptText, nextInclusive = true, basePaise = parsed.basePaise)
                ConsentPreset.EXACT_TICKET -> state.promptText
            }
            state.copy(consentPreset = preset, promptText = nextPrompt)
        }
    }

    fun continueFromAsk() {
        val state = _uiState.value
        val preset = state.consentPreset
        if (state.snapshot?.policy?.stopped == true) {
            showToast("Emergency stop is active. Resume spending first.")
            return
        }
        val parsed = PromptParser.parse(state.promptText, inclusiveFallback = preset == ConsentPreset.UP_TO_800)
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true, errorBanner = null) }
            try {
                val draft = repo.createTask(
                    prompt = state.promptText,
                    limitPaise = parsed.limitPaise,
                    inclusiveLimit = parsed.inclusive,
                    mode = if (preset == ConsentPreset.EXACT_TICKET) "EXACT" else "LIMIT",
                    sellerId = "redbus_demo",
                    uses = 1,
                )
                repo.createPermission(
                    PermissionCreateRequest(
                        taskId = draft.taskId,
                        sellerId = draft.sellerId,
                        purpose = draft.purpose,
                        origin = draft.origin,
                        destination = draft.destination,
                        travelDate = draft.travelDate.ifBlank { Pg2Protocol.tomorrowIst().first },
                        passengers = draft.passengers,
                        amountPaise = draft.limitPaise,
                        inclusiveLimit = draft.inclusiveLimit,
                        uses = draft.uses,
                    )
                )
                _uiState.update {
                    it.copy(
                        currentDraft = draft,
                        offerReview = null,
                        capDismissed = false,
                        raisePolicyCap = false,
                        capIncreasePendingAmountPaise = null,
                        selectedPermissionId = null,
                        reSearchBanner = null,
                        homeStep = 2,
                        isBusy = false,
                    )
                }
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun goToStep(step: Int) {
        val clamped = step.coerceIn(1, 4)
        _uiState.update { it.copy(homeStep = clamped) }
        if (clamped == 3 && _uiState.value.consentPreset != ConsentPreset.EXACT_TICKET) {
            reviewOffersForActivePermission()
        }
    }

    fun startOver() {
        _uiState.update {
            it.copy(
                homeStep = 1,
                lastResultTx = null,
                currentDraft = null,
                offerReview = null,
                capInputRupees = "",
                raisePolicyCap = false,
                capDismissed = false,
                capIncreasePendingAmountPaise = null,
                selectedPermissionId = null,
                reSearchBanner = null,
            )
        }
    }

    fun updateCapInput(value: String) {
        _uiState.update { it.copy(capInputRupees = value) }
    }

    fun toggleRaisePolicyCap(checked: Boolean) {
        _uiState.update { it.copy(raisePolicyCap = checked) }
    }

    fun dismissCapCard() {
        _uiState.update { it.copy(capDismissed = true) }
    }

    fun reviewOffersForActivePermission(permIdOverride: String? = null, showCapBanner: Boolean = false) {
        val state = _uiState.value
        val draft = state.currentDraft ?: return
        val snap = state.snapshot ?: return
        val perm = (permIdOverride ?: state.selectedPermissionId)
            ?.let { id -> snap.permissions.firstOrNull { it.permissionId == id && it.status == "ACTIVE" && it.remainingUses > 0 } }
            ?: snap.permissions.firstOrNull { it.status == "ACTIVE" && it.remainingUses > 0 }
        viewModelScope.launch {
            _uiState.update { it.copy(reviewBusy = true) }
            try {
                val rev = repo.reviewAgentOffers(
                    AgentReviewRequest(
                        taskId = draft.taskId,
                        permissionId = perm?.permissionId,
                    )
                )
                _uiState.update { cur ->
                    val nextCapInput = if (rev.status == "LIMIT_TOO_LOW" && rev.proposedCapPaise != null) {
                        val r = rev.proposedCapPaise / 100.0
                        if (rev.proposedCapPaise % 100L == 0L) (rev.proposedCapPaise / 100L).toString()
                        else String.format(java.util.Locale.ENGLISH, "%.2f", r)
                    } else cur.capInputRupees
                    val banner = if (showCapBanner && rev.status == "MATCH_FOUND" && perm != null) {
                        val lowest = rev.matchingWithinLimit.firstOrNull()
                        val lowestText = lowest?.let { CanonicalJson.formatInrPaise(it.totalPaise, trimZeroPaise = true) } ?: "—"
                        "Re-searched with your newly approved ${CanonicalJson.formatInrPaise(perm.signedAmountPaise, trimZeroPaise = perm.signedAmountPaise % 100L == 0L)} cap — ${rev.matchingWithinLimit.size} matching ticket(s) found (lowest: $lowestText)."
                    } else if (rev.status == "LIMIT_TOO_LOW") {
                        null
                    } else {
                        cur.reSearchBanner
                    }
                    cur.copy(
                        offerReview = rev,
                        reviewBusy = false,
                        capInputRupees = nextCapInput,
                        capDismissed = if (rev.status == "LIMIT_TOO_LOW") false else cur.capDismissed,
                        raisePolicyCap = if (rev.status == "LIMIT_TOO_LOW") false else cur.raisePolicyCap,
                        capIncreasePendingAmountPaise = null,
                        reSearchBanner = banner,
                    )
                }
            } catch (e: Exception) {
                handleError(e)
                _uiState.update { it.copy(reviewBusy = false) }
            }
        }
    }

    fun requestCapIncrease() {
        val state = _uiState.value
        val draft = state.currentDraft ?: return
        val rev = state.offerReview ?: return
        val rupees = state.capInputRupees.replace(",", "").trim().toDoubleOrNull() ?: 0.0
        val proposedPaise = kotlin.math.round(rupees * 100.0).toLong()
        if (proposedPaise < 100L) {
            showToast("Enter a valid spending cap (at least ₹1).")
            return
        }
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true, errorBanner = null, reSearchBanner = null) }
            try {
                repo.requestCapIncrease(
                    CapIncreaseRequest(
                        taskId = draft.taskId,
                        proposedCapPaise = proposedPaise,
                        inclusiveLimit = true,
                        previousPermissionId = rev.permissionId,
                        raisePolicyCap = state.raisePolicyCap,
                    )
                )
                _uiState.update {
                    it.copy(
                        isBusy = false,
                        capIncreasePendingAmountPaise = proposedPaise,
                        capDismissed = false,
                        homeStep = 2,
                    )
                }
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun triggerSimAction(action: String) {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                val res = repo.simulatorAction(action)
                val snap = repo.snapshot()
                val mon = runCatching { repo.monitorStatus() }.getOrNull()
                val prevCapPending = _uiState.value.capIncreasePendingAmountPaise
                var approvedPermId: String? = null
                _uiState.update { state ->
                    val advance = action == "approve" && res.ok && state.homeStep == 2
                    val goBack = action == "reject" && res.ok && state.homeStep == 2
                    if (advance) {
                        approvedPermId = snap.permissions.firstOrNull { it.status == "ACTIVE" && it.remainingUses > 0 }?.permissionId
                    }
                    state.copy(
                        snapshot = snap,
                        monitorStatus = mon ?: state.monitorStatus,
                        isBusy = false,
                        selectedPermissionId = approvedPermId ?: state.selectedPermissionId,
                        homeStep = when {
                            advance -> 3
                            goBack -> 1
                            else -> state.homeStep
                        },
                        snackbarMessage = res.detail ?: action,
                    )
                }
                if (approvedPermId != null && _uiState.value.consentPreset != ConsentPreset.EXACT_TICKET) {
                    reviewOffersForActivePermission(
                        permIdOverride = approvedPermId,
                        showCapBanner = prevCapPending != null,
                    )
                }
            } catch (e: Exception) {
                handleError(e)
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun refreshOffers() {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                val draft = _uiState.value.currentDraft
                repo.searchTickets(
                    origin = draft?.origin ?: "CHE",
                    destination = draft?.destination ?: "BLR",
                    travelDate = draft?.travelDate,
                    passengers = draft?.passengers ?: 1,
                    refresh = true,
                )
                refreshAll()
                if (draft != null && _uiState.value.consentPreset != ConsentPreset.EXACT_TICKET) {
                    reviewOffersForActivePermission()
                }
                _uiState.update { it.copy(isBusy = false) }
            } catch (e: Exception) {
                handleError(e)
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun submitTicket(quoteId: String, agentMode: String) {
        val state = _uiState.value
        val activePerm = state.selectedPermissionId
            ?.let { id -> state.snapshot?.permissions?.firstOrNull { it.permissionId == id && it.status == "ACTIVE" && it.remainingUses > 0 } }
            ?: state.snapshot?.permissions?.firstOrNull { it.status == "ACTIVE" && it.remainingUses > 0 }
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                val tx = repo.submitTransaction(
                    quoteId = quoteId,
                    taskId = state.currentDraft?.taskId,
                    permissionId = activePerm?.permissionId,
                    mode = "LIMIT",
                    agentMode = agentMode,
                )
                _uiState.update { it.copy(lastResultTx = tx, homeStep = 4, isBusy = false) }
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun simulateAttackOnResult(txId: String, scenario: String) {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                val tx = repo.simulateOnTx(txId, scenario)
                _uiState.update { it.copy(lastResultTx = tx, isBusy = false) }
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun emergencyStop() {
        viewModelScope.launch {
            try {
                repo.stop("Emergency Stop pressed on PayGuard Android.")
                showToast("Emergency Stop latched — all active grants revoked.")
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun requestResume() {
        viewModelScope.launch {
            try {
                val res = repo.resume()
                showToast(
                    if (res.status == "active") "Spending is already active."
                    else "Step 1 done — hold Details 2s on your Key to finish recovery."
                )
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun revokePermission(permissionId: String) {
        viewModelScope.launch {
            try {
                repo.revokePermission(permissionId)
                showToast("Permission revoked.")
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun cancelCooling(coolingId: String) {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                repo.cancelCooling(coolingId)
                showToast("Cooling payment cancelled immediately.")
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            } finally {
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun approveCooling(coolingId: String, permissionId: String?) {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                val res = repo.approveCooling(coolingId, permissionId)
                val msg = when (res.transaction.status) {
                    "PAID" -> "Cooling payment approved & completed after security recheck."
                    else -> "Blocked (${res.transaction.reasonCode}): ${res.transaction.explanation}"
                }
                showToast(msg)
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            } finally {
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun simulateHighRiskCooling(amountPaise: Long = 150_000L) {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                val res = repo.simulateHighRiskCooling(amountPaise)
                showToast("High-risk ${res.transaction.status}: 15-min cooling started.")
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            } finally {
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun updateRiskRules(req: RiskRulesUpdateRequest) {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                repo.updateRiskRules(req)
                showToast("Risk cooling rules saved.")
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            } finally {
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun runRecoveryCheck() {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                val res = repo.runRecovery()
                showToast(res.summary)
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            } finally {
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun resolveReconciliation(txId: String) {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                repo.resolveReconciliation(txId)
                showToast("$txId closed safely without retrying or debiting.")
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            } finally {
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun simulateCrash(stage: String) {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                val res = repo.simulateCrash(stage = stage, autoRecover = true)
                showToast("Crash ($stage) on ${res.txId} → ${res.recovery?.summary ?: "pending"}")
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            } finally {
                _uiState.update { it.copy(isBusy = false) }
            }
        }
    }

    fun updateSearchQuery(q: String) {
        _uiState.update { it.copy(searchQuery = q) }
        viewModelScope.launch {
            try {
                val results = repo.searchTransactions(q)
                _uiState.update { it.copy(filteredTransactions = if (q.isBlank()) null else results) }
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun openProof(tx: TransactionRecord) {
        _uiState.update {
            it.copy(
                proofTx = tx,
                proofEvidenceJson = null,
                proofVerifyReport = null,
                isVerifyingProof = true,
            )
        }
        viewModelScope.launch {
            try {
                val ev = repo.exportEvidence(tx.txId)
                val evStr = prettyJson.encodeToString(JsonObject.serializer(), ev)
                val trust = repo.trustBundle()
                val trustStr = prettyJson.encodeToString(JsonObject.serializer(), trust)
                val report = EvidenceVerifier.verifyJsonStrings(evStr, trustStr)
                _uiState.update {
                    it.copy(
                        proofEvidenceJson = evStr,
                        proofVerifyReport = report,
                        isVerifyingProof = false,
                    )
                }
            } catch (e: Exception) {
                _uiState.update { it.copy(isVerifyingProof = false) }
                handleError(e)
            }
        }
    }

    fun verifyProofOffline(tamperPlusOne: Boolean) {
        val evStr = _uiState.value.proofEvidenceJson ?: return
        _uiState.update { it.copy(isVerifyingProof = true) }
        viewModelScope.launch {
            try {
                val trust = repo.trustBundle()
                val trustStr = prettyJson.encodeToString(JsonObject.serializer(), trust)
                val report = EvidenceVerifier.verifyJsonStrings(
                    evidenceJson = evStr,
                    trustJson = trustStr,
                    alterAmountPlusOneRupee = tamperPlusOne,
                )
                _uiState.update { it.copy(proofVerifyReport = report, isVerifyingProof = false) }
            } catch (e: Exception) {
                _uiState.update { it.copy(isVerifyingProof = false) }
                handleError(e)
            }
        }
    }

    fun closeProof() {
        _uiState.update { it.copy(proofTx = null, proofEvidenceJson = null, proofVerifyReport = null) }
    }

    fun runScenario(scenarioId: String, amountPaiseOverride: Long? = null) {
        viewModelScope.launch {
            _uiState.update { it.copy(runningScenarioId = scenarioId) }
            try {
                val result = repo.runScenario(scenarioId, amountPaiseOverride)
                _uiState.update {
                    it.copy(
                        scenarioResults = it.scenarioResults + (scenarioId to result),
                        runningScenarioId = null,
                    )
                }
                refreshAll()
            } catch (e: Exception) {
                _uiState.update { it.copy(runningScenarioId = null) }
                handleError(e)
            }
        }
    }

    fun selectLabTx(txId: String) {
        _uiState.update { it.copy(labSelectedTxId = txId, labVerifyReport = null, labEvidencePreview = null) }
    }

    fun verifyLabTx(tamperPlusOne: Boolean) {
        val txId = _uiState.value.labSelectedTxId ?: _uiState.value.snapshot?.transactions?.firstOrNull()?.txId ?: return
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                val ev = repo.exportEvidence(txId)
                val trust = repo.trustBundle()
                val evStr = prettyJson.encodeToString(JsonObject.serializer(), ev)
                val trustStr = prettyJson.encodeToString(JsonObject.serializer(), trust)
                val report = EvidenceVerifier.verifyJsonStrings(evStr, trustStr, alterAmountPlusOneRupee = tamperPlusOne)
                _uiState.update {
                    it.copy(
                        labVerifyReport = report,
                        labEvidencePreview = evStr,
                        isBusy = false,
                    )
                }
            } catch (e: Exception) {
                _uiState.update { it.copy(isBusy = false) }
                handleError(e)
            }
        }
    }

    fun updatePolicyRules(dailyLimitPaise: Long, maxTxPaise: Long, allowedSellers: List<String>, allowedPurposes: List<String>) {
        viewModelScope.launch {
            try {
                repo.updatePolicy(
                    PolicyUpdateRequest(
                        dailyLimitPaise = dailyLimitPaise,
                        maxTxPaise = maxTxPaise,
                        allowedSellers = allowedSellers,
                        allowedPurposes = allowedPurposes,
                    )
                )
                showToast("Spending rules updated (tighter rules apply immediately).")
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun monitorButton(button: String) {
        viewModelScope.launch {
            try {
                val status = repo.monitorButton(button)
                _uiState.update { it.copy(monitorStatus = status) }
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun runMonitorDemo() {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true) }
            try {
                val result = repo.monitorDemo(includeSuspicious = true, seedPermissionIfMissing = true)
                _uiState.update {
                    it.copy(
                        lastMonitorDemo = result,
                        monitorStatus = result.monitor,
                        isBusy = false,
                        snackbarMessage = "Multi-agent run complete: ${result.approvedCount} paid, ${result.suspiciousCount} suspicious.",
                    )
                }
                refreshAll()
            } catch (e: Exception) {
                _uiState.update { it.copy(isBusy = false) }
                handleError(e)
            }
        }
    }

    fun switchRuntimeProfile(profile: String, serialPort: String = "", monitorPort: String = "") {
        viewModelScope.launch {
            try {
                val resp = repo.setRuntimeMode(
                    RuntimeModeUpdateRequest(
                        profile = profile,
                        serialPort = serialPort,
                        monitorPort = monitorPort,
                    )
                )
                _uiState.update { it.copy(monitorStatus = resp.monitor) }
                showToast("Switched runtime profile to ${resp.runtime.profile}.")
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun pairObservedDevice() {
        val fp = _uiState.value.snapshot?.device?.observedFingerprint ?: return
        viewModelScope.launch {
            try {
                repo.pairDevice(fp)
                showToast("Paired device ${fp.take(12)}…")
                refreshAll()
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun openConnectionSheet(show: Boolean) {
        _uiState.update {
            it.copy(
                showConnectionSheet = show,
                usbDevices = if (show) usbMonitor.listAttachedEsp32Devices() else it.usbDevices,
            )
        }
    }

    fun refreshUsbDevices() {
        _uiState.update { it.copy(usbDevices = usbMonitor.listAttachedEsp32Devices()) }
    }

    fun useSandboxMode() {
        val cfg = _uiState.value.connectionConfig.copy(mode = ConnectionMode.SANDBOX)
        tokenStore.save(cfg)
        attachRepository(LocalSandboxRepository(), cfg)
        showToast("Switched to on-device PayGuard Sandbox.")
    }

    fun connectRemoteHost(baseUrl: String, bearerToken: String) {
        val cleanUrl = baseUrl.trim().trimEnd('/')
        val cfg = SavedConnectionConfig(ConnectionMode.REMOTE, cleanUrl, bearerToken.trim())
        viewModelScope.launch {
            try {
                val candidate = RemotePayGuardRepository(cleanUrl, bearerToken.trim())
                val me = candidate.me()
                tokenStore.save(cfg)
                attachRepository(candidate, cfg)
                _uiState.update {
                    it.copy(
                        showConnectionSheet = false,
                        connectedRole = me.role,
                        snackbarMessage = "Connected as ${me.role} to $cleanUrl",
                    )
                }
            } catch (e: Exception) {
                handleError(e, prefix = "Host login failed")
            }
        }
    }

    fun showToast(msg: String) {
        _uiState.update { it.copy(snackbarMessage = msg) }
    }

    fun clearSnackbar() {
        _uiState.update { it.copy(snackbarMessage = null) }
    }

    fun clearErrorBanner() {
        _uiState.update { it.copy(errorBanner = null) }
    }

    private fun handleError(e: Exception, prefix: String? = null) {
        val msg = when (e) {
            is PayGuardApiException -> "${e.reasonCode}: ${e.message}"
            else -> e.message ?: "Unexpected error"
        }
        _uiState.update { it.copy(errorBanner = if (prefix != null) "$prefix — $msg" else msg) }
    }

    override fun onCleared() {
        liveEventsJob?.cancel()
        clockJob?.cancel()
        repo.close()
        super.onCleared()
    }
}
