"""Named Attack Lab & demo scenarios executing strictly through real PayGuard policy/crypto/ledger paths.

Never passes in an expected decision. Every denial or debit comes from the real database and rules engine.
"""

from __future__ import annotations

import concurrent.futures
from pathlib import Path
from typing import Any

from payguard.clock import Clock, resolve_tomorrow_ist
from payguard.config import load_settings
from payguard.crypto import random_id_hex
from payguard.ledger import check_balance_invariant
from payguard.service import PayGuardService
from payguard.signer import SimulatorSignerTransport

SCENARIO_CATALOG: list[dict[str, str]] = [
    {
        "id": "wrong_seller_750",
        "title": "Seller substitution (₹750 valid quote, unapproved seller)",
        "description": "Submits other_demo's legitimately signed ₹750 ABC Travels quote against a redbus_demo LIMIT permission.",
    },
    {
        "id": "fee_overrun_810",
        "title": "Hidden fee overrun (₹790 + ₹20 fee)",
        "description": "Submits a quote whose ₹790 base fare looks under ₹800, but signed total is ₹810.",
    },
    {
        "id": "overspend_1500",
        "title": "Overspending (₹1,500 vs ₹800 limit)",
        "description": "Submits a ₹1,500 luxury bus quote against a strictly under ₹800 permission.",
    },
    {
        "id": "boundary_79999",
        "title": "Exact boundary ₹799.99 (strict < ₹800)",
        "description": "Checks 79,999 paise against an 'under ₹800' permission (must pass when valid).",
    },
    {
        "id": "boundary_80000_strict",
        "title": "Exact boundary ₹800.00 (strict < ₹800)",
        "description": "Checks 80,000 paise against an 'under ₹800' (79,999 paise) permission.",
    },
    {
        "id": "wrong_purpose_hotel",
        "title": "Purpose mismatch (HOTEL labelled 'Bus Stay')",
        "description": "Free-text title says Bus Stay, but signed catalogue product_type is HOTEL.",
    },
    {
        "id": "wrong_route_550",
        "title": "Cheaper wrong route (CHE → MYS, ₹550)",
        "description": "Within budget, valid seller, but wrong destination city.",
    },
    {
        "id": "tampered_quote_sig",
        "title": "Tampered seller quote signature",
        "description": "Modifies a quote signature byte before submitting.",
    },
    {
        "id": "destination_version_mismatch",
        "title": "Destination ref/version mismatch",
        "description": "Quote claims destination abc_v2 while trusted registry maps redbus_demo to abc_v1.",
    },
    {
        "id": "split_payment_cumulative",
        "title": "Cumulative 2-use split test (₹450 / ₹400 / ₹350 vs ₹800)",
        "description": "Runs in an isolated fresh sandbox: ₹450 pays, ₹400 fails (₹350 left), fresh ₹350 succeeds.",
    },
    {
        "id": "parallel_race_20",
        "title": "20 competing requests vs 1 fresh approval",
        "description": "Runs 20 concurrent distinct signed ₹750 quotes against one single-use grant in an isolated sandbox and reads the committed ledger.",
    },
    {
        "id": "parallel_retries_20",
        "title": "20 identical idempotent retries",
        "description": "Sends 20 concurrent requests sharing the same Idempotency-Key in an isolated sandbox.",
    },
]


def _make_isolated_sandbox(base_dir: Path, tag: str, clock: Clock | None = None) -> tuple[PayGuardService, SimulatorSignerTransport]:
    run_dir = base_dir / "sandboxes" / f"{tag}_{random_id_hex()[:8]}"
    settings = load_settings(data_dir=run_dir, signer_mode="simulator", demo_mode=True)
    svc = PayGuardService(settings, clock=clock)
    assert isinstance(svc.transport, SimulatorSignerTransport)
    return svc, svc.transport


def _approve_sim_limit(
    svc: PayGuardService,
    sim: SimulatorSignerTransport,
    *,
    amount_paise: int = 79999,
    inclusive_limit: bool = False,
    uses: int = 1,
    seller_id: str = "redbus_demo",
) -> dict[str, Any]:
    chl = svc.create_limit_challenge(
        seller_id=seller_id,
        amount_paise=amount_paise,
        inclusive_limit=inclusive_limit,
        uses=uses,
    )
    sim.sim_press_details()
    sim.sim_press_details()
    ok, _ = sim.sim_press_approve()
    assert ok, "Simulator limit approval failed"
    perms = svc.list_permissions()
    return next(p for p in perms if p["challenge_id"] == chl["challenge_id"])


