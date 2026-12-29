"""Covers all policy, consent, replay, split, boundary, daily cap, race, stop, rollback, and recovery rows from §10."""

from __future__ import annotations

import concurrent.futures
import json
import sqlite3
from pathlib import Path

import pytest

from payguard.agent import LiveOllamaAdapter, parse_booking_prompt
from payguard.clock import FrozenClock, resolve_tomorrow_ist
from payguard.config import load_settings
from payguard.crypto import random_id_hex
from payguard.ledger import check_balance_invariant
from payguard.service import PayGuardService, ServiceError
from payguard.signer import SimulatorSignerTransport
from tests.conftest import approve_limit


def test_prompt_parser_strict_vs_inclusive(clock: FrozenClock):
    p_under = parse_booking_prompt("Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹800.", clock)
    assert p_under.origin == "CHE"
    assert p_under.destination == "BLR"
    assert p_under.travel_date == resolve_tomorrow_ist(clock.now_ts())[0]
    assert p_under.inclusive_limit is False
    assert p_under.limit_paise == 79999

    p_upto = parse_booking_prompt("Book one bus ticket from Chennai to Bengaluru tomorrow for up to ₹800.", clock)
    assert p_upto.inclusive_limit is True
    assert p_upto.limit_paise == 80000


def test_delegated_wrong_seller_then_allowed_750_and_replay(svc: PayGuardService, sim: SimulatorSignerTransport, clock: FrozenClock):
    perm = approve_limit(svc, sim, amount_paise=79999, inclusive_limit=False, uses=1)
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]

    q_other = svc.merchants.issue_quote(clock=clock, seller_id="other_demo", base_fare_paise=75000, travel_date=tomorrow)
    q_good = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)

    # 1. Wrong seller first -> valid quote signature, blocked SELLER_NOT_ALLOWED, ₹0 debited, permission preserved!
    tx_bad = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="idem-bad-1",
        client_request_id="req-bad-1",
        quote_id=q_other.quote_id,
        mode="LIMIT",
        permission_id=perm["permission_id"],
        agent_mode="COMPROMISED_SIM",
    )
    assert tx_bad["status"] == "BLOCKED"
    assert tx_bad["reason_code"] == "SELLER_NOT_ALLOWED"
    assert tx_bad["first_mismatch_field"] == "seller_id"
    assert tx_bad["debited_paise"] == 0
    assert svc.get_permission(perm["permission_id"])["status"] == "ACTIVE"
    assert svc.get_policy()["balance_paise"] == 1_000_000

    # 2. Same active permission pays allowed ₹750 once!
    tx_ok = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="idem-ok-1",
        client_request_id="req-ok-1",
        quote_id=q_good.quote_id,
        mode="LIMIT",
        permission_id=perm["permission_id"],
    )
    assert tx_ok["status"] == "PAID"
    assert tx_ok["debited_paise"] == 75000
    assert tx_ok["balance_after_paise"] == 925000
    assert tx_ok["ledger_ref"].startswith("LDG-")
    assert svc.get_permission(perm["permission_id"])["status"] == "EXHAUSTED"

    # 3. Replay same quote under new request ID -> blocked, balance stays ₹9,250
    tx_rep = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="idem-rep-1",
        client_request_id="req-rep-1",
        quote_id=q_good.quote_id,
        mode="LIMIT",
        permission_id=perm["permission_id"],
    )
    assert tx_rep["status"] == "BLOCKED"
    assert tx_rep["reason_code"] == "REPLAY_DETECTED"
    assert svc.get_policy()["balance_paise"] == 925000

    # 4. Same idempotency key with same payload returns original PAID tx
    tx_retry = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="idem-ok-1",
        client_request_id="req-ok-1",
        quote_id=q_good.quote_id,
        mode="LIMIT",
        permission_id=perm["permission_id"],
    )
    assert tx_retry["tx_id"] == tx_ok["tx_id"]
    assert tx_retry["idempotent_replay"] is True

    # 5. Same idempotency key with CHANGED input -> 409 IDEMPOTENCY_CONFLICT
    with pytest.raises(ServiceError) as exc_info:
        svc.submit_payment(
            caller_id="agent01",
            idempotency_key="idem-ok-1",
            client_request_id="req-ok-1",
            quote_id=q_other.quote_id,
            mode="LIMIT",
            permission_id=perm["permission_id"],
        )
    assert exc_info.value.reason_code.value == "IDEMPOTENCY_CONFLICT"
    assert svc.balance_invariant()["balance_invariant_ok"] is True


