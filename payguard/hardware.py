"""USB serial port discovery and runtime mode classification helpers for dual-mode PayGuard."""

from __future__ import annotations

from typing import Any, Literal

RuntimeProfile = Literal["software", "hybrid", "hardware"]


def classify_runtime_profile(signer_mode: str, monitor_port: str) -> RuntimeProfile:
    """Classify the active operating profile from live signer + monitor transport settings."""
    has_hw_signer = signer_mode == "serial"
    has_hw_monitor = bool((monitor_port or "").strip())
    if has_hw_signer and has_hw_monitor:
        return "hardware"
    if has_hw_signer or has_hw_monitor:
        return "hybrid"
    return "software"


def list_serial_ports(
    *,
    signer_port: str = "",
    monitor_port: str = "",
) -> list[dict[str, Any]]:
    """Safely enumerate available USB/serial ports without failing when none are attached."""
    norm_signer = (signer_port or "").strip().lower()
    norm_monitor = (monitor_port or "").strip().lower()
    out: list[dict[str, Any]] = []
    try:
        import serial.tools.list_ports  # type: ignore[import-untyped]

        for p in sorted(serial.tools.list_ports.comports(), key=lambda x: str(x.device)):
            dev = str(p.device)
            dev_l = dev.lower()
            in_use_by: str | None = None
            if norm_signer and dev_l == norm_signer:
                in_use_by = "signer"
            elif norm_monitor and dev_l == norm_monitor:
                in_use_by = "monitor"
            out.append(
                {
                    "device": dev,
                    "description": str(getattr(p, "description", "") or dev),
                    "manufacturer": str(getattr(p, "manufacturer", "") or "") or None,
                    "product": str(getattr(p, "product", "") or "") or None,
                    "vid": f"{p.vid:04x}" if getattr(p, "vid", None) is not None else None,
                    "pid": f"{p.pid:04x}" if getattr(p, "pid", None) is not None else None,
                    "hwid": str(getattr(p, "hwid", "") or "") or None,
                    "in_use_by": in_use_by,
                }
            )
    except Exception:
        return []
    return out


def validate_port_assignment(
    *,
    signer_mode: str,
    serial_port: str,
    monitor_mode: str,
    monitor_port: str,
) -> tuple[str, str]:
    """Validate and normalize dual-mode serial port assignments, preventing port collisions."""
    clean_signer = (serial_port or "").strip() if signer_mode == "serial" else ""
    clean_monitor = (monitor_port or "").strip() if monitor_mode == "serial" else ""
    if signer_mode == "serial" and not clean_signer:
        raise ValueError("Select a USB serial port for the PayGuard Key signer when enabling hardware signing.")
    if monitor_mode == "serial" and not clean_monitor:
        raise ValueError("Select a USB serial port for the ESP32 Monitor Console when enabling USB monitoring.")
    if clean_signer and clean_monitor and clean_signer.lower() == clean_monitor.lower():
        raise ValueError(
            f"Port conflict: {clean_signer} cannot be assigned to both the PayGuard Key signer and Monitor Console."
        )
    return clean_signer, clean_monitor
