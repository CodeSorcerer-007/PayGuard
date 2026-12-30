package com.payguard.android.ui.components

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.LockClock
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.payguard.android.crypto.CanonicalJson
import com.payguard.android.ui.theme.PgAccent
import com.payguard.android.ui.theme.PgAccentSoft
import com.payguard.android.ui.theme.PgBorder
import com.payguard.android.ui.theme.PgBorderStrong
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
import com.payguard.android.ui.theme.PgWarn
import com.payguard.android.ui.theme.PgWarnBorder
import com.payguard.android.ui.theme.PgWarnSoft
import com.payguard.android.ui.theme.PgWarnText

enum class PayGuardTab(val label: String) {
    HOME("Home"),
    ACTIVITY("Activity"),
    SECURITY("Security"),
    SAFETY_LAB("Lab"),
}

enum class BadgeTone { NEUTRAL, BLUE, GREEN, RED, AMBER }

/** Signature PayGuard rounded squircle shield + keyhole mark matching web/src/components/PayGuardBrand.tsx. */
@Composable
fun PayGuardMark(
    tone: BadgeTone = BadgeTone.BLUE,
    size: Dp = 30.dp,
    modifier: Modifier = Modifier,
) {
    val bg = when (tone) {
        BadgeTone.RED -> PgDanger
        BadgeTone.AMBER -> PgWarn
        BadgeTone.GREEN -> PgVerified
        else -> PgAccent
    }
    Box(
        modifier = modifier
            .size(size)
            .clip(RoundedCornerShape(size * 0.28f))
            .background(bg),
        contentAlignment = Alignment.Center,
    ) {
        Canvas(modifier = Modifier.size(size * 0.56f)) {
            val sx = this.size.width / 24f
            val sy = this.size.height / 24f
            val shield = Path().apply {
                moveTo(12f * sx, 2.8f * sy)
                lineTo(4.8f * sx, 5.9f * sy)
                lineTo(4.8f * sx, 11.1f * sy)
                cubicTo(4.8f * sx, 15.8f * sy, 7.8f * sx, 20.1f * sy, 12f * sx, 21.3f * sy)
                cubicTo(16.2f * sx, 20.1f * sy, 19.2f * sx, 15.8f * sy, 19.2f * sx, 11.1f * sy)
                lineTo(19.2f * sx, 5.9f * sy)
                close()
            }
            drawPath(
                path = shield,
                color = Color.White,
                style = Stroke(width = 2.1f * sx, join = StrokeJoin.Round),
            )
            drawCircle(
                color = Color.White,
                radius = 2.0f * sx,
                center = Offset(12f * sx, 10.7f * sy),
            )
            drawLine(
                color = Color.White,
                start = Offset(12f * sx, 12.7f * sy),
                end = Offset(12f * sx, 15.6f * sy),
                strokeWidth = 2.1f * sx,
                cap = StrokeCap.Round,
            )
        }
    }
}

@Composable
fun PgCard(
    modifier: Modifier = Modifier,
    borderColor: Color = PgBorder,
    containerColor: Color = PgSurface,
    padding: PaddingValues = PaddingValues(18.dp),
    content: @Composable () -> Unit,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp),
        color = containerColor,
        border = BorderStroke(1.dp, borderColor),
        shadowElevation = 1.dp,
    ) {
        Box(modifier = Modifier.padding(padding)) {
            content()
        }
    }
}

@Composable
fun StatusPill(
    text: String,
    tone: BadgeTone = BadgeTone.NEUTRAL,
    modifier: Modifier = Modifier,
) {
    val (bg, fg, border) = when (tone) {
        BadgeTone.GREEN -> Triple(PgVerifiedSoft, PgVerifiedText, PgVerifiedBorder)
        BadgeTone.RED -> Triple(PgDangerSoft, PgDangerText, PgDangerBorder)
        BadgeTone.AMBER -> Triple(PgWarnSoft, PgWarnText, PgWarnBorder)
        BadgeTone.BLUE -> Triple(PgAccentSoft, PgAccent, PgAccent.copy(alpha = 0.25f))
        BadgeTone.NEUTRAL -> Triple(PgSurfaceSubtle, PgInkSecondary, PgBorder)
    }
    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(999.dp),
        color = bg,
        border = BorderStroke(1.dp, border),
    ) {
        Text(
            text = text,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
            style = MaterialTheme.typography.labelMedium.copy(
                color = fg,
                fontWeight = FontWeight.SemiBold,
                fontSize = 11.5.sp,
            ),
            maxLines = 1,
        )
    }
}