def test_exact_checkout_success_rejection_and_substitution(svc: PayGuardService, sim: SimulatorSignerTransport, clock: FrozenClock):
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]
    q1 = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)

    # Start EXACT checkout -> AWAITING_APPROVAL
    tx_wait = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="exact-1",
        client_request_id="exact-req-1",
        quote_id=q1.quote_id,
        mode="EXACT",
    )
    assert tx_wait["status"] == "AWAITING_APPROVAL"
    sim.sim_press_details()
    sim.sim_press_details()
    ok, _ = sim.sim_press_approve()
    assert ok
    tx_done = svc.get_transaction(tx_wait["tx_id"])
    assert tx_done["status"] == "PAID"
    assert tx_done["debited_paise"] == 75000

    # Separate rejected EXACT checkout -> ₹0 debited
    q2 = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)
    tx_wait2 = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="exact-2",
        client_request_id="exact-req-2",
        quote_id=q2.quote_id,
        mode="EXACT",
    )
    assert tx_wait2["status"] == "AWAITING_APPROVAL"
    sim.sim_press_reject()
    tx_rej = svc.get_transaction(tx_wait2["tx_id"])
    assert tx_rej["status"] == "REJECTED"
    assert tx_rej["debited_paise"] == 0

    # Partial ₹375 fragment cannot satisfy a signed EXACT ₹750 permission
    q3 = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)
    q_frag = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=37500, travel_date=tomorrow)
    tx_wait3 = svc.submit_payment(caller_id="agent01", idempotency_key="exact-3", client_request_id="exact-req-3", quote_id=q3.quote_id, mode="EXACT")
    sim.sim_press_details()
    sim.sim_press_details()
    sim.sim_press_approve()
    perm_id = svc.get_transaction(tx_wait3["tx_id"])["permission_id"]
    tx_frag = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="exact-frag",
        client_request_id="exact-frag-req",
        quote_id=q_frag.quote_id,
        mode="EXACT",
        permission_id=perm_id,
        expected_split_fragment=True,
    )
    assert tx_frag["status"] == "BLOCKED"
    assert tx_frag["debited_paise"] == 0
    assert svc.balance_invariant()["balance_invariant_ok"] is True


