package com.payguard.android.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.MonitorHeart
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material.icons.rounded.Usb
import androidx.compose.material.icons.rounded.VerifiedUser
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.payguard.android.crypto.CanonicalJson
import com.payguard.android.model.DashboardSnapshot
import com.payguard.android.model.Humanize
import com.payguard.android.model.MonitorStatus
import com.payguard.android.ui.components.BadgeTone
import com.payguard.android.ui.components.HardwareKeyCard
import com.payguard.android.ui.components.PgCard
import com.payguard.android.ui.components.StatusPill
import com.payguard.android.ui.state.PayGuardUiState
import com.payguard.android.ui.state.SafetyLabSection
import com.payguard.android.ui.theme.OledTextStyle
import com.payguard.android.ui.theme.PayGuardMonoFamily
import com.payguard.android.ui.theme.PgAccent
import com.payguard.android.ui.theme.PgBorder
import com.payguard.android.ui.theme.PgDanger
import com.payguard.android.ui.theme.PgDangerBorder
import com.payguard.android.ui.theme.PgDangerSoft
import com.payguard.android.ui.theme.PgDangerText
import com.payguard.android.ui.theme.PgInk
import com.payguard.android.ui.theme.PgInkMuted
import com.payguard.android.ui.theme.PgInkSecondary
import com.payguard.android.ui.theme.PgOledBg
import com.payguard.android.ui.theme.PgOledFg
import com.payguard.android.ui.theme.PgOledMuted
import com.payguard.android.ui.theme.PgSurface
import com.payguard.android.ui.theme.PgSurfaceSubtle
import com.payguard.android.ui.theme.PgVerified
import com.payguard.android.ui.theme.PgVerifiedBorder
import com.payguard.android.ui.theme.PgVerifiedSoft
import com.payguard.android.ui.theme.PgVerifiedText
import com.payguard.android.ui.theme.PgWarn
import com.payguard.android.ui.theme.PgWarnText
import kotlinx.serialization.json.jsonPrimitive

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SafetyLabScreen(
    state: PayGuardUiState,
    snapshot: DashboardSnapshot,
    onSelectSection: (SafetyLabSection) -> Unit,
    onRunScenario: (String) -> Unit,
    onSimAction: (String) -> Unit,
    onPairDevice: () -> Unit,
    onSwitchProfile: (String) -> Unit,
    onMonitorButton: (String) -> Unit,
    onRunMonitorDemo: () -> Unit,
    onSelectLabTx: (String) -> Unit,
    onVerifyLabTx: (tamperPlusOne: Boolean) -> Unit,
    onUpdatePolicy: (dailyPaise: Long, maxTxPaise: Long, sellers: List<String>, purposes: List<String>) -> Unit,
    onOpenConnection: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp)
            .padding(top = 12.dp, bottom = 100.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text("Safety Lab", style = MaterialTheme.typography.headlineLarge)
            Text(
                "Test every protection, check your Key, verify receipts, or adjust spending limits.",
                style = MaterialTheme.typography.bodyMedium,
            )
        }

        // Segmented sub-tabs (2x2 wrapping pill container matching mobile screenshot 08_mobile_390x844.png)
        Surface(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(18.dp),
            color = PgSurfaceSubtle,
            border = BorderStroke(1.dp, PgBorder),
        ) {
            FlowRow(
                modifier = Modifier.padding(5.dp),
                horizontalArrangement = Arrangement.spacedBy(4.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                SafetyLabSection.entries.forEach { sec ->
                    val selected = sec == state.safetySection
                    Surface(
                        modifier = Modifier
                            .clip(RoundedCornerShape(999.dp))
                            .clickable { onSelectSection(sec) },
                        shape = RoundedCornerShape(999.dp),
                        color = if (selected) PgSurface else Color.Transparent,
                        shadowElevation = if (selected) 1.dp else 0.dp,
                    ) {
                        Text(
                            text = sec.label,
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 9.dp),
                            style = MaterialTheme.typography.labelLarge.copy(
                                color = if (selected) PgInk else PgInkSecondary,
                                fontSize = 13.sp,
                                fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
                            ),
                        )
                    }
                }
            }
        }

        when (state.safetySection) {
            SafetyLabSection.DEFENSES -> TestDefensesSection(
                state = state,
                snapshot = snapshot,
                onRunScenario = onRunScenario,
                onMonitorButton = onMonitorButton,
                onRunMonitorDemo = onRunMonitorDemo,
            )
            SafetyLabSection.DEVICE -> KeyAndDeviceSection(
                state = state,
                snapshot = snapshot,
                onSimAction = onSimAction,
                onPairDevice = onPairDevice,
                onSwitchProfile = onSwitchProfile,
                onOpenConnection = onOpenConnection,
            )
            SafetyLabSection.VERIFY -> VerifyReceiptSection(
                state = state,
                snapshot = snapshot,
                onSelectTx = onSelectLabTx,
                onVerify = onVerifyLabTx,
            )
            SafetyLabSection.RULES -> SpendingRulesSection(
                snapshot = snapshot,
                onSave = onUpdatePolicy,
            )
        }
    }
}

