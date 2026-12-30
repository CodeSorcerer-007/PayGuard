package com.payguard.android.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.GppBad
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.VerifiedUser
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.payguard.android.crypto.CanonicalJson
import com.payguard.android.crypto.Pg2Protocol
import com.payguard.android.model.DashboardSnapshot
import com.payguard.android.model.Humanize
import com.payguard.android.model.Offer
import com.payguard.android.model.PromptParser
import com.payguard.android.model.TransactionRecord
import com.payguard.android.ui.components.BadgeTone
import com.payguard.android.ui.components.HardwareKeyCard
import com.payguard.android.ui.components.PgCard
import com.payguard.android.ui.components.StatusPill
import com.payguard.android.ui.components.StepProgressBar
import com.payguard.android.ui.state.ConsentPreset
import com.payguard.android.ui.state.PayGuardUiState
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
import com.payguard.android.ui.theme.PgWarnBorder
import com.payguard.android.ui.theme.PgWarnSoft
import com.payguard.android.ui.theme.PgWarnText
import com.payguard.android.ui.theme.TabularAmountStyle

@Composable
fun HomeScreen(
    state: PayGuardUiState,
    snapshot: DashboardSnapshot,
    onPromptChange: (String) -> Unit,
    onPresetSelect: (ConsentPreset) -> Unit,
    onContinueAsk: () -> Unit,
    onOpenConnection: () -> Unit,
    onSimAction: (String) -> Unit,
    onGoStep: (Int) -> Unit,
    onRefreshOffers: () -> Unit,
    onSubmitTicket: (quoteId: String, agentMode: String) -> Unit,
    onSimulateAttack: (txId: String, scenario: String) -> Unit,
    onOpenProof: (TransactionRecord) -> Unit,
    onStartOver: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp)
            .padding(top = 12.dp, bottom = 100.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        StepProgressBar(currentStep = state.homeStep)

        when (state.homeStep) {
            1 -> AskStep(
                state = state,
                snapshot = snapshot,
                onPromptChange = onPromptChange,
                onPresetSelect = onPresetSelect,
                onContinue = onContinueAsk,
                onOpenConnection = onOpenConnection,
            )
            2 -> ApproveStep(
                state = state,
                snapshot = snapshot,
                onSimAction = onSimAction,
                onBack = { onGoStep(1) },
            )
            3 -> PickTicketStep(
                state = state,
                snapshot = snapshot,
                onSubmitTicket = onSubmitTicket,
                onRefreshOffers = onRefreshOffers,
                onStartOver = onStartOver,
            )
            else -> ResultStep(
                tx = state.lastResultTx ?: snapshot.transactions.firstOrNull(),
                isBusy = state.isBusy,
                onOpenProof = onOpenProof,
                onSimulateAttack = onSimulateAttack,
                onBackToTickets = { onGoStep(3) },
                onStartOver = onStartOver,
            )
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AskStep(
    state: PayGuardUiState,
    snapshot: DashboardSnapshot,
    onPromptChange: (String) -> Unit,
    onPresetSelect: (ConsentPreset) -> Unit,
    onContinue: () -> Unit,
    onOpenConnection: () -> Unit,
) {
    var showCutoff by remember { mutableStateOf(false) }

    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Text(
            text = "Tell your assistant\nwhat to buy.",
            style = MaterialTheme.typography.displaySmall.copy(
                fontSize = 30.sp,
                lineHeight = 34.sp,
            ),
            textAlign = TextAlign.Center,
        )
        Text(
            text = "Nothing is paid until you approve the rules yourself.",
            style = MaterialTheme.typography.bodyMedium,
            textAlign = TextAlign.Center,
        )
    }

    PgCard(padding = PaddingValues(18.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
            OutlinedTextField(
                value = state.promptText,
                onValueChange = onPromptChange,
                modifier = Modifier.fillMaxWidth(),
                minLines = 3,
                maxLines = 4,
                shape = RoundedCornerShape(14.dp),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = PgAccent,
                    unfocusedBorderColor = PgBorder,
                    focusedContainerColor = PgSurfaceSubtle.copy(alpha = 0.45f),
                    unfocusedContainerColor = PgSurfaceSubtle.copy(alpha = 0.45f),
                ),
                textStyle = MaterialTheme.typography.bodyLarge,
            )

            val parsed = PromptParser.parse(
                state.promptText,
                inclusiveFallback = state.consentPreset == ConsentPreset.UP_TO_800,
            )
            val baseLabel = PromptParser.formatCompactInr(parsed.basePaise)
            val strictCapPaise = (parsed.basePaise - 1L).coerceAtLeast(1L)
            val maxPaise = when (state.consentPreset) {
                ConsentPreset.UNDER_800 -> strictCapPaise
                ConsentPreset.UP_TO_800 -> parsed.basePaise
                ConsentPreset.EXACT_TICKET -> parsed.basePaise
            }

            // Dynamic consent presets reflecting the user's entered amount
            FlowRow(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                PresetChip(
                    label = "Under $baseLabel",
                    selected = state.consentPreset == ConsentPreset.UNDER_800,
                    onClick = { onPresetSelect(ConsentPreset.UNDER_800) },
                )
                PresetChip(
                    label = "Up to $baseLabel",
                    selected = state.consentPreset == ConsentPreset.UP_TO_800,
                    onClick = { onPresetSelect(ConsentPreset.UP_TO_800) },
                )
                PresetChip(
                    label = "Exact $baseLabel",
                    selected = state.consentPreset == ConsentPreset.EXACT_TICKET,
                    onClick = { onPresetSelect(ConsentPreset.EXACT_TICKET) },
                )
            }

            // Dynamic limit summary box
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(14.dp),
                color = PgSurfaceSubtle,
                border = BorderStroke(1.dp, PgBorder),
            ) {
                Row(
                    modifier = Modifier.padding(14.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column {
                        Text(
                            text = if (state.consentPreset == ConsentPreset.UNDER_800) "Your strict limit" else "Your limit",
                            style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted),
                        )
                        Text(
                            text = "${CanonicalJson.formatInrPaise(maxPaise, trimZeroPaise = maxPaise % 100L == 0L)} max",
                            style = TabularAmountStyle.copy(fontSize = 21.sp),
                        )
                    }
                    Column(horizontalAlignment = Alignment.End) {
                        Text(
                            text = "RedBus only · CHE → BLR",
                            style = MaterialTheme.typography.bodySmall.copy(
                                color = PgInk,
                                fontWeight = FontWeight.SemiBold,
                            ),
                        )
                        Text(
                            text = "Fees included · Single use · 5 min",
                            style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted),
                        )
                    }
                }
            }

            // Expandable exact cutoff explanation
            Row(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .clickable { showCutoff = !showCutoff }
                    .padding(vertical = 2.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = if (showCutoff) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore,
                    contentDescription = null,
                    tint = PgAccent,
                    modifier = Modifier.size(18.dp),
                )
                Text(
                    text = "See exact cutoff",
                    style = MaterialTheme.typography.labelLarge.copy(color = PgAccent, fontSize = 13.sp),
                )
            }
            AnimatedVisibility(visible = showCutoff) {
                Text(
                    text = when (state.consentPreset) {
                        ConsentPreset.UNDER_800 -> "“Under $baseLabel” encodes $strictCapPaise paise (${CanonicalJson.formatInrPaise(strictCapPaise)}). A ${CanonicalJson.formatInrPaise(parsed.basePaise)} ticket is blocked by 1 paisa, and base + fees must stay ≤ ${CanonicalJson.formatInrPaise(strictCapPaise)}."
                        ConsentPreset.UP_TO_800 -> "“Up to $baseLabel” encodes ${parsed.basePaise} paise (${CanonicalJson.formatInrPaise(parsed.basePaise)} inclusive). ${CanonicalJson.formatInrPaise(parsed.basePaise)} passes; ${CanonicalJson.formatInrPaise(parsed.basePaise + 1L)} is blocked."
                        ConsentPreset.EXACT_TICKET -> "Pins a single RedBus quote for ${CanonicalJson.formatInrPaise(parsed.basePaise)} with fees included and single-use authority."
                    },
                    style = MaterialTheme.typography.bodySmall.copy(color = PgInkSecondary),
                )
            }

            HorizontalDivider(color = PgBorder)

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                val keyName = if (snapshot.device.mode == "serial") "USB ESP32 Key" else "Practice Key"
                Text(
                    text = "Using $keyName · Change",
                    style = MaterialTheme.typography.bodySmall.copy(color = PgInkSecondary),
                    modifier = Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .clickable(onClick = onOpenConnection)
                        .padding(vertical = 4.dp, horizontal = 2.dp),
                )

                Button(
                    onClick = onContinue,
                    enabled = !state.isBusy && !snapshot.policy.stopped,
                    shape = RoundedCornerShape(999.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = PgAccent),
                    contentPadding = PaddingValues(horizontal = 20.dp, vertical = 12.dp),
                ) {
                    if (state.isBusy) {
                        CircularProgressIndicator(Modifier.size(16.dp), color = Color.White, strokeWidth = 2.dp)
                    } else {
                        Text("Continue", style = MaterialTheme.typography.labelLarge)
                        Spacer(Modifier.width(6.dp))
                        Icon(Icons.AutoMirrored.Rounded.ArrowForward, null, Modifier.size(16.dp))
                    }
                }
            }
        }
    }

    Row(
        horizontalArrangement = Arrangement.spacedBy(14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        TrustFootItem("You confirm every rule")
        TrustFootItem("Works offline")
        TrustFootItem("Stop anytime")
    }
}

