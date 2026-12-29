package com.payguard.android.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.VerifiedUser
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.payguard.android.crypto.CanonicalJson
import com.payguard.android.crypto.Pg2Protocol
import com.payguard.android.model.DashboardSnapshot
import com.payguard.android.model.Humanize
import com.payguard.android.model.TransactionRecord
import com.payguard.android.ui.components.BadgeTone
import com.payguard.android.ui.components.PgCard
import com.payguard.android.ui.components.StatusPill
import com.payguard.android.ui.state.PayGuardUiState
import com.payguard.android.ui.theme.PayGuardMonoFamily
import com.payguard.android.ui.theme.PgAccent
import com.payguard.android.ui.theme.PgBorder
import com.payguard.android.ui.theme.PgDangerText
import com.payguard.android.ui.theme.PgInk
import com.payguard.android.ui.theme.PgInkMuted
import com.payguard.android.ui.theme.PgSurface
import com.payguard.android.ui.theme.PgVerified
import com.payguard.android.ui.theme.PgVerifiedBorder
import com.payguard.android.ui.theme.PgVerifiedSoft
import com.payguard.android.ui.theme.PgVerifiedText
import com.payguard.android.ui.theme.PgWarn
import com.payguard.android.ui.theme.TabularAmountStyle

@Composable
fun ActivityScreen(
    state: PayGuardUiState,
    snapshot: DashboardSnapshot,
    onSearchChange: (String) -> Unit,
    onRevokePermission: (String) -> Unit,
    onOpenProof: (TransactionRecord) -> Unit,
    modifier: Modifier = Modifier,
) {
    val inv = snapshot.invariant
    val txs = state.filteredTransactions ?: snapshot.transactions

    Column(
        modifier = modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp)
            .padding(top = 12.dp, bottom = 100.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text("Activity", style = MaterialTheme.typography.headlineLarge)
            Text(
                "Every approval, blocked attempt, and verifiable receipt.",
                style = MaterialTheme.typography.bodyMedium,
            )
        }

        // Balance Invariant strip
        Surface(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(16.dp),
            color = if (inv.balanceInvariantOk && inv.permissionSyncOk) PgVerifiedSoft else PgSurface,
            border = BorderStroke(1.dp, if (inv.balanceInvariantOk && inv.permissionSyncOk) PgVerifiedBorder else PgBorder),
        ) {
            Row(
                modifier = Modifier.padding(14.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(
                        imageVector = if (inv.balanceInvariantOk) Icons.Rounded.CheckCircle else Icons.Rounded.WarningAmber,
                        contentDescription = null,
                        tint = if (inv.balanceInvariantOk) PgVerified else PgWarn,
                    )
                    Column {
                        Text(
                            text = if (inv.balanceInvariantOk) "Ledger invariant verified" else "Invariant warning",
                            style = MaterialTheme.typography.titleMedium.copy(
                                color = if (inv.balanceInvariantOk) PgVerifiedText else PgDangerText,
                            ),
                        )
                        Text(
                            text = "${CanonicalJson.formatInrPaise(inv.startingBalancePaise, trimZeroPaise = true)} − ${CanonicalJson.formatInrPaise(inv.ledgerDebitSumPaise, trimZeroPaise = true)} = ${CanonicalJson.formatInrPaise(inv.endingBalancePaise, trimZeroPaise = true)}",
                            style = MaterialTheme.typography.bodySmall.copy(fontFeatureSettings = "tnum"),
                        )
                    }
                }
                StatusPill("${inv.ledgerDebitCount} debit(s)", BadgeTone.NEUTRAL)
            }
        }

        // Active / recent permissions
        if (snapshot.permissions.isNotEmpty()) {
            Text("Signed Permissions", style = MaterialTheme.typography.titleLarge)
            snapshot.permissions.take(5).forEach { perm ->
                PgCard(padding = PaddingValues(14.dp)) {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = "${Humanize.seller(perm.sellerId)} · ${CanonicalJson.formatInrPaise(perm.signedAmountPaise)}",
                                style = MaterialTheme.typography.titleMedium.copy(fontFeatureSettings = "tnum"),
                            )
                            StatusPill(
                                text = perm.status,
                                tone = when (perm.status) {
                                    "ACTIVE" -> BadgeTone.GREEN
                                    "EXHAUSTED" -> BadgeTone.BLUE
                                    else -> BadgeTone.NEUTRAL
                                },
                            )
                        }
                        Text(
                            text = "${Humanize.city(perm.origin)} → ${Humanize.city(perm.destination)} · ${Pg2Protocol.formatTravelDateDisplay(perm.travelDate)} · ${perm.remainingUses}/${perm.signedUses} uses left",
                            style = MaterialTheme.typography.bodySmall,
                        )
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = "G${perm.generation} · FP ${perm.keyFingerprint.take(10)}…",
                                style = MaterialTheme.typography.labelSmall.copy(
                                    fontFamily = PayGuardMonoFamily,
                                    color = PgInkMuted,
                                ),
                            )
                            if (perm.status == "ACTIVE") {
                                OutlinedButton(
                                    onClick = { onRevokePermission(perm.permissionId) },
                                    shape = RoundedCornerShape(999.dp),
                                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                                ) {
                                    Text("Revoke", style = MaterialTheme.typography.labelMedium.copy(color = PgDangerText))
                                }
                            }
                        }
                    }
                }
            }
        }

        // Search bar
        OutlinedTextField(
            value = state.searchQuery,
            onValueChange = onSearchChange,
            modifier = Modifier.fillMaxWidth(),
            placeholder = { Text("Search seller, reason code, or tx ID") },
            leadingIcon = { Icon(Icons.Rounded.Search, null, tint = PgInkMuted) },
            singleLine = true,
            shape = RoundedCornerShape(14.dp),
            colors = OutlinedTextFieldDefaults.colors(
                focusedContainerColor = PgSurface,
                unfocusedContainerColor = PgSurface,
                focusedBorderColor = PgAccent,
                unfocusedBorderColor = PgBorder,
            ),
        )

        // Transactions
        Text("Transactions (${txs.size})", style = MaterialTheme.typography.titleLarge)
        if (txs.isEmpty()) {
            PgCard {
                Text(
                    "No transactions recorded yet. Complete the Home flow or run a Safety Lab check to inspect signed receipts.",
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
        } else {
            txs.forEach { tx ->
                val paid = tx.status == "PAID"
                PgCard(
                    modifier = Modifier
                        .clip(RoundedCornerShape(20.dp))
                        .clickable { onOpenProof(tx) },
                    padding = PaddingValues(15.dp),
                ) {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = Humanize.reasonHeadline(tx),
                                    style = MaterialTheme.typography.titleMedium,
                                )
                                Text(
                                    text = "${Humanize.seller(tx.requestedSellerId)} · ${Humanize.agentMode(tx.agentMode)}",
                                    style = MaterialTheme.typography.bodySmall,
                                )
                            }
                            Text(
                                text = if (paid) "−${CanonicalJson.formatInrPaise(tx.debitedPaise)}" else "₹0",
                                style = TabularAmountStyle.copy(
                                    color = if (paid) PgInk else PgInkMuted,
                                ),
                            )
                        }
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            StatusPill(
                                text = if (paid) "PAID" else tx.reasonCode,
                                tone = if (paid) BadgeTone.GREEN else BadgeTone.RED,
                            )
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Icon(Icons.Rounded.VerifiedUser, null, tint = PgAccent, modifier = Modifier.size(14.dp))
                                Spacer(Modifier.width(4.dp))
                                Text(
                                    "Verify proof",
                                    style = MaterialTheme.typography.labelMedium.copy(color = PgAccent, fontWeight = FontWeight.SemiBold),
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}