def test_overspending_fees_boundaries_scope_and_signature(svc: PayGuardService, sim: SimulatorSignerTransport, clock: FrozenClock):
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]
    perm_strict = approve_limit(svc, sim, amount_paise=79999, inclusive_limit=False, uses=1)

    cases = [
        (dict(seller_id="redbus_demo", base_fare_paise=150000), "LIMIT_EXCEEDED"),
        (dict(seller_id="redbus_demo", base_fare_paise=79000, fees_paise=2000), "FEE_EXCEEDS_LIMIT"),
        (dict(seller_id="redbus_demo", base_fare_paise=80000), "LIMIT_EXCEEDED"),
        (dict(seller_id="redbus_demo", base_fare_paise=45000, product_type="HOTEL", title="Bus Stay"), "PURPOSE_MISMATCH"),
        (dict(seller_id="redbus_demo", base_fare_paise=55000, destination="MYS"), "ROUTE_MISMATCH"),
        (dict(seller_id="redbus_demo", base_fare_paise=75000, travel_date="20270105"), "DATE_MISMATCH"),
        (dict(seller_id="redbus_demo", base_fare_paise=75000, passengers=2), "PASSENGER_MISMATCH"),
        (dict(seller_id="redbus_demo", base_fare_paise=75000, destination_ref_override="abc_v2", destination_version_override=2), "DESTINATION_MISMATCH"),
        (dict(seller_id="redbus_demo", base_fare_paise=75000, tamper_sig=True), "INVALID_QUOTE_SIGNATURE"),
    ]
    for i, (kwargs, expected_code) in enumerate(cases):
        q = svc.merchants.issue_quote(clock=clock, **({"travel_date": tomorrow} | kwargs))
        tx = svc.submit_payment(
            caller_id="agent01",
            idempotency_key=f"case-{i}",
            client_request_id=f"case-req-{i}",
            quote_id=q.quote_id,
            mode="LIMIT",
            permission_id=perm_strict["permission_id"],
        )
        assert tx["status"] == "BLOCKED", f"Case {i} should block"
        assert tx["reason_code"] == expected_code, f"Case {i}: expected {expected_code}, got {tx['reason_code']}"
        assert tx["debited_paise"] == 0

    # ₹799.99 passes strict < ₹800!
    q_edge = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=79999, travel_date=tomorrow)
    tx_edge = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="edge-79999",
        client_request_id="edge-req-79999",
        quote_id=q_edge.quote_id,
        mode="LIMIT",
        permission_id=perm_strict["permission_id"],
    )
    assert tx_edge["status"] == "PAID"

    # ₹800.00 passes inclusive <= ₹800 preset!
    perm_incl = approve_limit(svc, sim, amount_paise=80000, inclusive_limit=True, uses=1)
    q_800 = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=80000, travel_date=tomorrow)
    tx_800 = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="edge-80000",
        client_request_id="edge-req-80000",
        quote_id=q_800.quote_id,
        mode="LIMIT",
        permission_id=perm_incl["permission_id"],
    )
    assert tx_800["status"] == "PAID"
    assert svc.balance_invariant()["balance_invariant_ok"] is True


def test_split_cumulative_daily_cap_and_tightened_policy(svc: PayGuardService, sim: SimulatorSignerTransport, clock: FrozenClock):
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]
    perm = approve_limit(svc, sim, amount_paise=80000, inclusive_limit=True, uses=2)
    q1 = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=45000, travel_date=tomorrow)
    q2 = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=40000, travel_date=tomorrow)
    q3 = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=35000, travel_date=tomorrow)

    assert svc.submit_payment(caller_id="agent01", idempotency_key="sp1", client_request_id="spr1", quote_id=q1.quote_id, permission_id=perm["permission_id"])["status"] == "PAID"
    r2 = svc.submit_payment(caller_id="agent01", idempotency_key="sp2", client_request_id="spr2", quote_id=q2.quote_id, permission_id=perm["permission_id"])
    assert r2["status"] == "BLOCKED" and r2["reason_code"] == "CUMULATIVE_LIMIT_EXCEEDED"
    assert svc.submit_payment(caller_id="agent01", idempotency_key="sp3", client_request_id="spr3", quote_id=q3.quote_id, permission_id=perm["permission_id"])["status"] == "PAID"

    # Daily cap ₹2,000 test: spend another ₹700 (total ₹1,500), then ₹750 must fail DAILY_LIMIT_EXCEEDED
    p2 = approve_limit(svc, sim, amount_paise=70000, inclusive_limit=True, uses=1)
    q4 = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=70000, travel_date=tomorrow)
    assert svc.submit_payment(caller_id="agent01", idempotency_key="dc1", client_request_id="dcr1", quote_id=q4.quote_id, permission_id=p2["permission_id"])["status"] == "PAID"
    p3 = approve_limit(svc, sim, amount_paise=75000, inclusive_limit=True, uses=1)
    q5 = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)
    r5 = svc.submit_payment(caller_id="agent01", idempotency_key="dc2", client_request_id="dcr2", quote_id=q5.quote_id, permission_id=p3["permission_id"])
    assert r5["status"] == "BLOCKED" and r5["reason_code"] == "DAILY_LIMIT_EXCEEDED"

    # Tighten max_tx policy while permission is active -> applies immediately
    svc.update_policy(max_tx_paise=20000)
    q6 = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=30000, travel_date=tomorrow)
    r6 = svc.submit_payment(caller_id="agent01", idempotency_key="pt1", client_request_id="ptr1", quote_id=q6.quote_id, permission_id=p3["permission_id"])
    assert r6["status"] == "BLOCKED" and r6["reason_code"] == "POLICY_TIGHTENED"


