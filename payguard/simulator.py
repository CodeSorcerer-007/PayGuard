"""Standalone local CLI driver for the isolated PayGuard simulator (second window).

Uses the exact owner credentials from PG_DATA_DIR/credentials.json over loopback HTTP.
No auto-approval; every button action requires explicit operator input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

from payguard.config import load_settings


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m payguard.simulator",
        description="Interactive local PayGuard Key simulator window (explicit actions only).",
    )
    parser.add_argument("--url", default=None, help="Backend URL (default http://127.0.0.1:PG_PORT)")
    parser.add_argument("--data-dir", type=Path, default=None, help="Workspace data dir holding credentials.json")
    parser.add_argument("--action", choices=("status", "details", "approve", "reject", "stop", "recover_hold", "swap_b", "unswap_b", "disconnect", "reconnect", "display_fault", "display_ok"))
    args = parser.parse_args()

    cfg = load_settings(data_dir=args.data_dir) if args.data_dir else load_settings()
    base = (args.url or f"http://127.0.0.1:{cfg.port}").rstrip("/")
    creds_path = cfg.credentials_path
    if not creds_path.exists():
        print(f"Credentials file not found: {creds_path}. Start the server or run workspace init first.", file=sys.stderr)
        return 1
    owner_token = json.loads(creds_path.read_text(encoding="utf-8"))["owner_token"]
    headers = {"Authorization": f"Bearer {owner_token}"}

    def send_action(act: str) -> None:
        if act == "status":
            r = httpx.get(f"{base}/api/device/status", headers=headers, timeout=5.0)
        else:
            r = httpx.post(f"{base}/api/simulator/action", headers=headers, json={"action": act}, timeout=5.0)
        print(json.dumps(r.json(), indent=2))

    if args.action:
        send_action(args.action)
        return 0

    print("PayGuard Simulator Key (explicit local operator control). Commands:")
    print("  s=status  d=details  a=approve  r=reject  x=STOP  h=recover_hold  b=swap_B  u=unswap_B  q=quit")
    mapping = {
        "s": "status",
        "d": "details",
        "a": "approve",
        "r": "reject",
        "x": "stop",
        "h": "recover_hold",
        "b": "swap_b",
        "u": "unswap_b",
    }
    while True:
        try:
            cmd = input("sim> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 0
        if cmd == "q":
            return 0
        if cmd in mapping:
            send_action(mapping[cmd])
        else:
            print("Unknown command.")


if __name__ == "__main__":
    raise SystemExit(main())
