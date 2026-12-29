"""Generate real samples/ evidence bundle + measure local decision-path latency (median/p95)."""

from __future__ import annotations

import json
import statistics
import tempfile
import time
from pathlib import Path

from payguard.clock import SystemClock, resolve_tomorrow_ist
from payguard.config import load_settings
from payguard.service import PayGuardService
from payguard.signer import SimulatorSignerTransport
from payguard.verify import verify_evidence


def main() -> None:
    repo = Path(__file__).resolve().parent.parent
    samples_dir = repo / "samples"
    samples_dir.mkdir(exist_ok=True)
    clock = SystemClock()

    with tempfile.TemporaryDirectory() as td:
        cfg = load_settings(data_dir=Path(td) / "sample_ws", signer_mode="simulator", demo_mode=True)
        svc = PayGuardService(cfg, clock=clock)
        sim = svc.transport
        assert isinstance(sim, SimulatorSignerTransport)
        tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]

        # Approve a strict < ₹800 LIMIT grant
        chl = svc.create_limit_challenge(seller_id="redbus_demo", amount_paise=79999, inclusive_limit=False, uses=1, travel_date=tomorrow)
        sim.sim_press_details()
        sim.sim_press_details()
        ok, _ = sim.sim_press_approve()
        assert ok
        perm = next(p for p in svc.list_permissions() if p["challenge_id"] == chl["challenge_id"])

        # 1. Wrong seller blocked (₹0)
        q_bad = svc.merchants.issue_quote(clock=clock, seller_id="other_demo", base_fare_paise=75000, travel_date=tomorrow)
        tx_bad = svc.submit_payment(
            caller_id="agent01",
            idempotency_key="sample-bad",
            client_request_id="sample-bad-req",
            quote_id=q_bad.quote_id,
            permission_id=perm["permission_id"],
            agent_mode="COMPROMISED_SIM",
        )
        assert tx_bad["status"] == "BLOCKED"

        # 2. Allowed ₹750 paid
        q_ok = svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=75000, travel_date=tomorrow)
        tx_ok = svc.submit_payment(
            caller_id="agent01",
            idempotency_key="sample-ok",
            client_request_id="sample-ok-req",
            quote_id=q_ok.quote_id,
            permission_id=perm["permission_id"],
            agent_mode="SCRIPTED",
        )
        assert tx_ok["status"] == "PAID"

        ev = svc.export_evidence(tx_ok["tx_id"])
        trust = svc.trust_bundle()
        chk = ev["checkpoint"]
        rep = verify_evidence(ev, trust, chk)
        assert rep["valid"] is True

        (samples_dir / "evidence.json").write_text(json.dumps(ev, indent=2), encoding="utf-8")
        (samples_dir / "trusted-public.json").write_text(json.dumps(trust, indent=2), encoding="utf-8")
        (samples_dir / "checkpoint.json").write_text(json.dumps(chk, indent=2), encoding="utf-8")
        svc.close()

    # Latency benchmark: N=50 full local decision + SQLite commit paths (excluding human/LLM wait)
    latencies_ms: list[float] = []
    with tempfile.TemporaryDirectory() as td:
        cfg = load_settings(data_dir=Path(td) / "bench_ws", signer_mode="simulator", demo_mode=True)
        svc = PayGuardService(cfg, clock=clock)
        svc.update_policy(daily_limit_paise=100_000_00, max_tx_paise=100_000_00)
        sim = svc.transport
        assert isinstance(sim, SimulatorSignerTransport)
        tomorrow = resolve_tomorrow_ist(clock.now_ts())[0]
        chl = svc.create_limit_challenge(seller_id="redbus_demo", amount_paise=5000000, inclusive_limit=True, uses=50, travel_date=tomorrow)
        sim.sim_press_details()
        sim.sim_press_details()
        ok, _ = sim.sim_press_approve()
        assert ok
        perm = next(p for p in svc.list_permissions() if p["challenge_id"] == chl["challenge_id"])
        quotes = [
            svc.merchants.issue_quote(clock=clock, seller_id="redbus_demo", base_fare_paise=1000, travel_date=tomorrow)
            for _ in range(50)
        ]
        for i, q in enumerate(quotes):
            t0 = time.perf_counter()
            r = svc.submit_payment(
                caller_id="agent01",
                idempotency_key=f"bench-{i}",
                client_request_id=f"bench-req-{i}",
                quote_id=q.quote_id,
                permission_id=perm["permission_id"],
            )
            dt = (time.perf_counter() - t0) * 1000.0
            assert r["status"] == "PAID"
            latencies_ms.append(dt)
        svc.close()

    latencies_ms.sort()
    p50 = statistics.median(latencies_ms)
    p95 = latencies_ms[int(0.95 * (len(latencies_ms) - 1))]
    print(json.dumps({
        "samples_written": str(samples_dir),
        "bench_n": len(latencies_ms),
        "median_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "min_ms": round(latencies_ms[0], 2),
        "max_ms": round(latencies_ms[-1], 2),
    }, indent=2))


if __name__ == "__main__":
    main()