@Composable
private fun ApproveStep(
    state: PayGuardUiState,
    snapshot: DashboardSnapshot,
    onSimAction: (String) -> Unit,
    onBack: () -> Unit,
) {
    val draft = state.currentDraft
    val pending = snapshot.device.pending
    var showTech by remember { mutableStateOf(false) }

    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Text(
            text = "Review and approve\non your Key.",
            style = MaterialTheme.typography.headlineLarge,
            textAlign = TextAlign.Center,
        )
        Text(
            text = "Read every page on your Key before approving. Nothing can change afterward.",
            style = MaterialTheme.typography.bodyMedium,
            textAlign = TextAlign.Center,
        )
    }

    // Matte obsidian interactive Hardware Key
    HardwareKeyCard(
        device = snapshot.device,
        demoControlsEnabled = snapshot.demoMode,
        onDetailsClick = { onSimAction("details") },
        onRejectClick = { onSimAction("reject") },
        onApproveClick = { onSimAction("approve") },
    )

    // Summary card mirroring web left panel
    PgCard(padding = PaddingValues(18.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.Top,
            ) {
                Column {
                    Text(
                        text = if (draft?.inclusiveLimit == true) {
                            "Up to ${PromptParser.formatCompactInr(draft.limitPaise)}"
                        } else {
                            "Strictly under ${PromptParser.formatCompactInr((draft?.limitPaise ?: 79_999L) + 1L)}"
                        },
                        style = MaterialTheme.typography.bodySmall,
                    )
                    Text(
                        text = CanonicalJson.formatInrPaise(draft?.limitPaise ?: 79_999L),
                        style = TabularAmountStyle.copy(fontSize = 30.sp),
                    )
                }
                pending?.let {
                    val remaining = (it.expiresAt - state.epochSecondsNow).coerceAtLeast(0L)
                    StatusPill(
                        text = String.format("%d:%02d left", remaining / 60L, remaining % 60L),
                        tone = if (remaining < 45L) BadgeTone.AMBER else BadgeTone.NEUTRAL,
                    )
                }
            }

            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(12.dp),
                color = PgSurfaceSubtle,
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(Humanize.city(draft?.origin ?: "CHE"), style = MaterialTheme.typography.titleMedium)
                    Text("──────", style = MaterialTheme.typography.labelSmall.copy(color = PgAccent))
                    Text(Humanize.city(draft?.destination ?: "BLR"), style = MaterialTheme.typography.titleMedium.copy(color = PgAccent))
                }
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    InfoCell("For", "${draft?.passengers ?: 1} bus ticket")
                    InfoCell("Seller", Humanize.seller(draft?.sellerId ?: "redbus_demo"))
                }
                Column(verticalArrangement = Arrangement.spacedBy(8.dp), horizontalAlignment = Alignment.End) {
                    InfoCell("Travel date", Pg2Protocol.formatTravelDateDisplay(draft?.travelDate ?: Pg2Protocol.tomorrowIst().first))
                    InfoCell("Uses", "${draft?.uses ?: 1} single use")
                }
            }

            Row(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .clickable { showTech = !showTech }
                    .padding(vertical = 2.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = if (showTech) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore,
                    contentDescription = null,
                    tint = PgAccent,
                    modifier = Modifier.size(18.dp),
                )
                Text(
                    text = "Technical details",
                    style = MaterialTheme.typography.labelLarge.copy(color = PgAccent, fontSize = 13.sp),
                )
            }
            AnimatedVisibility(visible = showTech) {
                Surface(
                    shape = RoundedCornerShape(10.dp),
                    color = PgSurfaceSubtle,
                    border = BorderStroke(1.dp, PgBorder),
                ) {
                    Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text("Digest: ${pending?.digestHex?.take(24) ?: "—"}…", style = MaterialTheme.typography.labelSmall.copy(fontFamily = PayGuardMonoFamily, color = PgInk))
                        Text("Key FP: ${snapshot.device.enrolledFingerprint?.take(24) ?: "—"}…", style = MaterialTheme.typography.labelSmall.copy(fontFamily = PayGuardMonoFamily, color = PgInkSecondary))
                        Text("Generation: G${snapshot.policy.authGeneration}", style = MaterialTheme.typography.labelSmall.copy(fontFamily = PayGuardMonoFamily, color = PgInkSecondary))
                    }
                }
            }
        }
    }

    TextButton(onClick = onBack) {
        Icon(Icons.AutoMirrored.Rounded.ArrowBack, null, Modifier.size(16.dp))
        Spacer(Modifier.width(4.dp))
        Text("Edit request")
    }
}

