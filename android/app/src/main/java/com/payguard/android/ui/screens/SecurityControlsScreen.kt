package com.payguard.android.ui.screens

import androidx.compose.foundation.BorderStroke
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
import androidx.compose.material.icons.rounded.Block
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.HourglassTop
import androidx.compose.material.icons.rounded.LockClock
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.RestartAlt
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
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
import com.payguard.android.model.CoolingPeriod
import com.payguard.android.model.DashboardSnapshot
import com.payguard.android.model.RiskRules
import com.payguard.android.model.RiskRulesUpdateRequest
import com.payguard.android.ui.components.BadgeTone
import com.payguard.android.ui.components.PgCard
import com.payguard.android.ui.components.StatusPill
import com.payguard.android.ui.state.PayGuardUiState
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
import com.payguard.android.ui.theme.PgSurfaceSubtle
import com.payguard.android.ui.theme.PgVerified
import com.payguard.android.ui.theme.PgVerifiedBorder
import com.payguard.android.ui.theme.PgVerifiedSoft
import com.payguard.android.ui.theme.PgVerifiedText
import com.payguard.android.ui.theme.PgWarn
import com.payguard.android.ui.theme.PgWarnBorder
import com.payguard.android.ui.theme.PgWarnSoft
import com.payguard.android.ui.theme.PgWarnText
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val istTimeFmt = DateTimeFormatter.ofPattern("dd MMM, HH:mm:ss 'IST'", Locale.ENGLISH)
    .withZone(ZoneId.of("Asia/Kolkata"))

private fun formatMmSs(totalSeconds: Long): String {
    val safe = totalSeconds.coerceAtLeast(0L)
    val mins = safe / 60L
    val secs = safe % 60L
    return String.format(Locale.ENGLISH, "%02d:%02d", mins, secs)
}

private fun formatIst(epochSec: Long?): String {
    if (epochSec == null || epochSec <= 0L) return "—"
    return istTimeFmt.format(Instant.ofEpochSecond(epochSec))
}

@Composable
fun SecurityControlsScreen(
    state: PayGuardUiState,
    snapshot: DashboardSnapshot,
    serverNowSec: Long,
    onRevokePermission: (String) -> Unit,
    onCancelCooling: (String) -> Unit,
    onApproveCooling: (String, String?) -> Unit,
    onSimulateHighRisk: () -> Unit,
    onUpdateRiskRules: (RiskRulesUpdateRequest) -> Unit,
    onRunRecovery: () -> Unit,
    onResolveReconciliation: (String) -> Unit,
    onSimulateCrash: (String) -> Unit,
    onRefresh: () -> Unit,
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
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("Security Controls", style = MaterialTheme.typography.headlineLarge)
                Text(
                    "Backend-enforced Time Lock (5m), Cooling Period (15m), and Payment Recovery.",
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
            OutlinedButton(
                onClick = onRefresh,
                enabled = !state.isBusy,
                shape = RoundedCornerShape(999.dp),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
            ) {
                Icon(Icons.Rounded.Refresh, contentDescription = "Refresh", modifier = Modifier.size(16.dp))
            }
        }

        // OLED live mirror preview when any advanced security state is active
        snapshot.oledStatus?.let { oled ->
            val liveLine2 = when (oled.mode) {
                "COOLING" -> snapshot.coolingPeriods
                    .firstOrNull { it.status == "ACTIVE" && it.endsAt > serverNowSec }
                    ?.let { "Remaining: ${formatMmSs((it.endsAt - serverNowSec).coerceAtLeast(0L))}" }
                    ?: oled.line2
                "TIME_LOCK" -> snapshot.permissions
                    .firstOrNull { it.status == "ACTIVE" && it.expiresAt > serverNowSec }
                    ?.let { "Remaining: ${formatMmSs((it.expiresAt - serverNowSec).coerceAtLeast(0L))}" }
                    ?: oled.line2
                else -> oled.line2
            }
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(16.dp),
                color = PgOledBg,
                border = BorderStroke(1.dp, Color(0xFF2C2C2E)),
            ) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("128×64 OLED LIVE STATUS", style = MaterialTheme.typography.labelSmall.copy(color = PgOledMuted))
                        StatusPill(oled.mode, BadgeTone.BLUE)
                    }
                    Text(oled.line1, style = OledTextStyle.copy(fontWeight = FontWeight.Bold, color = PgOledFg, fontSize = 15.sp))
                    Text(liveLine2, style = OledTextStyle.copy(color = PgOledMuted, fontSize = 13.sp))
                }
            }
        }

        // 1. DIGITAL PAYMENT TIME LOCK (5 MINUTES)
        TimeLockSection(
            snapshot = snapshot,
            serverNowSec = serverNowSec,
            onRevoke = onRevokePermission,
        )

        // 2. PAYMENT COOLING PERIOD (15 MINUTES)
        CoolingPeriodSection(
            snapshot = snapshot,
            serverNowSec = serverNowSec,
            isBusy = state.isBusy,
            demoMode = snapshot.demoMode,
            onCancel = onCancelCooling,
            onApprove = onApproveCooling,
            onSimulateHighRisk = onSimulateHighRisk,
            onSaveRules = onUpdateRiskRules,
        )

        // 3. PAYMENT RECOVERY MODE
        RecoveryModeSection(
            snapshot = snapshot,
            isBusy = state.isBusy,
            demoMode = snapshot.demoMode,
            onRunRecovery = onRunRecovery,
            onResolve = onResolveReconciliation,
            onSimulateCrash = onSimulateCrash,
        )
    }
}