@Composable
private fun TestDefensesSection(
    state: PayGuardUiState,
    snapshot: DashboardSnapshot,
    onRunScenario: (String) -> Unit,
    onMonitorButton: (String) -> Unit,
    onRunMonitorDemo: () -> Unit,
) {
    val scenarios = snapshot.scenarios.ifEmpty { Humanize.defaultScenarioCatalog }
    val everyday = scenarios.filter { !Humanize.scenarioInfo(it.id).isStress }
    val stress = scenarios.filter { Humanize.scenarioInfo(it.id).isStress }

    Text("Everyday checks", style = MaterialTheme.typography.titleLarge)
    Text(
        "See how PayGuard stops common mistakes and overcharges.",
        style = MaterialTheme.typography.bodySmall,
    )
    everyday.forEach { item ->
        ScenarioCard(
            id = item.id,
            result = state.scenarioResults[item.id],
            running = state.runningScenarioId == item.id,
            onRun = { onRunScenario(item.id) },
        )
    }

    Spacer(Modifier.height(4.dp))
    Text("Stress and concurrency", style = MaterialTheme.typography.titleLarge)
    Text(
        "Tampered quotes, split charges, and 20 requests arriving at once.",
        style = MaterialTheme.typography.bodySmall,
    )
    stress.forEach { item ->
        ScenarioCard(
            id = item.id,
            result = state.scenarioResults[item.id],
            running = state.runningScenarioId == item.id,
            onRun = { onRunScenario(item.id) },
        )
    }

    // Hardware Monitoring Console Card (matching mobile screenshot bottom card)
    Spacer(Modifier.height(4.dp))
    state.monitorStatus?.let { mon ->
        MonitorConsoleCard(
            monitor = mon,
            isBusy = state.isBusy,
            onButton = onMonitorButton,
            onRunDemo = onRunMonitorDemo,
        )
    }
}

@Composable
private fun ScenarioCard(
    id: String,
    result: kotlinx.serialization.json.JsonObject?,
    running: Boolean,
    onRun: () -> Unit,
) {
    val info = Humanize.scenarioInfo(id)
    val summaryResult = result?.let { obj ->
        val status = obj["status"]?.jsonPrimitive?.content
        val reason = obj["reason_code"]?.jsonPrimitive?.content
        val paidCount = obj["paid_count"]?.jsonPrimitive?.content
        val debitCount = obj["ledger_debit_count"]?.jsonPrimitive?.content
        val uniqueOps = obj["unique_operations"]?.jsonPrimitive?.content
        val invOk = obj["balance_invariant_ok"]?.jsonPrimitive?.content
        when {
            paidCount != null -> "paid=$paidCount / 20 · debits=$debitCount · invariant=${invOk ?: "true"}"
            uniqueOps != null -> "unique_ops=$uniqueOps / 20 · debits=$debitCount · invariant=${invOk ?: "true"}"
            debitCount != null -> "steps=3 · debits=$debitCount · invariant=${invOk ?: "true"}"
            status != null -> "$status · ${reason ?: ""}"
            else -> "Executed"
        }
    }

    PgCard(padding = PaddingValues(15.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    text = info.indexLabel,
                    style = MaterialTheme.typography.labelMedium.copy(
                        fontFamily = PayGuardMonoFamily,
                        color = PgInkMuted,
                    ),
                    modifier = Modifier.padding(top = 2.dp),
                )
                Column(verticalArrangement = Arrangement.spacedBy(2.dp), modifier = Modifier.weight(1f)) {
                    Text(info.title, style = MaterialTheme.typography.titleMedium)
                    Text(info.summary, style = MaterialTheme.typography.bodySmall)
                }
            }
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                OutlinedButton(
                    onClick = onRun,
                    enabled = !running,
                    shape = RoundedCornerShape(999.dp),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 7.dp),
                ) {
                    if (running) {
                        CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp)
                        Spacer(Modifier.width(6.dp))
                    }
                    Text("Run test", style = MaterialTheme.typography.labelLarge.copy(color = PgInk, fontSize = 13.sp))
                }
                if (summaryResult != null) {
                    StatusPill(
                        text = summaryResult,
                        tone = if (summaryResult.startsWith("PAID")) BadgeTone.GREEN else BadgeTone.BLUE,
                    )
                }
            }
        }
    }
}