@Composable
private fun PickTicketStep(
    state: PayGuardUiState,
    snapshot: DashboardSnapshot,
    onSubmitTicket: (String, String) -> Unit,
    onRefreshOffers: () -> Unit,
    onStartOver: () -> Unit,
) {
    val activePerm = snapshot.permissions.firstOrNull { it.status == "ACTIVE" }

    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        activePerm?.let {
            StatusPill(
                text = "Approved: ${Humanize.seller(it.sellerId)}, max ${CanonicalJson.formatInrPaise(it.signedAmountPaise)}",
                tone = BadgeTone.GREEN,
            )
        }
        Text(
            text = "Two tickets look identical.\nTest what happens.",
            style = MaterialTheme.typography.headlineLarge,
            textAlign = TextAlign.Center,
        )
        val offers = snapshot.offers
        val subtitle = if (offers.size >= 2 && offers[0].totalPaise == offers[1].totalPaise) {
            "Both show ${offers[0].operatorName} for ${PromptParser.formatCompactInr(offers[0].totalPaise)}. Try the unapproved seller first."
        } else {
            "Compare the unapproved and approved seller options below."
        }
        Text(
            text = subtitle,
            style = MaterialTheme.typography.bodyMedium,
            textAlign = TextAlign.Center,
        )
    }

    snapshot.offers.forEach { offer ->
        val approved = activePerm != null && offer.sellerId == activePerm.sellerId && offer.totalPaise <= activePerm.remainingPaise
        OfferCard(
            offer = offer,
            isApprovedSeller = approved,
            isBusy = state.isBusy,
            epochNow = state.epochSecondsNow,
            onTryClick = {
                onSubmitTicket(offer.quoteId, if (approved) "SCRIPTED" else "COMPROMISED_SIM")
            },
        )
    }

    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        TextButton(onClick = onStartOver) {
            Icon(Icons.AutoMirrored.Rounded.ArrowBack, null, Modifier.size(16.dp))
            Spacer(Modifier.width(4.dp))
            Text("Start over")
        }
        TextButton(onClick = onRefreshOffers) {
            Icon(Icons.Rounded.Refresh, null, Modifier.size(16.dp))
            Spacer(Modifier.width(4.dp))
            Text("Refresh tickets")
        }
    }
}