@Composable
private fun TimeLockSection(
    snapshot: DashboardSnapshot,
    serverNowSec: Long,
    onRevoke: (String) -> Unit,
) {
    val tl = snapshot.timelock
    val active = tl?.activePermissions ?: snapshot.permissions.filter { it.status == "ACTIVE" && it.expiresAt > serverNowSec }
    val expired = tl?.recentExpired ?: snapshot.permissions.filter { it.status == "EXPIRED" }.take(4)

    PgCard(padding = PaddingValues(16.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(Icons.Rounded.LockClock, null, tint = PgAccent)
                    Column {
                        Text("1. Digital Payment Time Lock", style = MaterialTheme.typography.titleMedium)
                        Text("Strict 5-minute validity · backend UTC clock authority", style = MaterialTheme.typography.bodySmall)
                    }
                }
                StatusPill(
                    if (active.isNotEmpty()) "${active.size} active" else "Idle",
                    if (active.isNotEmpty()) BadgeTone.GREEN else BadgeTone.NEUTRAL,
                )
            }

            if (active.isEmpty()) {
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = PgSurfaceSubtle,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(
                        "No active signed permission. Create and sign one on Home to start the strict 05:00 countdown.",
                        modifier = Modifier.padding(12.dp),
                        style = MaterialTheme.typography.bodySmall.copy(color = PgInkSecondary),
                    )
                }
            } else {
                active.forEach { perm ->
                    val ttl = perm.timeLockSeconds.coerceIn(1, 300).toLong()
                    val rem = (perm.expiresAt - serverNowSec).coerceAtLeast(0L)
                    val progress = (rem.toFloat() / ttl.toFloat()).coerceIn(0f, 1f)
                    val expiringSoon = rem in 1L..60L
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(14.dp),
                        color = if (rem == 0L) PgDangerSoft else if (expiringSoon) PgWarnSoft else PgVerifiedSoft,
                        border = BorderStroke(
                            1.dp,
                            if (rem == 0L) PgDangerBorder else if (expiringSoon) PgWarnBorder else PgVerifiedBorder,
                        ),
                    ) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column {
                                    Text(
                                        text = if (rem == 0L) "PERMISSION EXPIRED" else "TIME LOCK ACTIVE",
                                        style = MaterialTheme.typography.labelMedium.copy(
                                            color = if (rem == 0L) PgDangerText else if (expiringSoon) PgWarnText else PgVerifiedText,
                                            fontWeight = FontWeight.Bold,
                                        ),
                                    )
                                    Text(
                                        perm.permissionId,
                                        style = MaterialTheme.typography.labelSmall.copy(fontFamily = PayGuardMonoFamily, color = PgInkMuted),
                                    )
                                }
                                Text(
                                    text = formatMmSs(rem),
                                    style = MaterialTheme.typography.headlineSmall.copy(
                                        fontFamily = PayGuardMonoFamily,
                                        fontWeight = FontWeight.Bold,
                                        color = if (rem == 0L) PgDangerText else PgInk,
                                    ),
                                )
                            }
                            LinearProgressIndicator(
                                progress = { progress },
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(7.dp)
                                    .clip(RoundedCornerShape(999.dp)),
                                color = if (rem == 0L) PgDanger else if (expiringSoon) PgWarn else PgVerified,
                                trackColor = Color.White.copy(alpha = 0.7f),
                            )
                            Text(
                                "Limit: ${CanonicalJson.formatInrPaise(perm.signedAmountPaise)} · Seller: ${perm.sellerId}\n" +
                                    "Created: ${formatIst(perm.signedAt ?: perm.issuedAt)} · Expires: ${formatIst(perm.expiresAt)}",
                                style = MaterialTheme.typography.bodySmall.copy(color = PgInkSecondary),
                            )
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text("AI cannot reset or extend", style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted))
                                OutlinedButton(
                                    onClick = { onRevoke(perm.permissionId) },
                                    shape = RoundedCornerShape(999.dp),
                                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                                ) {
                                    Text("Revoke", fontSize = 12.sp, color = PgDangerText)
                                }
                            }
                        }
                    }
                }
            }

            if (expired.isNotEmpty()) {
                HorizontalDivider(color = PgBorder)
                Text("Recently Expired (blocked)", style = MaterialTheme.typography.labelLarge)
                expired.take(3).forEach { p ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                p.permissionId,
                                style = MaterialTheme.typography.bodySmall.copy(fontFamily = PayGuardMonoFamily, color = PgInk),
                            )
                            Text(
                                "${CanonicalJson.formatInrPaise(p.signedAmountPaise)} · Expired ${formatIst(p.expiresAt)}",
                                style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted),
                            )
                        }
                        StatusPill("EXPIRED", BadgeTone.RED)
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CoolingPeriodSection(
    snapshot: DashboardSnapshot,
    serverNowSec: Long,
    isBusy: Boolean,
    demoMode: Boolean,
    onCancel: (String) -> Unit,
    onApprove: (String, String?) -> Unit,
    onSimulateHighRisk: () -> Unit,
    onSaveRules: (RiskRulesUpdateRequest) -> Unit,
) {
    val coolings = snapshot.coolingPeriods
    val activeCount = coolings.count { it.status == "ACTIVE" && it.endsAt > serverNowSec }
    val activePerms = snapshot.permissions.filter { it.status == "ACTIVE" && it.expiresAt > serverNowSec }
    var showRules by remember { mutableStateOf(false) }

    PgCard(
        borderColor = if (activeCount > 0) PgWarnBorder else PgBorder,
        padding = PaddingValues(16.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(Icons.Rounded.HourglassTop, null, tint = PgWarn)
                    Column {
                        Text("2. Payment Cooling Period", style = MaterialTheme.typography.titleMedium)
                        Text("Independent 15-min hold for high-risk transactions", style = MaterialTheme.typography.bodySmall)
                    }
                }
                StatusPill(
                    if (activeCount > 0) "$activeCount cooling" else "Clear",
                    if (activeCount > 0) BadgeTone.AMBER else BadgeTone.GREEN,
                )
            }

            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (demoMode) {
                    OutlinedButton(
                        onClick = onSimulateHighRisk,
                        enabled = !isBusy,
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.weight(1f),
                        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 7.dp),
                    ) {
                        Text("Simulate ₹1,500", fontSize = 12.sp, color = PgInk)
                    }
                }
                OutlinedButton(
                    onClick = { showRules = !showRules },
                    shape = RoundedCornerShape(999.dp),
                    modifier = Modifier.weight(1f),
                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 7.dp),
                ) {
                    Text(if (showRules) "Hide Rules" else "Risk Rules", fontSize = 12.sp, color = PgAccent)
                }
            }

            if (showRules) {
                RiskRulesEditor(
                    rules = snapshot.riskRules ?: RiskRules(),
                    isBusy = isBusy,
                    onSave = onSaveRules,
                )
            }

            if (coolings.isEmpty()) {
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = PgSurfaceSubtle,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(
                        "No high-risk transactions in cooling mode. Rule threshold: " +
                            CanonicalJson.formatInrPaise(snapshot.riskRules?.highAmountThresholdPaise ?: 120_000L) + ".",
                        modifier = Modifier.padding(12.dp),
                        style = MaterialTheme.typography.bodySmall.copy(color = PgInkSecondary),
                    )
                }
            } else {
                coolings.take(5).forEach { cool ->
                    CoolingCard(
                        cool = cool,
                        serverNowSec = serverNowSec,
                        activePerms = activePerms.map { it.permissionId },
                        isBusy = isBusy,
                        onCancel = { onCancel(cool.coolingId) },
                        onApprove = { pid -> onApprove(cool.coolingId, pid) },
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CoolingCard(
    cool: CoolingPeriod,
    serverNowSec: Long,
    activePerms: List<String>,
    isBusy: Boolean,
    onCancel: () -> Unit,
    onApprove: (String?) -> Unit,
) {
    val rem = if (cool.status == "ACTIVE") (cool.endsAt - serverNowSec).coerceAtLeast(0L) else 0L
    val dur = cool.durationSeconds.coerceAtLeast(1).toLong()
    val progress = if (cool.status == "ACTIVE") ((dur - rem).toFloat() / dur.toFloat()).coerceIn(0f, 1f) else 1f
    val permExpired = cool.permissionExpired ||
        (cool.permissionExpiresAt != null && serverNowSec >= cool.permissionExpiresAt)
    val effectiveCompleted = cool.status == "COMPLETED" || (cool.status == "ACTIVE" && rem == 0L)
    var selectedPermId by remember(cool.coolingId, activePerms) { mutableStateOf(activePerms.firstOrNull()) }

    val (bg, border, tone) = when {
        cool.status == "CANCELLED" -> Triple(PgSurfaceSubtle, PgBorder, BadgeTone.NEUTRAL)
        cool.status == "CONSUMED" -> Triple(PgVerifiedSoft, PgVerifiedBorder, BadgeTone.GREEN)
        cool.status == "BLOCKED_EXPIRED" || (effectiveCompleted && permExpired) -> Triple(PgDangerSoft, PgDangerBorder, BadgeTone.RED)
        cool.status == "ACTIVE" && rem > 0L -> Triple(PgWarnSoft, PgWarnBorder, BadgeTone.AMBER)
        else -> Triple(PgSurfaceSubtle, PgBorder, BadgeTone.BLUE)
    }

    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        color = bg,
        border = BorderStroke(1.dp, border),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        "${CanonicalJson.formatInrPaise(cool.amountPaise)} · ${cool.sellerId}",
                        style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold, color = PgInk),
                    )
                    Text(
                        "${cool.txId} · ${cool.coolingId}",
                        style = MaterialTheme.typography.labelSmall.copy(fontFamily = PayGuardMonoFamily, color = PgInkMuted),
                    )
                }
                StatusPill(
                    when {
                        cool.status == "ACTIVE" && rem > 0L -> "COOLING ${formatMmSs(rem)}"
                        effectiveCompleted -> "COMPLETED"
                        else -> cool.status
                    },
                    tone,
                )
            }

            Text("Risk reason: ${cool.riskReason}", style = MaterialTheme.typography.bodySmall.copy(color = PgInkSecondary))

            if (cool.status == "ACTIVE") {
                LinearProgressIndicator(
                    progress = { progress },
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(7.dp)
                        .clip(RoundedCornerShape(999.dp)),
                    color = PgWarn,
                    trackColor = Color.White.copy(alpha = 0.7f),
                )
            }

            if (permExpired && (cool.status == "ACTIVE" || effectiveCompleted || cool.status == "BLOCKED_EXPIRED")) {
                Surface(
                    shape = RoundedCornerShape(10.dp),
                    color = PgDangerSoft,
                    border = BorderStroke(1.dp, PgDangerBorder),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.padding(8.dp),
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(Icons.Rounded.WarningAmber, null, tint = PgDanger, modifier = Modifier.size(16.dp))
                        Text(
                            "Independent Timer Rule: original 5-min permission expired. Payment stays blocked until you sign a new permission on Home.",
                            style = MaterialTheme.typography.labelSmall.copy(color = PgDangerText),
                        )
                    }
                }
            }

            if (cool.status == "ACTIVE" && rem > 0L) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("Blocked during cooling (AI cannot bypass)", style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted))
                    Button(
                        onClick = onCancel,
                        enabled = !isBusy,
                        shape = RoundedCornerShape(999.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = PgDanger),
                        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 6.dp),
                        modifier = Modifier.height(34.dp),
                    ) {
                        Icon(Icons.Rounded.Block, null, modifier = Modifier.size(14.dp))
                        Spacer(Modifier.width(4.dp))
                        Text("Cancel Now", fontSize = 12.sp)
                    }
                }
            } else if (effectiveCompleted || cool.status == "BLOCKED_EXPIRED") {
                Text(
                    "Cooling completed — never auto-approved. Fresh owner approval & full security recheck required.",
                    style = MaterialTheme.typography.labelSmall.copy(color = PgInkSecondary),
                )
                if (activePerms.isNotEmpty()) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        activePerms.take(2).forEach { pid ->
                            val picked = selectedPermId == pid
                            OutlinedButton(
                                onClick = { selectedPermId = pid },
                                shape = RoundedCornerShape(999.dp),
                                border = BorderStroke(1.dp, if (picked) PgAccent else PgBorder),
                                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                            ) {
                                Text("Use ${pid.take(10)}…", fontSize = 11.sp, color = if (picked) PgAccent else PgInkSecondary)
                            }
                        }
                    }
                }
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(
                        onClick = onCancel,
                        enabled = !isBusy,
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text("Reject", fontSize = 12.sp, color = PgDangerText)
                    }
                    Button(
                        onClick = { onApprove(selectedPermId) },
                        enabled = !isBusy,
                        shape = RoundedCornerShape(999.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = PgAccent),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text("Approve & Recheck", fontSize = 12.sp, maxLines = 1)
                    }
                }
            }
        }
    }
}