@Composable
private fun MonitorConsoleCard(
    monitor: MonitorStatus,
    isBusy: Boolean,
    onButton: (String) -> Unit,
    onRunDemo: () -> Unit,
) {
    PgCard(
        borderColor = if (monitor.stopped) PgDangerBorder else PgBorder,
        padding = PaddingValues(16.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Rounded.MonitorHeart, null, tint = if (monitor.stopped) PgDanger else PgAccent)
                Column {
                    Text("Hardware Monitoring Console", style = MaterialTheme.typography.titleMedium)
                    Text(
                        "Optional ESP32 + 1.96\" OLED companion. Every rule is enforced on the host.",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatusPill(if (monitor.connected) "USB Connected" else "No USB attached", if (monitor.connected) BadgeTone.GREEN else BadgeTone.NEUTRAL)
                StatusPill(
                    monitor.systemState,
                    when (monitor.systemState) {
                        "STOPPED" -> BadgeTone.RED
                        "ALERT" -> BadgeTone.AMBER
                        else -> BadgeTone.GREEN
                    },
                )
            }
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                CounterCell("ACTIVE", monitor.activeRequests.toString(), PgInk)
                CounterCell("SUSPICIOUS", monitor.suspiciousCount.toString(), PgWarnText)
                CounterCell("APPROVED", monitor.approvedCount.toString(), PgVerifiedText)
                CounterCell("STOP", if (monitor.stopped) "STOPPED" else "ARMED", if (monitor.stopped) PgDangerText else PgVerifiedText)
            }

            // 1.96" OLED Alert Preview
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(14.dp),
                color = PgOledBg,
                border = BorderStroke(1.dp, Color(0xFF262629)),
            ) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = if (monitor.alertTotal > 0) "OLED ${monitor.alertIndex + 1}/${monitor.alertTotal}" else "OLED idle",
                            style = MaterialTheme.typography.labelSmall.copy(color = PgOledMuted),
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            OutlinedButton(
                                onClick = { onButton("PREV") },
                                shape = RoundedCornerShape(999.dp),
                                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 2.dp),
                                border = BorderStroke(1.dp, Color(0xFF48484A)),
                            ) {
                                Text("Prev", color = PgOledFg, fontSize = 11.sp)
                            }
                            OutlinedButton(
                                onClick = { onButton("NEXT") },
                                shape = RoundedCornerShape(999.dp),
                                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 2.dp),
                                border = BorderStroke(1.dp, Color(0xFF48484A)),
                            ) {
                                Text("Next", color = PgOledFg, fontSize = 11.sp)
                            }
                        }
                    }
                    val sel = monitor.selectedAlert
                    if (monitor.oledMode != null && !monitor.stopped) {
                        Text(
                            monitor.oledLine1 ?: monitor.oledMode,
                            style = OledTextStyle.copy(fontWeight = FontWeight.Bold),
                        )
                        Text(
                            monitor.oledLine2 ?: "",
                            style = OledTextStyle.copy(color = PgOledMuted),
                        )
                    } else if (sel != null) {
                        Text(
                            "${sel.category} · ${sel.agentId} ${sel.amountInr}",
                            style = OledTextStyle.copy(fontWeight = FontWeight.Bold),
                        )
                        Text("${sel.sellerId} · ${sel.reasonCode} (${sel.status})", style = OledTextStyle.copy(color = PgOledMuted))
                    } else {
                        Text("No alerts yet. Run multi-agent demo below.", style = OledTextStyle.copy(color = PgOledMuted))
                    }
                }
            }

            OutlinedButton(
                onClick = onRunDemo,
                enabled = !isBusy,
                shape = RoundedCornerShape(999.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Icon(Icons.Rounded.PlayArrow, null, Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                Text("Run Multi-Agent Demo", color = PgInk)
            }
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(
                    onClick = { onButton("RESUME") },
                    shape = RoundedCornerShape(999.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Text("Simulate Resume", maxLines = 1, fontSize = 12.sp, color = PgInk)
                }
                Button(
                    onClick = { onButton("STOP") },
                    shape = RoundedCornerShape(999.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = PgDanger),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(Icons.Rounded.Stop, null, Modifier.size(14.dp))
                    Spacer(Modifier.width(4.dp))
                    Text("Simulate STOP", maxLines = 1, fontSize = 12.sp)
                }
            }
            Text(monitor.securityNotice, style = MaterialTheme.typography.bodySmall.copy(color = PgInkMuted))
        }
    }
}

