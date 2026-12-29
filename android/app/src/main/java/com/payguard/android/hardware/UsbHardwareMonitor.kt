package com.payguard.android.hardware

import android.content.Context
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbManager

data class AttachedUsbBridge(
    val deviceName: String,
    val vendorIdHex: String,
    val productIdHex: String,
    val bridgeLabel: String,
    val productName: String?,
    val hasPermission: Boolean,
)

/**
 * Uses Android's native UsbManager to detect ESP32 USB-to-UART bridges attached over OTG.
 * Read-only discovery: never silently substitutes software simulation when hardware is expected.
 */
class UsbHardwareMonitor(private val context: Context) {
    fun listAttachedEsp32Devices(): List<AttachedUsbBridge> {
        val manager = context.getSystemService(Context.USB_SERVICE) as? UsbManager ?: return emptyList()
        return manager.deviceList.values.mapNotNull { device -> toBridge(manager, device) }
            .sortedBy { it.deviceName }
    }

    private fun toBridge(manager: UsbManager, device: UsbDevice): AttachedUsbBridge? {
        val label = KNOWN_VIDS[device.vendorId] ?: return null
        return AttachedUsbBridge(
            deviceName = device.deviceName,
            vendorIdHex = String.format("%04X", device.vendorId),
            productIdHex = String.format("%04X", device.productId),
            bridgeLabel = label,
            productName = device.productName,
            hasPermission = manager.hasPermission(device),
        )
    }

    companion object {
        private val KNOWN_VIDS = mapOf(
            0x10C4 to "Silicon Labs CP210x (ESP32)",
            0x1A86 to "QinHeng CH340/CH9102 (ESP32)",
            0x0403 to "FTDI FT232 Serial Bridge",
            0x303A to "Espressif Native USB JTAG/Serial",
        )
    }
}
