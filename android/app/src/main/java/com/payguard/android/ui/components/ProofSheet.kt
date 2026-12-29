package com.payguard.android.ui.components

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material.icons.rounded.VerifiedUser
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.payguard.android.crypto.CanonicalJson
import com.payguard.android.model.Humanize
import com.payguard.android.model.TransactionRecord
import com.payguard.android.model.VerifyReport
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
import com.payguard.android.ui.theme.PgSurface
import com.payguard.android.ui.theme.PgSurfaceSubtle
import com.payguard.android.ui.theme.PgVerified
import com.payguard.android.ui.theme.PgVerifiedBorder
import com.payguard.android.ui.theme.PgVerifiedSoft
import com.payguard.android.ui.theme.PgVerifiedText

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ProofSheet(
    tx: TransactionRecord,
    evidenceJson: String?,
    verifyReport: VerifyReport?,
    isVerifying: Boolean,
    onDismiss: () -> Unit,
    onVerifyOffline: (tamperPlusOne: Boolean) -> Unit,
    onToast: (String) -> Unit,
) {
    val context = LocalContext.current
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = PgSurface,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp)
                .padding(bottom = 32.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            // Header
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "Cryptographic Proof",
                        style = MaterialTheme.typography.titleLarge,
                    )
                    Text(
                        text = tx.txId,
                        style = MaterialTheme.typography.bodySmall.copy(
                            fontFamily = PayGuardMonoFamily,
                            color = PgInkMuted,
                        ),
                    )
                }
                StatusPill(
                    text = tx.status,
                    tone = when (tx.status) {
                        "PAID" -> BadgeTone.GREEN
                        "AWAITING_APPROVAL" -> BadgeTone.AMBER
                        else -> BadgeTone.RED
                    },
                )
            }

            // Summary card
            PgCard(
                containerColor = PgSurfaceSubtle,
                borderColor = PgBorder,
                padding = PaddingValues(14.dp),
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(
                        text = Humanize.reasonHeadline(tx),
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(
                        text = Humanize.reasonBody(tx),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Spacer(Modifier.height(4.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        MetaPair("Seller", Humanize.seller(tx.requestedSellerId))
                        MetaPair("Debited", CanonicalJson.formatInrPaise(tx.debitedPaise))
                        MetaPair("Ledger", tx.ledgerRef ?: "None")
                    }
                    if (tx.firstMismatchField != null) {
                        Spacer(Modifier.height(2.dp))
                        StatusPill("First mismatch: ${tx.firstMismatchField}", BadgeTone.RED)
                    }
                }
            }

            // On-device Ed25519 verification actions
            Text(
                text = "Offline Ed25519 verification",
                style = MaterialTheme.typography.titleMedium,
            )
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Button(
                    onClick = { onVerifyOffline(false) },
                    enabled = !isVerifying,
                    shape = RoundedCornerShape(999.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = PgAccent),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(Icons.Rounded.VerifiedUser, null, Modifier.size(16.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Verify intact", maxLines = 1)
                }
                OutlinedButton(
                    onClick = { onVerifyOffline(true) },
                    enabled = !isVerifying,
                    shape = RoundedCornerShape(999.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Text("Tamper +₹1", maxLines = 1)
                }
            }

            // Verification Report
            verifyReport?.let { report ->
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(16.dp),
                    color = if (report.valid) PgVerifiedSoft else PgDangerSoft,
                    border = androidx.compose.foundation.BorderStroke(
                        1.dp,
                        if (report.valid) PgVerifiedBorder else PgDangerBorder,
                    ),
                ) {
                    Column(
                        modifier = Modifier.padding(14.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Icon(
                                imageVector = if (report.valid) Icons.Rounded.CheckCircle else Icons.Rounded.ErrorOutline,
                                contentDescription = null,
                                tint = if (report.valid) PgVerified else PgDanger,
                                modifier = Modifier.size(20.dp),
                            )
                            Text(
                                text = if (report.valid) {
                                    "VALID · ${report.checks.size} checks passed on device"
                                } else {
                                    "TAMPERED / INVALID · ${report.failureCount} failure(s)"
                                },
                                style = MaterialTheme.typography.titleMedium.copy(
                                    color = if (report.valid) PgVerifiedText else PgDangerText,
                                    fontSize = 14.sp,
                                ),
                            )
                        }
                        report.firstFailure?.let { ff ->
                            Text(
                                text = "[${ff.check}] ${ff.detail}",
                                style = MaterialTheme.typography.bodyMedium.copy(
                                    color = PgDangerText,
                                    fontWeight = FontWeight.Medium,
                                ),
                            )
                        }
                        report.signedFacts.forEach { fact ->
                            Text("• $fact", style = MaterialTheme.typography.bodySmall.copy(color = PgInkSecondary))
                        }
                    }
                }
            }

            // Decision trace
            if (tx.decisionTrace.isNotEmpty()) {
                HorizontalDivider(color = PgBorder)
                Text(
                    text = "Policy decision trace (${tx.decisionTrace.size} checks)",
                    style = MaterialTheme.typography.titleMedium,
                )
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(PgSurfaceSubtle, RoundedCornerShape(14.dp))
                        .padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    tx.decisionTrace.forEach { step ->
                        val ok = step.status == "PASS"
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = Humanize.checkName(step.check),
                                style = MaterialTheme.typography.bodyMedium.copy(
                                    color = PgInk,
                                    fontWeight = if (ok) FontWeight.Normal else FontWeight.SemiBold,
                                ),
                                modifier = Modifier.weight(1f),
                            )
                            StatusPill(
                                text = if (ok) "PASS" else step.reasonCode,
                                tone = if (ok) BadgeTone.GREEN else BadgeTone.RED,
                            )
                        }
                    }
                }
            }

            // Export / Copy Evidence JSON
            if (!evidenceJson.isNullOrBlank()) {
                HorizontalDivider(color = PgBorder)
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    OutlinedButton(
                        onClick = {
                            copyToClipboard(context, "PayGuard Evidence", evidenceJson)
                            onToast("Copied evidence.json to clipboard")
                        },
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Icon(Icons.Rounded.ContentCopy, null, Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Copy JSON")
                    }
                    OutlinedButton(
                        onClick = {
                            shareText(context, "PayGuard Evidence ${tx.txId}", evidenceJson)
                        },
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Icon(Icons.Rounded.Share, null, Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Share bundle")
                    }
                }
            }
        }
    }
}

@Composable
private fun MetaPair(label: String, value: String) {
    Column {
        Text(label, style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted))
        Text(
            value,
            style = MaterialTheme.typography.bodyMedium.copy(
                color = PgInk,
                fontWeight = FontWeight.SemiBold,
                fontFeatureSettings = "tnum",
            ),
        )
    }
}

fun copyToClipboard(context: Context, label: String, text: String) {
    val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager ?: return
    cm.setPrimaryClip(ClipData.newPlainText(label, text))
}

fun shareText(context: Context, title: String, text: String) {
    val send = Intent(Intent.ACTION_SEND).apply {
        type = "application/json"
        putExtra(Intent.EXTRA_SUBJECT, title)
        putExtra(Intent.EXTRA_TEXT, text)
    }
    context.startActivity(Intent.createChooser(send, title))
}