@Composable
private fun KeyAndDeviceSection(
    state: PayGuardUiState,
    snapshot: DashboardSnapshot,
    onSimAction: (String) -> Unit,
    onPairDevice: () -> Unit,
    onSwitchProfile: (String) -> Unit,
    onOpenConnection: () -> Unit,
) {
    HardwareKeyCard(
        device = snapshot.device,
        demoControlsEnabled = snapshot.demoMode,
        onDetailsClick = { onSimAction("details") },
        onRejectClick = { onSimAction("reject") },
        onApproveClick = { onSimAction("approve") },
    )

    PgCard(padding = PaddingValues(16.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("Runtime Profile", style = MaterialTheme.typography.titleMedium)
                StatusPill(snapshot.runtime?.profile ?: "software", BadgeTone.BLUE)
            }
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("software" to "Software", "hybrid" to "Hybrid", "hardware" to "Hardware").forEach { (id, label) ->
                    val active = (snapshot.runtime?.profile ?: "software") == id
                    OutlinedButton(
                        onClick = { onSwitchProfile(id) },
                        shape = RoundedCornerShape(999.dp),
                        border = BorderStroke(1.dp, if (active) PgAccent else PgBorder),
                        modifier = Modifier.weight(1f),
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 8.dp),
                    ) {
                        Text(label, fontSize = 12.sp, color = if (active) PgAccent else PgInk)
                    }
                }
            }
            Text(
                "No silent fallback to simulator when hardware is unplugged. Emergency Stop stays latched across switches.",
                style = MaterialTheme.typography.bodySmall,
            )
            OutlinedButton(onClick = onOpenConnection, shape = RoundedCornerShape(999.dp)) {
                Icon(Icons.Rounded.Usb, null, Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                Text("Connection & USB OTG Scanner")
            }
        }
    }

    PgCard(padding = PaddingValues(16.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Device Identity", style = MaterialTheme.typography.titleMedium)
            Text(
                "Enrolled FP: ${snapshot.device.enrolledFingerprint?.take(24) ?: "—"}…",
                style = MaterialTheme.typography.bodySmall.copy(fontFamily = PayGuardMonoFamily),
            )
            Text(
                "Observed FP: ${snapshot.device.observedFingerprint?.take(24) ?: "—"}…",
                style = MaterialTheme.typography.bodySmall.copy(fontFamily = PayGuardMonoFamily),
            )
            if (snapshot.device.keyMismatch) {
                StatusPill("DEVICE_KEY_MISMATCH — spending blocked", BadgeTone.RED)
            }
            if (snapshot.device.mode == "serial") {
                OutlinedButton(onClick = onPairDevice, shape = RoundedCornerShape(999.dp)) {
                    Text("Pair observed ESP32 key")
                }
            }
        }
    }

    if (snapshot.demoMode && snapshot.device.mode == "simulator") {
        PgCard(padding = PaddingValues(16.dp)) {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Simulator Fault Injection", style = MaterialTheme.typography.titleMedium)
                Text("Prove PayGuard never silently falls back on tampering or disconnects.", style = MaterialTheme.typography.bodySmall)
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { onSimAction(if (snapshot.device.keyMismatch) "unswap_b" else "swap_b") }, shape = RoundedCornerShape(999.dp), modifier = Modifier.weight(1f)) {
                        Text(if (snapshot.device.keyMismatch) "Restore Key A" else "Swap Board B", maxLines = 1, fontSize = 12.sp)
                    }
                    OutlinedButton(onClick = { onSimAction(if (snapshot.device.online) "disconnect" else "reconnect") }, shape = RoundedCornerShape(999.dp), modifier = Modifier.weight(1f)) {
                        Text(if (snapshot.device.online) "Disconnect" else "Reconnect", maxLines = 1, fontSize = 12.sp)
                    }
                }
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { onSimAction(if (snapshot.device.displayVerified) "display_fault" else "display_ok") }, shape = RoundedCornerShape(999.dp), modifier = Modifier.weight(1f)) {
                        Text(if (snapshot.device.displayVerified) "Display Fault" else "Restore Display", maxLines = 1, fontSize = 12.sp)
                    }
                    OutlinedButton(onClick = { onSimAction("recover_hold") }, shape = RoundedCornerShape(999.dp), modifier = Modifier.weight(1f)) {
                        Text("2s Recover Hold", maxLines = 1, fontSize = 12.sp)
                    }
                }
            }
        }
    }
}

