"""Append-only SHA-256 hash-chained audit events, signed receipts, checkpoints, and evidence export."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from nacl.signing import SigningKey

from payguard.canonical import canonical_json_bytes, canonical_json_str, sha256_hex
from payguard.crypto import load_or_create_seed_file, pubkey_hex, random_id_hex, sign_tagged_object
from payguard.db import immediate_tx

GENESIS_HASH = "0" * 64


class AuditLog:
    """Manages hash-chained security events, server receipt signing key, and checkpoint exports."""

    def __init__(self, conn: sqlite3.Connection, keys_dir: Path, checkpoint_path: Path | None = None) -> None:
        self._conn = conn
        self._receipt_sk: SigningKey = load_or_create_seed_file(keys_dir / "server_receipt.seed")
        self._checkpoint_path = checkpoint_path

    @property
    def receipt_pubkey_hex(self) -> str:
        return pubkey_hex(self._receipt_sk.verify_key)

    @property
    def receipt_fingerprint(self) -> str:
        return sha256_hex(bytes(self._receipt_sk.verify_key))

    def append_event_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        event_type: str,
        owner_id: str,
        actor: str,
        outcome: str,
        reason_code: str,
        created_at: int,
        entity_type: str | None = None,
        entity_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append one hash-chained event inside an active BEGIN IMMEDIATE transaction."""
        last = conn.execute(
            "SELECT seq, event_hash FROM security_events ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        if last is None:
            seq = 1
            prev_hash = GENESIS_HASH
        else:
            seq = int(last["seq"]) + 1
            prev_hash = str(last["event_hash"])

        event_id = f"evt_{random_id_hex()[:16]}"
        body: dict[str, Any] = {
            "seq": seq,
            "event_id": event_id,
            "event_type": event_type,
            "owner_id": owner_id,
            "actor": actor,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "outcome": outcome,
            "reason_code": reason_code,
            "prev_hash": prev_hash,
            "created_at": created_at,
            "details": details or {},
        }
        event_hash = sha256_hex(canonical_json_bytes(body))
        body_json = canonical_json_str(body)

        conn.execute(
            """
            INSERT INTO security_events (
                seq, event_id, event_type, owner_id, actor, entity_type,
                entity_id, outcome, reason_code, prev_hash, event_hash,
                body_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                seq,
                event_id,
                event_type,
                owner_id,
                actor,
                entity_type,
                entity_id,
                outcome,
                reason_code,
                prev_hash,
                event_hash,
                body_json,
                created_at,
            ),
        )
        return {**body, "event_hash": event_hash}

    def append_event(self, **kwargs: Any) -> dict[str, Any]:
        with immediate_tx(self._conn):
            return self.append_event_in_tx(self._conn, **kwargs)

    def create_receipt_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        tx_id: str,
        owner_id: str,
        event: dict[str, Any],
        receipt_body: dict[str, Any],
        created_at: int,
    ) -> dict[str, Any]:
        """Create and sign a receipt bound to the committed transaction event hash."""
        receipt_id = f"rcp_{random_id_hex()[:16]}"
        full_body = {
            "receipt_id": receipt_id,
            "tx_id": tx_id,
            "event_seq": event["seq"],
            "event_hash": event["event_hash"],
            **receipt_body,
        }
        r_bytes = canonical_json_bytes(full_body)
        r_sha = sha256_hex(r_bytes)
        r_json = r_bytes.decode("utf-8")
        sig_hex = sign_tagged_object(self._receipt_sk, "RECEIPT_V1", full_body)

        conn.execute(
            """
            INSERT INTO receipts (
                receipt_id, tx_id, owner_id, event_seq, event_hash,
                receipt_json, receipt_sha256, server_receipt_sig,
                server_receipt_pubkey, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                receipt_id,
                tx_id,
                owner_id,
                event["seq"],
                event["event_hash"],
                r_json,
                r_sha,
                sig_hex,
                self.receipt_pubkey_hex,
                created_at,
            ),
        )
        return {
            "receipt_id": receipt_id,
            "receipt_sha256": r_sha,
            "server_receipt_sig": sig_hex,
            "server_receipt_pubkey": self.receipt_pubkey_hex,
            "body": full_body,
        }

    def build_checkpoint(self, *, created_at: int) -> dict[str, Any]:
        last = self._conn.execute(
            "SELECT seq, event_hash FROM security_events ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        if last is None:
            head_seq = 0
            head_hash = GENESIS_HASH
        else:
            head_seq = int(last["seq"])
            head_hash = str(last["event_hash"])
        body = {
            "checkpoint_id": f"chk_{random_id_hex()[:12]}",
            "head_seq": head_seq,
            "head_hash": head_hash,
            "created_at": created_at,
            "server_receipt_pubkey": self.receipt_pubkey_hex,
        }
        sig = sign_tagged_object(self._receipt_sk, "CHECKPOINT_V1", body)
        checkpoint = {
            "type": "CHECKPOINT_V1",
            "body": body,
            "signature_hex": sig,
        }
        return checkpoint

    def write_checkpoint_file(self, *, created_at: int, path: Path | None = None) -> dict[str, Any]:
        chk = self.build_checkpoint(created_at=created_at)
        target = path or self._checkpoint_path
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(chk, indent=2, sort_keys=False), encoding="utf-8")
        return chk

    def export_evidence(self, *, tx_id: str, owner_id: str, created_at: int) -> dict[str, Any]:
        """Export portable JSON evidence bundle + ordered event chain through a signed checkpoint."""
        tx_row = self._conn.execute(
            "SELECT * FROM transactions WHERE tx_id = ? AND owner_id = ?",
            (tx_id, owner_id),
        ).fetchone()
        if tx_row is None:
            raise KeyError(f"Transaction not found for owner: {tx_id}")

        rcp_row = self._conn.execute(
            "SELECT * FROM receipts WHERE tx_id = ? AND owner_id = ?",
            (tx_id, owner_id),
        ).fetchone()
        if rcp_row is None:
            raise KeyError(f"No receipt found for transaction: {tx_id}")

        # Build checkpoint at current head so verifier checks full chain through this receipt.
        checkpoint = self.build_checkpoint(created_at=created_at)
        head_seq = int(checkpoint["body"]["head_seq"])
        event_rows = self._conn.execute(
            "SELECT seq, body_json, event_hash FROM security_events WHERE seq <= ? ORDER BY seq ASC",
            (head_seq,),
        ).fetchall()
        events_chain = [
            {
                "body": json.loads(r["body_json"]),
                "event_hash": r["event_hash"],
            }
            for r in event_rows
        ]

        receipt_body = json.loads(rcp_row["receipt_json"])
        quote_row = None
        if tx_row["quote_id"]:
            quote_row = self._conn.execute(
                "SELECT * FROM quotes WHERE quote_id = ?", (tx_row["quote_id"],)
            ).fetchone()
        perm_row = None
        if tx_row["permission_id"]:
            perm_row = self._conn.execute(
                "SELECT * FROM permissions WHERE permission_id = ?", (tx_row["permission_id"],)
            ).fetchone()
        ledger_row = self._conn.execute(
            "SELECT * FROM ledger_entries WHERE tx_id = ?", (tx_id,)
        ).fetchone()

        evidence: dict[str, Any] = {
            "format": "PAYGUARD_EVIDENCE_V1",
            "environment": "demo",
            "exported_at": created_at,
            "receipt": {
                "type": "RECEIPT_V1",
                "body": receipt_body,
                "receipt_sha256": rcp_row["receipt_sha256"],
                "signature_hex": rcp_row["server_receipt_sig"],
                "server_receipt_pubkey": rcp_row["server_receipt_pubkey"],
            },
            "authorisation": (
                {
                    "available": True,
                    "permission_id": perm_row["permission_id"],
                    "mode": perm_row["mode"],
                    "key_fingerprint": perm_row["key_fingerprint"],
                    "payload_ascii": perm_row["payload_ascii"],
                    "signature_hex": perm_row["signature_hex"],
                    "inclusive_limit": bool(perm_row["inclusive_limit"]),
                    "issued_at": int(perm_row["issued_at"]),
                    "expires_at": int(perm_row["expires_at"]),
                }
                if perm_row is not None
                else {
                    "available": False,
                    "reason": "No signed permission was attached or accepted for this attempt.",
                }
            ),
            "quote": (
                {
                    "available": True,
                    "quote_id": quote_row["quote_id"],
                    "seller_id": quote_row["seller_id"],
                    "body": json.loads(quote_row["body_json"]),
                    "quote_sha256": quote_row["quote_sha256"],
                    "signature_hex": quote_row["signature_hex"],
                }
                if quote_row is not None
                else {"available": False, "reason": "No seller quote attached."}
            ),
            "ledger": (
                {
                    "debited": True,
                    "ledger_ref": ledger_row["ledger_ref"],
                    "amount_paise": int(ledger_row["amount_paise"]),
                    "balance_before_paise": int(ledger_row["balance_before_paise"]),
                    "balance_after_paise": int(ledger_row["balance_after_paise"]),
                    "committed_at": int(ledger_row["committed_at"]),
                    "ist_day": ledger_row["ist_day"],
                }
                if ledger_row is not None
                else {
                    "debited": False,
                    "ledger_ref": None,
                    "amount_paise": 0,
                    "reason": "No debit was committed for this attempt.",
                }
            ),
            "events": events_chain,
            "checkpoint": checkpoint,
        }
        return evidence

    def build_trust_bundle(self, *, device_info: dict[str, Any] | None, merchants_map: dict[str, dict[str, Any]], created_at: int) -> dict[str, Any]:
        signers: dict[str, dict[str, Any]] = {}
        if device_info and device_info.get("pubkey_hex"):
            signers[device_info["key_fingerprint"]] = {
                "key_fingerprint": device_info["key_fingerprint"],
                "pubkey_hex": device_info["pubkey_hex"],
                "role": device_info.get("role", "terminal"),
                "label": device_info.get("device_label", "PayGuard Key"),
            }
        return {
            "format": "PAYGUARD_TRUST_V1",
            "environment": "demo",
            "created_at": created_at,
            "signers": signers,
            "merchants": merchants_map,
            "server_receipt_key": {
                "role": "server_receipt",
                "pubkey_hex": self.receipt_pubkey_hex,
                "key_fingerprint": self.receipt_fingerprint,
            },
        }
