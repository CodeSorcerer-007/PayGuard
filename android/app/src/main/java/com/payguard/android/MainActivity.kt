package com.payguard.android

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.payguard.android.security.ConnectionMode
import com.payguard.android.ui.components.ConnectionSheet
import com.payguard.android.ui.components.PayGuardBottomBar
import com.payguard.android.ui.components.PayGuardTab
import com.payguard.android.ui.components.PayGuardTopBar
import com.payguard.android.ui.components.ProofSheet
import com.payguard.android.ui.components.StoppedBanner
import com.payguard.android.ui.screens.ActivityScreen
import com.payguard.android.ui.screens.HomeScreen
import com.payguard.android.ui.screens.SafetyLabScreen
import com.payguard.android.ui.screens.SecurityControlsScreen
import com.payguard.android.ui.state.PayGuardViewModel
import com.payguard.android.ui.theme.PayGuardTheme
import com.payguard.android.ui.theme.PgCanvas
import com.payguard.android.ui.theme.PgCanvasStopped
import com.payguard.android.ui.theme.PgDangerBorder
import com.payguard.android.ui.theme.PgDangerSoft
import com.payguard.android.ui.theme.PgDangerText
import com.payguard.android.ui.theme.PgInk
import com.payguard.android.ui.theme.PgWarnBorder
import com.payguard.android.ui.theme.PgWarnSoft
import com.payguard.android.ui.theme.PgWarnText

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            PayGuardTheme {
                PayGuardRoot()
            }
        }
    }
}

