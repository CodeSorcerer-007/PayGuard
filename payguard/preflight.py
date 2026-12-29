"""Environment and readiness preflight checker for Windows dev hosts and Raspberry Pi 5."""

from __future__ import annotations

import json
import sqlite3
import sys
from typing import Any

from payguard.clock import SystemClock, format_ist_display, is_clock_plausible
from payguard.config import load_settings


def run_preflight() -> dict[str, Any]:
    cfg = load_settings()
    clock = SystemClock()
    now = clock.now_ts()
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, critical: bool = True) -> None:
        checks.append({"check": name, "ok": ok, "detail": detail, "critical": critical})

    add("python_version", sys.version_info >= (3, 11), f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")
    add("sqlite_strict_support", sqlite3.sqlite_version_info >= (3, 37, 0), f"SQLite {sqlite3.sqlite_version}")

    for mod in ("fastapi", "pydantic", "uvicorn", "websockets", "nacl", "serial", "httpx", "tzdata"):
        try:
            __import__(mod)
            add(f"dep_{mod}", True, "installed")
        except ImportError as exc:
            add(f"dep_{mod}", False, str(exc))

    add("clock_sanity", is_clock_plausible(now), f"{now} ({format_ist_display(now)})")
    add("web_dist_assets", (cfg.web_dist_dir / "index.html").exists(), str(cfg.web_dist_dir / "index.html"), critical=False)
    add("data_dir", True, str(cfg.data_dir.resolve()), critical=False)
    add("trust_bundle", cfg.trust_path.exists(), str(cfg.trust_path), critical=False)

    ports: list[str] = []
    try:
        from payguard.hardware import classify_runtime_profile, list_serial_ports

        detected = list_serial_ports(signer_port=cfg.serial_port, monitor_port=cfg.monitor_port)
        ports = [f"{p['device']} ({p['description']})" for p in detected]
        needs_serial = cfg.signer_mode == "serial" or bool(cfg.monitor_port)
        add(
            "serial_ports",
            True if (not needs_serial or bool(ports)) else False,
            f"Detected: {ports or 'none'}",
            critical=(cfg.signer_mode == "serial"),
        )
        profile = classify_runtime_profile(cfg.signer_mode, cfg.monitor_port)
    except Exception as exc:
        profile = "software"
        add("serial_ports", False, str(exc), critical=(cfg.signer_mode == "serial"))

    all_ok = all(c["ok"] for c in checks if c["critical"])
    return {
        "ok": all_ok,
        "profile": profile,
        "signer_mode": cfg.signer_mode,
        "serial_port": cfg.serial_port,
        "monitor_port": cfg.monitor_port,
        "detected_ports": ports,
        "checks": checks,
    }


def main() -> int:
    report = run_preflight()
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
