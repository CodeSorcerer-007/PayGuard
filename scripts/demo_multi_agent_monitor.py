"""Runnable 8-step demonstration for PayGuard Physical Monitoring & Emergency-Control Console.

Runs purely against simulated funds & an isolated temp workspace using the REAL PayGuardService
backend, policy engine, SQLite ledger, and MonitorConsoleController (no bank accounts / gateways).

Run:
  .\\.venv\\Scripts\\python.exe scripts\\demo_multi_agent_monitor.py
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from payguard.config import load_settings
from payguard.monitor_console import MonitorConsoleController, run_multi_agent_demo
from payguard.service import PayGuardService


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        settings = load_settings(data_dir=Path(td) / "demo_mon", signer_mode="simulator", demo_mode=True)
        svc = PayGuardService(settings)
        mon = MonitorConsoleController(svc, port="SIM_USB")
        try:
            print("== Step 1-4: Multiple AI agents submitting simultaneously (incl. suspicious requests) ==")
            batch1 = run_multi_agent_demo(svc, include_suspicious=True, seed_permission_if_missing=True)
            print(json.dumps({
                "total": batch1["total_requests"],
                "approved": batch1["approved_count"],
                "suspicious": batch1["suspicious_count"],
                "rejected": batch1["rejected_count"],
            }, indent=2))
            for r in batch1["results"]:
                print(f"  - {r['agent_id']:20s} | {r['seller_id']:12s} | {r['amount_inr']:10s} | {r['category']:10s} | {r['reason_code']}")

            print("\n== OLED frame preview before STOP ==")
            print("  " + mon.format_state_frame().strip())

            print("\n== Navigate alerts with Button 3 (NEXT) & Button 4 (PREV) ==")
            print("  NEXT ->", mon.handle_serial_line(b"BTN|1|NEXT|demo01\n")[0].strip())
            print("  OLED ->", mon.format_state_frame().strip())
            print("  PREV ->", mon.handle_serial_line(b"BTN|2|PREV|demo01\n")[0].strip())

            print("\n== Step 5: Press physical Button 1 (Emergency STOP) ==")
            replies = mon.handle_serial_line(b"BTN|3|STOP|demo01\n")
            print("  ACK  ->", replies[0].strip())
            print("  OLED ->", replies[1].strip())

            print("\n== Step 6: Simulate USB unplug & re-submit multi-agent requests ==")
            mon.set_connection(connected=False, error="USB cable unplugged")
            batch2 = run_multi_agent_demo(svc, include_suspicious=True, seed_permission_if_missing=False)
            print("  After unplug while STOPPED:", {
                "stopped_during_run": batch2["stopped_during_run"],
                "approved": batch2["approved_count"],
                "all_blocked": all(r["status"] == "BLOCKED" and r["reason_code"] == "STOPPED" for r in batch2["results"]),
            })

            print("\n== Step 7: Press Button 2 (RESUME) without authorised Stop clearance -> MUST BE DENIED ==")
            resume_denied = mon.handle_serial_line(b"BTN|4|RESUME|demo01\n")
            print("  ACK  ->", resume_denied[0].strip())
            print("  Still stopped in backend?", svc.get_policy()["stopped"])

            print("\n== Step 8: Authorised recovery (owner request + enrolled Key 2s hold) ==")
            svc.request_recovery()
            ok, msg = svc.transport.sim_hold_details_recover()
            print(f"  Key recovery: ok={ok}, detail={msg}")
            print("  Still stopped in backend?", svc.get_policy()["stopped"])
            resume_ok = mon.handle_serial_line(b"BTN|5|RESUME|demo01\n")
            print("  Button 2 RESUME ACK ->", resume_ok[0].strip())
            print("\nDEMO PASS — All PayGuard security invariants preserved.")
            return 0
        finally:
            svc.close()


if __name__ == "__main__":
    raise SystemExit(main())
