"""Tests for agent cap-increase review and explicit Key-approved limit escalation."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from payguard.agent import evaluate_offers_for_limit
from payguard.api import create_app
from payguard.config import load_settings
from payguard.signer import SimulatorSignerTransport


def _make_client(tmp_path: Path) -> tuple[TestClient, object, str, str]:
    cfg = load_settings(
        data_dir=tmp_path / "cap_ws",
        signer_mode="simulator",
        demo_mode=True,
        local_demo_bootstrap=False,
    )
    app = create_app(cfg)
    client = TestClient(app)
    client.__enter__()
    creds = app.state.creds
    return client, app.state.service, creds.owner_token, creds.agent_token


def _login(client: TestClient, token: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"token": token})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def test_evaluate_offers_excludes_unapproved_and_wrong_scope_and_respects_boundary() -> None:
    offers = [
        {"quote_id": "q_unapp", "seller_id": "other_demo", "product_type": "BUS", "origin": "CHE", "destination": "BLR", "total_paise": 75000, "is_paid": False, "expires_at": 9999999999},
        {"quote_id": "q_mys", "seller_id": "redbus_demo", "product_type": "BUS", "origin": "CHE", "destination": "MYS", "total_paise": 55000, "is_paid": False, "expires_at": 9999999999},
        {"quote_id": "q_1000", "seller_id": "redbus_demo", "product_type": "BUS", "origin": "CHE", "destination": "BLR", "total_paise": 100000, "is_paid": False, "expires_at": 9999999999},
        {"quote_id": "q_1250", "seller_id": "redbus_demo", "product_type": "BUS", "origin": "CHE", "destination": "BLR", "total_paise": 125000, "is_paid": False, "expires_at": 9999999999},
    ]
    res = evaluate_offers_for_limit(
        offers,
        preferred_seller="redbus_demo",
        purpose="BUS",
        origin="CHE",
        destination="BLR",
        limit_paise=80000,
        inclusive_limit=True,
        max_tx_paise=200000,
        daily_remaining_paise=200000,
        now_ts=100,
    )
    assert res["status"] == "LIMIT_TOO_LOW"
    assert res["requires_owner_approval"] is True
    assert res["proposed_cap_paise"] == 100000
    assert res["lowest_above_limit"]["quote_id"] == "q_1000"
    assert res["lowest_above_limit"]["delta_paise"] == 20000
    assert res["excluded_unapproved_count"] == 1
    assert res["excluded_unapproved_cheapest_paise"] == 75000
    assert res["excluded_wrong_scope_count"] == 1

    # Strict vs inclusive boundary check on ₹1,000 exact
    strict_res = evaluate_offers_for_limit(offers, limit_paise=100000, inclusive_limit=False, now_ts=100)
    assert strict_res["status"] == "LIMIT_TOO_LOW"
    incl_res = evaluate_offers_for_limit(offers, limit_paise=100000, inclusive_limit=True, now_ts=100)
    assert incl_res["status"] == "MATCH_FOUND"
    assert incl_res["matching_within_limit"][0]["quote_id"] == "q_1000"


def test_cap_increase_end_to_end_requires_owner_and_key_approval(tmp_path: Path) -> None:
    client, svc, owner_tok, agent_tok = _make_client(tmp_path)
    try:
        hdr = _login(client, owner_tok)
        # 1. Owner asks for under ₹800 and signs the ₹799.99 permission on Key
        t = client.post("/api/tasks", json={"prompt": "Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹800."}, headers=hdr)
        assert t.status_code == 200, t.text
        task = t.json()
        assert task["limit_paise"] == 79999

        chl = client.post(
            "/api/permissions",
            json={
                "task_id": task["task_id"],
                "seller_id": task["seller_id"],
                "purpose": task["purpose"],
                "origin": task["origin"],
                "destination": task["destination"],
                "travel_date": task["travel_date"],
                "passengers": task["passengers"],
                "amount_paise": 79999,
                "inclusive_limit": False,
                "uses": 1,
            },
            headers=hdr,
        )
        assert chl.status_code == 200, chl.text
        assert isinstance(svc.transport, SimulatorSignerTransport)
        svc.transport.sim_press_details()
        svc.transport.sim_press_details()
        ok, msg = svc.transport.sim_press_approve(require_all_pages=True)
        assert ok, msg
        old_perm = next(p for p in svc.list_permissions() if p["challenge_id"] == chl.json()["challenge_id"])

        # 2. High-demand review: nothing fits under ₹799.99; lowest approved offer is ₹1,000
        rev = client.post(
            "/api/agent/review",
            json={"task_id": task["task_id"], "permission_id": old_perm["permission_id"], "high_demand_demo": True},
            headers=hdr,
        )
        assert rev.status_code == 200, rev.text
        rev_data = rev.json()
        assert rev_data["status"] == "LIMIT_TOO_LOW"
        assert rev_data["proposed_cap_paise"] == 100000
        assert rev_data["excluded_unapproved_count"] == 1
        batch_ts = rev_data["batch_issued_at"]
        q_1000 = rev_data["lowest_above_limit"]["quote_id"]
        q_other = next(o["quote_id"] for o in rev_data["offers"] if o["seller_id"] == "other_demo")

        # 3. Old ₹799.99 permission still rejects ₹1,000 (no silent bypass!)
        blocked = client.post(
            "/api/transactions",
            json={"quote_id": q_1000, "task_id": task["task_id"], "permission_id": old_perm["permission_id"], "mode": "LIMIT"},
            headers={**hdr, "Idempotency-Key": "cap-old-1"},
        )
        assert blocked.status_code == 200, blocked.text
        assert blocked.json()["status"] == "BLOCKED"
        assert blocked.json()["reason_code"] == "LIMIT_EXCEEDED"

        # 4. Daily limit & policy-cap guards enforced on request-cap-increase
        over_daily = client.post(
            "/api/agent/request-cap-increase",
            json={"task_id": task["task_id"], "proposed_cap_paise": 250000, "previous_permission_id": old_perm["permission_id"]},
            headers=hdr,
        )
        assert over_daily.status_code == 400
        assert over_daily.json()["reason_code"] == "DAILY_LIMIT_EXCEEDED"

        # Tighten max_tx_paise to ₹900 -> proposing ₹1,000 requires explicit raise_policy_cap=True
        client.patch("/api/policy", json={"max_tx_paise": 90000}, headers=hdr)
        needs_pol = client.post(
            "/api/agent/request-cap-increase",
            json={"task_id": task["task_id"], "proposed_cap_paise": 100000, "previous_permission_id": old_perm["permission_id"]},
            headers=hdr,
        )
        assert needs_pol.status_code == 400
        assert needs_pol.json()["reason_code"] == "POLICY_TIGHTENED"

        # 5. Agent role cannot request a cap increase (owner-only!)
        ag_hdr = _login(client, agent_tok)
        ag_deny = client.post(
            "/api/agent/request-cap-increase",
            json={"task_id": task["task_id"], "proposed_cap_paise": 100000, "raise_policy_cap": True},
            headers=ag_hdr,
        )
        assert ag_deny.status_code == 403

        # 6. Owner explicitly consents to cap increase + policy cap update -> creates unsigned Key challenge
        hdr = _login(client, owner_tok)
        inc = client.post(
            "/api/agent/request-cap-increase",
            json={
                "task_id": task["task_id"],
                "proposed_cap_paise": 100000,
                "inclusive_limit": True,
                "previous_permission_id": old_perm["permission_id"],
                "raise_policy_cap": True,
            },
            headers=hdr,
        )
        assert inc.status_code == 200, inc.text
        new_chl_id = inc.json()["challenge_id"]
        assert all(p["challenge_id"] != new_chl_id for p in svc.list_permissions())

        # Approve new ₹1,000 permission on the Key
        svc.transport.sim_press_details()
        svc.transport.sim_press_details()
        ok2, msg2 = svc.transport.sim_press_approve(require_all_pages=True)
        assert ok2, msg2
        new_perm = next(p for p in svc.list_permissions() if p["challenge_id"] == new_chl_id)
        assert new_perm["signed_amount_paise"] == 100000

        # 7. Re-search with new ₹1,000 permission -> MATCH_FOUND!
        rev2 = client.post(
            "/api/agent/review",
            json={"task_id": task["task_id"], "permission_id": new_perm["permission_id"], "min_issued_at": batch_ts},
            headers=hdr,
        )
        assert rev2.status_code == 200, rev2.text
        assert rev2.json()["status"] == "MATCH_FOUND"
        assert rev2.json()["matching_within_limit"][0]["quote_id"] == q_1000

        # 8. Unapproved cheaper seller still BLOCKED; ₹1,000 approved seller PAID!
        bad_seller = client.post(
            "/api/transactions",
            json={"quote_id": q_other, "task_id": task["task_id"], "permission_id": new_perm["permission_id"], "mode": "LIMIT"},
            headers={**hdr, "Idempotency-Key": "cap-other-1"},
        )
        assert bad_seller.json()["status"] == "BLOCKED"
        assert bad_seller.json()["reason_code"] == "SELLER_NOT_ALLOWED"

        paid = client.post(
            "/api/transactions",
            json={"quote_id": q_1000, "task_id": task["task_id"], "permission_id": new_perm["permission_id"], "mode": "LIMIT"},
            headers={**hdr, "Idempotency-Key": "cap-ok-1"},
        )
        assert paid.json()["status"] == "PAID"
        assert paid.json()["debited_paise"] == 100000

        # 9. Audit trail records both negotiation steps
        ev_types = {e["event_type"] for e in svc.list_security_events(after_seq=0, limit=100)}
        assert "AGENT_LIMIT_TOO_LOW" in ev_types
        assert "CAP_INCREASE_REQUESTED" in ev_types

        # 10. Emergency STOP blocks cap-increase requests
        client.post("/api/stop", json={"reason": "Test stop"}, headers=hdr)
        stopped_res = client.post(
            "/api/agent/request-cap-increase",
            json={"task_id": task["task_id"], "proposed_cap_paise": 100000},
            headers=hdr,
        )
        assert stopped_res.status_code == 409
        assert stopped_res.json()["reason_code"] == "STOPPED"
    finally:
        client.__exit__(None, None, None)
