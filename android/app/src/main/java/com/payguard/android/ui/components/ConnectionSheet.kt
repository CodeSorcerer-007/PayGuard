package com.payguard.android.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.payguard.android.hardware.AttachedUsbBridge
import com.payguard.android.security.ConnectionMode
import com.payguard.android.security.SavedConnectionConfig
import com.payguard.android.ui.theme.PayGuardMonoFamily
import com.payguard.android.ui.theme.PgAccent
import com.payguard.android.ui.theme.PgBorder
import com.payguard.android.ui.theme.PgInk
import com.payguard.android.ui.theme.PgInkMuted
import com.payguard.android.ui.theme.PgSurface
import com.payguard.android.ui.theme.PgSurfaceSubtle

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ConnectionSheet(
    current: SavedConnectionConfig,
    usbDevices: List<AttachedUsbBridge>,
    onDismiss: () -> Unit,
    onSelectSandbox: () -> Unit,
    onConnectRemote: (baseUrl: String, bearerToken: String) -> Unit,
    onRefreshUsb: () -> Unit,
) {
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    var urlInput by remember(current.baseUrl) { mutableStateOf(current.baseUrl) }
    var tokenInput by remember(current.bearerToken) { mutableStateOf(current.bearerToken) }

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
            Text("PayGuard Connection", style = MaterialTheme.typography.titleLarge)
            Text(
                "Run standalone on-device with real Ed25519 keys, or connect to a live Raspberry Pi 5 / desktop PayGuard host.",
                style = MaterialTheme.typography.bodyMedium,
            )

            // Mode selector cards
            PgCard(
                borderColor = if (current.mode == ConnectionMode.SANDBOX) PgAccent else PgBorder,
                containerColor = if (current.mode == ConnectionMode.SANDBOX) PgSurface else PgSurfaceSubtle,
                padding = PaddingValues(14.dp),
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("On-Device Sandbox", style = MaterialTheme.typography.titleMedium)
                        StatusPill(
                            if (current.mode == ConnectionMode.SANDBOX) "Active" else "Offline",
                            if (current.mode == ConnectionMode.SANDBOX) BadgeTone.GREEN else BadgeTone.NEUTRAL,
                        )
                    }
                    Text(
                        "Synthetic ₹10,000 balance, real Ed25519 signing, hash-chained audit log, and all 12 Attack Lab checks run locally on Android.",
                        style = MaterialTheme.typography.bodySmall,
                    )
                    if (current.mode != ConnectionMode.SANDBOX) {
                        Spacer(Modifier.height(2.dp))
                        OutlinedButton(
                            onClick = {
                                onSelectSandbox()
                                onDismiss()
                            },
                            shape = RoundedCornerShape(999.dp),
                        ) {
                            Text("Switch to Sandbox")
                        }
                    }
                }
            }

            PgCard(
                borderColor = if (current.mode == ConnectionMode.REMOTE) PgAccent else PgBorder,
                padding = PaddingValues(14.dp),
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("Live PayGuard Host", style = MaterialTheme.typography.titleMedium)
                        StatusPill(
                            if (current.mode == ConnectionMode.REMOTE) "Connected" else "Remote",
                            if (current.mode == ConnectionMode.REMOTE) BadgeTone.BLUE else BadgeTone.NEUTRAL,
                        )
                    }

                    OutlinedTextField(
                        value = urlInput,
                        onValueChange = { urlInput = it },
                        label = { Text("Host URL") },
                        placeholder = { Text("http://10.0.2.2:8000 or https://pi.local") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = tokenInput,
                        onValueChange = { tokenInput = it },
                        label = { Text("Bearer Token (encrypted in Android Keystore)") },
                        placeholder = { Text("pg_own_...") },
                        singleLine = true,
                        visualTransformation = PasswordVisualTransformation(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Text(
                        "Tokens come from <data_dir>/credentials.json on the host. Use owner_token for approvals or viewer_token for read-only monitoring. Release builds require HTTPS except localhost/10.0.2.2.",
                        style = MaterialTheme.typography.bodySmall.copy(color = PgInkMuted),
                    )
                    Button(
                        onClick = { onConnectRemote(urlInput.trim(), tokenInput.trim()) },
                        enabled = urlInput.isNotBlank() && tokenInput.isNotBlank(),
                        shape = RoundedCornerShape(999.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = PgAccent),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text("Connect & Authenticate")
                    }
                }
            }

            // Native USB OTG ESP32 detection
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(16.dp),
                color = PgSurfaceSubtle,
                border = BorderStroke(1.dp, PgBorder),
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("USB OTG ESP32 Bridges", style = MaterialTheme.typography.titleMedium)
                        OutlinedButton(
                            onClick = onRefreshUsb,
                            shape = RoundedCornerShape(999.dp),
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                        ) {
                            Text("Scan", style = MaterialTheme.typography.labelMedium)
                        }
                    }
                    if (usbDevices.isEmpty()) {
                        Text(
                            "No ESP32 USB-to-UART bridge detected on this phone. Plug in via USB-C OTG (CP210x, CH340, FTDI, Espressif) to inspect.",
                            style = MaterialTheme.typography.bodySmall,
                        )
                    } else {
                        usbDevices.forEach { dev ->
                            Text(
                                text = "${dev.bridgeLabel} · ${dev.vendorIdHex}:${dev.productIdHex}",
                                style = MaterialTheme.typography.bodyMedium.copy(
                                    color = PgInk,
                                    fontWeight = FontWeight.Medium,
                                ),
                            )
                            Text(
                                text = "${dev.deviceName} · permission=${if (dev.hasPermission) "granted" else "pending"}",
                                style = MaterialTheme.typography.bodySmall.copy(fontFamily = PayGuardMonoFamily),
                            )
                        }
                    }
                }
            }
        }
    }
}
