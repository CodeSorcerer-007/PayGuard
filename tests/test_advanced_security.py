"""Comprehensive deterministic tests for the 3 new PayGuard security features:
1. Digital Payment Time Lock (5 minutes strict, persistent, backend-authoritative)
2. Payment Cooling Period (15 minutes independent, configurable risk rules, cancel & fresh approval)
3. Payment Recovery Mode (crash before debit, crash after debit, uncertain, idempotency, audit logs, safe migration)
4. OLED & ESP32 status frame integration + API RBAC/CSRF checks
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from payguard.api import create_app
from payguard.clock import FrozenClock, resolve_tomorrow_ist
from payguard.config import load_settings
from payguard.monitor_console import MonitorConsoleController
from payguard.service import PayGuardService, ServiceError
from payguard.signer import SimulatorSignerTransport
from tests.conftest import TEST_EPOCH_1500_IST, approve_limit


def _make_api_client(tmp_path: Path, clock: FrozenClock):
    cfg = load_settings(
        data_dir=tmp_path / "adv_ws",
        signer_mode="simulator",
        demo_mode=True,
        local_demo_bootstrap=False,
    )
    svc = PayGuardService(cfg, clock=clock)
    app = create_app(cfg, service=svc)
    return app, svc, app.state.creds


def _login_headers(client: TestClient, token: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"token": token})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


# =============================================================================
# 1. DIGITAL PAYMENT TIME LOCK (5 MINUTES)
# =============================================================================


def test_timelock_valid_within_5_min_and_expires_after_5_min(
    svc: PayGuardService,
    sim: SimulatorSignerTransport,
    clock: FrozenClock,
) -> None:
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]

    # Strict 5-minute maximum enforced (rejects >300s)
    with pytest.raises(ServiceError) as exc_info:
        svc.create_limit_challenge(amount_paise=79999, ttl_seconds=600)
    assert "300" in exc_info.value.message

    # Create & sign permission at T=0 (10:00 AM equivalent)
    t0 = clock.now_ts()
    perm = approve_limit(svc, sim, amount_paise=79999, uses=1, ttl_seconds=300)
    assert perm["expires_at"] == t0 + 300
    assert perm["signed_at"] == t0
    assert perm["time_lock_seconds"] == 300
    assert perm["status"] == "ACTIVE"

    # At T+299s (04:59 elapsed, 1s remaining): still valid & pays!
    clock.advance(299)
    tl = svc.get_timelock_status()
    assert tl["active_count"] == 1
    assert tl["primary_active"]["remaining_seconds"] == 1
    q_ok = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=50000, travel_date=tomorrow)
    tx_ok = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="tl-ok-1",
        client_request_id="tl-req-1",
        quote_id=q_ok.quote_id,
        permission_id=perm["permission_id"],
    )
    assert tx_ok["status"] == "PAID"
    assert tx_ok["debited_paise"] == 50000

    # Create second permission & let 5 full minutes expire
    perm2 = approve_limit(svc, sim, amount_paise=79999, uses=1, ttl_seconds=300)
    clock.advance(300)
    # Issue a FRESH quote after expiry so QUOTE_EXPIRED doesn't mask permission EXPIRED
    q_late = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=50000, travel_date=tomorrow)

    # Automatically marked EXPIRED on sweep/payment attempt
    sweep = svc.sweep_timers()
    assert perm2["permission_id"] in sweep["expired_permissions"]
    assert svc.get_permission(perm2["permission_id"])["status"] == "EXPIRED"

    # Payment using expired permission is BLOCKED with EXPIRED & ₹0 debit
    tx_exp = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="tl-exp-1",
        client_request_id="tl-exp-req-1",
        quote_id=q_late.quote_id,
        permission_id=perm2["permission_id"],
    )
    assert tx_exp["status"] == "BLOCKED"
    assert tx_exp["reason_code"] == "EXPIRED"
    assert tx_exp["debited_paise"] == 0

    oled = svc.oled_display_state()
    assert oled is not None
    assert oled["line1"] == "PAYMENT BLOCKED"
    assert oled["line2"] == "Permission expired."


def test_timelock_persists_across_raspberry_pi_restart(tmp_path: Path, clock: FrozenClock) -> None:
    data_dir = tmp_path / "tl_persist"
    cfg = load_settings(data_dir=data_dir, signer_mode="simulator", demo_mode=True)
    svc1 = PayGuardService(cfg, clock=clock)
    sim1 = svc1.transport
    assert isinstance(sim1, SimulatorSignerTransport)
    t0 = clock.now_ts()
    perm = approve_limit(svc1, sim1, amount_paise=79999, uses=1, ttl_seconds=300)
    perm_id = perm["permission_id"]
    svc1.close()

    # Advance 180s (3 min) while Pi is powered off, then restart!
    clock.advance(180)
    svc2 = PayGuardService(cfg, clock=clock)
    p_after = svc2.get_permission(perm_id)
    assert p_after["expires_at"] == t0 + 300
    assert p_after["remaining_seconds"] == 120
    assert p_after["status"] == "ACTIVE"
    svc2.close()

    # Advance remaining 120s while Pi is powered off, then restart again -> EXPIRED!
    clock.advance(120)
    svc3 = PayGuardService(cfg, clock=clock)
    p_exp = svc3.get_permission(perm_id)
    assert p_exp["status"] == "EXPIRED"
    assert p_exp["remaining_seconds"] == 0
    svc3.close()


# =============================================================================
# 2. PAYMENT COOLING PERIOD (15 MINUTES) & INDEPENDENT TIMER RULE
# =============================================================================


def test_cooling_period_high_risk_blocks_cancel_and_independent_timers(
    svc: PayGuardService,
    sim: SimulatorSignerTransport,
    clock: FrozenClock,
) -> None:
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]

    # Configure high-risk threshold to ₹1,200 (default) & 15-min cooling (900s)
    rules = svc.get_risk_rules()
    assert rules["cooling_duration_seconds"] == 900
    assert rules["high_amount_threshold_paise"] == 120000

    # Sign a 5-min permission for ₹1,800 (180000 paise) and submit high-risk ₹1,500 booking
    perm1 = approve_limit(svc, sim, amount_paise=180000, inclusive_limit=True, uses=1, ttl_seconds=300)
    q_high = svc.merchants.issue_quote(
        clock=clock,
        seller_id="redbus_demo",
        base_fare_paise=150000,
        travel_date=tomorrow,
        ttl_seconds=3600,
    )
    tx_cool = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="cool-1",
        client_request_id="cool-req-1",
        quote_id=q_high.quote_id,
        permission_id=perm1["permission_id"],
    )
    assert tx_cool["status"] == "COOLING"
    assert tx_cool["reason_code"] == "HIGH_RISK_COOLING"
    assert tx_cool["debited_paise"] == 0
    cool_id = tx_cool["cooling_id"]
    assert cool_id is not None

    # OLED shows COOLING PERIOD ACTIVE
    oled = svc.oled_display_state()
    assert oled is not None
    assert oled["mode"] == "COOLING"
    assert oled["line1"] == "COOLING PERIOD ACTIVE"
    assert "15:00" in oled["line2"] or "14:5" in oled["line2"]

    # Attempting to bypass or re-submit same quote during cooling is BLOCKED
    with pytest.raises(ServiceError) as exc_bypass:
        svc.approve_cooling_period(cool_id)
    assert exc_bypass.value.reason_code.value == "COOLING_PERIOD_ACTIVE"

    tx_dup = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="cool-dup-1",
        client_request_id="cool-dup-req-1",
        quote_id=q_high.quote_id,
        permission_id=perm1["permission_id"],
    )
    assert tx_dup["status"] == "BLOCKED"
    assert tx_dup["reason_code"] == "COOLING_PERIOD_ACTIVE"
    assert tx_dup["debited_paise"] == 0

    # Advance 5 minutes (300s): 5-min permission EXPIRES while 15-min cooling stays ACTIVE (10 min left!)
    clock.advance(300)
    svc.sweep_timers()
    assert svc.get_permission(perm1["permission_id"])["status"] == "EXPIRED"
    c_mid = svc.get_cooling_period(cool_id)
    assert c_mid["status"] == "ACTIVE"
    assert c_mid["remaining_seconds"] == 600
    assert c_mid["permission_expired"] is True

    # Advance remaining 10 minutes (600s): cooling marks COMPLETED, does NOT auto-execute!
    clock.advance(600)
    svc.sweep_timers()
    c_done = svc.get_cooling_period(cool_id)
    assert c_done["status"] == "COMPLETED"
    assert svc.get_policy()["balance_paise"] == 1_000_000  # NO auto debit!

    # Attempting fresh approval with original EXPIRED 5-min permission MUST remain BLOCKED!
    res_exp = svc.approve_cooling_period(cool_id)
    assert res_exp["transaction"]["status"] == "BLOCKED"
    assert res_exp["transaction"]["reason_code"] == "EXPIRED"
    assert res_exp["transaction"]["debited_paise"] == 0
    assert res_exp["cooling"]["status"] == "BLOCKED_EXPIRED"

    # Now user creates & signs a BRAND NEW 5-minute permission and approves after cooling!
    perm2 = approve_limit(svc, sim, amount_paise=180000, inclusive_limit=True, uses=1, ttl_seconds=300)
    res_ok = svc.approve_cooling_period(cool_id, permission_id=perm2["permission_id"])
    assert res_ok["transaction"]["status"] == "PAID"
    assert res_ok["transaction"]["debited_paise"] == 150000
    assert res_ok["cooling"]["status"] == "CONSUMED"
    assert svc.balance_invariant()["balance_invariant_ok"] is True


def test_cooling_period_immediate_cancel_and_configurable_rules(
    svc: PayGuardService,
    sim: SimulatorSignerTransport,
    clock: FrozenClock,
) -> None:
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]

    # Configure rule: trigger cooling on new sellers OR untrusted notes
    svc.update_risk_rules(
        high_amount_threshold_paise=500000,
        trigger_on_new_seller=True,
        trigger_on_untrusted_note=True,
    )
    perm = approve_limit(svc, sim, amount_paise=79999, uses=1)
    q = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=45000, travel_date=tomorrow)
    tx_cool = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="cool-cancel-1",
        client_request_id="cool-cancel-req-1",
        quote_id=q.quote_id,
        permission_id=perm["permission_id"],
    )
    assert tx_cool["status"] == "COOLING"
    cool_id = tx_cool["cooling_id"]

    # Owner cancels immediately during cooling
    cancelled = svc.cancel_cooling_period(cool_id, reason="User rejected high-risk booking.")
    assert cancelled["status"] == "CANCELLED"
    assert svc.get_transaction(tx_cool["tx_id"])["status"] == "CANCELLED"
    assert svc.get_policy()["balance_paise"] == 1_000_000
    assert svc.get_permission(perm["permission_id"])["used_count"] == 0


# =============================================================================
# 3. PAYMENT RECOVERY MODE (CRASH BEFORE/AFTER DEBIT, UNCERTAIN, RESTART)
# =============================================================================


def test_recovery_crash_after_debit_before_debit_and_uncertain(tmp_path: Path, clock: FrozenClock) -> None:
    data_dir = tmp_path / "rec_ws"
    cfg = load_settings(data_dir=data_dir, signer_mode="simulator", demo_mode=True)
    svc1 = PayGuardService(cfg, clock=clock)
    sim1 = svc1.transport
    assert isinstance(sim1, SimulatorSignerTransport)
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]

    # Scenario A: Crash AFTER ledger debit (PG-001)
    perm1 = approve_limit(svc1, sim1, amount_paise=79999, uses=1)
    q1 = svc1.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=45000, travel_date=tomorrow)
    with pytest.raises(RuntimeError, match="AFTER ledger debit"):
        svc1.submit_payment(
            caller_id="agent01",
            idempotency_key="rec-after-1",
            client_request_id="rec-after-req-1",
            quote_id=q1.quote_id,
            permission_id=perm1["permission_id"],
            simulate_crash_stage="after_debit",
            custom_tx_id="PG-001",
        )

    # Scenario B: Crash BEFORE ledger debit (PG-002)
    perm2 = approve_limit(svc1, sim1, amount_paise=79999, uses=1)
    q2 = svc1.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=50000, travel_date=tomorrow)
    with pytest.raises(RuntimeError, match="BEFORE ledger debit"):
        svc1.submit_payment(
            caller_id="agent01",
            idempotency_key="rec-before-1",
            client_request_id="rec-before-req-1",
            quote_id=q2.quote_id,
            permission_id=perm2["permission_id"],
            simulate_crash_stage="before_debit",
            custom_tx_id="PG-002",
        )

    # Scenario C: Uncertain ledger outcome (PG-003)
    perm3 = approve_limit(svc1, sim1, amount_paise=79999, uses=1)
    q3 = svc1.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=35000, travel_date=tomorrow)
    with pytest.raises(RuntimeError, match="UNCERTAIN"):
        svc1.submit_payment(
            caller_id="agent01",
            idempotency_key="rec-unc-1",
            client_request_id="rec-unc-req-1",
            quote_id=q3.quote_id,
            permission_id=perm3["permission_id"],
            simulate_crash_stage="uncertain",
            custom_tx_id="PG-003",
        )

    svc1.close()

    # Simulate Raspberry Pi restart -> automatic recovery runs on startup!
    svc2 = PayGuardService(cfg, clock=clock)
    tx1 = svc2.get_transaction("PG-001")
    tx2 = svc2.get_transaction("PG-002")
    tx3 = svc2.get_transaction("PG-003")

    assert tx1["status"] == "PAID"
    assert tx1["ledger_check_status"] == "DEBIT_CONFIRMED"
    assert tx1["recovery_status"] == "SUCCESS_RESTORED"
    assert tx1["debited_paise"] == 45000
    assert tx1["receipt_id"] is not None

    assert tx2["status"] == "PENDING_RECONCILIATION"
    assert tx2["ledger_check_status"] == "NO_DEBIT"
    assert tx2["recovery_status"] == "PENDING_RECONCILIATION"
    assert tx2["debited_paise"] == 0

    assert tx3["status"] == "UNRESOLVED"
    assert tx3["ledger_check_status"] == "UNCERTAIN"
    assert tx3["recovery_status"] == "UNCERTAIN_DO_NOT_RETRY"
    assert tx3["debited_paise"] == 0

    # Retrying PG-001 with same idempotency key returns restored PAID tx WITHOUT a second debit!
    retry_res = svc2.submit_payment(
        caller_id="agent01",
        idempotency_key="rec-after-1",
        client_request_id="rec-after-req-1",
        quote_id=q1.quote_id,
        permission_id=perm1["permission_id"],
    )
    assert retry_res["tx_id"] == "PG-001"
    assert retry_res["status"] == "PAID"
    assert retry_res["idempotent_replay"] is True

    inv = svc2.balance_invariant()
    assert inv["ledger_debit_count"] == 1
    assert inv["ledger_debit_sum_paise"] == 45000
    assert inv["ending_balance_paise"] == 955000
    assert inv["balance_invariant_ok"] is True

    # Audit log & OLED verified
    rec_status = svc2.get_recovery_status()
    assert len(rec_status["audit_logs"]) == 3
    by_tx = {l["tx_id"]: l for l in rec_status["audit_logs"]}
    assert by_tx["PG-001"]["previous_status"] == "PROCESSING"
    assert by_tx["PG-001"]["ledger_status"] == "DEBIT_CONFIRMED"
    assert by_tx["PG-001"]["recovered_status"] == "SUCCESS_RESTORED"
    assert by_tx["PG-002"]["ledger_status"] == "NO_DEBIT"
    assert by_tx["PG-003"]["ledger_status"] == "UNCERTAIN"

    oled = svc2.oled_display_state()
    assert oled is not None
    assert oled["line1"] == "RECOVERY COMPLETED"
    assert oled["line2"] == "No duplicate debit."

    # Closing pending reconciliation does not debit
    closed = svc2.resolve_pending_reconciliation("PG-002")
    assert closed["status"] == "CANCELLED"
    assert svc2.balance_invariant()["ledger_debit_count"] == 1

    # Second restart must NOT re-log or re-debit anything
    svc2.close()
    svc3 = PayGuardService(cfg, clock=clock)
    assert len(svc3.get_recovery_status()["audit_logs"]) == 3
    assert svc3.balance_invariant()["ledger_debit_count"] == 1
    svc3.close()


def test_safe_migration_preserves_existing_data(tmp_path: Path, clock: FrozenClock) -> None:
    """Verify 002_security_features.sql safely upgrades a real existing v1 SQLite database."""
    src_db = Path("data/local_preview/payguard.db")
    if not src_db.exists():
        pytest.skip("data/local_preview/payguard.db not present")

    dst_dir = tmp_path / "migrated_preview"
    shutil.copytree(src_db.parent, dst_dir)

    before = sqlite3.connect(str(dst_dir / "payguard.db"))
    before_txs = before.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    before_perms = before.execute("SELECT COUNT(*) FROM permissions").fetchone()[0]
    before_ldg = before.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0]
    before_bal = before.execute("SELECT balance_paise FROM owner_state").fetchone()[0]
    before.close()

    cfg = load_settings(data_dir=dst_dir, signer_mode="simulator", demo_mode=True)
    svc = PayGuardService(cfg, clock=clock)
    try:
        assert svc.balance_invariant()["balance_invariant_ok"] is True
        after = sqlite3.connect(str(dst_dir / "payguard.db"))
        assert after.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == before_txs
        assert after.execute("SELECT COUNT(*) FROM permissions").fetchone()[0] == before_perms
        assert after.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0] == before_ldg
        assert after.execute("SELECT balance_paise FROM owner_state").fetchone()[0] == before_bal
        versions = [r[0] for r in after.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
        assert versions == [1, 2]
        after.close()
    finally:
        svc.close()


# =============================================================================
# 4. API RBAC, CSRF, TIMERS & OLED MONITOR FRAMES
# =============================================================================


def test_api_rbac_for_timelock_cooling_recovery_and_oled_frames(tmp_path: Path, clock: FrozenClock) -> None:
    app, svc, creds = _make_api_client(tmp_path, clock)
    with TestClient(app) as client:
        owner_hdr = {"Authorization": f"Bearer {creds.owner_token}"}
        agent_hdr = {"Authorization": f"Bearer {creds.agent_token}"}
        viewer_hdr = {"Authorization": f"Bearer {creds.viewer_token}"}

        # 1. Agent cannot modify risk rules, approve/cancel cooling, run recovery, or exceed 300s time lock
        assert client.patch("/api/risk-rules", json={"cooling_duration_seconds": 60}, headers=agent_hdr).status_code == 403
        assert client.post("/api/cooling/cool_x/approve", headers=agent_hdr).status_code == 403
        assert client.post("/api/cooling/cool_x/cancel", headers=agent_hdr).status_code == 403
        assert client.post("/api/recovery/run", headers=agent_hdr).status_code == 403
        assert client.post("/api/permissions", json={"amount_paise": 79999, "ttl_seconds": 600}, headers=owner_hdr).status_code == 422

        # 2. Viewer can read all new status endpoints but cannot mutate
        assert client.get("/api/timelock/status", headers=viewer_hdr).status_code == 200
        assert client.get("/api/cooling", headers=viewer_hdr).status_code == 200
        assert client.get("/api/recovery/status", headers=viewer_hdr).status_code == 200
        assert client.get("/api/risk-rules", headers=viewer_hdr).status_code == 200
        assert client.post("/api/recovery/run", headers=viewer_hdr).status_code == 403

        # 3. Owner simulates high-risk cooling via API -> monitor frame shows COOLING PERIOD ACTIVE
        r_cool = client.post("/api/cooling/simulate-high-risk", json={"amount_paise": 150000}, headers=owner_hdr)
        assert r_cool.status_code == 200, r_cool.text
        cool_id = r_cool.json()["transaction"]["cooling_id"]
        mon = MonitorConsoleController(svc, port="TEST")
        frame = mon.format_state_frame()
        assert "|COOLING|COOLING PERIOD ACTIVE|Remaining:" in frame

        # Early approve via API rejected 409
        r_early = client.post(f"/api/cooling/{cool_id}/approve", headers=owner_hdr)
        assert r_early.status_code == 409
        assert r_early.json()["reason_code"] == "COOLING_PERIOD_ACTIVE"

        # 4. Owner simulates crash-after-debit + recovery via API -> OLED shows RECOVERY COMPLETED
        r_crash = client.post(
            "/api/recovery/simulate-crash",
            json={"stage": "after_debit", "amount_paise": 45000, "auto_recover": True, "custom_tx_id": "PG-099"},
            headers=owner_hdr,
        )
        assert r_crash.status_code == 200, r_crash.text
        assert r_crash.json()["recovery"]["restored_success_count"] == 1
        assert r_crash.json()["invariant"]["balance_invariant_ok"] is True

        frame2 = mon.format_state_frame()
        assert "|RECOVERY_DONE|RECOVERY COMPLETED|No duplicate debit." in frame2

        # 5. Dashboard snapshot exposes all three new sections
        snap = client.get("/api/dashboard/snapshot", headers=owner_hdr).json()
        assert "timelock" in snap
        assert "risk_rules" in snap
        assert "cooling_periods" in snap
        assert "recovery" in snap
        assert snap["timelock"]["ai_can_modify_timer"] is False
    svc.close()
