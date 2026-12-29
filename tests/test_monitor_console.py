"""Tests for the additive PayGuard Physical Monitoring & Emergency-Control Console."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from payguard.api import create_app
from payguard.config import load_settings
from payguard.monitor_console import (
    MAX_SERIAL_LINE_BYTES,
    MonitorConsoleController,
    MonitorSerialBridge,
    run_multi_agent_demo,
)
from payguard.service import PayGuardService


def _make_service(tmp_path: Path) -> PayGuardService:
    cfg = load_settings(data_dir=tmp_path / "pg_mon", signer_mode="simulator", demo_mode=True)
    return PayGuardService(cfg)


def test_serial_frame_validation_rejects_malformed_and_oversized(tmp_path: Path) -> None:
    svc = _make_service(tmp_path)
    try:
        ctrl = MonitorConsoleController(svc, port="TEST_USB")

        # Oversized line rejected
        over = b"BTN|1|STOP|" + b"A" * (MAX_SERIAL_LINE_BYTES + 10)
        assert ctrl.handle_serial_line(over) == ["ACK|0|ERR|LINE_TOO_LONG\n"]

        # Non-ASCII rejected
        assert ctrl.handle_serial_line(b"BTN|1|STOP|ab\xff") == ["ACK|0|ERR|NON_ASCII\n"]

        # Control character rejected
        assert ctrl.handle_serial_line("BTN|1|STOP|ab\x07") == ["ACK|0|ERR|BAD_CHARS\n"]

        # Unknown button / payment approval attempt rejected
        assert ctrl.handle_serial_line(b"APPROVE|1|99999|hack") == ["ACK|0|ERR|INVALID_FRAME\n"]
        assert ctrl.handle_serial_line(b"BTN|1|APPROVE|boot1") == ["ACK|0|ERR|INVALID_FRAME\n"]
        assert ctrl.handle_serial_line(b"HELLO|0.1.0-mon|b01")[0] == "ACK|0|HELLO|OK\n"

        st = ctrl.status_dict()
        assert st["connected"] is True
        assert st["firmware_version"] == "0.1.0-mon"
        assert st["boot_id"] == "b01"
        assert st["stats"]["commands_rejected"] == 5
        assert st["stopped"] is False
    finally:
        svc.close()


def test_button_dedup_sequence_and_bounce_cooldown(tmp_path: Path) -> None:
    svc = _make_service(tmp_path)
    now = [100.0]
    try:
        ctrl = MonitorConsoleController(svc, port="TEST_USB", time_fn=lambda: now[0])
        # Seed 2 transactions so NEXT/PREV have alerts to cycle
        run_multi_agent_demo(svc, include_suspicious=True, seed_permission_if_missing=True)

        # First NEXT accepted
        r1 = ctrl.handle_serial_line(b"BTN|1|NEXT|bootA")
        assert r1[0] == "ACK|1|NEXT|OK\n"

        # Exact sequence replay ignored
        r_dup = ctrl.handle_serial_line(b"BTN|1|NEXT|bootA")
        assert r_dup[0] == "ACK|1|NEXT|DEDUP_SEQ\n"

        # Rapid bounce within cooldown ignored even with higher seq
        now[0] += 0.10
        r_bounce = ctrl.handle_serial_line(b"BTN|2|NEXT|bootA")
        assert r_bounce[0] == "ACK|2|NEXT|DEDUP_DEBOUNCE\n"

        # After cooldown elapses, next press accepted
        now[0] += 0.50
        r_ok = ctrl.handle_serial_line(b"BTN|3|NEXT|bootA")
        assert r_ok[0] == "ACK|3|NEXT|OK\n"

        # PREV works
        r_prev = ctrl.handle_serial_line(b"BTN|4|PREV|bootA")
        assert r_prev[0] == "ACK|4|PREV|OK\n"

        assert ctrl.status_dict()["stats"]["commands_deduped"] == 2
    finally:
        svc.close()


def test_multi_agent_demo_classifies_approved_suspicious_rejected(tmp_path: Path) -> None:
    svc = _make_service(tmp_path)
    try:
        ctrl = MonitorConsoleController(svc, port="TEST_USB")
        batch = run_multi_agent_demo(svc, include_suspicious=True, seed_permission_if_missing=True)

        assert batch["total_requests"] == 4
        assert batch["approved_count"] == 1
        assert batch["suspicious_count"] >= 1
        assert batch["rejected_count"] >= 1

        agents = {r["agent_id"] for r in batch["results"]}
        assert {"agent_travel_alpha", "agent_budget_beta", "agent_promo_gamma", "agent_fees_delta"} == agents

        st = ctrl.status_dict()
        assert st["system_state"] == "ALERT"
        assert st["suspicious_count"] == batch["suspicious_count"]
        assert st["alert_total"] == 4
        frame = ctrl.format_state_frame()
        assert frame.startswith("STATE|ALERT|")
        assert frame.endswith("\n")
        assert all(32 <= ord(ch) <= 126 for ch in frame.strip())
    finally:
        svc.close()


def test_physical_stop_enforced_after_usb_disconnect_and_resume_gated(tmp_path: Path) -> None:
    svc = _make_service(tmp_path)
    now = [200.0]
    try:
        ctrl = MonitorConsoleController(svc, port="TEST_USB", time_fn=lambda: now[0])
        # Seed active permission and confirm initial transaction succeeds
        batch1 = run_multi_agent_demo(svc, include_suspicious=True, seed_permission_if_missing=True)
        assert batch1["approved_count"] == 1

        # Physical STOP (Button 1)
        replies = ctrl.handle_serial_line(b"BTN|1|STOP|esp01")
        assert replies[0] == "ACK|1|STOP|STOPPED\n"
        assert replies[1].startswith("STATE|STOPPED|")
        assert svc.get_policy()["stopped"] is True
        # Active permissions revoked by existing backend emergency_stop()
        assert all(p["status"] != "ACTIVE" for p in svc.list_permissions())

        # Simulate USB cable unplug after STOP
        ctrl.set_connection(connected=False, error="USB unplugged")
        assert ctrl.status_dict()["connected"] is False
        assert ctrl.status_dict()["stopped"] is True

        # Subsequent multi-agent requests MUST ALL be blocked by backend
        batch2 = run_multi_agent_demo(svc, include_suspicious=True, seed_permission_if_missing=False)
        assert batch2["stopped_during_run"] is True
        assert batch2["approved_count"] == 0
        assert all(r["status"] == "BLOCKED" and r["reason_code"] == "STOPPED" for r in batch2["results"])

        # Physical Button 2 RESUME over USB MUST NOT bypass Stop clearance
        now[0] += 1.0
        resume_denied = ctrl.handle_serial_line(b"BTN|2|RESUME|esp01")
        assert resume_denied[0] == "ACK|2|RESUME|RECOVERY_REQUIRED\n"
        assert svc.get_policy()["stopped"] is True

        # Authorised recovery via existing PayGuard owner request + enrolled Key 2s hold
        svc.request_recovery()
        ok, _ = svc.transport.sim_hold_details_recover()
        assert ok is True
        assert svc.get_policy()["stopped"] is False

        # Only AFTER authorised Stop clearance does physical RESUME report RESUMED
        now[0] += 1.0
        resume_ok = ctrl.handle_serial_line(b"BTN|3|RESUME|esp01")
        assert resume_ok[0] == "ACK|3|RESUME|RESUMED\n"
        assert ctrl.status_dict()["stopped"] is False
    finally:
        svc.close()


def test_serial_bridge_handles_disconnect_gracefully(tmp_path: Path) -> None:
    class FakeSerial:
        def __init__(self, _port: str, _baud: int, timeout: float = 0.25) -> None:
            self._timeout = timeout
            self._chunks = [b"HELLO|0.1.0-mon|b99\n", b"BTN|1|STOP|b99\n"]
            self.written: list[bytes] = []
            self._closed = False

        def read(self, _n: int) -> bytes:
            if self._chunks:
                return self._chunks.pop(0)
            time.sleep(0.05)
            raise OSError("Simulated USB unplug")

        def write(self, data: bytes) -> int:
            self.written.append(data)
            return len(data)

        def close(self) -> None:
            self._closed = True

    svc = _make_service(tmp_path)
    created: list[FakeSerial] = []
    lock = threading.Lock()

    def factory(port: str, baud: int, timeout: float = 0.25) -> FakeSerial:
        ser = FakeSerial(port, baud, timeout=timeout)
        with lock:
            created.append(ser)
        return ser

    try:
        ctrl = MonitorConsoleController(svc, port="FAKE_COM9")
        bridge = MonitorSerialBridge(ctrl, port="FAKE_COM9", baud=115200, serial_factory=factory)
        bridge.start()

        deadline = time.time() + 3.0
        while time.time() < deadline and not svc.get_policy()["stopped"]:
            time.sleep(0.05)
        assert svc.get_policy()["stopped"] is True

        # Wait briefly for FakeSerial to trigger simulated USB disconnect
        deadline2 = time.time() + 2.0
        while time.time() < deadline2 and ctrl.status_dict()["connected"]:
            time.sleep(0.05)

        bridge.stop()
        st = ctrl.status_dict()
        assert st["stopped"] is True
        assert st["connected"] is False
        assert len(created) >= 1
        assert any(b"ACK|1|STOP|STOPPED\n" in w for w in created[0].written)
        # Backend still works normally after disconnect
        assert svc.balance_invariant()["balance_invariant_ok"] is True
    finally:
        svc.close()


def test_monitor_api_rbac_csrf_and_flow(tmp_path: Path) -> None:
    cfg = load_settings(data_dir=tmp_path / "pg_api_mon", signer_mode="simulator", demo_mode=True)
    app = create_app(cfg)
    with TestClient(app) as client:
        # Unauthenticated blocked
        assert client.get("/api/monitor/status").status_code == 401
        assert client.post("/api/monitor/button", json={"button": "STOP"}).status_code == 401
        assert client.post("/api/monitor/demo", json={}).status_code == 401

        creds = app.state.creds
        viewer_headers = {"Authorization": f"Bearer {creds.viewer_token}"}
        owner_headers = {"Authorization": f"Bearer {creds.owner_token}"}

        # Viewer can read status but cannot press STOP or trigger demo
        r_v = client.get("/api/monitor/status", headers=viewer_headers)
        assert r_v.status_code == 200
        assert r_v.json()["system_state"] == "MONITORING"
        assert client.post("/api/monitor/button", json={"button": "STOP"}, headers=viewer_headers).status_code == 403
        assert client.post("/api/monitor/demo", json={}, headers=viewer_headers).status_code == 403

        # Owner runs multi-agent demo
        r_demo = client.post("/api/monitor/demo", json={"include_suspicious": True}, headers=owner_headers)
        assert r_demo.status_code == 200
        body: dict[str, Any] = r_demo.json()
        assert body["total_requests"] == 4
        assert body["monitor"]["system_state"] == "ALERT"

        # Cookie-based owner without CSRF blocked
        client.post("/api/auth/login", json={"token": creds.owner_token})
        assert client.post("/api/monitor/button", json={"button": "STOP"}).status_code == 403

        # Owner STOP via bearer token works and latches Stop
        r_stop = client.post("/api/monitor/button", json={"button": "STOP"}, headers=owner_headers)
        assert r_stop.status_code == 200
        assert r_stop.json()["result"] == "STOPPED"
        assert app.state.service.get_policy()["stopped"] is True

        # Owner dashboard RESUME initiates authorised recovery (still stopped until Key 2s hold!)
        r_res = client.post("/api/monitor/button", json={"button": "RESUME"}, headers=owner_headers)
        assert r_res.status_code == 200
        assert r_res.json()["result"] == "RECOVERY_REQUESTED"
        assert app.state.service.get_policy()["stopped"] is True

        # Confirm snapshot + existing API untouched
        r_snap = client.get("/api/dashboard/snapshot", headers=owner_headers)
        assert r_snap.status_code == 200
        assert r_snap.json()["policy"]["stopped"] is True
        assert r_snap.json()["invariant"]["balance_invariant_ok"] is True
