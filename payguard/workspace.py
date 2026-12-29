"""Safe isolated workspace initializer preserving prior runs and evidence."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from payguard.auth import load_or_create_credentials
from payguard.config import load_settings
from payguard.service import PayGuardService


def init_workspace(target_dir: Path, *, signer_mode: str = "simulator") -> dict[str, str]:
    if target_dir.exists() and (target_dir / "payguard.db").exists():
        raise FileExistsError(f"Workspace already exists at {target_dir}. Choose a new directory to preserve prior runs.")
    cfg = load_settings(data_dir=target_dir, signer_mode=signer_mode, demo_mode=True)
    svc = PayGuardService(cfg)
    try:
        creds = load_or_create_credentials(cfg.credentials_path)
        svc.audit.write_checkpoint_file(created_at=svc.clock.now_ts())
        return {
            "data_dir": str(target_dir.resolve()),
            "db_path": str(cfg.db_path.resolve()),
            "trust_path": str(cfg.trust_path.resolve()),
            "checkpoint_path": str(cfg.checkpoint_path.resolve()),
            "credentials_path": str(cfg.credentials_path.resolve()),
            "owner_token_prefix": creds.owner_token[:12] + "...",
        }
    finally:
        svc.close()


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m payguard.workspace")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Create a fresh isolated demo workspace")
    p_init.add_argument("--dir", type=Path, required=True, help="New workspace directory")
    p_init.add_argument("--signer-mode", choices=("simulator", "serial"), default="simulator")
    args = parser.parse_args()
    out = init_workspace(args.dir, signer_mode=args.signer_mode)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