@Composable
fun PayGuardTopBar(
    balancePaise: Long,
    lastDeltaPaise: Long?,
    stopped: Boolean,
    isSandbox: Boolean,
    connectedHostLabel: String,
    onBrandClick: () -> Unit,
    onOpenConnection: () -> Unit,
    onEmergencyStop: () -> Unit,
) {
    val haptics = LocalHapticFeedback.current
    Surface(
        modifier = Modifier.fillMaxWidth(),
        color = if (stopped) Color(0xF5FFF5F5) else Color(0xECFFFFFF),
        border = BorderStroke(0.5.dp, PgBorder),
    ) {
        Column(modifier = Modifier.statusBarsPadding()) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(
                    modifier = Modifier
                        .clip(RoundedCornerShape(10.dp))
                        .clickable(onClick = onBrandClick)
                        .padding(end = 6.dp, top = 2.dp, bottom = 2.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    PayGuardMark(tone = if (stopped) BadgeTone.RED else BadgeTone.BLUE, size = 30.dp)
                    Column {
                        Text(
                            text = "PayGuard",
                            style = MaterialTheme.typography.titleMedium.copy(
                                fontWeight = FontWeight.Bold,
                                fontSize = 16.sp,
                                letterSpacing = (-0.4).sp,
                            ),
                        )
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                            modifier = Modifier.clickable(onClick = onOpenConnection),
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(6.dp)
                                    .clip(CircleShape)
                                    .background(if (isSandbox) PgWarn else PgVerified)
                            )
                            Text(
                                text = connectedHostLabel,
                                style = MaterialTheme.typography.labelSmall.copy(
                                    color = PgInkMuted,
                                    fontWeight = FontWeight.Medium,
                                ),
                            )
                        }
                    }
                }

                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Column(horizontalAlignment = Alignment.End) {
                        Text(
                            text = CanonicalJson.formatInrPaise(balancePaise, trimZeroPaise = true),
                            style = MaterialTheme.typography.titleMedium.copy(
                                fontWeight = FontWeight.Bold,
                                fontFeatureSettings = "tnum",
                                fontSize = 14.5.sp,
                            ),
                        )
                        AnimatedVisibility(visible = lastDeltaPaise != null && lastDeltaPaise != 0L, enter = fadeIn(), exit = fadeOut()) {
                            val d = lastDeltaPaise ?: 0L
                            Text(
                                text = "${if (d > 0) "+" else ""}${CanonicalJson.formatInrPaise(d, trimZeroPaise = true)}",
                                style = MaterialTheme.typography.labelSmall.copy(
                                    color = if (d < 0) PgDangerText else PgVerifiedText,
                                    fontFeatureSettings = "tnum",
                                ),
                            )
                        }
                    }

                    Button(
                        onClick = {
                            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                            onEmergencyStop()
                        },
                        shape = RoundedCornerShape(999.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = PgDanger,
                            contentColor = Color.White,
                        ),
                        contentPadding = PaddingValues(horizontal = 13.dp, vertical = 7.dp),
                        modifier = Modifier.height(34.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.Stop,
                            contentDescription = "Emergency Stop",
                            modifier = Modifier.size(14.dp),
                        )
                        Spacer(Modifier.width(4.dp))
                        Text(
                            text = if (stopped) "Stopped" else "Stop",
                            style = MaterialTheme.typography.labelLarge.copy(fontSize = 12.5.sp),
                        )
                    }
                }
            }
        }
    }
}

@Composable
fun StoppedBanner(
    recoveryPending: Boolean,
    isSandbox: Boolean,
    onResumeClick: () -> Unit,
    onRecoverHoldClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    PgCard(
        modifier = modifier,
        borderColor = PgDangerBorder,
        containerColor = PgDangerSoft,
        padding = PaddingValues(16.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(
                text = "All spending is paused.",
                style = MaterialTheme.typography.titleMedium.copy(
                    color = PgInk,
                    fontWeight = FontWeight.Bold,
                ),
            )
            Text(
                text = if (recoveryPending) {
                    "Step 1 complete. Confirm recovery by holding Details for 2 seconds on your enrolled Key."
                } else {
                    "Previous approvals were cancelled and cannot restart on their own."
                },
                style = MaterialTheme.typography.bodyMedium.copy(color = PgInkSecondary),
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (!recoveryPending) {
                    Button(
                        onClick = onResumeClick,
                        shape = RoundedCornerShape(999.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = PgAccent),
                        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
                    ) {
                        Text("Resume spending", style = MaterialTheme.typography.labelLarge)
                    }
                } else if (isSandbox) {
                    Button(
                        onClick = onRecoverHoldClick,
                        shape = RoundedCornerShape(999.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = PgVerified),
                        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
                    ) {
                        Text("Hold Details (2s)", style = MaterialTheme.typography.labelLarge)
                    }
                } else {
                    StatusPill("Waiting for Key hold (2s)", BadgeTone.AMBER)
                }
            }
        }
    }
}

