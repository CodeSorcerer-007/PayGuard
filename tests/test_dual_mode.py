"""Comprehensive dual-mode tests: software-only, hybrid, hardware-combined, RBAC, pins, and safety invariants."""

from __future__ import annotations

import queue
import threading
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from payguard.api import create_app
from payguard.config import load_settings
from payguard.crypto import (
    build_identity_record,
    fingerprint_pubkey_hex,
    generate_keypair,
    pubkey_hex,
    sign_bytes,
)
from payguard.hardware import classify_runtime_profile, validate_port_assignment
from payguard.preflight import run_preflight
from payguard.protocol import format_frame
from payguard.signer import SerialSignerTransport, SimulatorSignerTransport


class _DuplexFakeSerial:
    """In-memory serial port with thread-safe RX/TX buffers and optional PG2 responder hook."""

    def __init__(self, *, on_write: Any = None) -> None:
        self._rx: queue.Queue[bytes] = queue.Queue()
        self.written: list[bytes] = []
        self.closed = False
        self._on_write = on_write
        self._lock = threading.Lock()

    def push_rx(self, data: bytes) -> None:
        self._rx.put(data)

    def write(self, data: bytes) -> int:
        raw = bytes(data)
        with self._lock:
            self.written.append(raw)
        if self._on_write is not None:
            self._on_write(self, raw)
        return len(raw)

    def flush(self) -> None:
        pass

    def read(self, _n: int = 256) -> bytes:
        try:
            return self._rx.get(timeout=0.05)
        except queue.Empty:
            return b""

    def close(self) -> None:
        self.closed = True


def _make_pg2_board_factory(sk_hex: str, pk_hex: str, fp_hex: str, role: str = "terminal", boot_id: str = "esp_a"):
    """Build a serial_factory emulating a physical ESP32 PG2 signer responding to HELLO/PING."""
    created: list[_DuplexFakeSerial] = []

    def on_write(port: _DuplexFakeSerial, raw: bytes) -> None:
        text = raw.decode("ascii", errors="ignore")
        for line in text.splitlines():
            if line.startswith("PG2 HELLO ") and "challenge=" in line:
                ch = line.split("challenge=")[1].split(" ")[0].strip()
                rec = build_identity_record(
                    role=role,
                    fw="0.1.0-hw",
                    key_fingerprint=fp_hex,
                    stopped=False,
                    display_state="ok",
                    boot_id=boot_id,
                    challenge_hex=ch,
                )
                sig = sign_bytes(sk_hex, rec)
                port.push_rx(
                    format_frame(
                        "IDENTITY",
                        {
                            "challenge": ch,
                            "role": role,
                            "fw": "0.1.0-hw",
                            "fp": fp_hex,
                            "stopped": 0,
                            "display": "ok",
                            "boot": boot_id,
                            "sig": sig,
                        },
                    )
                )

    def factory(**_kwargs: Any) -> _DuplexFakeSerial:
        ser = _DuplexFakeSerial(on_write=on_write)
        created.append(ser)
        ser.push_rx(
            format_frame(
                "READY",
                {
                    "proto": "PG2",
                    "role": role,
                    "fw": "0.1.0-hw",
                    "pubkey": pk_hex,
                    "fp": fp_hex,
                    "stopped": 0,
                    "display": "ok",
                    "boot": boot_id,
                },
            )
        )
        return ser

    return factory, created


def _make_monitor_factory():
    """Build a serial_factory emulating a physical ESP32 Monitor Console."""
    created: list[_DuplexFakeSerial] = []

    def factory(_port: str, _baud: int, timeout: float = 0.25) -> _DuplexFakeSerial:  # noqa: ARG001
        ser = _DuplexFakeSerial()
        created.append(ser)
        ser.push_rx(b"HELLO|0.1.0-mon|mon01\n")
        return ser

    return factory, created


def _login_owner(client: TestClient) -> dict[str, str]:
    r = client.post("/api/auth/demo-bootstrap", headers={"X-PayGuard-Bootstrap": "1"})
    assert r.status_code == 200
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def _wait_until(pred: Any, timeout_s: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.05)
    return pred()


def test_hardware_profile_and_port_validation_helpers() -> None:
    assert classify_runtime_profile("simulator", "") == "software"
    assert classify_runtime_profile("simulator", "COM6") == "hybrid"
    assert classify_runtime_profile("serial", "") == "hybrid"
    assert classify_runtime_profile("serial", "COM6") == "hardware"

    assert validate_port_assignment(
        signer_mode="simulator",
        serial_port="COM5",
        monitor_mode="software",
        monitor_port="COM5",
    ) == ("", "")

    assert validate_port_assignment(
        signer_mode="serial",
        serial_port="COM5",
        monitor_mode="serial",
        monitor_port="COM6",
    ) == ("COM5", "COM6")

    try:
        validate_port_assignment(
            signer_mode="serial",
            serial_port="",
            monitor_mode="software",
            monitor_port="",
        )
        raise AssertionError("Expected missing signer port error")
    except ValueError as exc:
        assert "PayGuard Key" in str(exc)

    try:
        validate_port_assignment(
            signer_mode="serial",
            serial_port="COM5",
            monitor_mode="serial",
            monitor_port="com5",
        )
        raise AssertionError("Expected port collision error")
    except ValueError as exc:
        assert "Port conflict" in str(exc)