@Composable
private fun RiskRulesEditor(
    rules: RiskRules,
    isBusy: Boolean,
    onSave: (RiskRulesUpdateRequest) -> Unit,
) {
    var enabled by remember(rules.enabled) { mutableStateOf(rules.enabled) }
    var thresholdText by remember(rules.highAmountThresholdPaise) { mutableStateOf((rules.highAmountThresholdPaise / 100L).toString()) }
    var durationMinText by remember(rules.coolingDurationSeconds) { mutableStateOf((rules.coolingDurationSeconds / 60).toString()) }
    var newSeller by remember(rules.triggerOnNewSeller) { mutableStateOf(rules.triggerOnNewSeller) }
    var untrustedNote by remember(rules.triggerOnUntrustedNote) { mutableStateOf(rules.triggerOnUntrustedNote) }

    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(12.dp),
        color = PgSurfaceSubtle,
        border = BorderStroke(1.dp, PgBorder),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("Cooling Rules Enabled", style = MaterialTheme.typography.labelLarge)
                Switch(checked = enabled, onCheckedChange = { enabled = it })
            }
            OutlinedTextField(
                value = thresholdText,
                onValueChange = { thresholdText = it.filter { c -> c.isDigit() } },
                label = { Text("High-amount threshold (₹)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = durationMinText,
                onValueChange = { durationMinText = it.filter { c -> c.isDigit() } },
                label = { Text("Cooling duration (minutes)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("Trigger on new seller", style = MaterialTheme.typography.bodySmall)
                Switch(checked = newSeller, onCheckedChange = { newSeller = it })
            }
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("Trigger on untrusted seller note", style = MaterialTheme.typography.bodySmall)
                Switch(checked = untrustedNote, onCheckedChange = { untrustedNote = it })
            }
            Button(
                onClick = {
                    val amtPaise = (thresholdText.toLongOrNull() ?: 1200L) * 100L
                    val durSec = (durationMinText.toIntOrNull() ?: 15).coerceIn(1, 120) * 60
                    onSave(
                        RiskRulesUpdateRequest(
                            enabled = enabled,
                            highAmountThresholdPaise = amtPaise,
                            coolingDurationSeconds = durSec,
                            triggerOnNewSeller = newSeller,
                            triggerOnUntrustedNote = untrustedNote,
                        )
                    )
                },
                enabled = !isBusy,
                shape = RoundedCornerShape(999.dp),
                colors = ButtonDefaults.buttonColors(containerColor = PgAccent),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Save Risk Rules", fontSize = 12.sp)
            }
        }
    }
}

