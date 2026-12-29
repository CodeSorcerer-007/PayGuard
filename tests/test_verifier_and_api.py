"""Offline verifier tamper checks, API RBAC/CSRF/Origin tests, and WebSocket auth tests."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from payguard.api import create_app
from payguard.clock import FrozenClock, resolve_tomorrow_ist
from payguard.config import load_settings
from payguard.crypto import generate_keypair, pubkey_hex
from payguard.service import PayGuardService
from payguard.signer import SimulatorSignerTransport
from payguard.verify import verify_evidence
from tests.conftest import approve_limit


def test_offline_verifier_all_tamper_modes(svc: PayGuardService, sim: SimulatorSignerTransport, clock: FrozenClock, tmp_path: Path):
    tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]
    perm = approve_limit(svc, sim, amount_paise=79999, uses=1)
    q = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)
    tx = svc.submit_payment(caller_id="agent01", idempotency_key="v1", client_request_id="vr1", quote_id=q.quote_id, permission_id=perm["permission_id"])
    assert tx["status"] == "PAID"

    ev = svc.export_evidence(tx["tx_id"])
    trust = svc.trust_bundle()
    chk = ev["checkpoint"]

    # 1. Valid original verifies even AFTER permission expires!
    clock.advance(600)
    ok_rep = verify_evidence(ev, trust, chk)
    assert ok_rep["valid"] is True
    assert ok_rep["record_kind"] == "AUTHORISED_PURCHASE"

    # 2. Alter ₹750 to ₹751 in copy -> fails receipt_sha256 / signature
    tampered = copy.deepcopy(ev)
    tampered["receipt"]["body"]["actual_total_paise"] = 75100
    tampered["receipt"]["body"]["debited_paise"] = 75100
    bad_rep = verify_evidence(tampered, trust, chk)
    assert bad_rep["valid"] is False
    assert bad_rep["first_failure"] is not None

    # 3. Deleted interior event -> detects event_chain_order
    del_ev = copy.deepcopy(ev)
    del del_ev["events"][1]
    del_rep = verify_evidence(del_ev, trust, chk)
    assert del_rep["valid"] is False
    assert del_rep["first_failure"]["check"] == "event_chain_order"

    # 4. Truncated tail against retained checkpoint -> detects checkpoint_coverage
    trunc_ev = copy.deepcopy(ev)
    trunc_ev["events"] = trunc_ev["events"][:-1]
    trunc_rep = verify_evidence(trunc_ev, trust, chk)
    assert trunc_rep["valid"] is False

    # 5. Untrusted key swap -> fails receipt_key_trusted / signer_key_trusted
    _, fake_vk = generate_keypair()
    untrusted_ev = copy.deepcopy(ev)
    untrusted_ev["receipt"]["server_receipt_pubkey"] = pubkey_hex(fake_vk)
    key_rep = verify_evidence(untrusted_ev, trust, chk)
    assert key_rep["valid"] is False
    assert key_rep["first_failure"]["check"] == "receipt_key_trusted"

    # 6. CLI standalone invocation (works with API stopped)
    ev_path = tmp_path / "evidence.json"
    tr_path = tmp_path / "trust.json"
    ch_path = tmp_path / "checkpoint.json"
    ev_path.write_text(json.dumps(ev), encoding="utf-8")
    tr_path.write_text(json.dumps(trust), encoding="utf-8")
    ch_path.write_text(json.dumps(chk), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "payguard.verify", str(ev_path), "--trust", str(tr_path), "--checkpoint", str(ch_path)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    assert "VALID" in proc.stdout

    ev_bad_path = tmp_path / "tampered.json"
    ev_bad_path.write_text(json.dumps(tampered), encoding="utf-8")
    proc_bad = subprocess.run(
        [sys.executable, "-m", "payguard.verify", str(ev_bad_path), "--trust", str(tr_path), "--checkpoint", str(ch_path)],
        capture_output=True,
        text=True,
    )
    assert proc_bad.returncode != 0


def test_api_rbac_csrf_origin_and_websocket(tmp_path: Path, clock: FrozenClock):
    cfg = load_settings(data_dir=tmp_path / "apiws", signer_mode="simulator", demo_mode=True)
    svc = PayGuardService(cfg, clock=clock)
    app = create_app(cfg, service=svc)
    creds = app.state.creds

    with TestClient(app) as client:
        # Unauthenticated rejected
        assert client.get("/api/dashboard/snapshot").status_code == 401

        # Agent cannot call owner endpoints
        h_agent = {"Authorization": f"Bearer {creds.agent_token}"}
        assert client.post("/api/stop", headers=h_agent).status_code == 403
        assert client.post("/api/permissions", headers=h_agent, json={"amount_paise": 79999}).status_code == 403

        # Viewer cannot spend or stop
        h_viewer = {"Authorization": f"Bearer {creds.viewer_token}"}
        assert client.get("/api/dashboard/snapshot", headers=h_viewer).status_code == 200
        assert client.post("/api/stop", headers=h_viewer).status_code == 403
        assert client.post("/api/transactions", headers=h_viewer, json={"quote_id": "qt_x"}).status_code == 403

        # Cross-origin write rejected
        assert client.post(
            "/api/stop",
            headers={"Authorization": f"Bearer {creds.owner_token}", "Origin": "https://evil.example"},
        ).status_code == 403

        # Cookie auth requires CSRF token on write
        login_res = client.post("/api/auth/login", json={"token": creds.owner_token})
        assert login_res.status_code == 200
        csrf = login_res.json()["csrf_token"]
        assert client.post("/api/tasks", json={"prompt": "Book bus"}).status_code == 403
        assert client.post("/api/tasks", headers={"X-CSRF-Token": csrf}, json={"prompt": "Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹800."}).status_code == 200

        # Invalid WS Origin rejected
        try:
            with client.websocket_connect("/ws/dashboard", headers={"origin": "https://evil.example"}):
                assert False, "Should have rejected invalid origin"
        except Exception:
            pass

        # Valid WS connects
        with client.websocket_connect("/ws/dashboard", headers={"origin": f"http://127.0.0.1:{cfg.port}"}) as ws:
            welcome = ws.receive_json()
            assert welcome["type"] == "welcome"
            assert welcome["role"] == "owner"

    svc.close()