@Composable
private fun PayGuardRoot(vm: PayGuardViewModel = viewModel()) {
    val state by vm.uiState.collectAsStateWithLifecycle()
    val snackbarHostState = remember { SnackbarHostState() }

    LaunchedEffect(state.snackbarMessage) {
        val msg = state.snackbarMessage ?: return@LaunchedEffect
        snackbarHostState.showSnackbar(msg)
        vm.clearSnackbar()
    }

    val snapshot = state.snapshot
    val stopped = snapshot?.policy?.stopped == true
    val isSandbox = state.connectionConfig.mode == ConnectionMode.SANDBOX
    val hostLabel = if (isSandbox) "Offline Sandbox" else {
        state.connectionConfig.baseUrl.removePrefix("https://").removePrefix("http://")
    }

    val bgBrush = if (stopped) {
        Brush.verticalGradient(listOf(PgCanvasStopped, PgCanvas, PgCanvas))
    } else {
        Brush.verticalGradient(listOf(PgCanvas, PgCanvas))
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(bgBrush),
    ) {
        Scaffold(
            containerColor = androidx.compose.ui.graphics.Color.Transparent,
            snackbarHost = {
                SnackbarHost(
                    hostState = snackbarHostState,
                    modifier = Modifier.padding(bottom = 74.dp),
                )
            },
            topBar = {
                PayGuardTopBar(
                    balancePaise = snapshot?.policy?.balancePaise ?: 1_000_000L,
                    lastDeltaPaise = state.lastBalanceDeltaPaise,
                    stopped = stopped,
                    isSandbox = isSandbox,
                    connectedHostLabel = hostLabel,
                    onBrandClick = { vm.selectTab(PayGuardTab.HOME) },
                    onOpenConnection = { vm.openConnectionSheet(true) },
                    onEmergencyStop = { vm.emergencyStop() },
                )
            },
            bottomBar = {
                Box(modifier = Modifier.navigationBarsPadding()) {
                    PayGuardBottomBar(
                        selected = state.selectedTab,
                        onSelect = { vm.selectTab(it) },
                    )
                }
            },
        ) { innerPadding ->
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding),
            ) {
                AnimatedVisibility(visible = state.errorBanner != null) {
                    Surface(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp, vertical = 8.dp),
                        shape = RoundedCornerShape(14.dp),
                        color = PgDangerSoft,
                        border = BorderStroke(1.dp, PgDangerBorder),
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = state.errorBanner.orEmpty(),
                                style = MaterialTheme.typography.bodySmall.copy(color = PgDangerText),
                                modifier = Modifier.weight(1f),
                            )
                            TextButton(onClick = { vm.clearErrorBanner() }) {
                                Text("Dismiss")
                            }
                        }
                    }
                }

                if (stopped) {
                    StoppedBanner(
                        recoveryPending = snapshot.policy.recoveryPending,
                        isSandbox = isSandbox && snapshot.device.mode == "simulator",
                        onResumeClick = { vm.requestResume() },
                        onRecoverHoldClick = { vm.triggerSimAction("recover_hold") },
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                    )
                }

                if (snapshot != null && state.selectedTab != PayGuardTab.SECURITY) {
                    val activePerm = snapshot.permissions.firstOrNull { it.status == "ACTIVE" && it.expiresAt > state.serverNowSec }
                    val activeCool = snapshot.coolingPeriods.firstOrNull { it.status == "ACTIVE" && it.endsAt > state.serverNowSec }
                    val incCount = snapshot.recovery?.incompleteCount ?: 0
                    if (activeCool != null || activePerm != null || incCount > 0) {
                        val label: String
                        val bg: androidx.compose.ui.graphics.Color
                        val border: androidx.compose.ui.graphics.Color
                        val fg: androidx.compose.ui.graphics.Color
                        when {
                            activeCool != null -> {
                                val rem = (activeCool.endsAt - state.serverNowSec).coerceAtLeast(0L)
                                label = "COOLING PERIOD ACTIVE · ${String.format("%02d:%02d", rem / 60, rem % 60)}"
                                bg = PgWarnSoft; border = PgWarnBorder; fg = PgWarnText
                            }
                            activePerm != null -> {
                                val rem = (activePerm.expiresAt - state.serverNowSec).coerceAtLeast(0L)
                                label = "TIME LOCK ACTIVE · ${String.format("%02d:%02d", rem / 60, rem % 60)}"
                                bg = PgWarnSoft; border = PgWarnBorder; fg = PgInk
                            }
                            else -> {
                                label = "RECOVERY MODE · $incCount item(s) awaiting review"
                                bg = PgDangerSoft; border = PgDangerBorder; fg = PgDangerText
                            }
                        }
                        Surface(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 16.dp, vertical = 4.dp),
                            shape = RoundedCornerShape(12.dp),
                            color = bg,
                            border = BorderStroke(1.dp, border),
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    text = label,
                                    style = MaterialTheme.typography.labelSmall.copy(color = fg),
                                    modifier = Modifier.weight(1f),
                                )
                                TextButton(onClick = { vm.selectTab(PayGuardTab.SECURITY) }) {
                                    Text("Open")
                                }
                            }
                        }
                    }
                }

                if (state.isLoading || snapshot == null) {
                    Box(
                        modifier = Modifier.fillMaxSize(),
                        contentAlignment = Alignment.Center,
                    ) {
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            CircularProgressIndicator()
                            Text("Loading PayGuard…", style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                } else {
                    when (state.selectedTab) {
                        PayGuardTab.HOME -> HomeScreen(
                            state = state,
                            snapshot = snapshot,
                            onPromptChange = vm::setPromptText,
                            onPresetSelect = vm::setConsentPreset,
                            onContinueAsk = vm::continueFromAsk,
                            onOpenConnection = { vm.openConnectionSheet(true) },
                            onSimAction = vm::triggerSimAction,
                            onGoStep = vm::goToStep,
                            onRefreshOffers = vm::refreshOffers,
                            onSubmitTicket = vm::submitTicket,
                            onCapInputChange = vm::updateCapInput,
                            onToggleRaisePolicyCap = vm::toggleRaisePolicyCap,
                            onDismissCapCard = vm::dismissCapCard,
                            onRequestCapIncrease = vm::requestCapIncrease,
                            onSimulateAttack = vm::simulateAttackOnResult,
                            onOpenProof = vm::openProof,
                            onStartOver = vm::startOver,
                        )
                        PayGuardTab.ACTIVITY -> ActivityScreen(
                            state = state,
                            snapshot = snapshot,
                            onSearchChange = vm::updateSearchQuery,
                            onRevokePermission = vm::revokePermission,
                            onOpenProof = vm::openProof,
                        )
                        PayGuardTab.SECURITY -> SecurityControlsScreen(
                            state = state,
                            snapshot = snapshot,
                            serverNowSec = state.serverNowSec,
                            onRevokePermission = vm::revokePermission,
                            onCancelCooling = vm::cancelCooling,
                            onApproveCooling = vm::approveCooling,
                            onSimulateHighRisk = { vm.simulateHighRiskCooling() },
                            onUpdateRiskRules = vm::updateRiskRules,
                            onRunRecovery = vm::runRecoveryCheck,
                            onResolveReconciliation = vm::resolveReconciliation,
                            onSimulateCrash = vm::simulateCrash,
                            onRefresh = vm::refreshAll,
                        )
                        PayGuardTab.SAFETY_LAB -> SafetyLabScreen(
                            state = state,
                            snapshot = snapshot,
                            onSelectSection = vm::selectSafetySection,
                            onRunScenario = vm::runScenario,
                            onSimAction = vm::triggerSimAction,
                            onPairDevice = vm::pairObservedDevice,
                            onSwitchProfile = { profile -> vm.switchRuntimeProfile(profile) },
                            onMonitorButton = vm::monitorButton,
                            onRunMonitorDemo = vm::runMonitorDemo,
                            onSelectLabTx = vm::selectLabTx,
                            onVerifyLabTx = vm::verifyLabTx,
                            onUpdatePolicy = vm::updatePolicyRules,
                            onOpenConnection = { vm.openConnectionSheet(true) },
                        )
                    }
                }
            }
        }

        state.proofTx?.let { tx ->
            ProofSheet(
                tx = tx,
                evidenceJson = state.proofEvidenceJson,
                verifyReport = state.proofVerifyReport,
                isVerifying = state.isVerifyingProof,
                onDismiss = vm::closeProof,
                onVerifyOffline = vm::verifyProofOffline,
                onToast = vm::showToast,
            )
        }

        if (state.showConnectionSheet) {
            ConnectionSheet(
                current = state.connectionConfig,
                usbDevices = state.usbDevices,
                onDismiss = { vm.openConnectionSheet(false) },
                onSelectSandbox = vm::useSandboxMode,
                onConnectRemote = vm::connectRemoteHost,
                onRefreshUsb = vm::refreshUsbDevices,
            )
        }
    }
}