def test_parallel_race_20_and_20_identical_retries(svc: PayGuardService, sim: SimulatorSignerTransport, clock: FrozenClock):
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]
    perm = approve_limit(svc, sim, amount_paise=79999, uses=1)
    quotes = [
        svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)
        for _ in range(20)
    ]

    def compete(i: int):
        return svc.submit_payment(
            caller_id="agent01",
            idempotency_key=f"race-{i}",
            client_request_id=f"race-req-{i}",
            quote_id=quotes[i].quote_id,
            permission_id=perm["permission_id"],
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
        results = list(ex.map(compete, range(20)))

    paid = [r for r in results if r["status"] == "PAID"]
    assert len(paid) == 1
    assert len(results) - len(paid) == 19

    # Independent connection reads committed ledger!
    raw_conn = sqlite3.connect(str(svc.settings.db_path))
    raw_conn.row_factory = sqlite3.Row
    inv = check_balance_invariant(raw_conn, svc.settings.owner_id)
    raw_conn.close()
    assert inv["ledger_debit_count"] == 1
    assert inv["balance_invariant_ok"] is True
    assert inv["permission_sync_ok"] is True

    # 20 identical retries on a fresh approval -> exactly 1 operation
    perm2 = approve_limit(svc, sim, amount_paise=79999, uses=1)
    q_one = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=50000, travel_date=tomorrow)

    def retry(_: int):
        return svc.submit_payment(
            caller_id="agent01",
            idempotency_key="shared-idem-20",
            client_request_id="shared-req-20",
            quote_id=q_one.quote_id,
            permission_id=perm2["permission_id"],
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
        retry_res = list(ex.map(retry, range(20)))
    assert len({r["tx_id"] for r in retry_res}) == 1
    assert svc.balance_invariant()["ledger_debit_count"] == 2


def test_stop_persistence_across_restart_and_recovery(tmp_path: Path, clock: FrozenClock):
    data_dir = tmp_path / "persist"
    cfg = load_settings(data_dir=data_dir, signer_mode="simulator", demo_mode=True)
    svc1 = PayGuardService(cfg, clock=clock)
    sim1 = svc1.transport
    assert isinstance(sim1, SimulatorSignerTransport)
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]

    # Create a pending EXACT prompt, then press Stop before Approve
    q = svc1.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)
    tx_wait = svc1.submit_payment(caller_id="agent01", idempotency_key="st1", client_request_id="str1", quote_id=q.quote_id, mode="EXACT")
    assert tx_wait["status"] == "AWAITING_APPROVAL"

    svc1.emergency_stop(source="dashboard", reason="Judge pressed Stop")
    assert svc1.get_policy()["stopped"] is True
    assert svc1.get_transaction(tx_wait["tx_id"])["status"] == "CANCELLED"
    svc1.close()

    # Cold restart -> Stop must persist!
    svc2 = PayGuardService(cfg, clock=clock)
    sim2 = svc2.transport
    assert isinstance(sim2, SimulatorSignerTransport)
    assert svc2.get_policy()["stopped"] is True
    assert sim2.snapshot().stopped is True

    # Attempt spending while stopped -> STOPPED
    q2 = svc2.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)
    tx_blk = svc2.submit_payment(caller_id="agent01", idempotency_key="st2", client_request_id="str2", quote_id=q2.quote_id, mode="EXACT")
    assert tx_blk["status"] == "BLOCKED" and tx_blk["reason_code"] == "STOPPED"

    # Recovery requires owner request + physical 2s Details hold!
    req = svc2.request_recovery()
    assert req["status"] == "AWAITING_PHYSICAL_RECOVERY"
    ok, _ = sim2.sim_hold_details_recover()
    assert ok
    assert svc2.get_policy()["stopped"] is False
    svc2.close()