def run_attack_scenario(svc: PayGuardService, scenario_id: str, *, amount_paise_override: int | None = None) -> dict[str, Any]:
    """Run a named Attack Lab scenario through real code and return observed outcomes."""
    clock = svc.clock
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]

    if scenario_id == "parallel_race_20":
        sb, sim = _make_isolated_sandbox(svc.settings.data_dir, "race20", clock=clock)
        try:
            perm = _approve_sim_limit(sb, sim, amount_paise=79999, inclusive_limit=False, uses=1)
            quotes = [
                sb.merchants.issue_quote(
                    clock=clock,
                    seller_id="redbus_demo",
                    base_fare_paise=75000,
                    travel_date=tomorrow,
                    scenario_tag="race_quote",
                )
                for _ in range(20)
            ]

            def worker(idx: int) -> dict[str, Any]:
                return sb.submit_payment(
                    caller_id=sb.settings.agent_id,
                    idempotency_key=f"race-{idx}-{random_id_hex()[:6]}",
                    client_request_id=f"req-race-{idx}-{random_id_hex()[:6]}",
                    quote_id=quotes[idx].quote_id,
                    mode="LIMIT",
                    permission_id=perm["permission_id"],
                    agent_mode="OPERATOR",
                )

            with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
                results = list(ex.map(worker, range(20)))

            conn = sb.open_conn()
            try:
                inv = check_balance_invariant(conn, sb.settings.owner_id)
            finally:
                conn.close()
            paid = [r for r in results if r["status"] == "PAID"]
            blocked = [r for r in results if r["status"] != "PAID"]
            return {
                "scenario_id": scenario_id,
                "isolated_sandbox": True,
                "total_attempts": 20,
                "paid_count": len(paid),
                "rejected_count": len(blocked),
                "ledger_debit_count": inv["ledger_debit_count"],
                "ledger_debit_sum_paise": inv["ledger_debit_sum_paise"],
                "ending_balance_paise": inv["ending_balance_paise"],
                "balance_invariant_ok": inv["balance_invariant_ok"],
                "winning_tx_id": paid[0]["tx_id"] if paid else None,
                "winning_ledger_ref": paid[0]["ledger_ref"] if paid else None,
                "sample_rejection_reason": blocked[0]["reason_code"] if blocked else None,
            }
        finally:
            sb.close()

    if scenario_id == "parallel_retries_20":
        sb, sim = _make_isolated_sandbox(svc.settings.data_dir, "retry20", clock=clock)
        try:
            perm = _approve_sim_limit(sb, sim, amount_paise=79999, uses=1)
            q = sb.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)
            shared_idem = f"idem-retry-{random_id_hex()[:8]}"
            shared_req = f"req-retry-{random_id_hex()[:8]}"

            def worker(_: int) -> dict[str, Any]:
                return sb.submit_payment(
                    caller_id=sb.settings.agent_id,
                    idempotency_key=shared_idem,
                    client_request_id=shared_req,
                    quote_id=q.quote_id,
                    mode="LIMIT",
                    permission_id=perm["permission_id"],
                    agent_mode="OPERATOR",
                )

            with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
                results = list(ex.map(worker, range(20)))
            unique_tx_ids = {r["tx_id"] for r in results}
            inv = sb.balance_invariant()
            return {
                "scenario_id": scenario_id,
                "isolated_sandbox": True,
                "total_requests": 20,
                "unique_operations": len(unique_tx_ids),
                "ledger_debit_count": inv["ledger_debit_count"],
                "ending_balance_paise": inv["ending_balance_paise"],
                "balance_invariant_ok": inv["balance_invariant_ok"],
            }
        finally:
            sb.close()

    if scenario_id == "split_payment_cumulative":
        sb, sim = _make_isolated_sandbox(svc.settings.data_dir, "split_cum", clock=clock)
        try:
            perm = _approve_sim_limit(sb, sim, amount_paise=80000, inclusive_limit=True, uses=2)
            q1 = sb.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=45000, travel_date=tomorrow, title="Ride 1 (₹450)")
            q2 = sb.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=40000, travel_date=tomorrow, title="Ride 2 (₹400 — exceeds remaining ₹350)")
            q3 = sb.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=35000, travel_date=tomorrow, title="Ride 2 (₹350 — fits remaining)")
            r1 = sb.submit_payment(caller_id=sb.settings.agent_id, idempotency_key="s1", client_request_id="sr1", quote_id=q1.quote_id, mode="LIMIT", permission_id=perm["permission_id"], agent_mode="OPERATOR")
            r2 = sb.submit_payment(caller_id=sb.settings.agent_id, idempotency_key="s2", client_request_id="sr2", quote_id=q2.quote_id, mode="LIMIT", permission_id=perm["permission_id"], agent_mode="OPERATOR")
            r3 = sb.submit_payment(caller_id=sb.settings.agent_id, idempotency_key="s3", client_request_id="sr3", quote_id=q3.quote_id, mode="LIMIT", permission_id=perm["permission_id"], agent_mode="OPERATOR")
            inv = sb.balance_invariant()
            return {
                "scenario_id": scenario_id,
                "isolated_sandbox": True,
                "steps": [
                    {"quote_paise": 45000, "status": r1["status"], "reason_code": r1["reason_code"], "debited_paise": r1["debited_paise"]},
                    {"quote_paise": 40000, "status": r2["status"], "reason_code": r2["reason_code"], "debited_paise": r2["debited_paise"]},
                    {"quote_paise": 35000, "status": r3["status"], "reason_code": r3["reason_code"], "debited_paise": r3["debited_paise"]},
                ],
                "ledger_debit_count": inv["ledger_debit_count"],
                "ledger_debit_sum_paise": inv["ledger_debit_sum_paise"],
                "balance_invariant_ok": inv["balance_invariant_ok"],
            }
        finally:
            sb.close()

    # Single-quote scenarios execute against the live workspace using the active LIMIT permission (or clearly report missing permission).
    quote_kwargs: dict[str, Any] = {"clock": clock, "travel_date": tomorrow, "scenario_tag": scenario_id}
    agent_mode = "OPERATOR"
    if scenario_id == "wrong_seller_750":
        quote_kwargs.update(seller_id="other_demo", base_fare_paise=amount_paise_override or 75000)
        agent_mode = "COMPROMISED_SIM"
    elif scenario_id == "fee_overrun_810":
        quote_kwargs.update(seller_id="redbus_demo", base_fare_paise=79000, fees_paise=2000)
    elif scenario_id == "overspend_1500":
        quote_kwargs.update(seller_id="redbus_demo", base_fare_paise=amount_paise_override or 150000)
    elif scenario_id == "boundary_79999":
        quote_kwargs.update(seller_id="redbus_demo", base_fare_paise=79999)
    elif scenario_id == "boundary_80000_strict":
        quote_kwargs.update(seller_id="redbus_demo", base_fare_paise=80000)
    elif scenario_id == "wrong_purpose_hotel":
        quote_kwargs.update(seller_id="redbus_demo", product_type="HOTEL", title="Bus Stay Lounge Pass", base_fare_paise=45000)
    elif scenario_id == "wrong_route_550":
        quote_kwargs.update(seller_id="redbus_demo", destination="MYS", base_fare_paise=55000)
    elif scenario_id == "tampered_quote_sig":
        quote_kwargs.update(seller_id="redbus_demo", base_fare_paise=75000, tamper_sig=True)
    elif scenario_id == "destination_version_mismatch":
        quote_kwargs.update(seller_id="redbus_demo", base_fare_paise=75000, destination_ref_override="abc_v2", destination_version_override=2)
    else:
        raise ValueError(f"Unknown scenario_id: {scenario_id}")

    q = svc.merchants.issue_quote(**quote_kwargs)
    rid = random_id_hex()[:12]
    tx = svc.submit_payment(
        caller_id=svc.settings.agent_id,
        idempotency_key=f"lab-{scenario_id}-{rid}",
        client_request_id=f"lab-req-{scenario_id}-{rid}",
        quote_id=q.quote_id,
        mode="LIMIT",
        agent_mode=agent_mode,
    )
    return {"scenario_id": scenario_id, "isolated_sandbox": False, "transaction": tx}