@Composable
private fun VerifyReceiptSection(
    state: PayGuardUiState,
    snapshot: DashboardSnapshot,
    onSelectTx: (String) -> Unit,
    onVerify: (tamperPlusOne: Boolean) -> Unit,
) {
    PgCard(padding = PaddingValues(16.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("Offline Ed25519 Verifier", style = MaterialTheme.typography.titleMedium)
            Text(
                "Independently verifies PAYGUARD_EVIDENCE_V1 receipts, merchant quotes, PG2 authorisations, SHA-256 hash chain, and checkpoint entirely on Android.",
                style = MaterialTheme.typography.bodySmall,
            )
            if (snapshot.transactions.isEmpty()) {
                Text("No transactions yet. Complete a booking on Home or run a Safety Lab test first.", style = MaterialTheme.typography.bodyMedium)
            } else {
                snapshot.transactions.take(5).forEach { tx ->
                    val selected = tx.txId == state.labSelectedTxId
                    Surface(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(12.dp))
                            .clickable { onSelectTx(tx.txId) },
                        shape = RoundedCornerShape(12.dp),
                        color = if (selected) PgSurfaceSubtle else PgSurface,
                        border = BorderStroke(1.dp, if (selected) PgAccent else PgBorder),
                    ) {
                        Row(
                            modifier = Modifier.padding(12.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(Humanize.reasonHeadline(tx), style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.SemiBold, color = PgInk))
                                Text(tx.txId, style = MaterialTheme.typography.labelSmall.copy(fontFamily = PayGuardMonoFamily, color = PgInkMuted))
                            }
                            StatusPill(tx.status, if (tx.status == "PAID") BadgeTone.GREEN else BadgeTone.RED)
                        }
                    }
                }
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = { onVerify(false) },
                        enabled = !state.isBusy,
                        shape = RoundedCornerShape(999.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = PgAccent),
                        modifier = Modifier.weight(1f),
                    ) {
                        Icon(Icons.Rounded.VerifiedUser, null, Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Verify intact")
                    }
                    OutlinedButton(
                        onClick = { onVerify(true) },
                        enabled = !state.isBusy,
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text("Tamper +₹1")
                    }
                }
            }

            state.labVerifyReport?.let { report ->
                HorizontalDivider(color = PgBorder)
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = if (report.valid) PgVerifiedSoft else PgDangerSoft,
                    border = BorderStroke(1.dp, if (report.valid) PgVerifiedBorder else PgDangerBorder),
                ) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Icon(
                                if (report.valid) Icons.Rounded.CheckCircle else Icons.Rounded.ErrorOutline,
                                null,
                                tint = if (report.valid) PgVerified else PgDanger,
                            )
                            Text(
                                if (report.valid) "VALID · ${report.checks.size} checks passed" else "INVALID · ${report.failureCount} failure(s)",
                                style = MaterialTheme.typography.titleMedium.copy(
                                    color = if (report.valid) PgVerifiedText else PgDangerText,
                                ),
                            )
                        }
                        report.firstFailure?.let {
                            Text("[${it.check}] ${it.detail}", style = MaterialTheme.typography.bodySmall.copy(color = PgDangerText, fontWeight = FontWeight.Medium))
                        }
                        report.signedFacts.forEach {
                            Text("• $it", style = MaterialTheme.typography.bodySmall.copy(color = PgInkSecondary))
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SpendingRulesSection(
    snapshot: DashboardSnapshot,
    onSave: (dailyPaise: Long, maxTxPaise: Long, sellers: List<String>, purposes: List<String>) -> Unit,
) {
    val pol = snapshot.policy
    var dailyText by remember(pol.dailyLimitPaise) { mutableStateOf((pol.dailyLimitPaise / 100L).toString()) }
    var maxTxText by remember(pol.maxTxPaise) { mutableStateOf((pol.maxTxPaise / 100L).toString()) }
    var allowRedbus by remember(pol.allowedSellers) { mutableStateOf(pol.allowedSellers.contains("redbus_demo")) }
    var allowOther by remember(pol.allowedSellers) { mutableStateOf(pol.allowedSellers.contains("other_demo")) }
    var error by remember { mutableStateOf<String?>(null) }

    PgCard(padding = PaddingValues(16.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("Spending Rules", style = MaterialTheme.typography.titleMedium)
                StatusPill("v${pol.policyVersion} · G${pol.authGeneration}", BadgeTone.NEUTRAL)
            }
            Text(
                "Current rules can only tighten active grants; tightening applies immediately on the next payment attempt.",
                style = MaterialTheme.typography.bodySmall,
            )
            OutlinedTextField(
                value = dailyText,
                onValueChange = { dailyText = it.filter { c -> c.isDigit() || c == '.' } },
                label = { Text("Daily spending cap (₹, IST day)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = maxTxText,
                onValueChange = { maxTxText = it.filter { c -> c.isDigit() || c == '.' } },
                label = { Text("Single-transaction cap (₹)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Text("Allowed sellers", style = MaterialTheme.typography.labelLarge)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TogglePill("RedBus", allowRedbus) { allowRedbus = !allowRedbus }
                TogglePill("Other Seller", allowOther) { allowOther = !allowOther }
            }
            error?.let {
                Text(it, style = MaterialTheme.typography.bodySmall.copy(color = PgDangerText))
            }
            Button(
                onClick = {
                    val daily = runCatching { CanonicalJson.parseInrToPaise(dailyText) }.getOrNull()
                    val maxTx = runCatching { CanonicalJson.parseInrToPaise(maxTxText) }.getOrNull()
                    val sellers = buildList {
                        if (allowRedbus) add("redbus_demo")
                        if (allowOther) add("other_demo")
                    }
                    if (daily == null || maxTx == null || sellers.isEmpty()) {
                        error = "Enter valid rupee amounts and allow at least one seller."
                    } else {
                        error = null
                        onSave(daily, maxTx, sellers, pol.allowedPurposes)
                    }
                },
                shape = RoundedCornerShape(999.dp),
                colors = ButtonDefaults.buttonColors(containerColor = PgAccent),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Save Spending Rules")
            }
        }
    }
}

@Composable
private fun CounterCell(label: String, value: String, color: Color) {
    Column {
        Text(label, style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted))
        Text(value, style = MaterialTheme.typography.titleMedium.copy(color = color, fontWeight = FontWeight.Bold, fontFeatureSettings = "tnum"))
    }
}

@Composable
private fun TogglePill(label: String, selected: Boolean, onClick: () -> Unit) {
    Surface(
        modifier = Modifier
            .clip(RoundedCornerShape(999.dp))
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(999.dp),
        color = if (selected) PgInk else PgSurfaceSubtle,
        border = BorderStroke(1.dp, if (selected) PgInk else PgBorder),
    ) {
        Text(
            text = label,
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
            style = MaterialTheme.typography.labelMedium.copy(
                color = if (selected) Color.White else PgInk,
                fontWeight = FontWeight.SemiBold,
            ),
        )
    }
}