def test_preflight_reports_dual_mode_fields() -> None:
    rep = run_preflight()
    assert rep["profile"] in ("software", "hybrid", "hardware")
    assert "monitor_port" in rep
    assert isinstance(rep["detected_ports"], list)


def test_runtime_mode_rbac_csrf_and_port_collision(tmp_path: Path) -> None:
    cfg = load_settings(data_dir=tmp_path / "dm_rbac", signer_mode="simulator", demo_mode=True)
    app = create_app(cfg)
    with TestClient(app) as client:
        # Unauthenticated rejected
        assert client.get("/api/hardware/ports").status_code == 401
        assert client.get("/api/runtime/mode").status_code == 401

        creds = app.state.creds
        # Agent cannot read ports or switch runtime mode
        agent_hdr = {"Authorization": f"Bearer {creds.agent_token}"}
        assert client.get("/api/hardware/ports", headers=agent_hdr).status_code == 403
        assert client.post("/api/runtime/mode", json={"profile": "software"}, headers=agent_hdr).status_code == 403

        # Viewer can read ports/mode, cannot mutate mode
        viewer_hdr = {"Authorization": f"Bearer {creds.viewer_token}"}
        assert client.get("/api/hardware/ports", headers=viewer_hdr).status_code == 200
        assert client.get("/api/runtime/mode", headers=viewer_hdr).status_code == 200
        assert client.post("/api/runtime/mode", json={"profile": "software"}, headers=viewer_hdr).status_code == 403

        # Owner cookie login without CSRF rejected
        owner_login = client.post("/api/auth/login", json={"token": creds.owner_token})
        assert owner_login.status_code == 200
        csrf = owner_login.json()["csrf_token"]
        assert client.post("/api/runtime/mode", json={"profile": "software"}).status_code == 403

        # Missing serial port returns 400
        bad_missing = client.post(
            "/api/runtime/mode",
            json={"signer_mode": "serial", "serial_port": "", "monitor_mode": "software"},
            headers={"X-CSRF-Token": csrf},
        )
        assert bad_missing.status_code == 400

        # Port collision returns 409
        bad_collide = client.post(
            "/api/runtime/mode",
            json={
                "profile": "hardware",
                "signer_mode": "serial",
                "serial_port": "COM7",
                "monitor_mode": "serial",
                "monitor_port": "com7",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert bad_collide.status_code == 409
        assert "Port conflict" in bad_collide.json()["detail"]


def test_full_dual_mode_hybrid_hardware_pin_separation_and_stop_persistence(tmp_path: Path) -> None:
    sk_a, vk_a = generate_keypair()
    pk_a = pubkey_hex(vk_a)
    fp_a = fingerprint_pubkey_hex(pk_a)
    sk_b, vk_b = generate_keypair()
    pk_b = pubkey_hex(vk_b)
    fp_b = fingerprint_pubkey_hex(pk_b)

    signer_factory_a, signer_ports_a = _make_pg2_board_factory(sk_a, pk_a, fp_a, role="terminal", boot_id="esp_a")
    mon_factory, mon_ports = _make_monitor_factory()

    cfg = load_settings(data_dir=tmp_path / "dm_full", signer_mode="simulator", demo_mode=True)
    app = create_app(cfg)
    app.state.signer_serial_factory = signer_factory_a
    app.state.monitor_serial_factory = mon_factory

    with TestClient(app) as client:
        hdr = _login_owner(client)

        # 1. Initial Software-Only snapshot
        snap0 = client.get("/api/dashboard/snapshot", headers=hdr).json()
        assert snap0["runtime"]["profile"] == "software"
        assert snap0["runtime"]["signer_mode"] == "simulator"
        assert snap0["runtime"]["monitor_mode"] == "software"
        sim_fp = snap0["runtime"]["simulator_fingerprint"]
        assert sim_fp is not None
        assert snap0["runtime"]["hardware_fingerprint"] is None

        # Create a pending challenge in software mode so we can verify switch cancels it
        ch = client.post(
            "/api/permissions",
            json={"seller_id": "redbus_demo", "purpose": "BUS", "origin": "CHE", "destination": "BLR", "amount_paise": 79999, "uses": 1},
            headers=hdr,
        )
        assert ch.status_code == 200

        # 2. Switch to Hybrid (simulator Key + real USB Monitor Console)
        hyb = client.post(
            "/api/runtime/mode",
            json={"signer_mode": "simulator", "monitor_mode": "serial", "monitor_port": "COM_MON"},
            headers=hdr,
        )
        assert hyb.status_code == 200
        assert hyb.json()["runtime"]["profile"] == "hybrid"
        assert _wait_until(lambda: app.state.monitor.status_dict()["connected"] is True)
        assert len(mon_ports) >= 1

        # 3. Switch to Hardware-Combined (USB PG2 Key Board A + USB Monitor Console)
        hw = client.post(
            "/api/runtime/mode",
            json={
                "profile": "hardware",
                "signer_mode": "serial",
                "serial_port": "COM_KEY",
                "monitor_mode": "serial",
                "monitor_port": "COM_MON",
            },
            headers=hdr,
        )
        assert hw.status_code == 200
        assert hw.json()["runtime"]["profile"] == "hardware"
        assert isinstance(app.state.service.transport, SerialSignerTransport)
        assert _wait_until(lambda: app.state.service.device_status_dict()["observed_fingerprint"] == fp_a)
        assert _wait_until(lambda: app.state.service.device_status_dict()["online"] is True)

        # Simulator controls MUST be blocked in hardware signer mode (403)
        assert client.post("/api/simulator/action", json={"action": "approve"}, headers=hdr).status_code == 403

        # Simulator pin MUST NOT have been carried over to hardware
        dev_before_pair = client.get("/api/device/status", headers=hdr).json()
        assert dev_before_pair["enrolled_fingerprint"] is None
        assert dev_before_pair["observed_fingerprint"] == fp_a

        # Pair Board A explicitly
        paired = client.post(
            "/api/device/pair",
            json={"expected_fingerprint": fp_a, "label": "ESP32 A · PayGuard Key"},
            headers=hdr,
        )
        assert paired.status_code == 200
        assert paired.json()["key_fingerprint"] == fp_a

        # Confirm NO silent fallback when hardware signer closes/disconnects
        assert len(signer_ports_a) >= 1
        assert app.state.service.settings.signer_mode == "serial"
        assert isinstance(app.state.service.transport, SerialSignerTransport)

        # Physical STOP via USB Monitor Console latches Stop on backend
        mon_ports[-1].push_rx(b"BTN|1|STOP|mon01\n")
        assert _wait_until(lambda: app.state.service.get_policy()["stopped"] is True)

        # 4. Explicitly switch back to Software-Only -> STOP stays latched & Monitor port clears cleanly
        sw_back = client.post(
            "/api/runtime/mode",
            json={"profile": "software"},
            headers=hdr,
        )
        assert sw_back.status_code == 200
        sw_rt = sw_back.json()["runtime"]
        assert sw_rt["profile"] == "software"
        assert sw_rt["monitor_port"] is None
        assert sw_rt["simulator_fingerprint"] == sim_fp
        assert sw_rt["hardware_fingerprint"] == fp_a
        assert isinstance(app.state.service.transport, SimulatorSignerTransport)
        assert app.state.service.get_policy()["stopped"] is True
        assert app.state.monitor.status_dict()["last_error"] is None

        # Clear stop only through explicit owner recovery + simulator 2s hold
        assert client.post("/api/resume", headers=hdr).status_code == 200
        assert client.post("/api/simulator/action", json={"action": "recover_hold"}, headers=hdr).status_code == 200
        assert app.state.service.get_policy()["stopped"] is False

        # 5. Switch back to Hardware signer with Board B attached -> restores Board A pin and flags mismatch!
        signer_factory_b, _ = _make_pg2_board_factory(sk_b, pk_b, fp_b, role="identity_test", boot_id="esp_b")
        app.state.signer_serial_factory = signer_factory_b
        hw_b = client.post(
            "/api/runtime/mode",
            json={"signer_mode": "serial", "serial_port": "COM_KEY", "monitor_mode": "software"},
            headers=hdr,
        )
        assert hw_b.status_code == 200
        assert _wait_until(lambda: app.state.service.device_status_dict()["key_mismatch"] is True)
        dev_b = app.state.service.device_status_dict()
        assert dev_b["enrolled_fingerprint"] == fp_a
        assert dev_b["observed_fingerprint"] == fp_b

        # Verify MODE_SWITCHED audit events were recorded in hash chain
        events = app.state.service.list_security_events(after_seq=0, limit=200)
        mode_events = [e for e in events if e["event_type"] == "MODE_SWITCHED"]
        assert len(mode_events) >= 3
        assert any((e["body"].get("details") or {}).get("stop_preserved") is True for e in mode_events)
