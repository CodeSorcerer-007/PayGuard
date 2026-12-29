package com.payguard.android.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.payguard.android.model.DeviceStatus
import com.payguard.android.ui.theme.OledTextStyle
import com.payguard.android.ui.theme.PgAccent
import com.payguard.android.ui.theme.PgDanger
import com.payguard.android.ui.theme.PgHwBody
import com.payguard.android.ui.theme.PgHwBorder
import com.payguard.android.ui.theme.PgHwTop
import com.payguard.android.ui.theme.PgOledBg
import com.payguard.android.ui.theme.PgOledFg
import com.payguard.android.ui.theme.PgOledMuted
import com.payguard.android.ui.theme.PgVerified
import com.payguard.android.ui.theme.PgWarn

/**
 * Matte Anodized Obsidian PayGuard Hardware Key with live SSD1306 OLED screen mirror
 * and tactile 3-page review controls (gated Approve button requiring all pages viewed).
 */
@Composable
fun HardwareKeyCard(
    device: DeviceStatus,
    demoControlsEnabled: Boolean,
    onDetailsClick: () -> Unit,
    onRejectClick: () -> Unit,
    onApproveClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val haptics = LocalHapticFeedback.current
    val pending = device.pending
    val currentPageIdx = pending?.let { (it.pagesViewed - 1).coerceIn(0, (it.pages.size - 1).coerceAtLeast(0)) } ?: 0
    val allPagesViewed = pending != null && pending.pagesViewed >= pending.pages.size

    val ledColor = when {
        device.stopped || device.keyMismatch || !device.displayVerified -> PgDanger
        !device.online -> PgOledMuted
        pending != null -> PgWarn
        else -> PgVerified
    }
    val keyLabel = if (device.mode == "serial") "ESP32 PayGuard Key" else "Practice Key"

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(24.dp),
        border = BorderStroke(1.dp, PgHwBorder),
        shadowElevation = 8.dp,
        color = PgHwBody,
    ) {
        Column(
            modifier = Modifier
                .background(Brush.verticalGradient(listOf(PgHwTop, PgHwBody)))
                .padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            // Header with glowing status LED
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Box(
                        modifier = Modifier
                            .size(8.dp)
                            .clip(CircleShape)
                            .background(ledColor),
                    )
                    Text(
                        text = keyLabel,
                        style = MaterialTheme.typography.titleMedium.copy(
                            color = PgOledFg,
                            fontSize = 14.sp,
                        ),
                    )
                }
                Text(
                    text = if (pending != null) {
                        "Page ${pending.pagesViewed} of ${pending.pages.size}"
                    } else {
                        device.state.uppercase()
                    },
                    style = MaterialTheme.typography.labelMedium.copy(color = PgOledMuted),
                )
            }

            // OLED Screen (SSD1306 128x64 aesthetic)
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(14.dp),
                color = PgOledBg,
                border = BorderStroke(1.dp, Color(0xFF262629)),
            ) {
                Column(
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 18.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    val lines = when {
                        !device.online -> listOf(
                            "OFFLINE",
                            "USB link disconnected",
                            "No silent fallback.",
                            "Reconnect enrolled Key.",
                        )
                        device.keyMismatch -> listOf(
                            "KEY MISMATCH",
                            "Unexpected Board B key",
                            "OBS: ${device.observedFingerprint?.take(12) ?: "-"}",
                            "EXP: ${device.enrolledFingerprint?.take(12) ?: "-"}",
                        )
                        !device.displayVerified -> listOf(
                            "DISPLAY FAULT",
                            "OLED self-test failed",
                            "Signing locked safely.",
                            "Check wiring / I2C.",
                        )
                        device.stopped -> listOf(
                            "EMERGENCY STOP",
                            "All grants revoked.",
                            "Hold Details 2s after",
                            "resume to unlock.",
                        )
                        pending != null -> pending.pages.getOrElse(currentPageIdx) { emptyList() }
                        else -> listOf(
                            "PAYGUARD KEY READY",
                            "FP: ${device.enrolledFingerprint?.take(12) ?: "—"}",
                            "FW: ${device.firmwareVersion}",
                            "Waiting for approval...",
                        )
                    }
                    lines.forEachIndexed { idx, line ->
                        Text(
                            text = line,
                            style = OledTextStyle.copy(
                                fontWeight = if (idx == 0) FontWeight.Bold else FontWeight.Medium,
                                color = if (idx == 0) PgOledFg else PgOledFg.copy(alpha = 0.88f),
                                fontSize = if (idx == 0) 13.sp else 12.5.sp,
                            ),
                        )
                    }
                }
            }

            // 3-segment OLED review indicator
            if (pending != null) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    repeat(pending.pages.size) { idx ->
                        val active = idx < pending.pagesViewed
                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .height(3.dp)
                                .clip(RoundedCornerShape(999.dp))
                                .background(if (active) PgAccent else Color(0xFF3A3A3C)),
                        )
                    }
                }
            }

            // Physical button controls (enabled for simulator demo; physical ESP32 prompt for serial mode)
            if (pending != null && demoControlsEnabled && device.mode == "simulator") {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    OutlinedButton(
                        onClick = {
                            haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                            onDetailsClick()
                        },
                        shape = RoundedCornerShape(999.dp),
                        border = BorderStroke(1.dp, Color(0xFF48484A)),
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = PgOledFg),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text(
                            text = if (allPagesViewed) "Next" else "Next (${pending.pagesViewed}/${pending.pages.size})",
                            maxLines = 1,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }

                    OutlinedButton(
                        onClick = {
                            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                            onRejectClick()
                        },
                        shape = RoundedCornerShape(999.dp),
                        border = BorderStroke(1.dp, Color(0xFF48484A)),
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = PgOledFg),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
                    ) {
                        Text("Decline", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                    }

                    Button(
                        onClick = {
                            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                            onApproveClick()
                        },
                        enabled = allPagesViewed && device.online && !device.keyMismatch && device.displayVerified,
                        shape = RoundedCornerShape(999.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = PgVerified,
                            contentColor = Color.White,
                            disabledContainerColor = Color(0xFF2C2C2E),
                            disabledContentColor = Color(0xFF6E6E73),
                        ),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
                        modifier = Modifier.weight(1.1f),
                    ) {
                        Text(
                            text = if (allPagesViewed) "Approve" else "Read all",
                            maxLines = 1,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            } else if (pending != null && device.mode == "serial") {
                Spacer(Modifier.height(2.dp))
                Text(
                    text = "Press Details on your physical ESP32 Key to read all 3 pages, then press Approve.",
                    style = MaterialTheme.typography.bodySmall.copy(color = PgOledMuted),
                )
            }
        }
    }
}