def test_rollback_fault_injection_and_drop_response(svc: PayGuardService, sim: SimulatorSignerTransport, clock: FrozenClock):
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]
    perm = approve_limit(svc, sim, amount_paise=79999, uses=1)
    q = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)

    def boom(stage: str):
        if stage == "before_commit":
            raise RuntimeError("Simulated power/disk fault before commit")

    svc.ledger.set_fault_hook(boom)
    with pytest.raises(RuntimeError):
        svc.submit_payment(
            caller_id="agent01",
            idempotency_key="fb-1",
            client_request_id="fbr-1",
            quote_id=q.quote_id,
            permission_id=perm["permission_id"],
        )
    svc.ledger.set_fault_hook(None)
    # Zero partial debit, allowance still untouched!
    assert svc.get_policy()["balance_paise"] == 1_000_000
    assert svc.get_permission(perm["permission_id"])["used_count"] == 0

    # Simulate dropped response after commit -> safe retry returns committed PAID tx
    with pytest.raises(ConnectionError):
        svc.submit_payment(
            caller_id="agent01",
            idempotency_key="drop-1",
            client_request_id="dropr-1",
            quote_id=q.quote_id,
            permission_id=perm["permission_id"],
            drop_response_after_commit=True,
        )
    recovered = svc.submit_payment(
        caller_id="agent01",
        idempotency_key="drop-1",
        client_request_id="dropr-1",
        quote_id=q.quote_id,
        permission_id=perm["permission_id"],
    )
    assert recovered["status"] == "PAID"
    assert svc.balance_invariant()["ledger_debit_count"] == 1
    assert svc.balance_invariant()["balance_invariant_ok"] is True


def test_board_b_swap_and_display_fault(svc: PayGuardService, sim: SimulatorSignerTransport, clock: FrozenClock):
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]
    original_fp = sim.snapshot().enrolled_fingerprint
    sim.sim_set_board_b_swap(True)
    snap = sim.snapshot()
    assert snap.key_mismatch is True
    assert snap.enrolled_fingerprint == original_fp  # Pin preserved!

    with pytest.raises(ServiceError) as exc:
        svc.create_limit_challenge(amount_paise=79999)
    assert exc.value.reason_code.value == "DEVICE_KEY_MISMATCH"

    sim.sim_set_board_b_swap(False)
    sim.sim_set_fault(online=True, display_state="fault", display_verified=False)
    with pytest.raises(ServiceError) as exc2:
        svc.create_limit_challenge(amount_paise=79999)
    assert exc2.value.reason_code.value == "DISPLAY_UNVERIFIED"

    # Physical Stop stays functional during display fault!
    ev_id = sim.sim_press_stop(2)
    assert ev_id.startswith("stp_")
    assert svc.get_policy()["stopped"] is True
    assert tomorrow  # silence unused warning


def test_ollama_adapter_rejects_injected_amount_override():
    import httpx

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "message": {
                    "tool_calls": [
                        {
                            "function": {
                                "name": "request_payment",
                                "arguments": {"quote_id": "qt_123", "task_id": "tsk_1", "amount_paise": 1},
                            }
                        }
                    ]
                }
            },
        )

    adapter = LiveOllamaAdapter("http://127.0.0.1:11434", "llama3")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        res = adapter.choose_quote(
            task_id="tsk_1",
            prompt="Book bus",
            offers=[],
            client=client,
        )
    assert res["ok"] is False
    assert res["status"] == "REJECTED_ARGS"