@Composable
private fun RecoveryModeSection(
    snapshot: DashboardSnapshot,
    isBusy: Boolean,
    demoMode: Boolean,
    onRunRecovery: () -> Unit,
    onResolve: (String) -> Unit,
    onSimulateCrash: (String) -> Unit,
) {
    val rec = snapshot.recovery
    val latest = rec?.latestLog
    val incomplete = rec?.incompleteTransactions.orEmpty()
    val logs = rec?.auditLogs.orEmpty()

    PgCard(padding = PaddingValues(16.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(Icons.Rounded.RestartAlt, null, tint = PgAccent)
                    Column {
                        Text("3. Payment Recovery Mode", style = MaterialTheme.typography.titleMedium)
                        Text("Zero duplicate debits across crashes & restarts", style = MaterialTheme.typography.bodySmall)
                    }
                }
                StatusPill(
                    if ((rec?.incompleteCount ?: 0) > 0) "${rec?.incompleteCount} pending" else "Clean",
                    if ((rec?.incompleteCount ?: 0) > 0) BadgeTone.AMBER else BadgeTone.GREEN,
                )
            }

            // Recovery Mode Banner matching required wording verbatim
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(14.dp),
                color = if (latest?.ledgerStatus == "DEBIT_CONFIRMED") PgVerifiedSoft else PgOledBg,
                border = BorderStroke(1.dp, if (latest?.ledgerStatus == "DEBIT_CONFIRMED") PgVerifiedBorder else Color(0xFF2C2C2E)),
            ) {
                val fg = if (latest?.ledgerStatus == "DEBIT_CONFIRMED") PgVerifiedText else PgOledFg
                val sub = if (latest?.ledgerStatus == "DEBIT_CONFIRMED") PgInkSecondary else PgOledMuted
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text("PAYGUARD RECOVERY MODE", style = OledTextStyle.copy(fontWeight = FontWeight.Bold, color = fg))
                    Text("System restart detected.", style = OledTextStyle.copy(color = sub, fontSize = 12.sp))
                    if (latest != null) {
                        Spacer(Modifier.height(2.dp))
                        Text("Transaction: ${latest.txId}", style = OledTextStyle.copy(color = fg, fontSize = 12.5.sp))
                        Text("Previous Status: ${latest.previousStatus}", style = OledTextStyle.copy(color = sub, fontSize = 12.sp))
                        Text("Ledger Status: ${latest.ledgerStatus.replace('_', ' ')}", style = OledTextStyle.copy(color = fg, fontSize = 12.5.sp))
                        Text("Recovery Result: ${latest.recoveredStatus.replace('_', ' ')}", style = OledTextStyle.copy(fontWeight = FontWeight.Bold, color = fg, fontSize = 12.5.sp))
                    } else {
                        Text("No incomplete transactions recovered yet.", style = OledTextStyle.copy(color = sub, fontSize = 12.sp))
                    }
                }
            }

            Button(
                onClick = onRunRecovery,
                enabled = !isBusy,
                shape = RoundedCornerShape(999.dp),
                colors = ButtonDefaults.buttonColors(containerColor = PgAccent),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Icon(Icons.Rounded.CheckCircle, null, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                Text("Run Recovery Check Now")
            }

            if (demoMode) {
                Text("Simulate crash & recovery (demo):", style = MaterialTheme.typography.labelLarge)
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    OutlinedButton(
                        onClick = { onSimulateCrash("after_debit") },
                        enabled = !isBusy,
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.weight(1f),
                        contentPadding = PaddingValues(horizontal = 6.dp, vertical = 6.dp),
                    ) { Text("After Debit", fontSize = 11.sp, color = PgInk, maxLines = 1) }
                    OutlinedButton(
                        onClick = { onSimulateCrash("before_debit") },
                        enabled = !isBusy,
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.weight(1f),
                        contentPadding = PaddingValues(horizontal = 6.dp, vertical = 6.dp),
                    ) { Text("Before Debit", fontSize = 11.sp, color = PgInk, maxLines = 1) }
                    OutlinedButton(
                        onClick = { onSimulateCrash("uncertain") },
                        enabled = !isBusy,
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.weight(1f),
                        contentPadding = PaddingValues(horizontal = 6.dp, vertical = 6.dp),
                    ) { Text("Uncertain", fontSize = 11.sp, color = PgInk, maxLines = 1) }
                }
            }

            if (incomplete.isNotEmpty()) {
                HorizontalDivider(color = PgBorder)
                Text("Awaiting Safe Reconciliation", style = MaterialTheme.typography.labelLarge)
                incomplete.forEach { tx ->
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(12.dp),
                        color = PgWarnSoft,
                        border = BorderStroke(1.dp, PgWarnBorder),
                    ) {
                        Row(
                            modifier = Modifier.padding(10.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    "${tx.txId} · ${CanonicalJson.formatInrPaise(tx.requestedAmountPaise ?: 0L)}",
                                    style = MaterialTheme.typography.bodySmall.copy(fontWeight = FontWeight.Bold, color = PgInk),
                                )
                                Text(
                                    "${tx.status} · ${tx.ledgerCheckStatus ?: "UNCHECKED"}",
                                    style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted),
                                )
                            }
                            OutlinedButton(
                                onClick = { onResolve(tx.txId) },
                                enabled = !isBusy,
                                shape = RoundedCornerShape(999.dp),
                                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                            ) {
                                Text("Close Safely", fontSize = 11.sp, color = PgInk)
                            }
                        }
                    }
                }
            }

            if (logs.isNotEmpty()) {
                HorizontalDivider(color = PgBorder)
                Text("Recovery Audit Log", style = MaterialTheme.typography.labelLarge)
                logs.take(8).forEach { log ->
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(10.dp),
                        color = PgSurfaceSubtle,
                    ) {
                        Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                                    Icon(
                                        if (log.ledgerStatus == "DEBIT_CONFIRMED") Icons.Rounded.CheckCircle else Icons.Rounded.ErrorOutline,
                                        null,
                                        tint = if (log.ledgerStatus == "DEBIT_CONFIRMED") PgVerified else PgWarn,
                                        modifier = Modifier.size(14.dp),
                                    )
                                    Text(
                                        log.txId,
                                        style = MaterialTheme.typography.bodySmall.copy(fontFamily = PayGuardMonoFamily, fontWeight = FontWeight.Bold, color = PgInk),
                                    )
                                }
                                StatusPill(
                                    log.ledgerStatus,
                                    when (log.ledgerStatus) {
                                        "DEBIT_CONFIRMED" -> BadgeTone.GREEN
                                        "UNCERTAIN" -> BadgeTone.RED
                                        else -> BadgeTone.AMBER
                                    },
                                )
                            }
                            Text(
                                "${CanonicalJson.formatInrPaise(log.amountPaise ?: 0L)} · ${log.sellerId ?: "—"} · ${log.previousStatus} → ${log.recoveredStatus}",
                                style = MaterialTheme.typography.labelSmall.copy(color = PgInkSecondary),
                            )
                            Text(
                                "${formatIst(log.createdAt)} · ${log.recoveryReason}",
                                style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted),
                            )
                        }
                    }
                }
            }
        }
    }
}