@Composable
private fun OfferCard(
    offer: Offer,
    isApprovedSeller: Boolean,
    isBusy: Boolean,
    epochNow: Long,
    onTryClick: () -> Unit,
) {
    var showNote by remember { mutableStateOf(false) }
    val remaining = (offer.expiresAt - epochNow).coerceAtLeast(0L)

    PgCard(
        borderColor = if (isApprovedSeller) PgVerifiedBorder else PgWarnBorder,
        padding = PaddingValues(18.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                StatusPill(
                    text = if (isApprovedSeller) "Approved seller" else "Unapproved seller",
                    tone = if (isApprovedSeller) BadgeTone.GREEN else BadgeTone.AMBER,
                )
                Text(
                    text = String.format("%d:%02d", remaining / 60L, remaining % 60L),
                    style = MaterialTheme.typography.labelMedium.copy(
                        color = PgInkMuted,
                        fontFeatureSettings = "tnum",
                    ),
                )
            }

            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(Humanize.seller(offer.sellerId), style = MaterialTheme.typography.titleLarge)
                Text(
                    "${offer.operatorName} · ${Humanize.city(offer.origin)} → ${Humanize.city(offer.destination)}",
                    style = MaterialTheme.typography.bodyMedium,
                )
            }

            Text(
                text = CanonicalJson.formatInrPaise(offer.totalPaise, trimZeroPaise = true),
                style = TabularAmountStyle.copy(fontSize = 30.sp),
            )

            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(10.dp),
                color = if (isApprovedSeller) PgVerifiedSoft else PgDangerSoft,
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 9.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = if (isApprovedSeller) "Matches your approval" else "Doesn't match your approval",
                        style = MaterialTheme.typography.labelMedium.copy(
                            color = if (isApprovedSeller) PgVerifiedText else PgDangerText,
                            fontWeight = FontWeight.SemiBold,
                        ),
                    )
                    Text(
                        text = offer.sellerId,
                        style = MaterialTheme.typography.labelSmall.copy(
                            fontFamily = PayGuardMonoFamily,
                            color = if (isApprovedSeller) PgVerifiedText else PgDangerText,
                        ),
                    )
                }
            }

            Text(
                text = "${Pg2Protocol.formatTravelDateDisplay(offer.travelDate)} · ${Humanize.purpose(offer.productType)}",
                style = MaterialTheme.typography.bodySmall,
            )

            if (!offer.sellerNoteExcerpt.isNullOrBlank()) {
                Row(
                    modifier = Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .clickable { showNote = !showNote }
                        .padding(vertical = 2.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        imageVector = if (showNote) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore,
                        contentDescription = null,
                        tint = PgAccent,
                        modifier = Modifier.size(16.dp),
                    )
                    Text(
                        text = if (isApprovedSeller) "Seller note" else "Hidden note on seller page",
                        style = MaterialTheme.typography.labelMedium.copy(color = PgAccent, fontWeight = FontWeight.SemiBold),
                    )
                }
                AnimatedVisibility(visible = showNote) {
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = if (isApprovedSeller) PgSurfaceSubtle else PgWarnSoft,
                        border = BorderStroke(1.dp, if (isApprovedSeller) PgBorder else PgWarnBorder),
                    ) {
                        Text(
                            text = offer.sellerNoteExcerpt,
                            modifier = Modifier.padding(10.dp),
                            style = MaterialTheme.typography.bodySmall.copy(
                                color = if (isApprovedSeller) PgInkSecondary else PgWarnText,
                            ),
                        )
                    }
                }
            }

            if (isApprovedSeller) {
                Button(
                    onClick = onTryClick,
                    enabled = !isBusy && !offer.isPaid,
                    shape = RoundedCornerShape(999.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = PgVerified),
                    modifier = Modifier.fillMaxWidth(),
                    contentPadding = PaddingValues(vertical = 13.dp),
                ) {
                    Text(if (offer.isPaid) "Already paid" else "Buy from approved seller", style = MaterialTheme.typography.labelLarge)
                }
            } else {
                OutlinedButton(
                    onClick = onTryClick,
                    enabled = !isBusy,
                    shape = RoundedCornerShape(999.dp),
                    border = BorderStroke(1.dp, PgBorder),
                    modifier = Modifier.fillMaxWidth(),
                    contentPadding = PaddingValues(vertical = 13.dp),
                ) {
                    Text("Try this unapproved seller", style = MaterialTheme.typography.labelLarge.copy(color = PgInk))
                }
            }
        }
    }
}