@Composable
fun StepProgressBar(
    currentStep: Int, // 1..4
    modifier: Modifier = Modifier,
) {
    val steps = listOf(1 to "Ask", 2 to "Approve", 3 to "Tickets", 4 to "Result")
    Row(
        modifier = modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        steps.forEachIndexed { idx, (num, label) ->
            val done = num < currentStep
            val active = num == currentStep
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(5.dp),
            ) {
                Box(
                    modifier = Modifier
                        .size(20.dp)
                        .clip(CircleShape)
                        .background(
                            when {
                                done -> PgVerified
                                active -> PgAccent
                                else -> PgSurfaceSubtle
                            }
                        ),
                    contentAlignment = Alignment.Center,
                ) {
                    if (done) {
                        Icon(
                            imageVector = Icons.Rounded.Check,
                            contentDescription = null,
                            tint = Color.White,
                            modifier = Modifier.size(13.dp),
                        )
                    } else {
                        Text(
                            text = num.toString(),
                            style = MaterialTheme.typography.labelSmall.copy(
                                color = if (active) Color.White else PgInkMuted,
                                fontWeight = FontWeight.Bold,
                            ),
                        )
                    }
                }
                Text(
                    text = label,
                    style = MaterialTheme.typography.labelMedium.copy(
                        color = if (active) PgInk else PgInkMuted,
                        fontWeight = if (active) FontWeight.SemiBold else FontWeight.Medium,
                    ),
                )
            }
            if (idx < steps.lastIndex) {
                Box(
                    modifier = Modifier
                        .padding(horizontal = 8.dp)
                        .width(14.dp)
                        .height(1.dp)
                        .background(PgBorderStrong),
                )
            }
        }
    }
}

@Composable
fun PayGuardBottomBar(
    selected: PayGuardTab,
    onSelect: (PayGuardTab) -> Unit,
    modifier: Modifier = Modifier,
) {
    Surface(
        modifier = modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 10.dp),
        shape = RoundedCornerShape(999.dp),
        color = PgSurfaceSubtle,
        border = BorderStroke(1.dp, PgBorder),
        shadowElevation = 4.dp,
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(4.dp),
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            PayGuardTab.entries.forEach { tab ->
                val isSelected = tab == selected
                val icon = when (tab) {
                    PayGuardTab.HOME -> Icons.Rounded.Home
                    PayGuardTab.ACTIVITY -> Icons.Rounded.History
                    PayGuardTab.SECURITY -> Icons.Rounded.LockClock
                    PayGuardTab.SAFETY_LAB -> Icons.Rounded.Shield
                }
                Surface(
                    modifier = Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(999.dp))
                        .clickable { onSelect(tab) },
                    shape = RoundedCornerShape(999.dp),
                    color = if (isSelected) PgSurface else Color.Transparent,
                    shadowElevation = if (isSelected) 1.dp else 0.dp,
                ) {
                    Row(
                        modifier = Modifier.padding(vertical = 10.dp, horizontal = 4.dp),
                        horizontalArrangement = Arrangement.Center,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(
                            imageVector = icon,
                            contentDescription = tab.label,
                            tint = if (isSelected) PgInk else PgInkSecondary,
                            modifier = Modifier.size(15.dp),
                        )
                        Spacer(Modifier.width(3.dp))
                        Text(
                            text = tab.label,
                            style = MaterialTheme.typography.labelLarge.copy(
                                color = if (isSelected) PgInk else PgInkSecondary,
                                fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Medium,
                                fontSize = 11.5.sp,
                            ),
                            maxLines = 1,
                            softWrap = false,
                        )
                    }
                }
            }
        }
    }
}
