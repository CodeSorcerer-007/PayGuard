"""Tests for PayGuard Security Testing Lab (10 attack tests, 4-agent sim, live demo, audit, RBAC, report)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from payguard.api import create_app
from payguard.config import load_settings
from payguard.monitor_console import MonitorConsoleController
from payguard.reasons import ReasonCode
from payguard.security_lab import (
    SECURITY_TEST_CATALOG,
    build_security_report,
    run_all_security_tests,
    run_multi_agent_attack,
    run_security_test,
    start_security_demo,
    verify_demo_stop_and_resume,
)
from payguard.service import PayGuardService


def _make_svc(tmp_path: Path, name: str = "seclab") -> PayGuardService:
    cfg = load_settings(data_dir=tmp_path / name, signer_mode="simulator", demo_mode=True)
    return PayGuardService(cfg)


def test_all_10_security_tests_pass_and_preserve_live_workspace(tmp_path: Path) -> None:
    svc = _make_svc(tmp_path, "all10")
    try:
        bal_before = svc.get_policy()["balance_paise"]
        tx_before = len(svc.list_transactions())
        perm_before = len(svc.list_permissions())
        stop_before = svc.get_policy()["stopped"]

        status = run_all_security_tests(svc)

        # Every test in the 10-scenario catalog executed with real PASS assertions
        assert len(SECURITY_TEST_CATALOG) == 10
        assert status["summary"]["total_tests"] == 10
        assert status["summary"]["executed_tests"] == 10
        assert status["summary"]["passed"] == 10, [
            (k, v["status"], v["actual_result"]) for k, v in status["latest_by_test"].items() if v["status"] != "PASS"
        ]
        assert status["summary"]["failed"] == 0
        assert status["summary"]["blocked_attack_attempts"] >= 27
        assert len(status["history"]) == 10

        # Live workspace records MUST remain 100% untouched (isolated sandboxes!)
        assert svc.get_policy()["balance_paise"] == bal_before
        assert len(svc.list_transactions()) == tx_before
        assert len(svc.list_permissions()) == perm_before
        assert svc.get_policy()["stopped"] == stop_before

        # Test 09 honestly marks simulated USB disconnect as not physically verified
        t9 = status["latest_by_test"]["hardware_disconnection"]
        assert t9["execution_mode"] == "simulated_usb_disconnect"
        assert t9["physical_hardware_verified"] is False
    finally:
        svc.close()


def test_multi_agent_attack_custom_requests_isolated_and_live(tmp_path: Path) -> None:
    svc = _make_svc(tmp_path, "multi")
    try:
        bal_before = svc.get_policy()["balance_paise"]
        iso = run_multi_agent_attack(svc, isolated_sandbox=True)
        assert iso["total_requests"] == 4
        assert iso["isolated_sandbox"] is True
        assert iso["simulated"] is True
        assert {r["agent_name"] for r in iso["results"]} == {"TravelAI", "ShopAI", "BookingBot", "FinanceAgent"}
        assert iso["approved_count"] == 2
        assert iso["rejected_count"] == 2
        assert svc.get_policy()["balance_paise"] == bal_before

        by_agent = {r["agent_name"]: r for r in iso["results"]}
        assert by_agent["TravelAI"]["status"] == "PAID"
        assert by_agent["FinanceAgent"]["status"] == "PAID"
        assert by_agent["ShopAI"]["status"] == "BLOCKED"
        assert by_agent["ShopAI"]["reason_code"] == ReasonCode.SELLER_NOT_ALLOWED.value
        assert by_agent["BookingBot"]["status"] == "BLOCKED"
        assert by_agent["BookingBot"]["reason_code"] == ReasonCode.LIMIT_EXCEEDED.value
    finally:
        svc.close()


def test_security_demo_flow_and_audit_events(tmp_path: Path) -> None:
    svc = _make_svc(tmp_path, "demo")
    try:
        mon = MonitorConsoleController(svc, port="TEST_COM")
        mon.set_connection(connected=True, port="TEST_COM", firmware_version="0.1.0-mon", boot_id="b1")
        mon.set_connection(connected=False, port="TEST_COM", error="USB unplugged")

        demo = start_security_demo(svc, mon)
        assert demo["simulated"] is True
        assert demo["batch"]["total_requests"] == 4
        assert demo["batch"]["approved_count"] >= 1
        assert demo["replay_attempt"] is not None
        assert demo["replay_attempt"]["status"] == "BLOCKED"
        assert demo["replay_attempt"]["reason_code"] == ReasonCode.REPLAY_DETECTED.value
        assert demo["monitor"]["suspicious_count"] >= 1

        # Verify STOP check fails before STOP is actually pressed
        pre = verify_demo_stop_and_resume(svc, mon)
        assert pre["ok"] is False
        assert pre["stopped"] is False

        # Trigger STOP, then verify post-STOP payment blocked & unauthorised Resume denied
        mon.handle_button("STOP", source="esp32_usb", operator_authorized=False)
        post = verify_demo_stop_and_resume(svc, mon)
        assert post["ok"] is True
        assert post["stopped"] is True
        assert post["post_stop_tx"]["reason_code"] == ReasonCode.STOPPED.value
        assert post["unauthorised_resume"]["result"] == "RECOVERY_REQUIRED"

        # Audit log captures hardware disconnect, emergency stop, replay block, and unauthorised resume!
        ev_types = {e["event_type"] for e in svc.list_security_events(limit=200)}
        assert "HARDWARE_CONNECTED" in ev_types
        assert "HARDWARE_DISCONNECTED" in ev_types
        assert "EMERGENCY_STOP" in ev_types
        assert "UNAUTHORISED_RESUME_ATTEMPTED" in ev_types
        assert "PAYMENT_BLOCKED" in ev_types

        # Report reflects actual run state & includes honesty disclosure
        run_security_test(svc, "overspending_attack")
        rep = build_security_report(svc, mon)
        assert rep["summary"]["executed_tests"] == 1
        assert "Honesty & Scope Disclosure" in rep["markdown"]
        assert "Overspending Attack" in rep["markdown"]
    finally:
        svc.close()


def test_security_lab_api_rbac_csrf_and_demo_flag(tmp_path: Path) -> None:
    cfg = load_settings(data_dir=tmp_path / "api_sec", signer_mode="simulator", demo_mode=True)
    app = create_app(cfg)
    with TestClient(app) as client:
        assert client.get("/api/security-lab/status").status_code == 401
        assert client.get("/api/security-lab/report").status_code == 401
        assert client.post("/api/security-lab/run", json={"test_id": "all"}).status_code == 401
        assert client.post("/api/security-lab/multi-agent", json={}).status_code == 401
        assert client.post("/api/security-lab/demo/start").status_code == 401

        creds = app.state.creds
        vwr = {"Authorization": f"Bearer {creds.viewer_token}"}
        own = {"Authorization": f"Bearer {creds.owner_token}"}

        # Viewer read-only
        assert client.get("/api/security-lab/status", headers=vwr).status_code == 200
        assert client.get("/api/security-lab/report", headers=vwr).status_code == 200
        assert client.post("/api/security-lab/run", json={"test_id": "overspending_attack"}, headers=vwr).status_code == 403
        assert client.post("/api/security-lab/multi-agent", json={}, headers=vwr).status_code == 403
        assert client.post("/api/security-lab/demo/start", headers=vwr).status_code == 403

        # Cookie auth without CSRF blocked
        client.post("/api/auth/login", json={"token": creds.owner_token})
        assert client.post("/api/security-lab/run", json={"test_id": "overspending_attack"}).status_code == 403

        # Owner single test & report via bearer token
        r_one = client.post("/api/security-lab/run", json={"test_id": "overspending_attack"}, headers=own)
        assert r_one.status_code == 200
        data: dict[str, Any] = r_one.json()
        assert data["result"]["status"] == "PASS"
        assert data["lab"]["summary"]["passed"] == 1

        # Unknown test id rejected cleanly
        r_bad = client.post("/api/security-lab/run", json={"test_id": "no_such_test"}, headers=own)
        assert r_bad.status_code == 400

        # Invalid multi-agent seller rejected by Pydantic
        r_bad_ma = client.post(
            "/api/security-lab/multi-agent",
            json={"requests": [{"agent_name": "X", "seller_id": "evil", "amount_paise": 50000, "purpose": "BUS"}]},
            headers=own,
        )
        assert r_bad_ma.status_code == 422

        # Report returns markdown + oled_status present on monitor status
        r_rep = client.get("/api/security-lab/report", headers=own)
        assert r_rep.status_code == 200
        assert "PASS" in r_rep.json()["markdown"]
        r_mon = client.get("/api/monitor/status", headers=own)
        assert r_mon.status_code == 200
        assert "oled_status" in r_mon.json()

    # Demo mode disabled blocks mutating security lab endpoints
    cfg_prod = load_settings(data_dir=tmp_path / "api_prod", signer_mode="simulator", demo_mode=False)
    app_prod = create_app(cfg_prod)
    with TestClient(app_prod) as client:
        own_prod = {"Authorization": f"Bearer {app_prod.state.creds.owner_token}"}
        assert client.post("/api/security-lab/run", json={"test_id": "all"}, headers=own_prod).status_code == 403
        assert client.post("/api/security-lab/multi-agent", json={}, headers=own_prod).status_code == 403
        assert client.post("/api/security-lab/demo/start", headers=own_prod).status_code == 403