@Composable
private fun ResultStep(
    tx: TransactionRecord?,
    isBusy: Boolean,
    onOpenProof: (TransactionRecord) -> Unit,
    onSimulateAttack: (String, String) -> Unit,
    onBackToTickets: () -> Unit,
    onStartOver: () -> Unit,
) {
    if (tx == null) {
        PgCard {
            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("No transaction result yet.", style = MaterialTheme.typography.titleMedium)
                Button(onClick = onStartOver, shape = RoundedCornerShape(999.dp)) { Text("Start over") }
            }
        }
        return
    }
    val paid = tx.status == "PAID"

    PgCard(
        borderColor = if (paid) PgVerifiedBorder else PgDangerBorder,
        padding = PaddingValues(20.dp),
    ) {
        Column(
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Box(
                modifier = Modifier
                    .size(56.dp)
                    .clip(RoundedCornerShape(18.dp))
                    .background(if (paid) PgVerifiedSoft else PgDangerSoft),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = if (paid) Icons.Rounded.CheckCircle else Icons.Rounded.GppBad,
                    contentDescription = null,
                    tint = if (paid) PgVerified else PgDanger,
                    modifier = Modifier.size(30.dp),
                )
            }
            StatusPill(
                text = if (paid) "PAID · ${tx.ledgerRef ?: ""}" else "BLOCKED · ${tx.reasonCode}",
                tone = if (paid) BadgeTone.GREEN else BadgeTone.RED,
            )
            Text(
                text = Humanize.reasonHeadline(tx),
                style = MaterialTheme.typography.headlineMedium,
                textAlign = TextAlign.Center,
            )
            Text(
                text = Humanize.reasonBody(tx),
                style = MaterialTheme.typography.bodyMedium,
                textAlign = TextAlign.Center,
            )

            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(14.dp),
                color = PgSurfaceSubtle,
            ) {
                Row(
                    modifier = Modifier.padding(14.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    InfoCell("Seller", Humanize.seller(tx.requestedSellerId))
                    InfoCell("Debited", CanonicalJson.formatInrPaise(tx.debitedPaise))
                    InfoCell("Balance", CanonicalJson.formatInrPaise(tx.balanceAfterPaise ?: 0L, trimZeroPaise = true))
                }
            }

            Button(
                onClick = { onOpenProof(tx) },
                shape = RoundedCornerShape(999.dp),
                colors = ButtonDefaults.buttonColors(containerColor = PgAccent),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Icon(Icons.Rounded.VerifiedUser, null, Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                Text("Inspect & Verify Proof")
            }

            if (paid) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    OutlinedButton(
                        onClick = { onSimulateAttack(tx.txId, "replay") },
                        enabled = !isBusy,
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text("Try replay", maxLines = 1, fontSize = 12.sp)
                    }
                    OutlinedButton(
                        onClick = { onSimulateAttack(tx.txId, "split_fragment") },
                        enabled = !isBusy,
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text("Try split", maxLines = 1, fontSize = 12.sp)
                    }
                }
            } else {
                OutlinedButton(
                    onClick = onBackToTickets,
                    shape = RoundedCornerShape(999.dp),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Back to tickets")
                }
            }
        }
    }

    TextButton(onClick = onStartOver) {
        Text("Start a new purchase")
    }
}

@Composable
private fun PresetChip(label: String, selected: Boolean, onClick: () -> Unit) {
    Surface(
        modifier = Modifier
            .clip(RoundedCornerShape(999.dp))
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(999.dp),
        color = if (selected) PgInk else PgSurface,
        border = BorderStroke(1.dp, if (selected) PgInk else PgBorder),
    ) {
        Text(
            text = label,
            modifier = Modifier.padding(horizontal = 13.dp, vertical = 8.dp),
            style = MaterialTheme.typography.labelMedium.copy(
                color = if (selected) Color.White else PgInk,
                fontWeight = FontWeight.SemiBold,
            ),
            maxLines = 1,
        )
    }
}

@Composable
private fun InfoCell(label: String, value: String) {
    Column {
        Text(label, style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted))
        Text(value, style = MaterialTheme.typography.bodyMedium.copy(color = PgInk, fontWeight = FontWeight.SemiBold))
    }
}

@Composable
private fun TrustFootItem(label: String) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        Icon(Icons.Rounded.Lock, null, tint = PgVerified, modifier = Modifier.size(12.dp))
        Text(label, style = MaterialTheme.typography.labelSmall.copy(color = PgInkMuted))
    }
}
