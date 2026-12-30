"""Transactional PayGuard orchestrator bridging DB, policy, ledger, audit, signer, and WS events."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from payguard.audit import AuditLog
from payguard.canonical import (
    canonical_json_str,
    format_inr_paise,
    sha256_hex,
    validate_paise,
)
from payguard.clock import Clock, SystemClock, ist_day_bounds_utc, resolve_tomorrow_ist
from payguard.config import Settings
from payguard.crypto import (
    build_recovery_record,
    fingerprint_pubkey_hex,
    random_id_hex,
    verify_signature,
    verify_tagged_object,
)
from payguard.db import apply_migrations, connect_db, immediate_tx
from payguard.events import EventHub
from payguard.ledger import LedgerError, MockBankLedger, check_balance_invariant
from payguard.merchants import MerchantRegistry
from payguard.policy import (
    DeviceTrustState,
    OwnerPolicyState,
    PermissionRecord,
    PolicyDecision,
    QuoteRecord,
    RiskRulesConfig,
    evaluate_payment,
    evaluate_risk_rules,
)
from payguard.protocol import PG2Payload, parse_pg2_payload
from payguard.reasons import REASON_DESCRIPTIONS, ReasonCode
from payguard.signer import (
    SerialSignerTransport,
    SignerCallbacks,
    SignerSnapshot,
    SignerTransport,
    SimulatorSignerTransport,
)

DEFAULT_STARTING_BALANCE_PAISE = 1_000_000  # ₹10,000.00
DEFAULT_DAILY_LIMIT_PAISE = 200_000  # ₹2,000.00
DEFAULT_MAX_TX_PAISE = 200_000  # ₹2,000.00
DEFAULT_PERMISSION_TTL_S = 300  # 5 min strict digital payment time lock
STRICT_TIME_LOCK_MAX_S = 300  # 5 min hard ceiling (cannot be extended)
DEFAULT_REVIEW_TTL_S = 60  # 60 sec
DEFAULT_COOLING_SECONDS = 900  # 15 min mandatory high-risk cooling period
DEFAULT_HIGH_AMOUNT_THRESHOLD_PAISE = 120_000  # ₹1,200.00


class ServiceError(RuntimeError):
    def __init__(self, reason_code: ReasonCode, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.message = message
        self.status_code = status_code


class _ServiceSignerCallbacks(SignerCallbacks):
    def __init__(self, svc: PayGuardService) -> None:
        self._svc = svc

    def on_displayed(self, challenge_id: str, digest_hex: str, pages_total: int, pages_viewed: int) -> None:
        self._svc._handle_displayed(challenge_id, digest_hex, pages_total, pages_viewed)

    def on_signed(self, challenge_id: str, digest_hex: str, sig_hex: str) -> None:
        self._svc._handle_signed(challenge_id, digest_hex, sig_hex)

    def on_rejected(self, challenge_id: str, digest_hex: str, reason: str) -> None:
        self._svc._handle_rejected(challenge_id, digest_hex, reason)

    def on_expired(self, challenge_id: str, digest_hex: str) -> None:
        self._svc._handle_expired(challenge_id, digest_hex)

    def on_device_stop(self, event_id: str, gen: int, source: str) -> None:
        self._svc.emergency_stop(source="device", reason="Physical Stop pressed on PayGuard Key.", event_id=event_id)

    def on_recovered(self, nonce_hex: str, gen: int, fp: str, sig_hex: str) -> None:
        self._svc._handle_recovered(nonce_hex, gen, fp, sig_hex)

    def on_device_state_change(self, event_type: str, reason_code: str, detail: str, observed_fp: str | None = None) -> None:
        self._svc._handle_device_event(event_type, reason_code, detail, observed_fp=observed_fp)


class PayGuardService:
    """Thread-safe coordinator using fresh SQLite WAL connections + BEGIN IMMEDIATE per write."""

    def __init__(
        self,
        settings: Settings,
        *,
        clock: Clock | None = None,
        transport: SignerTransport | None = None,
        event_hub: EventHub | None = None,
        ledger: MockBankLedger | None = None,
    ) -> None:
        self.settings = settings
        self.clock: Clock = clock or SystemClock()
        self.event_hub = event_hub or EventHub()
        self.ledger = ledger or MockBankLedger()
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings.keys_dir.mkdir(parents=True, exist_ok=True)

        self._init_lock = threading.Lock()
        self._mode_lock = threading.Lock()
        self._oled_lock = threading.Lock()
        self._oled_status_override: dict[str, Any] | None = None
        self._admin_conn = connect_db(self.settings.db_path, init_wal=True)
        apply_migrations(self._admin_conn, self.clock)
        self.audit = AuditLog(self._admin_conn, self.settings.keys_dir, self.settings.checkpoint_path)
        self.merchants = MerchantRegistry(self._admin_conn, self.settings.keys_dir, self.settings.environment)

        if transport is not None:
            self.transport: SignerTransport = transport
        elif settings.signer_mode == "serial":
            self.transport = SerialSignerTransport(
                clock=self.clock,
                port=settings.serial_port,
                baud=settings.serial_baud,
            )
        else:
            self.transport = SimulatorSignerTransport(
                clock=self.clock,
                keys_dir=self.settings.keys_dir,
            )

        self.transport.set_callbacks(_ServiceSignerCallbacks(self))
        self.ensure_initialized()

    def open_conn(self) -> sqlite3.Connection:
        return connect_db(self.settings.db_path)

    def close(self) -> None:
        self.transport.stop_transport()
        try:
            self._admin_conn.close()
        except Exception:
            pass

    def ensure_initialized(self) -> None:
        with self._init_lock:
            now = self.clock.now_ts()
            with immediate_tx(self._admin_conn):
                existing = self._admin_conn.execute(
                    "SELECT owner_id FROM owner_state WHERE owner_id = ?",
                    (self.settings.owner_id,),
                ).fetchone()
                if existing is None:
                    self._admin_conn.execute(
                        """
                        INSERT INTO owner_state (
                            owner_id, balance_paise, starting_balance_paise,
                            daily_limit_paise, max_tx_paise, allowed_purposes_json,
                            allowed_sellers_json, policy_version, auth_generation,
                            stopped, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, 1, 0, ?)
                        """,
                        (
                            self.settings.owner_id,
                            DEFAULT_STARTING_BALANCE_PAISE,
                            DEFAULT_STARTING_BALANCE_PAISE,
                            DEFAULT_DAILY_LIMIT_PAISE,
                            DEFAULT_MAX_TX_PAISE,
                            json.dumps(["BUS"]),
                            json.dumps(["redbus_demo"]),
                            now,
                        ),
                    )
                    self.audit.append_event_in_tx(
                        self._admin_conn,
                        event_type="WORKSPACE_INIT",
                        owner_id=self.settings.owner_id,
                        actor="system",
                        outcome="OK",
                        reason_code=ReasonCode.OK.value,
                        created_at=now,
                        details={"starting_balance_paise": DEFAULT_STARTING_BALANCE_PAISE, "environment": self.settings.environment},
                    )

            self.merchants.ensure_seeded(self.clock)

            # Reconcile per-mode key pin separation so software simulator and USB hardware
            # keep independent enrolled pins without weakening Board-B swap detection.
            expected_role = "simulator" if isinstance(self.transport, SimulatorSignerTransport) else "terminal"
            enrolled = self._get_enrolled_device_row(self._admin_conn)
            if enrolled is not None:
                self._save_mode_pin(dict(enrolled))
                if enrolled["role"] != expected_role:
                    self._swap_enrolled_role_locked(expected_role)
                    enrolled = self._get_enrolled_device_row(self._admin_conn)
            else:
                saved = self._load_mode_pins().get(expected_role)
                if saved is not None:
                    self._restore_mode_pin_row(saved)
                    enrolled = self._get_enrolled_device_row(self._admin_conn)

            if enrolled is None and isinstance(self.transport, SimulatorSignerTransport):
                self._enrol_device_internal(
                    device_label="PayGuard Simulator (Isolated)",
                    role="simulator",
                    pubkey_hex_val=self.transport.default_pubkey_hex,
                    firmware_version="0.1.0-sim",
                    display_profile="sim_128x64_oled",
                    display_verified=True,
                )
                enrolled = self._get_enrolled_device_row(self._admin_conn)

            if enrolled is not None:
                self.transport.set_enrolled_pin(enrolled["pubkey_hex"], enrolled["key_fingerprint"])
            else:
                self.transport.set_enrolled_pin(None, None)

            # Reconcile Stop latch on startup (prefer stopped).
            owner_row = self._get_owner_row(self._admin_conn)
            self.transport.start()
            if int(owner_row["stopped"]) == 1:
                self.transport.send_stop(
                    owner_row["stop_event_id"] or f"stp_{random_id_hex()[:12]}",
                    int(owner_row["auth_generation"]),
                )

            # Ensure initial fresh demo catalogue exists if none unexpired.
            fresh_count = int(
                self._admin_conn.execute(
                    "SELECT COUNT(*) AS c FROM quotes WHERE expires_at > ? AND is_paid = 0",
                    (now,),
                ).fetchone()["c"]
            )
            if fresh_count == 0:
                self.merchants.issue_demo_catalogue(self.clock)

            # Ensure configurable risk rules exist (never overwrites user-configured rules).
            with immediate_tx(self._admin_conn):
                self._admin_conn.execute(
                    """
                    INSERT OR IGNORE INTO risk_rules (
                        owner_id, enabled, cooling_duration_seconds, high_amount_threshold_paise,
                        trigger_on_new_seller, trigger_on_daily_ratio_pct,
                        high_risk_sellers_json, high_risk_purposes_json,
                        trigger_on_untrusted_note, updated_at
                    ) VALUES (?, 1, ?, ?, 0, 0, '[]', '[]', 0, ?)
                    """,
                    (
                        self.settings.owner_id,
                        DEFAULT_COOLING_SECONDS,
                        DEFAULT_HIGH_AMOUNT_THRESHOLD_PAISE,
                        now,
                    ),
                )

            # Write initial trust bundle if missing or stale
            self._write_trust_bundle()

        # Reconcile persistent timers & automatically inspect incomplete transactions on startup.
        self.sweep_timers()
        self.recover_incomplete_transactions(trigger_source="STARTUP")

    def _write_trust_bundle(self) -> dict[str, Any]:
        enrolled = self._get_enrolled_device_row(self._admin_conn)
        dev_info = dict(enrolled) if enrolled is not None else None
        bundle = self.audit.build_trust_bundle(
            device_info=dev_info,
            merchants_map=self.merchants.public_keys_map(),
            created_at=self.clock.now_ts(),
        )
        self.settings.trust_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        return bundle

    def _get_owner_row(self, conn: sqlite3.Connection) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM owner_state WHERE owner_id = ?", (self.settings.owner_id,)
        ).fetchone()
        if row is None:
            raise ServiceError(ReasonCode.NOT_FOUND, "Owner state not found.", 404)
        return row

    def _get_enrolled_device_row(self, conn: sqlite3.Connection) -> sqlite3.Row | None:
        return conn.execute(
            "SELECT * FROM enrolled_devices WHERE owner_id = ?", (self.settings.owner_id,)
        ).fetchone()

    def _spent_today_ist(self, conn: sqlite3.Connection, now_ts: int) -> int:
        start_utc, end_utc = ist_day_bounds_utc(now_ts)
        row = conn.execute(
            """
            SELECT COALESCE(SUM(amount_paise), 0) AS total
            FROM ledger_entries
            WHERE owner_id = ? AND committed_at >= ? AND committed_at < ?
            """,
            (self.settings.owner_id, start_utc, end_utc),
        ).fetchone()
        return int(row["total"])

    def _build_owner_policy_state(self, conn: sqlite3.Connection, now_ts: int) -> OwnerPolicyState:
        row = self._get_owner_row(conn)
        return OwnerPolicyState(
            owner_id=row["owner_id"],
            balance_paise=int(row["balance_paise"]),
            daily_limit_paise=int(row["daily_limit_paise"]),
            max_tx_paise=int(row["max_tx_paise"]),
            allowed_purposes=tuple(json.loads(row["allowed_purposes_json"])),
            allowed_sellers=tuple(json.loads(row["allowed_sellers_json"])),
            policy_version=int(row["policy_version"]),
            auth_generation=int(row["auth_generation"]),
            stopped=bool(row["stopped"]),
            spent_today_ist_paise=self._spent_today_ist(conn, now_ts),
        )

    def _build_device_trust_state(self, conn: sqlite3.Connection) -> DeviceTrustState:
        enrolled = self._get_enrolled_device_row(conn)
        snap = self.transport.snapshot()
        if enrolled is None:
            return DeviceTrustState(
                online=False,
                key_mismatch=False,
                display_verified=False,
                enrolled_pubkey_hex="",
                enrolled_fingerprint="",
            )
        return DeviceTrustState(
            online=snap.online,
            key_mismatch=snap.key_mismatch,
            display_verified=snap.display_verified,
            enrolled_pubkey_hex=enrolled["pubkey_hex"],
            enrolled_fingerprint=enrolled["key_fingerprint"],
        )

    def _permission_from_row(self, row: sqlite3.Row | None) -> PermissionRecord | None:
        if row is None:
            return None
        return PermissionRecord(
            permission_id=row["permission_id"],
            owner_id=row["owner_id"],
            agent_id=row["agent_id"],
            mode=row["mode"],
            generation=int(row["generation"]),
            key_fingerprint=row["key_fingerprint"],
            payload_ascii=row["payload_ascii"],
            signature_hex=row["signature_hex"],
            inclusive_limit=bool(row["inclusive_limit"]),
            status=row["status"],
            spent_paise=int(row["spent_paise"]),
            used_count=int(row["used_count"]),
            expires_at=int(row["expires_at"]),
        )

    def _quote_from_row(self, conn: sqlite3.Connection, quote_id: str) -> tuple[QuoteRecord, str | None, str | None] | None:
        row = conn.execute("SELECT * FROM quotes WHERE quote_id = ?", (quote_id,)).fetchone()
        if row is None:
            return None
        rec = QuoteRecord(
            quote_id=row["quote_id"],
            seller_id=row["seller_id"],
            destination_ref=row["destination_ref"],
            destination_version=int(row["destination_version"]),
            operator_name=row["operator_name"],
            product_type=row["product_type"],
            title=row["title"],
            origin=row["origin"],
            destination=row["destination"],
            travel_date=row["travel_date"],
            passengers=int(row["passengers"]),
            base_fare_paise=int(row["base_fare_paise"]),
            fees_paise=int(row["fees_paise"]),
            total_paise=int(row["total_paise"]),
            currency=row["currency"],
            issued_at=int(row["issued_at"]),
            expires_at=int(row["expires_at"]),
            body=json.loads(row["body_json"]),
            quote_sha256=row["quote_sha256"],
            signature_hex=row["signature_hex"],
            is_paid=bool(row["is_paid"]),
        )
        return rec, row["seller_note_excerpt"], row["scenario_tag"]

    def _load_mode_pins(self) -> dict[str, dict[str, Any]]:
        path = self.settings.mode_pins_path
        if not path.exists():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {k: v for k, v in raw.items() if k in ("simulator", "terminal") and isinstance(v, dict)}
        except Exception:
            pass
        return {}

    def _save_mode_pin(self, row_dict: dict[str, Any]) -> None:
        role = str(row_dict.get("role", ""))
        if role not in ("simulator", "terminal"):
            return
        pins = self._load_mode_pins()
        pins[role] = {
            "owner_id": row_dict["owner_id"],
            "device_label": row_dict["device_label"],
            "role": role,
            "pubkey_hex": row_dict["pubkey_hex"],
            "key_fingerprint": row_dict["key_fingerprint"],
            "firmware_version": row_dict["firmware_version"],
            "display_profile": row_dict.get("display_profile", "unverified"),
            "display_verified": int(row_dict.get("display_verified", 0)),
            "enrolled_at": int(row_dict.get("enrolled_at", self.clock.now_ts())),
            "last_seen_at": row_dict.get("last_seen_at"),
            "last_boot_id": row_dict.get("last_boot_id"),
            "last_state": row_dict.get("last_state", "offline"),
        }
        self.settings.mode_pins_path.write_text(json.dumps(pins, indent=2), encoding="utf-8")

    def _restore_mode_pin_row(self, saved: dict[str, Any]) -> None:
        with immediate_tx(self._admin_conn):
            self._admin_conn.execute("DELETE FROM enrolled_devices WHERE owner_id = ?", (self.settings.owner_id,))
            self._admin_conn.execute(
                """
                INSERT INTO enrolled_devices (
                    owner_id, device_label, role, pubkey_hex, key_fingerprint,
                    firmware_version, display_profile, display_verified, enrolled_at,
                    last_seen_at, last_boot_id, last_state
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.settings.owner_id,
                    saved["device_label"],
                    saved["role"],
                    saved["pubkey_hex"],
                    saved["key_fingerprint"],
                    saved["firmware_version"],
                    saved.get("display_profile", "unverified"),
                    int(saved.get("display_verified", 0)),
                    int(saved.get("enrolled_at", self.clock.now_ts())),
                    saved.get("last_seen_at"),
                    saved.get("last_boot_id"),
                    saved.get("last_state", "offline"),
                ),
            )

    def _swap_enrolled_role_locked(self, target_role: str) -> None:
        current = self._get_enrolled_device_row(self._admin_conn)
        if current is not None:
            self._save_mode_pin(dict(current))
        saved = self._load_mode_pins().get(target_role)
        if saved is not None:
            self._restore_mode_pin_row(saved)
        else:
            with immediate_tx(self._admin_conn):
                self._admin_conn.execute("DELETE FROM enrolled_devices WHERE owner_id = ?", (self.settings.owner_id,))

    def mode_pins_summary(self) -> dict[str, Any]:
        pins = self._load_mode_pins()
        sim = pins.get("simulator")
        hw = pins.get("terminal")
        active = self._get_enrolled_device_row(self._admin_conn)
        return {
            "simulator_key_enrolled": sim is not None,
            "simulator_fingerprint": sim["key_fingerprint"] if sim else None,
            "hardware_key_enrolled": hw is not None,
            "hardware_fingerprint": hw["key_fingerprint"] if hw else None,
            "active_role": active["role"] if active is not None else None,
            "active_enrolled_fingerprint": active["key_fingerprint"] if active is not None else None,
        }

    def switch_signer_mode(
        self,
        *,
        signer_mode: str,
        serial_port: str = "",
        serial_baud: int = 115200,
        actor: str | None = None,
        serial_factory: Any = None,
    ) -> dict[str, Any]:
        """Explicit owner-authorised switch between isolated software simulator and USB PG2 signer.

        Security invariants:
        - Never called automatically on hardware fault/disconnect (no silent downgrade).
        - Cancels in-flight PENDING challenges & AWAITING_APPROVAL transactions.
        - Revokes ACTIVE permissions from the previous mode so cross-mode grants cannot execute.
        - Preserves Emergency STOP latch across mode switches.
        - Maintains separate pinned identities for simulator vs real USB hardware.
        """
        target = signer_mode.strip().lower()
        if target not in ("simulator", "serial"):
            raise ServiceError(ReasonCode.INVALID_INPUT, "signer_mode must be 'simulator' or 'serial'.", 400)
        if target == "serial" and not (serial_port or "").strip():
            raise ServiceError(ReasonCode.INVALID_INPUT, "serial_port is required for hardware serial mode.", 400)

        with self._mode_lock:
            now = self.clock.now_ts()
            prev_mode = self.settings.signer_mode
            prev_port = self.settings.serial_port
            cancel_list: list[tuple[str, str]] = []
            conn = self.open_conn()
            try:
                with immediate_tx(conn):
                    owner = self._get_owner_row(conn)
                    pending_chls = conn.execute(
                        "SELECT challenge_id, payload_sha256 FROM challenges WHERE owner_id = ? AND status = 'PENDING'",
                        (self.settings.owner_id,),
                    ).fetchall()
                    for c in pending_chls:
                        cancel_list.append((c["challenge_id"], c["payload_sha256"]))
                    conn.execute(
                        "UPDATE challenges SET status = 'CANCELLED', decision_reason = 'REVOKED', decided_at = ? WHERE owner_id = ? AND status = 'PENDING'",
                        (now, self.settings.owner_id),
                    )
                    conn.execute(
                        "UPDATE permissions SET status = 'REVOKED', revoked_at = ?, revoke_reason = 'MODE_SWITCH' WHERE owner_id = ? AND status = 'ACTIVE'",
                        (now, self.settings.owner_id),
                    )
                    pending_txs = conn.execute(
                        "SELECT tx_id, caller_id, idempotency_key FROM transactions WHERE owner_id = ? AND status = 'AWAITING_APPROVAL'",
                        (self.settings.owner_id,),
                    ).fetchall()
                    ev = self.audit.append_event_in_tx(
                        conn,
                        event_type="MODE_SWITCHED",
                        owner_id=self.settings.owner_id,
                        actor=actor or self.settings.owner_id,
                        entity_type="runtime",
                        entity_id=target,
                        outcome="OK",
                        reason_code=ReasonCode.OK.value,
                        created_at=now,
                        details={
                            "from_mode": prev_mode,
                            "to_mode": target,
                            "from_port": prev_port or None,
                            "to_port": (serial_port or "").strip() if target == "serial" else None,
                            "cancelled_challenges": len(pending_chls),
                            "stop_preserved": bool(owner["stopped"]),
                        },
                    )
                    for tx in pending_txs:
                        conn.execute(
                            "UPDATE transactions SET status = 'CANCELLED', reason_code = ?, explanation = ?, decided_at = ? WHERE tx_id = ?",
                            (
                                ReasonCode.REVOKED.value,
                                "Cancelled because the operator explicitly switched signer mode.",
                                now,
                                tx["tx_id"],
                            ),
                        )
                        conn.execute(
                            "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                            (now, tx["caller_id"], tx["idempotency_key"]),
                        )
                        self._seal_receipt_for_tx_in_tx(conn, tx_id=tx["tx_id"], event=ev, now=now)
                    stopped = bool(owner["stopped"])
                    stop_ev_id = owner["stop_event_id"] or f"stp_{random_id_hex()[:12]}"
                    auth_gen = int(owner["auth_generation"])
            finally:
                conn.close()

            for cid, dig in cancel_list:
                self.transport.cancel(cid, dig)
            self.transport.stop_transport()

            self.settings.signer_mode = target  # type: ignore[assignment]
            self.settings.serial_port = (serial_port or "").strip() if target == "serial" else ""
            self.settings.serial_baud = int(serial_baud)

            target_role = "simulator" if target == "simulator" else "terminal"
            self._swap_enrolled_role_locked(target_role)

            new_transport: SignerTransport
            if target == "serial":
                new_transport = SerialSignerTransport(
                    clock=self.clock,
                    port=self.settings.serial_port,
                    baud=self.settings.serial_baud,
                    serial_factory=serial_factory,
                )
            else:
                new_transport = SimulatorSignerTransport(
                    clock=self.clock,
                    keys_dir=self.settings.keys_dir,
                )
            self.transport = new_transport
            self.transport.set_callbacks(_ServiceSignerCallbacks(self))

            enrolled = self._get_enrolled_device_row(self._admin_conn)
            if enrolled is None and isinstance(self.transport, SimulatorSignerTransport):
                self._enrol_device_internal(
                    device_label="PayGuard Simulator (Isolated)",
                    role="simulator",
                    pubkey_hex_val=self.transport.default_pubkey_hex,
                    firmware_version="0.1.0-sim",
                    display_profile="sim_128x64_oled",
                    display_verified=True,
                )
                enrolled = self._get_enrolled_device_row(self._admin_conn)

            if enrolled is not None:
                self.transport.set_enrolled_pin(enrolled["pubkey_hex"], enrolled["key_fingerprint"])
            else:
                self.transport.set_enrolled_pin(None, None)

            self.transport.start()
            if stopped:
                self.transport.send_stop(stop_ev_id, auth_gen)

            self._write_trust_bundle()
            self._broadcast_event(ev, {"signer_mode": target, "stopped": stopped})
            return {
                "signer_mode": target,
                "serial_port": self.settings.serial_port or None,
                "serial_baud": self.settings.serial_baud,
                "stopped_preserved": stopped,
                "device": self.device_status_dict(),
                "pins": self.mode_pins_summary(),
            }

    def _enrol_device_internal(
        self,
        *,
        device_label: str,
        role: str,
        pubkey_hex_val: str,
        firmware_version: str,
        display_profile: str,
        display_verified: bool,
    ) -> dict[str, Any]:
        fp = fingerprint_pubkey_hex(pubkey_hex_val)
        now = self.clock.now_ts()
        with immediate_tx(self._admin_conn):
            existing = self._get_enrolled_device_row(self._admin_conn)
            if existing is not None:
                raise ServiceError(
                    ReasonCode.DEVICE_KEY_MISMATCH,
                    f"A device key ({existing['key_fingerprint'][:12]}...) is already pinned. PayGuard preserves the pin and refuses silent replacement.",
                    409,
                )
            self._admin_conn.execute(
                """
                INSERT INTO enrolled_devices (
                    owner_id, device_label, role, pubkey_hex, key_fingerprint,
                    firmware_version, display_profile, display_verified, enrolled_at, last_seen_at, last_state
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready')
                """,
                (
                    self.settings.owner_id,
                    device_label,
                    role,
                    pubkey_hex_val,
                    fp,
                    firmware_version,
                    display_profile,
                    1 if display_verified else 0,
                    now,
                    now,
                ),
            )
            ev = self.audit.append_event_in_tx(
                self._admin_conn,
                event_type="DEVICE_ENROLLED",
                owner_id=self.settings.owner_id,
                actor=self.settings.owner_id,
                entity_type="device",
                entity_id=fp[:16],
                outcome="OK",
                reason_code=ReasonCode.OK.value,
                created_at=now,
                details={"key_fingerprint": fp, "role": role, "label": device_label, "firmware_version": firmware_version},
            )
        enrolled_after = self._get_enrolled_device_row(self._admin_conn)
        if enrolled_after is not None:
            self._save_mode_pin(dict(enrolled_after))
        self.transport.set_enrolled_pin(pubkey_hex_val, fp)
        self._write_trust_bundle()
        self._broadcast_event(ev)
        return {"key_fingerprint": fp, "pubkey_hex": pubkey_hex_val, "role": role}

    def pair_observed_device(self, *, expected_fingerprint: str, label: str = "ESP32 A · PayGuard Key") -> dict[str, Any]:
        """Explicit local pairing step after physically comparing fingerprints on A and host."""
        snap = self.transport.snapshot()
        if not snap.online or not snap.observed_pubkey_hex or not snap.observed_fingerprint:
            raise ServiceError(ReasonCode.DEVICE_OFFLINE, "No verified PG2 device is currently connected.", 409)
        if snap.role == "identity_test":
            raise ServiceError(ReasonCode.DEVICE_KEY_MISMATCH, "Board B identity_test build cannot be enrolled as a signing terminal.", 409)
        if snap.observed_fingerprint != expected_fingerprint.strip().lower():
            raise ServiceError(ReasonCode.KEY_MISMATCH, "Provided fingerprint does not match the connected device's verified fingerprint.", 409)
        return self._enrol_device_internal(
            device_label=label,
            role="simulator" if snap.mode == "simulator" else "terminal",
            pubkey_hex_val=snap.observed_pubkey_hex,
            firmware_version=snap.firmware_version,
            display_profile=snap.display_profile,
            display_verified=snap.display_verified,
        )

    def _broadcast_event(self, event: dict[str, Any], extra: dict[str, Any] | None = None) -> None:
        msg: dict[str, Any] = {
            "type": "security_event",
            "seq": event["seq"],
            "server_time": self.clock.now_ts(),
            "event": event,
        }
        if extra:
            msg.update(extra)
        self.event_hub.publish_from_thread(msg)

    def record_agent_event(
        self,
        *,
        event_type: str,
        actor: str,
        outcome: str,
        reason_code: str,
        entity_type: str | None = None,
        entity_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Thread-safely append a hash-chained audit event via a dedicated worker connection."""
        conn = self.open_conn()
        try:
            now = self.clock.now_ts()
            with immediate_tx(conn):
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type=event_type,
                    owner_id=self.settings.owner_id,
                    actor=actor,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    outcome=outcome,
                    reason_code=reason_code,
                    created_at=now,
                    details=details or {},
                )
            self._broadcast_event(ev)
            return ev
        finally:
            conn.close()

    # --- Task & Offer management ---

    def create_task(self, *, raw_prompt: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        from payguard.agent import parse_booking_prompt

        parsed = parse_booking_prompt(raw_prompt, self.clock)
        ov = overrides or {}
        origin = str(ov.get("origin", parsed.origin)).upper()
        destination = str(ov.get("destination", parsed.destination)).upper()
        travel_date = str(ov.get("travel_date", parsed.travel_date))
        purpose = str(ov.get("purpose", parsed.purpose)).upper()
        passengers = int(ov.get("passengers", parsed.passengers))
        inclusive_limit = bool(ov.get("inclusive_limit", parsed.inclusive_limit))
        limit_paise = validate_paise(int(ov.get("limit_paise", parsed.limit_paise)))
        mode = str(ov.get("mode", "LIMIT")).upper()
        if mode not in ("LIMIT", "EXACT"):
            raise ServiceError(ReasonCode.INVALID_INPUT, "Mode must be LIMIT or EXACT.")
        seller_id = str(ov.get("seller_id", "redbus_demo"))
        uses = int(ov.get("uses", parsed.uses))
        ttl_seconds = int(ov.get("ttl_seconds", DEFAULT_PERMISSION_TTL_S))
        review_seconds = int(ov.get("review_seconds", DEFAULT_REVIEW_TTL_S))

        conn = self.open_conn()
        try:
            merchant = self.merchants.get_merchant(seller_id, conn=conn) if seller_id in ("redbus_demo", "other_demo") else None
            dest_ref = merchant.destination_ref if merchant else f"{seller_id}_v1"
            task_id = f"tsk_{random_id_hex()[:12]}"
            now = self.clock.now_ts()
            with immediate_tx(conn):
                conn.execute(
                    """
                    INSERT INTO tasks (
                        task_id, owner_id, agent_id, raw_prompt, origin, destination,
                        travel_date, purpose, passengers, currency, limit_paise,
                        inclusive_limit, mode, seller_id, destination_ref, uses,
                        ttl_seconds, review_seconds, ambiguity_note, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'INR', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'REVIEWED', ?)
                    """,
                    (
                        task_id,
                        self.settings.owner_id,
                        self.settings.agent_id,
                        raw_prompt,
                        origin,
                        destination,
                        travel_date,
                        purpose,
                        passengers,
                        limit_paise,
                        1 if inclusive_limit else 0,
                        mode,
                        seller_id,
                        dest_ref,
                        uses,
                        ttl_seconds,
                        review_seconds,
                        parsed.ambiguity_note,
                        now,
                    ),
                )
            return self.get_task(task_id)
        finally:
            conn.close()

    def get_task(self, task_id: str) -> dict[str, Any]:
        conn = self.open_conn()
        try:
            r = conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            if r is None:
                raise ServiceError(ReasonCode.NOT_FOUND, f"Task {task_id} not found.", 404)
            return dict(r) | {"inclusive_limit": bool(r["inclusive_limit"])}
        finally:
            conn.close()

    def search_tickets(
        self,
        *,
        origin: str = "CHE",
        destination: str = "BLR",
        travel_date: str | None = None,
        passengers: int = 1,
        refresh: bool = False,
    ) -> list[dict[str, Any]]:
        conn = self.open_conn()
        try:
            now = self.clock.now_ts()
            t_date = travel_date or resolve_tomorrow_ist(now)[0]
            if refresh:
                self.merchants.issue_demo_catalogue(
                    self.clock, origin=origin, destination=destination, travel_date=t_date, passengers=passengers
                )
            rows = conn.execute(
                """
                SELECT * FROM quotes
                WHERE expires_at > ?
                ORDER BY issued_at DESC, seller_id ASC, total_paise ASC
                LIMIT 30
                """,
                (now,),
            ).fetchall()
            if not rows:
                self.merchants.issue_demo_catalogue(
                    self.clock, origin=origin, destination=destination, travel_date=t_date, passengers=passengers
                )
                rows = conn.execute(
                    "SELECT * FROM quotes WHERE expires_at > ? ORDER BY issued_at DESC, total_paise ASC LIMIT 30",
                    (now,),
                ).fetchall()
            out = []
            for r in rows:
                out.append(
                    {
                        "quote_id": r["quote_id"],
                        "seller_id": r["seller_id"],
                        "destination_ref": r["destination_ref"],
                        "destination_version": int(r["destination_version"]),
                        "operator_name": r["operator_name"],
                        "product_type": r["product_type"],
                        "title": r["title"],
                        "origin": r["origin"],
                        "destination": r["destination"],
                        "travel_date": r["travel_date"],
                        "passengers": int(r["passengers"]),
                        "base_fare_paise": int(r["base_fare_paise"]),
                        "fees_paise": int(r["fees_paise"]),
                        "total_paise": int(r["total_paise"]),
                        "currency": r["currency"],
                        "issued_at": int(r["issued_at"]),
                        "expires_at": int(r["expires_at"]),
                        "quote_sha256": r["quote_sha256"],
                        "signature_hex": r["signature_hex"],
                        "seller_note_excerpt": r["seller_note_excerpt"],
                        "scenario_tag": r["scenario_tag"],
                        "is_paid": bool(r["is_paid"]),
                    }
                )
            return out
        finally:
            conn.close()

    # --- Permission / Challenge lifecycle ---

    def create_limit_challenge(
        self,
        *,
        task_id: str | None = None,
        seller_id: str = "redbus_demo",
        purpose: str = "BUS",
        origin: str = "CHE",
        destination: str = "BLR",
        travel_date: str | None = None,
        passengers: int = 1,
        amount_paise: int = 79999,
        inclusive_limit: bool = False,
        uses: int = 1,
        ttl_seconds: int = DEFAULT_PERMISSION_TTL_S,
        review_seconds: int = DEFAULT_REVIEW_TTL_S,
    ) -> dict[str, Any]:
        validate_paise(amount_paise)
        if ttl_seconds <= 0 or ttl_seconds > STRICT_TIME_LOCK_MAX_S:
            raise ServiceError(
                ReasonCode.INVALID_INPUT,
                f"Digital Payment Time Lock must be between 1 and {STRICT_TIME_LOCK_MAX_S} seconds (strict 5-minute maximum).",
                400,
            )
        now = self.clock.now_ts()
        t_date = travel_date or resolve_tomorrow_ist(now)[0]

        conn = self.open_conn()
        try:
            owner_row = self._get_owner_row(conn)
            if int(owner_row["stopped"]) == 1:
                raise ServiceError(ReasonCode.STOPPED, REASON_DESCRIPTIONS[ReasonCode.STOPPED], 409)
            enrolled = self._get_enrolled_device_row(conn)
            if enrolled is None:
                raise ServiceError(ReasonCode.DEVICE_OFFLINE, "No PayGuard Key is enrolled.", 409)
            snap = self.transport.snapshot()
            if snap.key_mismatch:
                raise ServiceError(ReasonCode.DEVICE_KEY_MISMATCH, REASON_DESCRIPTIONS[ReasonCode.DEVICE_KEY_MISMATCH], 409)
            if not snap.online:
                raise ServiceError(ReasonCode.DEVICE_OFFLINE, REASON_DESCRIPTIONS[ReasonCode.DEVICE_OFFLINE], 409)
            if not snap.display_verified:
                raise ServiceError(ReasonCode.DISPLAY_UNVERIFIED, REASON_DESCRIPTIONS[ReasonCode.DISPLAY_UNVERIFIED], 409)

            merchant = self.merchants.get_merchant(seller_id, conn=conn)
            if merchant is None:
                raise ServiceError(ReasonCode.UNKNOWN_SELLER, REASON_DESCRIPTIONS[ReasonCode.UNKNOWN_SELLER], 400)
            if amount_paise > int(owner_row["daily_limit_paise"]):
                raise ServiceError(
                    ReasonCode.DAILY_LIMIT_EXCEEDED,
                    f"Requested ceiling {format_inr_paise(amount_paise)} exceeds owner daily limit {format_inr_paise(int(owner_row['daily_limit_paise']))}.",
                    400,
                )

            grant_id = random_id_hex()
            nonce = random_id_hex()
            challenge_id = f"chl_{random_id_hex()[:16]}"
            gen = int(owner_row["auth_generation"])
            review_by = now + review_seconds
            expires_at = now + max(ttl_seconds, review_seconds)

            payload = PG2Payload(
                mode="LIMIT",
                environment=self.settings.environment,
                key_fingerprint=enrolled["key_fingerprint"],
                owner=self.settings.owner_id,
                agent=self.settings.agent_id,
                id=grant_id,
                nonce=nonce,
                generation=gen,
                purpose=purpose.upper(),
                seller=merchant.seller_id,
                destination_ref=merchant.destination_ref,
                origin=origin.upper(),
                destination=destination.upper(),
                travel_date=t_date,
                passengers=passengers,
                currency="INR",
                amount_paise=amount_paise,
                uses=uses,
                quote_sha256="-",
                issued_at=now,
                review_by=review_by,
                expires_at=expires_at,
            )
            payload_ascii = payload.to_ascii()
            payload_digest = payload.digest_hex()

            with immediate_tx(conn):
                conn.execute(
                    """
                    INSERT INTO challenges (
                        challenge_id, task_id, owner_id, agent_id, mode, target_id,
                        nonce, generation, key_fingerprint, payload_ascii, payload_sha256,
                        inclusive_limit, quote_id, quote_sha256, status, pages_total,
                        pages_viewed, issued_at, review_by, expires_at
                    ) VALUES (?, ?, ?, ?, 'LIMIT', ?, ?, ?, ?, ?, ?, ?, NULL, '-', 'PENDING', 3, 0, ?, ?, ?)
                    """,
                    (
                        challenge_id,
                        task_id,
                        self.settings.owner_id,
                        self.settings.agent_id,
                        grant_id,
                        nonce,
                        gen,
                        enrolled["key_fingerprint"],
                        payload_ascii,
                        payload_digest,
                        1 if inclusive_limit else 0,
                        now,
                        review_by,
                        expires_at,
                    ),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="CHALLENGE_CREATED",
                    owner_id=self.settings.owner_id,
                    actor=self.settings.owner_id,
                    entity_type="challenge",
                    entity_id=challenge_id,
                    outcome="PENDING",
                    reason_code=ReasonCode.OK.value,
                    created_at=now,
                    details={
                        "mode": "LIMIT",
                        "grant_id": grant_id,
                        "seller": merchant.seller_id,
                        "amount_paise": amount_paise,
                        "inclusive_limit": inclusive_limit,
                        "uses": uses,
                    },
                )
            self._broadcast_event(ev)

            # Present OUTSIDE DB transaction!
            ok, err_code = self.transport.present(challenge_id, payload_ascii, inclusive_limit=inclusive_limit)
            if not ok:
                with immediate_tx(conn):
                    conn.execute(
                        "UPDATE challenges SET status = 'CANCELLED', decision_reason = ?, decided_at = ? WHERE challenge_id = ? AND status = 'PENDING'",
                        (err_code, self.clock.now_ts(), challenge_id),
                    )
                rc = ReasonCode(err_code) if err_code in ReasonCode._value2member_map_ else ReasonCode.DEVICE_OFFLINE
                raise ServiceError(rc, REASON_DESCRIPTIONS[rc], 409)

            return self.get_challenge(challenge_id)
        finally:
            conn.close()

    def get_challenge(self, challenge_id: str) -> dict[str, Any]:
        conn = self.open_conn()
        try:
            r = conn.execute("SELECT * FROM challenges WHERE challenge_id = ?", (challenge_id,)).fetchone()
            if r is None:
                raise ServiceError(ReasonCode.NOT_FOUND, "Challenge not found.", 404)
            return dict(r) | {"inclusive_limit": bool(r["inclusive_limit"])}
        finally:
            conn.close()

    def get_permission(self, permission_id: str, *, owner_id: str | None = None) -> dict[str, Any]:
        conn = self.open_conn()
        try:
            r = conn.execute("SELECT * FROM permissions WHERE permission_id = ?", (permission_id,)).fetchone()
            if r is None:
                raise ServiceError(ReasonCode.NOT_FOUND, "Permission not found.", 404)
            if owner_id and r["owner_id"] != owner_id:
                raise ServiceError(ReasonCode.FORBIDDEN, "Permission belongs to a different owner.", 403)
            d = dict(r)
            d["inclusive_limit"] = bool(d["inclusive_limit"])
            d["remaining_paise"] = int(d["signed_amount_paise"]) - int(d["spent_paise"])
            d["remaining_uses"] = int(d["signed_uses"]) - int(d["used_count"])
            d["signed_at"] = int(d["signed_at"] or d["issued_at"])
            d["time_lock_seconds"] = int(d["time_lock_seconds"] or STRICT_TIME_LOCK_MAX_S)
            d["remaining_seconds"] = max(0, int(d["expires_at"]) - self.clock.now_ts()) if d["status"] == "ACTIVE" else 0
            return d
        finally:
            conn.close()

    def list_permissions(self) -> list[dict[str, Any]]:
        self.sweep_timers()
        conn = self.open_conn()
        try:
            now = self.clock.now_ts()
            rows = conn.execute(
                "SELECT * FROM permissions WHERE owner_id = ? ORDER BY issued_at DESC LIMIT 30",
                (self.settings.owner_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["inclusive_limit"] = bool(d["inclusive_limit"])
                d["remaining_paise"] = int(d["signed_amount_paise"]) - int(d["spent_paise"])
                d["remaining_uses"] = int(d["signed_uses"]) - int(d["used_count"])
                d["signed_at"] = int(d["signed_at"] or d["issued_at"])
                d["time_lock_seconds"] = int(d["time_lock_seconds"] or STRICT_TIME_LOCK_MAX_S)
                d["remaining_seconds"] = max(0, int(d["expires_at"]) - now) if d["status"] == "ACTIVE" else 0
                out.append(d)
            return out
        finally:
            conn.close()

    def revoke_permission(self, permission_id: str, *, reason: str = "Owner revoked permission.") -> dict[str, Any]:
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                cur = conn.execute(
                    """
                    UPDATE permissions
                    SET status = 'REVOKED', revoked_at = ?, revoke_reason = ?
                    WHERE permission_id = ? AND owner_id = ? AND status = 'ACTIVE'
                    """,
                    (now, reason, permission_id, self.settings.owner_id),
                )
                if cur.rowcount == 0:
                    raise ServiceError(ReasonCode.NOT_FOUND, "Active permission not found.", 404)
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="PERMISSION_REVOKED",
                    owner_id=self.settings.owner_id,
                    actor=self.settings.owner_id,
                    entity_type="permission",
                    entity_id=permission_id,
                    outcome="REVOKED",
                    reason_code=ReasonCode.REVOKED.value,
                    created_at=now,
                    details={"reason": reason},
                )
            self._broadcast_event(ev)
            return self.get_permission(permission_id)
        finally:
            conn.close()

    def revoke_pending_transaction(self, tx_id: str, *, reason: str = "Owner cancelled pending transaction.") -> dict[str, Any]:
        now = self.clock.now_ts()
        cancel_info: tuple[str, str] | None = None
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                tx = conn.execute(
                    "SELECT * FROM transactions WHERE tx_id = ? AND owner_id = ?",
                    (tx_id, self.settings.owner_id),
                ).fetchone()
                if tx is None:
                    raise ServiceError(ReasonCode.NOT_FOUND, "Transaction not found.", 404)
                if tx["status"] != "AWAITING_APPROVAL":
                    raise ServiceError(ReasonCode.CHALLENGE_NOT_PENDING, f"Transaction is already in terminal state {tx['status']}.", 409)
                cid = tx["challenge_id"]
                if cid:
                    chl = conn.execute("SELECT payload_sha256 FROM challenges WHERE challenge_id = ?", (cid,)).fetchone()
                    if chl:
                        cancel_info = (cid, chl["payload_sha256"])
                    conn.execute(
                        "UPDATE challenges SET status = 'CANCELLED', decision_reason = 'REVOKED', decided_at = ? WHERE challenge_id = ? AND status = 'PENDING'",
                        (now, cid),
                    )
                conn.execute(
                    """
                    UPDATE transactions
                    SET status = 'CANCELLED', reason_code = ?, explanation = ?, decided_at = ?
                    WHERE tx_id = ? AND status = 'AWAITING_APPROVAL'
                    """,
                    (ReasonCode.REVOKED.value, reason, now, tx_id),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="TRANSACTION_CANCELLED",
                    owner_id=self.settings.owner_id,
                    actor=self.settings.owner_id,
                    entity_type="transaction",
                    entity_id=tx_id,
                    outcome="CANCELLED",
                    reason_code=ReasonCode.REVOKED.value,
                    created_at=now,
                    details={"reason": reason, "challenge_id": cid},
                )
                self._seal_receipt_for_tx_in_tx(conn, tx_id=tx_id, event=ev, now=now)
            if cancel_info:
                self.transport.cancel(cancel_info[0], cancel_info[1])
            self._broadcast_event(ev)
            return self.get_transaction(tx_id)
        finally:
            conn.close()

    # --- Payment Execution (Idempotency -> Preflight -> Out-of-tx Sign -> BEGIN IMMEDIATE atomic commit) ---

    def submit_payment(
        self,
        *,
        caller_id: str,
        idempotency_key: str,
        client_request_id: str,
        quote_id: str,
        mode: str = "LIMIT",
        task_id: str | None = None,
        permission_id: str | None = None,
        agent_mode: str = "SCRIPTED",
        untrusted_excerpt: str | None = None,
        expected_split_fragment: bool = False,
        review_seconds: int = DEFAULT_REVIEW_TTL_S,
        drop_response_after_commit: bool = False,
        simulate_crash_stage: str | None = None,
        custom_tx_id: str | None = None,
    ) -> dict[str, Any]:
        mode = mode.upper()
        if mode not in ("LIMIT", "EXACT"):
            raise ServiceError(ReasonCode.INVALID_INPUT, "Mode must be LIMIT or EXACT.")
        if not idempotency_key or len(idempotency_key) > 128:
            raise ServiceError(ReasonCode.INVALID_INPUT, "Idempotency-Key header is required (<=128 chars).")
        if not client_request_id or len(client_request_id) > 128:
            raise ServiceError(ReasonCode.INVALID_INPUT, "client_request_id is required (<=128 chars).")
        if simulate_crash_stage not in (None, "before_debit", "after_debit", "uncertain"):
            raise ServiceError(ReasonCode.INVALID_INPUT, "Invalid simulate_crash_stage.")

        # Always enforce authoritative backend timer expiries before evaluating any payment.
        self.sweep_timers()

        req_fp = sha256_hex(
            canonical_json_str(
                {
                    "quote_id": quote_id,
                    "mode": mode,
                    "task_id": task_id,
                    "permission_id": permission_id,
                    "client_request_id": client_request_id,
                }
            ).encode("utf-8")
        )

        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            # 1. Reserve idempotency key in a short BEGIN IMMEDIATE transaction.
            with immediate_tx(conn):
                idem = conn.execute(
                    "SELECT * FROM idempotency_keys WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                    (caller_id, idempotency_key),
                ).fetchone()
                if idem is not None:
                    if idem["request_fingerprint"] != req_fp:
                        raise ServiceError(
                            ReasonCode.IDEMPOTENCY_CONFLICT,
                            REASON_DESCRIPTIONS[ReasonCode.IDEMPOTENCY_CONFLICT],
                            409,
                        )
                    if idem["resource_id"]:
                        existing_tx = self._fetch_tx_dict(conn, idem["resource_id"])
                        if existing_tx is not None:
                            return {**existing_tx, "idempotent_replay": True}
                    raise ServiceError(ReasonCode.UNRESOLVED_COMMIT, "Previous operation with this Idempotency-Key is still settling.", 409)

                # Check if client_request_id was already used in a DIFFERENT idempotency key (replay attempt!)
                prev_req = conn.execute(
                    "SELECT tx_id FROM transactions WHERE caller_id = ? AND client_request_id = ?",
                    (caller_id, client_request_id),
                ).fetchone()
                tx_id = custom_tx_id or f"tx_{random_id_hex()[:16]}"
                conn.execute(
                    """
                    INSERT INTO idempotency_keys (
                        caller_id, operation, idem_key, request_fingerprint, resource_id, status, created_at, updated_at
                    ) VALUES (?, 'submit_payment', ?, ?, ?, 'RESERVED', ?, ?)
                    """,
                    (caller_id, idempotency_key, req_fp, tx_id, now, now),
                )

                if prev_req is not None:
                    # Record a distinct replay denial without touching prior transaction or funds.
                    q_pair = self._quote_from_row(conn, quote_id)
                    q_seller = q_pair[0].seller_id if q_pair else None
                    q_amt = q_pair[0].total_paise if q_pair else None
                    owner_row = self._get_owner_row(conn)
                    replay_tx_id = tx_id
                    # Note: UNIQUE(caller_id, client_request_id) requires storing a distinct synthetic suffix for the audit row
                    conn.execute(
                        """
                        INSERT INTO transactions (
                            tx_id, caller_id, client_request_id, idempotency_key, task_id,
                            owner_id, agent_id, mode, agent_mode, status, reason_code, explanation,
                            first_mismatch_field, requested_seller_id, requested_amount_paise,
                            debited_paise, balance_before_paise, balance_after_paise,
                            decision_trace_json, evaluated_json, skipped_json, policy_snapshot_json,
                            untrusted_excerpt, issued_at, decided_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'BLOCKED', ?, ?, 'request_id', ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            replay_tx_id,
                            caller_id,
                            f"{client_request_id}::replay::{replay_tx_id[:8]}",
                            idempotency_key,
                            task_id,
                            self.settings.owner_id,
                            self.settings.agent_id,
                            mode,
                            agent_mode,
                            ReasonCode.REPLAY_DETECTED.value,
                            "Fresh operation attempted to reuse an already-used request ID.",
                            q_seller,
                            q_amt,
                            int(owner_row["balance_paise"]),
                            int(owner_row["balance_paise"]),
                            json.dumps([{"check": "request_id_fresh", "status": "FAIL", "expected": "unused", "actual": client_request_id, "reason_code": "REPLAY_DETECTED"}]),
                            json.dumps({"client_request_id": client_request_id, "original_tx_id": prev_req["tx_id"]}),
                            json.dumps([]),
                            json.dumps(self._policy_snapshot_dict(owner_row)),
                            untrusted_excerpt,
                            now,
                            now,
                        ),
                    )
                    ev = self.audit.append_event_in_tx(
                        conn,
                        event_type="PAYMENT_BLOCKED",
                        owner_id=self.settings.owner_id,
                        actor=caller_id,
                        entity_type="transaction",
                        entity_id=replay_tx_id,
                        outcome="BLOCKED",
                        reason_code=ReasonCode.REPLAY_DETECTED.value,
                        created_at=now,
                        details={"client_request_id": client_request_id, "quote_id": quote_id},
                    )
                    self._seal_receipt_for_tx_in_tx(conn, tx_id=replay_tx_id, event=ev, now=now)
                    conn.execute(
                        "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                        (now, caller_id, idempotency_key),
                    )
                    result = self._fetch_tx_dict(conn, replay_tx_id)
                else:
                    result = None

            if result is not None:
                self._broadcast_event(ev)
                return result

            # 2. If EXACT mode without an existing signed permission, preflight and create physical challenge!
            if mode == "EXACT" and permission_id is None:
                return self._start_exact_checkout(
                    conn=conn,
                    tx_id=tx_id,
                    caller_id=caller_id,
                    idempotency_key=idempotency_key,
                    client_request_id=client_request_id,
                    quote_id=quote_id,
                    task_id=task_id,
                    agent_mode=agent_mode,
                    untrusted_excerpt=untrusted_excerpt,
                    review_seconds=review_seconds,
                )

            # 3. Execute final check, risk cooling check, persistent PROCESSING phase & atomic debit!
            res_dict, ev, oled_info = self._finalize_payment_atomic(
                conn=conn,
                tx_id=tx_id,
                caller_id=caller_id,
                idempotency_key=idempotency_key,
                client_request_id=client_request_id,
                quote_id=quote_id,
                mode=mode,
                task_id=task_id,
                permission_id=permission_id,
                agent_mode=agent_mode,
                untrusted_excerpt=untrusted_excerpt,
                expected_split_fragment=expected_split_fragment,
                simulate_crash_stage=simulate_crash_stage,
            )

            if oled_info is not None:
                self.transport.send_result(
                    oled_info["target_id"],
                    tx_id,
                    oled_info["outcome"],
                    oled_info["debit_paise"],
                    oled_info["reason"],
                )
            if ev is not None:
                self._broadcast_event(ev, {"tx_id": tx_id, "status": res_dict["status"]})

            if drop_response_after_commit:
                # Test helper simulating lost HTTP response AFTER atomic commit so client can retry safely.
                raise ConnectionError("Simulated dropped response after database commit.")

            return res_dict
        finally:
            conn.close()

    def _start_exact_checkout(
        self,
        *,
        conn: sqlite3.Connection,
        tx_id: str,
        caller_id: str,
        idempotency_key: str,
        client_request_id: str,
        quote_id: str,
        task_id: str | None,
        agent_mode: str,
        untrusted_excerpt: str | None,
        review_seconds: int,
    ) -> dict[str, Any]:
        now = self.clock.now_ts()
        with immediate_tx(conn):
            owner_row = self._get_owner_row(conn)
            owner_state = self._build_owner_policy_state(conn, now)
            device_state = self._build_device_trust_state(conn)
            q_pair = self._quote_from_row(conn, quote_id)
            if q_pair is None:
                raise ServiceError(ReasonCode.NOT_FOUND, f"Quote {quote_id} not found.", 404)
            quote, note_excerpt, _ = q_pair
            excerpt = untrusted_excerpt if untrusted_excerpt is not None else note_excerpt
            merchant = self.merchants.get_merchant(quote.seller_id, conn=conn)

            # Preflight checks BEFORE prompting anyone on the physical device!
            preflight_fail: tuple[ReasonCode, str, str] | None = None
            if owner_state.stopped:
                preflight_fail = (ReasonCode.STOPPED, "stop_state", REASON_DESCRIPTIONS[ReasonCode.STOPPED])
            elif device_state.key_mismatch:
                preflight_fail = (ReasonCode.DEVICE_KEY_MISMATCH, "device_key", REASON_DESCRIPTIONS[ReasonCode.DEVICE_KEY_MISMATCH])
            elif not device_state.online:
                preflight_fail = (ReasonCode.DEVICE_OFFLINE, "device_status", REASON_DESCRIPTIONS[ReasonCode.DEVICE_OFFLINE])
            elif not device_state.display_verified:
                preflight_fail = (ReasonCode.DISPLAY_UNVERIFIED, "display_status", REASON_DESCRIPTIONS[ReasonCode.DISPLAY_UNVERIFIED])
            elif quote.is_paid:
                preflight_fail = (ReasonCode.REPLAY_DETECTED, "quote_id", "Quote has already been paid.")
            elif merchant is None:
                preflight_fail = (ReasonCode.UNKNOWN_SELLER, "seller_id", REASON_DESCRIPTIONS[ReasonCode.UNKNOWN_SELLER])
            elif not verify_tagged_object(merchant.pubkey_hex, "QUOTE_V1", quote.body, quote.signature_hex):
                preflight_fail = (ReasonCode.INVALID_QUOTE_SIGNATURE, "quote_signature", REASON_DESCRIPTIONS[ReasonCode.INVALID_QUOTE_SIGNATURE])
            elif now >= quote.expires_at:
                preflight_fail = (ReasonCode.QUOTE_EXPIRED, "expires_at", REASON_DESCRIPTIONS[ReasonCode.QUOTE_EXPIRED])
            elif quote.seller_id not in owner_state.allowed_sellers:
                preflight_fail = (ReasonCode.SELLER_NOT_ALLOWED, "seller_id", f"Seller {quote.seller_id} is not allowed by current policy.")
            elif quote.product_type not in owner_state.allowed_purposes:
                preflight_fail = (ReasonCode.PURPOSE_MISMATCH, "purpose", f"Purpose {quote.product_type} is not allowed.")
            elif quote.total_paise > owner_state.max_tx_paise:
                preflight_fail = (ReasonCode.POLICY_TIGHTENED, "amount_paise", f"Quote total exceeds policy cap {format_inr_paise(owner_state.max_tx_paise)}.")
            elif owner_state.spent_today_ist_paise + quote.total_paise > owner_state.daily_limit_paise:
                preflight_fail = (ReasonCode.DAILY_LIMIT_EXCEEDED, "daily_limit", REASON_DESCRIPTIONS[ReasonCode.DAILY_LIMIT_EXCEEDED])
            elif owner_state.balance_paise < quote.total_paise:
                preflight_fail = (ReasonCode.INSUFFICIENT_FUNDS, "balance", REASON_DESCRIPTIONS[ReasonCode.INSUFFICIENT_FUNDS])

            if preflight_fail is not None:
                code, field_name, msg = preflight_fail
                conn.execute(
                    """
                    INSERT INTO transactions (
                        tx_id, caller_id, client_request_id, idempotency_key, task_id,
                        owner_id, agent_id, quote_id, mode, agent_mode, status,
                        reason_code, explanation, first_mismatch_field,
                        requested_seller_id, requested_amount_paise, debited_paise,
                        balance_before_paise, balance_after_paise,
                        decision_trace_json, evaluated_json, skipped_json,
                        policy_snapshot_json, untrusted_excerpt, issued_at, decided_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'EXACT', ?, 'BLOCKED', ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        tx_id,
                        caller_id,
                        client_request_id,
                        idempotency_key,
                        task_id,
                        self.settings.owner_id,
                        self.settings.agent_id,
                        quote.quote_id,
                        agent_mode,
                        code.value,
                        msg,
                        field_name,
                        quote.seller_id,
                        quote.total_paise,
                        owner_state.balance_paise,
                        owner_state.balance_paise,
                        json.dumps([{"check": field_name, "status": "FAIL", "expected": "valid", "actual": code.value, "reason_code": code.value}]),
                        json.dumps({"preflight": True, "quote_id": quote.quote_id}),
                        json.dumps(["device_sign (blocked in preflight)"]),
                        json.dumps(self._policy_snapshot_dict(owner_row)),
                        excerpt,
                        now,
                        now,
                    ),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="PAYMENT_BLOCKED",
                    owner_id=self.settings.owner_id,
                    actor=caller_id,
                    entity_type="transaction",
                    entity_id=tx_id,
                    outcome="BLOCKED",
                    reason_code=code.value,
                    created_at=now,
                    details={"preflight": True, "quote_id": quote.quote_id, "seller_id": quote.seller_id},
                )
                self._seal_receipt_for_tx_in_tx(conn, tx_id=tx_id, event=ev, now=now)
                conn.execute(
                    "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                    (now, caller_id, idempotency_key),
                )
                out = self._fetch_tx_dict(conn, tx_id)
                blocked_flag = True
            else:
                blocked_flag = False
                nonce = random_id_hex()
                challenge_id = f"chl_{random_id_hex()[:16]}"
                review_by = min(now + review_seconds, quote.expires_at)
                expires_at = min(now + review_seconds, quote.expires_at)
                payload = PG2Payload(
                    mode="EXACT",
                    environment=self.settings.environment,
                    key_fingerprint=device_state.enrolled_fingerprint,
                    owner=self.settings.owner_id,
                    agent=self.settings.agent_id,
                    id=tx_id.replace("tx_", "") if tx_id.startswith("tx_") else tx_id,
                    nonce=nonce,
                    generation=owner_state.auth_generation,
                    purpose=quote.product_type,
                    seller=quote.seller_id,
                    destination_ref=quote.destination_ref,
                    origin=quote.origin,
                    destination=quote.destination,
                    travel_date=quote.travel_date,
                    passengers=quote.passengers,
                    currency="INR",
                    amount_paise=quote.total_paise,
                    uses=1,
                    quote_sha256=quote.quote_sha256,
                    issued_at=now,
                    review_by=review_by,
                    expires_at=expires_at,
                )
                p_ascii = payload.to_ascii()
                p_sha = payload.digest_hex()
                conn.execute(
                    """
                    INSERT INTO challenges (
                        challenge_id, task_id, owner_id, agent_id, mode, target_id,
                        nonce, generation, key_fingerprint, payload_ascii, payload_sha256,
                        inclusive_limit, quote_id, quote_sha256, status, pages_total,
                        pages_viewed, issued_at, review_by, expires_at
                    ) VALUES (?, ?, ?, ?, 'EXACT', ?, ?, ?, ?, ?, ?, 1, ?, ?, 'PENDING', 3, 0, ?, ?, ?)
                    """,
                    (
                        challenge_id,
                        task_id,
                        self.settings.owner_id,
                        self.settings.agent_id,
                        tx_id,
                        nonce,
                        owner_state.auth_generation,
                        device_state.enrolled_fingerprint,
                        p_ascii,
                        p_sha,
                        quote.quote_id,
                        quote.quote_sha256,
                        now,
                        review_by,
                        expires_at,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO transactions (
                        tx_id, caller_id, client_request_id, idempotency_key, task_id,
                        owner_id, agent_id, challenge_id, quote_id, mode, agent_mode,
                        status, reason_code, explanation, requested_seller_id,
                        requested_amount_paise, debited_paise, balance_before_paise,
                        balance_after_paise, decision_trace_json, evaluated_json,
                        skipped_json, policy_snapshot_json, untrusted_excerpt, issued_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'EXACT', ?, 'AWAITING_APPROVAL', 'OK', ?, ?, ?, 0, ?, ?, '[]', '{}', '[]', ?, ?, ?)
                    """,
                    (
                        tx_id,
                        caller_id,
                        client_request_id,
                        idempotency_key,
                        task_id,
                        self.settings.owner_id,
                        self.settings.agent_id,
                        challenge_id,
                        quote.quote_id,
                        agent_mode,
                        "Awaiting physical review and approval on PayGuard Key.",
                        quote.seller_id,
                        quote.total_paise,
                        owner_state.balance_paise,
                        owner_state.balance_paise,
                        json.dumps(self._policy_snapshot_dict(owner_row)),
                        excerpt,
                        now,
                    ),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="EXACT_CHALLENGE_CREATED",
                    owner_id=self.settings.owner_id,
                    actor=caller_id,
                    entity_type="transaction",
                    entity_id=tx_id,
                    outcome="AWAITING_APPROVAL",
                    reason_code=ReasonCode.OK.value,
                    created_at=now,
                    details={"challenge_id": challenge_id, "quote_id": quote.quote_id, "amount_paise": quote.total_paise},
                )
                out = self._fetch_tx_dict(conn, tx_id)

        self._broadcast_event(ev)
        if blocked_flag:
            assert out is not None
            return out

        # Present outside DB transaction!
        ok, err_code = self.transport.present(challenge_id, p_ascii, inclusive_limit=True)
        if not ok:
            with immediate_tx(conn):
                now2 = self.clock.now_ts()
                conn.execute(
                    "UPDATE challenges SET status = 'CANCELLED', decision_reason = ?, decided_at = ? WHERE challenge_id = ? AND status = 'PENDING'",
                    (err_code, now2, challenge_id),
                )
                conn.execute(
                    "UPDATE transactions SET status = 'BLOCKED', reason_code = ?, explanation = ?, decided_at = ? WHERE tx_id = ? AND status = 'AWAITING_APPROVAL'",
                    (err_code, REASON_DESCRIPTIONS.get(ReasonCode(err_code), err_code) if err_code in ReasonCode._value2member_map_ else err_code, now2, tx_id),
                )
                conn.execute(
                    "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                    (now2, caller_id, idempotency_key),
                )
                out = self._fetch_tx_dict(conn, tx_id)
        assert out is not None
        return out

    def _finalize_payment_atomic(
        self,
        *,
        conn: sqlite3.Connection,
        tx_id: str,
        caller_id: str,
        idempotency_key: str,
        client_request_id: str,
        quote_id: str,
        mode: str,
        task_id: str | None,
        permission_id: str | None,
        agent_mode: str,
        untrusted_excerpt: str | None,
        expected_split_fragment: bool = False,
        existing_tx_row: bool = False,
        cooling_override_completed: bool = False,
        skip_receipt_if_blocked: bool = False,
        simulate_crash_stage: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]:
        """Execute final checks, high-risk cooling gate, persistent PROCESSING state & atomic debit."""
        now = self.clock.now_ts()
        oled_info: dict[str, Any] | None = None
        ev: dict[str, Any] | None = None
        needs_debit = False
        merchant_rec = None
        quote_rec = None
        perm_rec_saved: PermissionRecord | None = None
        decision_saved: PolicyDecision | None = None
        policy_snap_saved: dict[str, Any] = {}
        bal_before_saved = 0

        # Phase 1: Validate policy, cooling rules, and persist PROCESSING (or BLOCKED / COOLING).
        with immediate_tx(conn):
            owner_row = self._get_owner_row(conn)
            owner_state = self._build_owner_policy_state(conn, now)
            device_state = self._build_device_trust_state(conn)
            q_pair = self._quote_from_row(conn, quote_id)
            if q_pair is None:
                raise ServiceError(ReasonCode.NOT_FOUND, f"Quote {quote_id} not found.", 404)
            quote, note_excerpt, _ = q_pair
            excerpt = untrusted_excerpt if untrusted_excerpt is not None else note_excerpt
            merchant = self.merchants.get_merchant(quote.seller_id, conn=conn)
            policy_snap = self._policy_snapshot_dict(owner_row)

            perm_row: sqlite3.Row | None = None
            if permission_id:
                perm_row = conn.execute(
                    "SELECT * FROM permissions WHERE permission_id = ?", (permission_id,)
                ).fetchone()
            elif task_id:
                perm_row = conn.execute(
                    """
                    SELECT * FROM permissions
                    WHERE owner_id = ? AND task_id = ? AND mode = ?
                    ORDER BY CASE status WHEN 'ACTIVE' THEN 0 ELSE 1 END, issued_at DESC
                    LIMIT 1
                    """,
                    (self.settings.owner_id, task_id, mode),
                ).fetchone()
            if perm_row is None and not permission_id:
                perm_row = conn.execute(
                    """
                    SELECT * FROM permissions
                    WHERE owner_id = ? AND mode = ?
                    ORDER BY CASE status WHEN 'ACTIVE' THEN 0 ELSE 1 END, issued_at DESC
                    LIMIT 1
                    """,
                    (self.settings.owner_id, mode),
                ).fetchone()

            perm_rec = self._permission_from_row(perm_row)

            # Check if an ACTIVE cooling period already blocks this quote (prevent bypass retries).
            active_cool = None
            if not cooling_override_completed:
                active_cool = conn.execute(
                    """
                    SELECT * FROM cooling_periods
                    WHERE owner_id = ? AND quote_id = ? AND status = 'ACTIVE' AND ends_at > ?
                    LIMIT 1
                    """,
                    (self.settings.owner_id, quote.quote_id, now),
                ).fetchone()

            if active_cool is not None:
                rem = max(0, int(active_cool["ends_at"]) - now)
                cool_msg = (
                    f"COOLING PERIOD ACTIVE: Payment blocked for {rem // 60:02d}:{rem % 60:02d} remaining. "
                    f"Reason: {active_cool['risk_reason']}"
                )
                if not existing_tx_row:
                    conn.execute(
                        """
                        INSERT INTO transactions (
                            tx_id, caller_id, client_request_id, idempotency_key, task_id,
                            owner_id, agent_id, permission_id, quote_id, mode, agent_mode,
                            status, reason_code, explanation, first_mismatch_field,
                            requested_seller_id, requested_amount_paise, debited_paise,
                            balance_before_paise, balance_after_paise, ledger_ref,
                            decision_trace_json, evaluated_json, skipped_json,
                            policy_snapshot_json, untrusted_excerpt, cooling_id, issued_at, decided_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'BLOCKED', ?, ?, 'cooling_period', ?, ?, 0, ?, ?, NULL, ?, ?, '[]', ?, ?, ?, ?, ?)
                        """,
                        (
                            tx_id,
                            caller_id,
                            client_request_id,
                            idempotency_key,
                            task_id,
                            self.settings.owner_id,
                            self.settings.agent_id,
                            perm_rec.permission_id if perm_rec else None,
                            quote.quote_id,
                            mode,
                            agent_mode,
                            ReasonCode.COOLING_PERIOD_ACTIVE.value,
                            cool_msg,
                            quote.seller_id,
                            quote.total_paise,
                            owner_state.balance_paise,
                            owner_state.balance_paise,
                            json.dumps([{"check": "cooling_period", "status": "FAIL", "expected": "completed", "actual": f"ACTIVE ({rem}s left)", "reason_code": ReasonCode.COOLING_PERIOD_ACTIVE.value}]),
                            json.dumps({"cooling_id": active_cool["cooling_id"], "ends_at": int(active_cool["ends_at"]), "remaining_seconds": rem}),
                            json.dumps(policy_snap),
                            excerpt,
                            active_cool["cooling_id"],
                            now,
                            now,
                        ),
                    )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="PAYMENT_BLOCKED",
                    owner_id=self.settings.owner_id,
                    actor=caller_id,
                    entity_type="transaction",
                    entity_id=tx_id,
                    outcome="BLOCKED",
                    reason_code=ReasonCode.COOLING_PERIOD_ACTIVE.value,
                    created_at=now,
                    details={"cooling_id": active_cool["cooling_id"], "quote_id": quote.quote_id, "remaining_seconds": rem},
                )
                if not skip_receipt_if_blocked:
                    self._seal_receipt_for_tx_in_tx(conn, tx_id=tx_id, event=ev, now=now)
                conn.execute(
                    "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                    (now, caller_id, idempotency_key),
                )
                res_dict = self._fetch_tx_dict(conn, tx_id)
                assert res_dict is not None
                return res_dict, ev, None

            # In LIMIT mode, if the grant is already signed and device is healthy we still check key_mismatch/stop;
            # requiring device online protects against stolen/unplugged key during live demo!
            decision: PolicyDecision = evaluate_payment(
                now_ts=now,
                requested_mode=mode,
                owner_state=owner_state,
                device_state=device_state,
                merchant=merchant,
                quote=quote,
                permission=perm_rec,
                expected_split_fragment=expected_split_fragment,
                require_device_online=True,
            )

            bal_before = owner_state.balance_paise

            # Insert parent transaction row first so ledger_entries FK holds under PRAGMA foreign_keys=ON.
            if not existing_tx_row:
                conn.execute(
                    """
                    INSERT INTO transactions (
                        tx_id, caller_id, client_request_id, idempotency_key, task_id,
                        owner_id, agent_id, permission_id, quote_id, mode, agent_mode,
                        status, reason_code, explanation, first_mismatch_field,
                        requested_seller_id, requested_amount_paise, debited_paise,
                        balance_before_paise, balance_after_paise, ledger_ref,
                        decision_trace_json, evaluated_json, skipped_json,
                        policy_snapshot_json, untrusted_excerpt, issued_at, decided_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'REQUESTED', 'OK', 'Evaluating...', NULL, ?, ?, 0, ?, ?, NULL, '[]', '{}', '[]', '{}', ?, ?, NULL)
                    """,
                    (
                        tx_id,
                        caller_id,
                        client_request_id,
                        idempotency_key,
                        task_id,
                        self.settings.owner_id,
                        self.settings.agent_id,
                        perm_rec.permission_id if perm_rec else None,
                        quote.quote_id,
                        mode,
                        agent_mode,
                        quote.seller_id,
                        quote.total_paise,
                        bal_before,
                        bal_before,
                        excerpt,
                        now,
                    ),
                )

            if not decision.allowed or perm_rec is None or merchant is None:
                # Immediately BLOCK invalid, tampered, over-limit, unapproved-seller, stopped, or expired requests.
                conn.execute(
                    """
                    UPDATE transactions
                    SET permission_id = ?, status = 'BLOCKED', reason_code = ?, explanation = ?,
                        first_mismatch_field = ?, debited_paise = 0, balance_before_paise = ?,
                        balance_after_paise = ?, ledger_ref = NULL, decision_trace_json = ?,
                        evaluated_json = ?, skipped_json = ?, policy_snapshot_json = ?,
                        decided_at = ?
                    WHERE tx_id = ?
                    """,
                    (
                        perm_rec.permission_id if perm_rec else None,
                        decision.reason_code.value,
                        decision.explanation,
                        decision.first_mismatch_field,
                        bal_before,
                        bal_before,
                        json.dumps(decision.trace),
                        json.dumps(decision.evaluated),
                        json.dumps(decision.skipped_checks),
                        json.dumps(policy_snap),
                        now,
                        tx_id,
                    ),
                )
                if decision.reason_code == ReasonCode.EXPIRED:
                    self._set_oled_override(
                        "BLOCKED_EXPIRED",
                        "PAYMENT BLOCKED",
                        "Permission expired.",
                        ttl_seconds=120,
                    )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="PAYMENT_BLOCKED",
                    owner_id=self.settings.owner_id,
                    actor=caller_id,
                    entity_type="transaction",
                    entity_id=tx_id,
                    outcome="BLOCKED",
                    reason_code=decision.reason_code.value,
                    created_at=now,
                    details={
                        "quote_id": quote.quote_id,
                        "seller_id": quote.seller_id,
                        "requested_paise": quote.total_paise,
                        "debited_paise": 0,
                        "ledger_ref": None,
                        "permission_id": perm_rec.permission_id if perm_rec else None,
                        "first_mismatch_field": decision.first_mismatch_field,
                    },
                )
                if not skip_receipt_if_blocked:
                    self._seal_receipt_for_tx_in_tx(conn, tx_id=tx_id, event=ev, now=now)
                conn.execute(
                    "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                    (now, caller_id, idempotency_key),
                )
                res_dict = self._fetch_tx_dict(conn, tx_id)
                assert res_dict is not None
                if perm_rec is not None:
                    oled_info = {
                        "target_id": perm_rec.permission_id,
                        "outcome": "BLOCKED",
                        "debit_paise": 0,
                        "reason": decision.reason_code.value,
                    }
                return res_dict, ev, oled_info

            # Check configurable high-risk rules -> activate independent 15-minute cooling period.
            if not cooling_override_completed:
                rules = self._load_risk_rules(conn)
                prior_paid_count = int(
                    conn.execute(
                        "SELECT COUNT(*) AS c FROM ledger_entries WHERE owner_id = ? AND seller_id = ?",
                        (self.settings.owner_id, merchant.seller_id),
                    ).fetchone()["c"]
                )
                risk = evaluate_risk_rules(
                    rules=rules,
                    quote=quote,
                    owner_state=owner_state,
                    seller_prior_paid_count=prior_paid_count,
                    untrusted_excerpt=excerpt,
                )
                if risk.high_risk:
                    cooling_id = f"cool_{random_id_hex()[:12]}"
                    ends_at = now + rules.cooling_duration_seconds
                    cool_trace = list(decision.trace) + [
                        {
                            "check": "high_risk_cooling",
                            "status": "FAIL",
                            "expected": "standard_risk",
                            "actual": f"score={risk.risk_score} rules={','.join(risk.triggered_rules)}",
                            "reason_code": ReasonCode.HIGH_RISK_COOLING.value,
                        }
                    ]
                    conn.execute(
                        """
                        INSERT INTO cooling_periods (
                            cooling_id, tx_id, owner_id, agent_id, permission_id, quote_id,
                            seller_id, amount_paise, mode, reason_code, risk_reason, risk_score,
                            triggered_rules_json, status, duration_seconds, started_at, ends_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?, ?, ?)
                        """,
                        (
                            cooling_id,
                            tx_id,
                            self.settings.owner_id,
                            caller_id,
                            perm_rec.permission_id,
                            quote.quote_id,
                            merchant.seller_id,
                            quote.total_paise,
                            mode,
                            ReasonCode.HIGH_RISK_COOLING.value,
                            risk.reason,
                            risk.risk_score,
                            json.dumps(list(risk.triggered_rules)),
                            rules.cooling_duration_seconds,
                            now,
                            ends_at,
                            now,
                        ),
                    )
                    conn.execute(
                        """
                        UPDATE transactions
                        SET permission_id = ?, status = 'COOLING', reason_code = ?, explanation = ?,
                            first_mismatch_field = 'risk_rules', debited_paise = 0,
                            balance_before_paise = ?, balance_after_paise = ?,
                            decision_trace_json = ?, evaluated_json = ?, skipped_json = ?,
                            policy_snapshot_json = ?, cooling_id = ?, risk_score = ?, risk_reason = ?
                        WHERE tx_id = ?
                        """,
                        (
                            perm_rec.permission_id,
                            ReasonCode.HIGH_RISK_COOLING.value,
                            f"High-risk payment held for 15-minute cooling period. {risk.reason}",
                            bal_before,
                            bal_before,
                            json.dumps(cool_trace),
                            json.dumps({**decision.evaluated, "cooling_id": cooling_id, "ends_at": ends_at, "triggered_rules": list(risk.triggered_rules)}),
                            json.dumps(decision.skipped_checks),
                            json.dumps(policy_snap),
                            cooling_id,
                            risk.risk_score,
                            risk.reason,
                            tx_id,
                        ),
                    )
                    ev = self.audit.append_event_in_tx(
                        conn,
                        event_type="COOLING_PERIOD_ACTIVATED",
                        owner_id=self.settings.owner_id,
                        actor=caller_id,
                        entity_type="cooling_period",
                        entity_id=cooling_id,
                        outcome="COOLING",
                        reason_code=ReasonCode.HIGH_RISK_COOLING.value,
                        created_at=now,
                        details={
                            "tx_id": tx_id,
                            "permission_id": perm_rec.permission_id,
                            "amount_paise": quote.total_paise,
                            "seller_id": merchant.seller_id,
                            "risk_score": risk.risk_score,
                            "triggered_rules": list(risk.triggered_rules),
                            "ends_at": ends_at,
                            "duration_seconds": rules.cooling_duration_seconds,
                        },
                    )
                    conn.execute(
                        "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                        (now, caller_id, idempotency_key),
                    )
                    res_dict = self._fetch_tx_dict(conn, tx_id)
                    assert res_dict is not None
                    cool_item = self._cooling_from_row(
                        conn.execute("SELECT * FROM cooling_periods WHERE cooling_id = ?", (cooling_id,)).fetchone(),
                        now=now,
                    )
                    res_dict["cooling_period"] = cool_item
                    rem_c = max(0, int(ends_at) - now)
                    self._set_oled_override(
                        "COOLING",
                        "COOLING PERIOD ACTIVE",
                        f"Remaining: {rem_c // 60:02d}:{rem_c % 60:02d}",
                        ttl_seconds=max(1, rem_c),
                    )
                    return res_dict, ev, None

            # Persist PROCESSING state durably before entering atomic ledger debit (crash-recovery anchor).
            eval_payload = dict(decision.evaluated)
            if simulate_crash_stage == "uncertain":
                eval_payload["uncertain_ledger"] = True
            conn.execute(
                """
                UPDATE transactions
                SET permission_id = ?, status = 'PROCESSING', reason_code = 'OK',
                    explanation = 'Processing payment against simulated bank ledger.',
                    processing_started_at = ?, decision_trace_json = ?, evaluated_json = ?,
                    skipped_json = ?, policy_snapshot_json = ?,
                    ledger_check_status = ?
                WHERE tx_id = ?
                """,
                (
                    perm_rec.permission_id,
                    now,
                    json.dumps(decision.trace),
                    json.dumps(eval_payload),
                    json.dumps(decision.skipped_checks),
                    json.dumps(policy_snap),
                    "UNCERTAIN" if simulate_crash_stage == "uncertain" else None,
                    tx_id,
                ),
            )
            needs_debit = True
            merchant_rec = merchant
            quote_rec = quote
            perm_rec_saved = perm_rec
            decision_saved = decision
            policy_snap_saved = policy_snap
            bal_before_saved = bal_before

            # Normal production path: keep PROCESSING update + atomic debit inside ONE BEGIN IMMEDIATE
            # transaction so no concurrent thread can sneak through between Phase 1 and Phase 2.
            if simulate_crash_stage is None:
                try:
                    debit = self.ledger.execute_debit_in_tx(
                        conn,
                        tx_id=tx_id,
                        quote_id=quote_rec.quote_id,
                        owner_id=self.settings.owner_id,
                        permission_id=perm_rec_saved.permission_id,
                        seller_id=merchant_rec.seller_id,
                        destination_ref=merchant_rec.destination_ref,
                        mock_account_id=merchant_rec.mock_account_id,
                        amount_paise=quote_rec.total_paise,
                        committed_at=now,
                    )
                except LedgerError as exc:
                    err_msg = str(exc)
                    race_code = (
                        ReasonCode.REPLAY_DETECTED
                        if "already marked paid" in err_msg.lower()
                        else ReasonCode.NO_USES_REMAINING
                    )
                    race_trace = list(decision_saved.trace) + [
                        {
                            "check": "atomic_ledger_debit",
                            "status": "FAIL",
                            "expected": "committed",
                            "actual": err_msg,
                            "reason_code": race_code.value,
                        }
                    ]
                    conn.execute(
                        """
                        UPDATE transactions
                        SET status = 'BLOCKED', reason_code = ?, explanation = ?,
                            first_mismatch_field = 'uses', debited_paise = 0,
                            balance_before_paise = ?, balance_after_paise = ?,
                            ledger_check_status = 'NO_DEBIT',
                            decision_trace_json = ?, decided_at = ?
                        WHERE tx_id = ?
                        """,
                        (
                            race_code.value,
                            err_msg,
                            bal_before_saved,
                            bal_before_saved,
                            json.dumps(race_trace),
                            now,
                            tx_id,
                        ),
                    )
                    ev = self.audit.append_event_in_tx(
                        conn,
                        event_type="PAYMENT_BLOCKED",
                        owner_id=self.settings.owner_id,
                        actor=caller_id,
                        entity_type="transaction",
                        entity_id=tx_id,
                        outcome="BLOCKED",
                        reason_code=race_code.value,
                        created_at=now,
                        details={"race_detail": err_msg, "quote_id": quote_rec.quote_id, "permission_id": perm_rec_saved.permission_id},
                    )
                    if not skip_receipt_if_blocked:
                        self._seal_receipt_for_tx_in_tx(conn, tx_id=tx_id, event=ev, now=now)
                    conn.execute(
                        "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                        (now, caller_id, idempotency_key),
                    )
                    res_dict = self._fetch_tx_dict(conn, tx_id)
                    assert res_dict is not None
                    return res_dict, ev, {
                        "target_id": perm_rec_saved.permission_id,
                        "outcome": "BLOCKED",
                        "debit_paise": 0,
                        "reason": race_code.value,
                    }

                ledger_ref = debit.ledger_ref
                bal_before = debit.balance_before_paise
                bal_after = debit.balance_after_paise
                debited_paise = quote_rec.total_paise
                final_status = "PAID"
                reason_code = decision_saved.reason_code.value
                explanation = f"Paid {format_inr_paise(debited_paise)} to {merchant_rec.seller_id} ({merchant_rec.destination_ref}). Ledger ref: {ledger_ref}."
                conn.execute(
                    """
                    UPDATE transactions
                    SET permission_id = ?, status = ?, reason_code = ?, explanation = ?,
                        first_mismatch_field = NULL, debited_paise = ?, balance_before_paise = ?,
                        balance_after_paise = ?, ledger_ref = ?, ledger_check_status = 'DEBIT_CONFIRMED',
                        decision_trace_json = ?, evaluated_json = ?, skipped_json = ?,
                        policy_snapshot_json = ?, decided_at = ?
                    WHERE tx_id = ?
                    """,
                    (
                        perm_rec_saved.permission_id,
                        final_status,
                        reason_code,
                        explanation,
                        debited_paise,
                        bal_before,
                        bal_after,
                        ledger_ref,
                        json.dumps(decision_saved.trace),
                        json.dumps(decision_saved.evaluated),
                        json.dumps(decision_saved.skipped_checks),
                        json.dumps(policy_snap_saved),
                        now,
                        tx_id,
                    ),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="PAYMENT_PAID",
                    owner_id=self.settings.owner_id,
                    actor=caller_id,
                    entity_type="transaction",
                    entity_id=tx_id,
                    outcome=final_status,
                    reason_code=reason_code,
                    created_at=now,
                    details={
                        "quote_id": quote_rec.quote_id,
                        "seller_id": quote_rec.seller_id,
                        "requested_paise": quote_rec.total_paise,
                        "debited_paise": debited_paise,
                        "ledger_ref": ledger_ref,
                        "permission_id": perm_rec_saved.permission_id,
                        "first_mismatch_field": None,
                    },
                )
                self._seal_receipt_for_tx_in_tx(conn, tx_id=tx_id, event=ev, now=now)
                conn.execute(
                    "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                    (now, caller_id, idempotency_key),
                )
                res_dict = self._fetch_tx_dict(conn, tx_id)
                assert res_dict is not None
                return res_dict, ev, {
                    "target_id": perm_rec_saved.permission_id,
                    "outcome": "PAID",
                    "debit_paise": debited_paise,
                    "reason": reason_code,
                }

        # Simulated crash hooks for automated recovery tests (only when explicitly requested).
        if simulate_crash_stage == "before_debit":
            raise RuntimeError("Simulated backend crash BEFORE ledger debit.")
        if simulate_crash_stage == "uncertain":
            raise RuntimeError("Simulated backend crash with UNCERTAIN ledger outcome.")

        assert needs_debit and merchant_rec is not None and quote_rec is not None and perm_rec_saved is not None and decision_saved is not None

        # Phase 2 (crash simulation only): commit ledger debit WITHOUT updating tx to PAID
        # so startup recovery detects the committed debit and restores SUCCESS without double-debiting!
        if simulate_crash_stage == "after_debit":
            with immediate_tx(conn):
                self.ledger.execute_debit_in_tx(
                    conn,
                    tx_id=tx_id,
                    quote_id=quote_rec.quote_id,
                    owner_id=self.settings.owner_id,
                    permission_id=perm_rec_saved.permission_id,
                    seller_id=merchant_rec.seller_id,
                    destination_ref=merchant_rec.destination_ref,
                    mock_account_id=merchant_rec.mock_account_id,
                    amount_paise=quote_rec.total_paise,
                    committed_at=now,
                )
            raise RuntimeError("Simulated backend crash AFTER ledger debit before transaction finalization.")

        raise RuntimeError(f"Unsupported simulate_crash_stage: {simulate_crash_stage}")

    def _seal_receipt_for_tx_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        tx_id: str,
        event: dict[str, Any],
        now: int,
    ) -> dict[str, Any]:
        tx = conn.execute("SELECT * FROM transactions WHERE tx_id = ?", (tx_id,)).fetchone()
        assert tx is not None
        receipt_body = {
            "owner_id": tx["owner_id"],
            "agent_id": tx["agent_id"],
            "permission_id": tx["permission_id"],
            "challenge_id": tx["challenge_id"],
            "quote_id": tx["quote_id"],
            "mode": tx["mode"],
            "agent_mode": tx["agent_mode"],
            "status": tx["status"],
            "reason_code": tx["reason_code"],
            "explanation": tx["explanation"],
            "requested_seller_id": tx["requested_seller_id"],
            "actual_total_paise": int(tx["requested_amount_paise"] or 0),
            "debited_paise": int(tx["debited_paise"]),
            "balance_before_paise": tx["balance_before_paise"],
            "balance_after_paise": tx["balance_after_paise"],
            "ledger_ref": tx["ledger_ref"],
            "first_mismatch_field": tx["first_mismatch_field"],
            "decision_trace": json.loads(tx["decision_trace_json"]),
            "policy_snapshot": json.loads(tx["policy_snapshot_json"]),
            "issued_at": int(tx["issued_at"]),
            "decided_at": int(tx["decided_at"] or now),
        }
        rcp = self.audit.create_receipt_in_tx(
            conn,
            tx_id=tx_id,
            owner_id=tx["owner_id"],
            event=event,
            receipt_body=receipt_body,
            created_at=now,
        )
        conn.execute(
            "UPDATE transactions SET receipt_id = ?, event_seq = ? WHERE tx_id = ?",
            (rcp["receipt_id"], event["seq"], tx_id),
        )
        return rcp

    def _policy_snapshot_dict(self, owner_row: sqlite3.Row) -> dict[str, Any]:
        return {
            "policy_version": int(owner_row["policy_version"]),
            "daily_limit_paise": int(owner_row["daily_limit_paise"]),
            "max_tx_paise": int(owner_row["max_tx_paise"]),
            "allowed_purposes": json.loads(owner_row["allowed_purposes_json"]),
            "allowed_sellers": json.loads(owner_row["allowed_sellers_json"]),
            "auth_generation": int(owner_row["auth_generation"]),
        }

    # --- Signer Callback Handlers ---

    def _handle_displayed(self, challenge_id: str, digest_hex: str, pages_total: int, pages_viewed: int) -> None:
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                conn.execute(
                    """
                    UPDATE challenges
                    SET pages_total = ?, pages_viewed = MAX(pages_viewed, ?), displayed_at = COALESCE(displayed_at, ?)
                    WHERE challenge_id = ? AND payload_sha256 = ? AND status = 'PENDING'
                    """,
                    (pages_total, pages_viewed, now, challenge_id, digest_hex),
                )
        finally:
            conn.close()
        self.event_hub.publish_from_thread(
            {
                "type": "oled_update",
                "challenge_id": challenge_id,
                "pages_total": pages_total,
                "pages_viewed": pages_viewed,
                "server_time": now,
            }
        )

    def _handle_signed(self, challenge_id: str, digest_hex: str, sig_hex: str) -> None:
        now = self.clock.now_ts()
        conn = self.open_conn()
        exact_tx_to_finalize: dict[str, Any] | None = None
        ev: dict[str, Any] | None = None
        result_msg: tuple[str, str, str, int, str] | None = None

        try:
            with immediate_tx(conn):
                chl = conn.execute(
                    "SELECT * FROM challenges WHERE challenge_id = ?", (challenge_id,)
                ).fetchone()
                if chl is None or chl["status"] != "PENDING":
                    return
                if chl["payload_sha256"] != digest_hex:
                    return

                owner_row = self._get_owner_row(conn)
                enrolled = self._get_enrolled_device_row(conn)
                parsed = parse_pg2_payload(chl["payload_ascii"])

                # Recheck stop, generation, expiry, and Ed25519 signature inside BEGIN IMMEDIATE!
                deny_code: ReasonCode | None = None
                if int(owner_row["stopped"]) == 1:
                    deny_code = ReasonCode.STOPPED
                elif int(owner_row["auth_generation"]) != int(chl["generation"]):
                    deny_code = ReasonCode.GENERATION_MISMATCH
                elif now >= int(chl["review_by"]) or now >= int(chl["expires_at"]):
                    deny_code = ReasonCode.EXPIRED
                elif enrolled is None or enrolled["key_fingerprint"] != parsed.key_fingerprint:
                    deny_code = ReasonCode.KEY_MISMATCH
                elif not verify_signature(enrolled["pubkey_hex"], parsed.to_bytes(), sig_hex):
                    deny_code = ReasonCode.BAD_SIGNATURE

                if deny_code is not None:
                    new_status = "EXPIRED" if deny_code == ReasonCode.EXPIRED else ("CANCELLED" if deny_code in (ReasonCode.STOPPED, ReasonCode.GENERATION_MISMATCH) else "REJECTED")
                    conn.execute(
                        "UPDATE challenges SET status = ?, decision_reason = ?, decided_at = ? WHERE challenge_id = ? AND status = 'PENDING'",
                        (new_status, deny_code.value, now, challenge_id),
                    )
                    tx = conn.execute("SELECT * FROM transactions WHERE challenge_id = ? AND status = 'AWAITING_APPROVAL'", (challenge_id,)).fetchone()
                    if tx is not None:
                        conn.execute(
                            "UPDATE transactions SET status = ?, reason_code = ?, explanation = ?, decided_at = ? WHERE tx_id = ?",
                            (new_status, deny_code.value, REASON_DESCRIPTIONS[deny_code], now, tx["tx_id"]),
                        )
                        conn.execute(
                            "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                            (now, tx["caller_id"], tx["idempotency_key"]),
                        )
                    ev = self.audit.append_event_in_tx(
                        conn,
                        event_type="CHALLENGE_DENIED_ON_SIGN",
                        owner_id=self.settings.owner_id,
                        actor=enrolled["key_fingerprint"][:12] if enrolled else "unknown",
                        entity_type="challenge",
                        entity_id=challenge_id,
                        outcome=new_status,
                        reason_code=deny_code.value,
                        created_at=now,
                    )
                    if tx is not None:
                        self._seal_receipt_for_tx_in_tx(conn, tx_id=tx["tx_id"], event=ev, now=now)
                    result_msg = (parsed.id, tx["tx_id"] if tx else "-", new_status, 0, deny_code.value)
                else:
                    # Conditional acceptance (nonce consumed exactly once!)
                    cur = conn.execute(
                        """
                        UPDATE challenges
                        SET status = 'ACCEPTED', signature_hex = ?, decision_reason = 'APPROVED', decided_at = ?
                        WHERE challenge_id = ? AND status = 'PENDING'
                        """,
                        (sig_hex, now, challenge_id),
                    )
                    if cur.rowcount != 1:
                        return
                    perm_id = f"prm_{parsed.id[:16]}"
                    time_lock_s = min(max(1, int(parsed.expires_at - parsed.issued_at)), STRICT_TIME_LOCK_MAX_S)
                    conn.execute(
                        """
                        INSERT INTO permissions (
                            permission_id, task_id, challenge_id, owner_id, agent_id, mode,
                            generation, key_fingerprint, purpose, seller_id, destination_ref,
                            origin, destination, travel_date, passengers, currency,
                            signed_amount_paise, inclusive_limit, signed_uses, spent_paise,
                            used_count, quote_sha256, payload_ascii, signature_hex,
                            policy_version, status, issued_at, signed_at, time_lock_seconds, expires_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'INR', ?, ?, ?, 0, 0, ?, ?, ?, ?, 'ACTIVE', ?, ?, ?, ?)
                        """,
                        (
                            perm_id,
                            chl["task_id"],
                            challenge_id,
                            parsed.owner,
                            parsed.agent,
                            parsed.mode,
                            parsed.generation,
                            parsed.key_fingerprint,
                            parsed.purpose,
                            parsed.seller,
                            parsed.destination_ref,
                            parsed.origin,
                            parsed.destination,
                            parsed.travel_date,
                            parsed.passengers,
                            parsed.amount_paise,
                            int(chl["inclusive_limit"]),
                            parsed.uses,
                            parsed.quote_sha256,
                            chl["payload_ascii"],
                            sig_hex,
                            int(owner_row["policy_version"]),
                            parsed.issued_at,
                            now,
                            time_lock_s,
                            parsed.expires_at,
                        ),
                    )
                    if chl["task_id"]:
                        conn.execute("UPDATE tasks SET status = 'ACTIVE' WHERE task_id = ?", (chl["task_id"],))
                    ev = self.audit.append_event_in_tx(
                        conn,
                        event_type="PERMISSION_SIGNED",
                        owner_id=parsed.owner,
                        actor=parsed.key_fingerprint[:12],
                        entity_type="permission",
                        entity_id=perm_id,
                        outcome="ACTIVE",
                        reason_code=ReasonCode.APPROVED.value,
                        created_at=now,
                        details={"mode": parsed.mode, "seller": parsed.seller, "amount_paise": parsed.amount_paise, "uses": parsed.uses},
                    )
                    tx = conn.execute(
                        "SELECT * FROM transactions WHERE challenge_id = ? AND status = 'AWAITING_APPROVAL'",
                        (challenge_id,),
                    ).fetchone()
                    if parsed.mode == "EXACT" and tx is not None:
                        exact_tx_to_finalize = {
                            "tx_id": tx["tx_id"],
                            "caller_id": tx["caller_id"],
                            "idempotency_key": tx["idempotency_key"],
                            "client_request_id": tx["client_request_id"],
                            "quote_id": tx["quote_id"],
                            "task_id": tx["task_id"],
                            "permission_id": perm_id,
                            "agent_mode": tx["agent_mode"],
                        }
                    else:
                        result_msg = (parsed.id, "-", "LIMIT_ACTIVE", 0, ReasonCode.OK.value)

            if ev is not None:
                self._broadcast_event(ev)
                if ev.get("event_type") == "PERMISSION_SIGNED":
                    rem = max(0, int(parsed.expires_at) - now)
                    self._set_oled_override(
                        "TIME_LOCK",
                        "TIME LOCK ACTIVE",
                        f"Remaining: {rem // 60:02d}:{rem % 60:02d}",
                        ttl_seconds=max(1, rem),
                    )

            if exact_tx_to_finalize is not None:
                res_dict, ev2, oled2 = self._finalize_payment_atomic(
                    conn=conn,
                    tx_id=exact_tx_to_finalize["tx_id"],
                    caller_id=exact_tx_to_finalize["caller_id"],
                    idempotency_key=exact_tx_to_finalize["idempotency_key"],
                    client_request_id=exact_tx_to_finalize["client_request_id"],
                    quote_id=exact_tx_to_finalize["quote_id"],
                    mode="EXACT",
                    task_id=exact_tx_to_finalize["task_id"],
                    permission_id=exact_tx_to_finalize["permission_id"],
                    agent_mode=exact_tx_to_finalize["agent_mode"],
                    untrusted_excerpt=None,
                    existing_tx_row=True,
                )
                if ev2:
                    self._broadcast_event(ev2, {"tx_id": res_dict["tx_id"], "status": res_dict["status"]})
                if oled2:
                    self.transport.send_result(oled2["target_id"], res_dict["tx_id"], oled2["outcome"], oled2["debit_paise"], oled2["reason"])
            elif result_msg is not None:
                self.transport.send_result(*result_msg)
        finally:
            conn.close()

    def _handle_rejected(self, challenge_id: str, digest_hex: str, reason: str) -> None:
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                cur = conn.execute(
                    "UPDATE challenges SET status = 'REJECTED', decision_reason = ?, decided_at = ? WHERE challenge_id = ? AND status = 'PENDING'",
                    (reason, now, challenge_id),
                )
                if cur.rowcount != 1:
                    return
                tx = conn.execute("SELECT * FROM transactions WHERE challenge_id = ? AND status = 'AWAITING_APPROVAL'", (challenge_id,)).fetchone()
                if tx is not None:
                    conn.execute(
                        "UPDATE transactions SET status = 'REJECTED', reason_code = ?, explanation = ?, decided_at = ? WHERE tx_id = ?",
                        (ReasonCode.USER_REJECTED.value, REASON_DESCRIPTIONS[ReasonCode.USER_REJECTED], now, tx["tx_id"]),
                    )
                    conn.execute(
                        "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                        (now, tx["caller_id"], tx["idempotency_key"]),
                    )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="CHALLENGE_REJECTED",
                    owner_id=self.settings.owner_id,
                    actor="device",
                    entity_type="challenge",
                    entity_id=challenge_id,
                    outcome="REJECTED",
                    reason_code=ReasonCode.USER_REJECTED.value,
                    created_at=now,
                    details={"reason": reason},
                )
                if tx is not None:
                    self._seal_receipt_for_tx_in_tx(conn, tx_id=tx["tx_id"], event=ev, now=now)
            self._broadcast_event(ev)
        finally:
            conn.close()

    def _handle_expired(self, challenge_id: str, digest_hex: str) -> None:
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                cur = conn.execute(
                    "UPDATE challenges SET status = 'EXPIRED', decision_reason = 'EXPIRED', decided_at = ? WHERE challenge_id = ? AND status = 'PENDING'",
                    (now, challenge_id),
                )
                if cur.rowcount != 1:
                    return
                tx = conn.execute("SELECT * FROM transactions WHERE challenge_id = ? AND status = 'AWAITING_APPROVAL'", (challenge_id,)).fetchone()
                if tx is not None:
                    conn.execute(
                        "UPDATE transactions SET status = 'EXPIRED', reason_code = ?, explanation = ?, decided_at = ? WHERE tx_id = ?",
                        (ReasonCode.EXPIRED.value, REASON_DESCRIPTIONS[ReasonCode.EXPIRED], now, tx["tx_id"]),
                    )
                    conn.execute(
                        "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                        (now, tx["caller_id"], tx["idempotency_key"]),
                    )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="CHALLENGE_EXPIRED",
                    owner_id=self.settings.owner_id,
                    actor="system",
                    entity_type="challenge",
                    entity_id=challenge_id,
                    outcome="EXPIRED",
                    reason_code=ReasonCode.EXPIRED.value,
                    created_at=now,
                )
                if tx is not None:
                    self._seal_receipt_for_tx_in_tx(conn, tx_id=tx["tx_id"], event=ev, now=now)
            self._broadcast_event(ev)
        finally:
            conn.close()

    # --- Emergency Stop & Deliberate Recovery ---

    def emergency_stop(self, *, source: str = "dashboard", reason: str = "Emergency Stop activated.", event_id: str | None = None) -> dict[str, Any]:
        """Durable global emergency stop latching owner, incrementing generation, cancelling pending work, revoking active grants."""
        now = self.clock.now_ts()
        stop_ev_id = event_id or f"stp_{random_id_hex()[:12]}"
        cancel_list: list[tuple[str, str]] = []
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                owner = self._get_owner_row(conn)
                new_gen = int(owner["auth_generation"]) + 1
                conn.execute(
                    """
                    UPDATE owner_state
                    SET stopped = 1, auth_generation = ?, stop_event_id = ?, stop_source = ?,
                        stop_reason = ?, stopped_at = ?, recovery_nonce = NULL,
                        recovery_requested_at = NULL, updated_at = ?
                    WHERE owner_id = ?
                    """,
                    (new_gen, stop_ev_id, source, reason, now, now, self.settings.owner_id),
                )
                pending_chls = conn.execute(
                    "SELECT challenge_id, payload_sha256 FROM challenges WHERE owner_id = ? AND status = 'PENDING'",
                    (self.settings.owner_id,),
                ).fetchall()
                for c in pending_chls:
                    cancel_list.append((c["challenge_id"], c["payload_sha256"]))
                conn.execute(
                    "UPDATE challenges SET status = 'CANCELLED', decision_reason = 'STOPPED', decided_at = ? WHERE owner_id = ? AND status = 'PENDING'",
                    (now, self.settings.owner_id),
                )
                conn.execute(
                    "UPDATE permissions SET status = 'REVOKED', revoked_at = ?, revoke_reason = 'STOPPED' WHERE owner_id = ? AND status = 'ACTIVE'",
                    (now, self.settings.owner_id),
                )
                pending_txs = conn.execute(
                    "SELECT tx_id, caller_id, idempotency_key FROM transactions WHERE owner_id = ? AND status = 'AWAITING_APPROVAL'",
                    (self.settings.owner_id,),
                ).fetchall()
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="EMERGENCY_STOP",
                    owner_id=self.settings.owner_id,
                    actor=source,
                    entity_type="owner",
                    entity_id=self.settings.owner_id,
                    outcome="STOPPED",
                    reason_code=ReasonCode.STOPPED.value,
                    created_at=now,
                    details={"stop_event_id": stop_ev_id, "auth_generation": new_gen, "reason": reason, "cancelled_challenges": len(pending_chls)},
                )
                for tx in pending_txs:
                    conn.execute(
                        "UPDATE transactions SET status = 'CANCELLED', reason_code = 'STOPPED', explanation = ?, decided_at = ? WHERE tx_id = ?",
                        (REASON_DESCRIPTIONS[ReasonCode.STOPPED], now, tx["tx_id"]),
                    )
                    conn.execute(
                        "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                        (now, tx["caller_id"], tx["idempotency_key"]),
                    )
                    self._seal_receipt_for_tx_in_tx(conn, tx_id=tx["tx_id"], event=ev, now=now)
        finally:
            conn.close()

        # Notify hardware AFTER commit (even if unreachable, DB latch is durable!).
        for cid, dig in cancel_list:
            self.transport.cancel(cid, dig)
        self.transport.send_stop(stop_ev_id, new_gen)
        self._broadcast_event(ev, {"stopped": True, "auth_generation": new_gen})
        return {"stopped": True, "stop_event_id": stop_ev_id, "auth_generation": new_gen, "source": source}

    def request_recovery(self) -> dict[str, Any]:
        """Step 1 of recovery: authenticated owner requests physical 2s Details hold on enrolled Key."""
        now = self.clock.now_ts()
        nonce = random_id_hex()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                owner = self._get_owner_row(conn)
                if int(owner["stopped"]) == 0:
                    return {"stopped": False, "status": "ALREADY_ACTIVE"}
                gen = int(owner["auth_generation"])
                conn.execute(
                    "UPDATE owner_state SET recovery_nonce = ?, recovery_requested_at = ?, updated_at = ? WHERE owner_id = ?",
                    (nonce, now, now, self.settings.owner_id),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="RECOVERY_REQUESTED",
                    owner_id=self.settings.owner_id,
                    actor=self.settings.owner_id,
                    entity_type="owner",
                    entity_id=self.settings.owner_id,
                    outcome="AWAITING_DEVICE",
                    reason_code=ReasonCode.OK.value,
                    created_at=now,
                    details={"auth_generation": gen, "nonce_prefix": nonce[:8]},
                )
        finally:
            conn.close()
        self._broadcast_event(ev)
        ok, code = self.transport.request_recovery(nonce, gen)
        if not ok:
            rc = ReasonCode(code) if code in ReasonCode._value2member_map_ else ReasonCode.DEVICE_OFFLINE
            raise ServiceError(rc, REASON_DESCRIPTIONS[rc], 409)
        return {"status": "AWAITING_PHYSICAL_RECOVERY", "auth_generation": gen, "nonce": nonce}

    def _handle_recovered(self, nonce_hex: str, gen: int, fp: str, sig_hex: str) -> None:
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                owner = self._get_owner_row(conn)
                enrolled = self._get_enrolled_device_row(conn)
                if enrolled is None or fp != enrolled["key_fingerprint"]:
                    return
                if not owner["recovery_nonce"] or nonce_hex != owner["recovery_nonce"]:
                    return
                if gen != int(owner["auth_generation"]):
                    return
                rec = build_recovery_record(key_fingerprint=fp, generation=gen, nonce_hex=nonce_hex)
                if not verify_signature(enrolled["pubkey_hex"], rec, sig_hex):
                    return
                # Clear latch ONLY. Old permissions stay REVOKED forever!
                conn.execute(
                    "UPDATE owner_state SET stopped = 0, recovery_nonce = NULL, recovery_requested_at = NULL, updated_at = ? WHERE owner_id = ?",
                    (now, self.settings.owner_id),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="EMERGENCY_RECOVERED",
                    owner_id=self.settings.owner_id,
                    actor=fp[:12],
                    entity_type="owner",
                    entity_id=self.settings.owner_id,
                    outcome="ACTIVE",
                    reason_code=ReasonCode.OK.value,
                    created_at=now,
                    details={"auth_generation": gen, "note": "Latch cleared; previous permissions remain revoked."},
                )
            self._broadcast_event(ev, {"stopped": False, "auth_generation": gen})
        finally:
            conn.close()

    def _handle_device_event(self, event_type: str, reason_code: str, detail: str, observed_fp: str | None = None) -> None:
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type=event_type,
                    owner_id=self.settings.owner_id,
                    actor="device_bridge",
                    entity_type="device",
                    entity_id=(observed_fp or "none")[:16],
                    outcome="ALERT" if reason_code != "OK" else "OK",
                    reason_code=reason_code,
                    created_at=now,
                    details={"detail": detail, "observed_fingerprint": observed_fp},
                )
        finally:
            conn.close()
        self._broadcast_event(ev)

    # --- Owner Policy ---

    def get_policy(self) -> dict[str, Any]:
        conn = self.open_conn()
        try:
            row = self._get_owner_row(conn)
            now = self.clock.now_ts()
            return {
                **self._policy_snapshot_dict(row),
                "owner_id": row["owner_id"],
                "balance_paise": int(row["balance_paise"]),
                "starting_balance_paise": int(row["starting_balance_paise"]),
                "spent_today_ist_paise": self._spent_today_ist(conn, now),
                "stopped": bool(row["stopped"]),
                "stop_event_id": row["stop_event_id"],
                "stop_source": row["stop_source"],
                "stop_reason": row["stop_reason"],
                "stopped_at": row["stopped_at"],
                "recovery_pending": bool(row["recovery_nonce"]),
            }
        finally:
            conn.close()

    def update_policy(
        self,
        *,
        daily_limit_paise: int | None = None,
        max_tx_paise: int | None = None,
        allowed_sellers: list[str] | None = None,
        allowed_purposes: list[str] | None = None,
    ) -> dict[str, Any]:
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                row = self._get_owner_row(conn)
                new_daily = validate_paise(daily_limit_paise) if daily_limit_paise is not None else int(row["daily_limit_paise"])
                new_max = validate_paise(max_tx_paise) if max_tx_paise is not None else int(row["max_tx_paise"])
                new_sellers = allowed_sellers if allowed_sellers is not None else json.loads(row["allowed_sellers_json"])
                new_purposes = [p.upper() for p in allowed_purposes] if allowed_purposes is not None else json.loads(row["allowed_purposes_json"])
                new_ver = int(row["policy_version"]) + 1
                conn.execute(
                    """
                    UPDATE owner_state
                    SET daily_limit_paise = ?, max_tx_paise = ?, allowed_sellers_json = ?,
                        allowed_purposes_json = ?, policy_version = ?, updated_at = ?
                    WHERE owner_id = ?
                    """,
                    (new_daily, new_max, json.dumps(new_sellers), json.dumps(new_purposes), new_ver, now, self.settings.owner_id),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="POLICY_UPDATED",
                    owner_id=self.settings.owner_id,
                    actor=self.settings.owner_id,
                    entity_type="policy",
                    entity_id=f"v{new_ver}",
                    outcome="OK",
                    reason_code=ReasonCode.OK.value,
                    created_at=now,
                    details={"daily_limit_paise": new_daily, "max_tx_paise": new_max, "allowed_sellers": new_sellers, "allowed_purposes": new_purposes},
                )
            self._broadcast_event(ev)
            return self.get_policy()
        finally:
            conn.close()

    # --- Read & Evidence APIs ---

    def _fetch_tx_dict(self, conn: sqlite3.Connection, tx_id: str) -> dict[str, Any] | None:
        r = conn.execute("SELECT * FROM transactions WHERE tx_id = ?", (tx_id,)).fetchone()
        if r is None:
            return None
        d = dict(r)
        d["decision_trace"] = json.loads(d.pop("decision_trace_json"))
        d["evaluated"] = json.loads(d.pop("evaluated_json"))
        d["skipped_checks"] = json.loads(d.pop("skipped_json"))
        d["policy_snapshot"] = json.loads(d.pop("policy_snapshot_json"))
        return d

    def get_transaction(self, tx_id: str, *, caller_role: str | None = None, caller_id: str | None = None, owner_id: str | None = None) -> dict[str, Any]:
        conn = self.open_conn()
        try:
            tx = self._fetch_tx_dict(conn, tx_id)
            if tx is None:
                raise ServiceError(ReasonCode.NOT_FOUND, "Transaction not found.", 404)
            if owner_id and tx["owner_id"] != owner_id:
                raise ServiceError(ReasonCode.FORBIDDEN, "Access denied.", 403)
            if caller_role == "agent" and caller_id and tx["caller_id"] != caller_id:
                raise ServiceError(ReasonCode.FORBIDDEN, "Agent can only read its own requests.", 403)
            return tx
        finally:
            conn.close()

    def list_transactions(self, *, search: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        conn = self.open_conn()
        try:
            if search and search.strip():
                like = f"%{search.strip()}%"
                rows = conn.execute(
                    """
                    SELECT tx_id FROM transactions
                    WHERE owner_id = ? AND (tx_id LIKE ? OR requested_seller_id LIKE ? OR reason_code LIKE ? OR status LIKE ? OR ledger_ref LIKE ?)
                    ORDER BY issued_at DESC, rowid DESC LIMIT ?
                    """,
                    (self.settings.owner_id, like, like, like, like, like, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT tx_id FROM transactions WHERE owner_id = ? ORDER BY issued_at DESC, rowid DESC LIMIT ?",
                    (self.settings.owner_id, limit),
                ).fetchall()
            out = []
            for r in rows:
                d = self._fetch_tx_dict(conn, r["tx_id"])
                if d is not None:
                    out.append(d)
            return out
        finally:
            conn.close()

    def list_security_events(self, *, after_seq: int = 0, limit: int = 200) -> list[dict[str, Any]]:
        conn = self.open_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM security_events WHERE owner_id = ? AND seq > ? ORDER BY seq ASC LIMIT ?",
                (self.settings.owner_id, after_seq, limit),
            ).fetchall()
            return [
                {
                    "seq": int(r["seq"]),
                    "event_id": r["event_id"],
                    "event_type": r["event_type"],
                    "actor": r["actor"],
                    "entity_type": r["entity_type"],
                    "entity_id": r["entity_id"],
                    "outcome": r["outcome"],
                    "reason_code": r["reason_code"],
                    "prev_hash": r["prev_hash"],
                    "event_hash": r["event_hash"],
                    "body": json.loads(r["body_json"]),
                    "created_at": int(r["created_at"]),
                }
                for r in rows
            ]
        finally:
            conn.close()

    def device_status_dict(self) -> dict[str, Any]:
        snap: SignerSnapshot = self.transport.snapshot()
        return {
            "mode": snap.mode,
            "role": snap.role,
            "online": snap.online,
            "port": snap.port,
            "firmware_version": snap.firmware_version,
            "display_profile": snap.display_profile,
            "display_state": snap.display_state,
            "display_verified": snap.display_verified,
            "stopped": snap.stopped,
            "key_mismatch": snap.key_mismatch,
            "observed_fingerprint": snap.observed_fingerprint,
            "enrolled_fingerprint": snap.enrolled_fingerprint,
            "last_ack_frame": snap.last_ack_frame,
            "boot_id": snap.boot_id,
            "state": snap.state,
            "last_error": snap.last_error,
            "pending": (
                {
                    "challenge_id": snap.pending.challenge_id,
                    "target_id": snap.pending.target_id,
                    "mode": snap.pending.mode,
                    "inclusive_limit": snap.pending.inclusive_limit,
                    "pages": snap.pending.pages,
                    "pages_viewed": snap.pending.pages_viewed,
                    "issued_at": snap.pending.issued_at,
                    "review_by": snap.pending.review_by,
                    "expires_at": snap.pending.expires_at,
                    "digest_hex": snap.pending.digest_hex,
                }
                if snap.pending
                else None
            ),
            "observed_events": snap.observed_events[:20],
            "physical_inputs": snap.physical_inputs[:15],
        }

    def export_evidence(self, tx_id: str, *, owner_id: str | None = None) -> dict[str, Any]:
        if owner_id and owner_id != self.settings.owner_id:
            raise ServiceError(ReasonCode.FORBIDDEN, "Evidence belongs to a different owner.", 403)
        try:
            evidence = self.audit.export_evidence(
                tx_id=tx_id,
                owner_id=self.settings.owner_id,
                created_at=self.clock.now_ts(),
            )
            return evidence
        except KeyError as exc:
            raise ServiceError(ReasonCode.NOT_FOUND, str(exc), 404) from exc

    def trust_bundle(self) -> dict[str, Any]:
        enrolled = self._get_enrolled_device_row(self._admin_conn)
        dev_info = dict(enrolled) if enrolled is not None else None
        return self.audit.build_trust_bundle(
            device_info=dev_info,
            merchants_map=self.merchants.public_keys_map(),
            created_at=self.clock.now_ts(),
        )

    def balance_invariant(self) -> dict[str, int | bool]:
        conn = self.open_conn()
        try:
            return check_balance_invariant(conn, self.settings.owner_id)
        finally:
            conn.close()

    # =========================================================================
    # FEATURE 1, 2 & 3: Time Lock (5m), Cooling Period (15m) & Recovery Mode
    # =========================================================================

    def _set_oled_override(self, mode: str, line1: str, line2: str, *, ttl_seconds: int = 30) -> None:
        now = self.clock.now_ts()
        with self._oled_lock:
            self._oled_status_override = {
                "mode": mode,
                "line1": line1,
                "line2": line2,
                "until_ts": now + ttl_seconds,
                "set_at": now,
            }
        try:
            self.transport.send_status(mode, line1, line2)
        except Exception:
            pass

    def _load_risk_rules(self, conn: sqlite3.Connection) -> RiskRulesConfig:
        row = conn.execute(
            "SELECT * FROM risk_rules WHERE owner_id = ?", (self.settings.owner_id,)
        ).fetchone()
        if row is None:
            return RiskRulesConfig()
        return RiskRulesConfig(
            enabled=bool(row["enabled"]),
            cooling_duration_seconds=int(row["cooling_duration_seconds"]),
            high_amount_threshold_paise=int(row["high_amount_threshold_paise"]),
            trigger_on_new_seller=bool(row["trigger_on_new_seller"]),
            trigger_on_daily_ratio_pct=int(row["trigger_on_daily_ratio_pct"]),
            high_risk_sellers=tuple(json.loads(row["high_risk_sellers_json"])),
            high_risk_purposes=tuple(json.loads(row["high_risk_purposes_json"])),
            trigger_on_untrusted_note=bool(row["trigger_on_untrusted_note"]),
        )

    def get_risk_rules(self) -> dict[str, Any]:
        conn = self.open_conn()
        try:
            row = conn.execute(
                "SELECT * FROM risk_rules WHERE owner_id = ?", (self.settings.owner_id,)
            ).fetchone()
            if row is None:
                return {
                    "enabled": True,
                    "cooling_duration_seconds": DEFAULT_COOLING_SECONDS,
                    "high_amount_threshold_paise": DEFAULT_HIGH_AMOUNT_THRESHOLD_PAISE,
                    "trigger_on_new_seller": False,
                    "trigger_on_daily_ratio_pct": 0,
                    "high_risk_sellers": [],
                    "high_risk_purposes": [],
                    "trigger_on_untrusted_note": False,
                    "updated_at": self.clock.now_ts(),
                }
            return {
                "enabled": bool(row["enabled"]),
                "cooling_duration_seconds": int(row["cooling_duration_seconds"]),
                "high_amount_threshold_paise": int(row["high_amount_threshold_paise"]),
                "trigger_on_new_seller": bool(row["trigger_on_new_seller"]),
                "trigger_on_daily_ratio_pct": int(row["trigger_on_daily_ratio_pct"]),
                "high_risk_sellers": json.loads(row["high_risk_sellers_json"]),
                "high_risk_purposes": json.loads(row["high_risk_purposes_json"]),
                "trigger_on_untrusted_note": bool(row["trigger_on_untrusted_note"]),
                "updated_at": int(row["updated_at"]),
            }
        finally:
            conn.close()

    def update_risk_rules(
        self,
        *,
        enabled: bool | None = None,
        cooling_duration_seconds: int | None = None,
        high_amount_threshold_paise: int | None = None,
        trigger_on_new_seller: bool | None = None,
        trigger_on_daily_ratio_pct: int | None = None,
        high_risk_sellers: list[str] | None = None,
        high_risk_purposes: list[str] | None = None,
        trigger_on_untrusted_note: bool | None = None,
    ) -> dict[str, Any]:
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                cur = self._load_risk_rules(conn)
                new_enabled = cur.enabled if enabled is None else bool(enabled)
                new_dur = cur.cooling_duration_seconds if cooling_duration_seconds is None else int(cooling_duration_seconds)
                if new_dur < 60 or new_dur > 86400:
                    raise ServiceError(ReasonCode.INVALID_INPUT, "Cooling duration must be between 60 and 86400 seconds.", 400)
                new_thresh = cur.high_amount_threshold_paise if high_amount_threshold_paise is None else validate_paise(int(high_amount_threshold_paise))
                new_seller_flag = cur.trigger_on_new_seller if trigger_on_new_seller is None else bool(trigger_on_new_seller)
                new_ratio = cur.trigger_on_daily_ratio_pct if trigger_on_daily_ratio_pct is None else int(trigger_on_daily_ratio_pct)
                if new_ratio < 0 or new_ratio > 100:
                    raise ServiceError(ReasonCode.INVALID_INPUT, "Daily ratio percent must be 0..100.", 400)
                new_sellers = list(cur.high_risk_sellers) if high_risk_sellers is None else [s.strip() for s in high_risk_sellers if s.strip()]
                new_purposes = list(cur.high_risk_purposes) if high_risk_purposes is None else [p.strip().upper() for p in high_risk_purposes if p.strip()]
                new_note = cur.trigger_on_untrusted_note if trigger_on_untrusted_note is None else bool(trigger_on_untrusted_note)

                conn.execute(
                    """
                    INSERT INTO risk_rules (
                        owner_id, enabled, cooling_duration_seconds, high_amount_threshold_paise,
                        trigger_on_new_seller, trigger_on_daily_ratio_pct,
                        high_risk_sellers_json, high_risk_purposes_json,
                        trigger_on_untrusted_note, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(owner_id) DO UPDATE SET
                        enabled = excluded.enabled,
                        cooling_duration_seconds = excluded.cooling_duration_seconds,
                        high_amount_threshold_paise = excluded.high_amount_threshold_paise,
                        trigger_on_new_seller = excluded.trigger_on_new_seller,
                        trigger_on_daily_ratio_pct = excluded.trigger_on_daily_ratio_pct,
                        high_risk_sellers_json = excluded.high_risk_sellers_json,
                        high_risk_purposes_json = excluded.high_risk_purposes_json,
                        trigger_on_untrusted_note = excluded.trigger_on_untrusted_note,
                        updated_at = excluded.updated_at
                    """,
                    (
                        self.settings.owner_id,
                        1 if new_enabled else 0,
                        new_dur,
                        new_thresh,
                        1 if new_seller_flag else 0,
                        new_ratio,
                        json.dumps(new_sellers),
                        json.dumps(new_purposes),
                        1 if new_note else 0,
                        now,
                    ),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="RISK_RULES_UPDATED",
                    owner_id=self.settings.owner_id,
                    actor=self.settings.owner_id,
                    entity_type="risk_rules",
                    entity_id=self.settings.owner_id,
                    outcome="OK",
                    reason_code=ReasonCode.OK.value,
                    created_at=now,
                    details={
                        "enabled": new_enabled,
                        "cooling_duration_seconds": new_dur,
                        "high_amount_threshold_paise": new_thresh,
                        "trigger_on_new_seller": new_seller_flag,
                        "trigger_on_daily_ratio_pct": new_ratio,
                        "high_risk_sellers": new_sellers,
                        "high_risk_purposes": new_purposes,
                        "trigger_on_untrusted_note": new_note,
                    },
                )
            self._broadcast_event(ev)
            return self.get_risk_rules()
        finally:
            conn.close()

    def _cooling_from_row(self, row: sqlite3.Row | None, *, now: int, perm_status_map: dict[str, tuple[str, int]] | None = None) -> dict[str, Any] | None:
        if row is None:
            return None
        pid = row["permission_id"]
        perm_status = None
        perm_expires_at = None
        perm_expired = False
        if pid and perm_status_map is not None and pid in perm_status_map:
            perm_status, perm_expires_at = perm_status_map[pid]
            perm_expired = (perm_status == "EXPIRED") or (now >= perm_expires_at)
        rem = max(0, int(row["ends_at"]) - now) if row["status"] == "ACTIVE" else 0
        return {
            "cooling_id": row["cooling_id"],
            "tx_id": row["tx_id"],
            "agent_id": row["agent_id"],
            "permission_id": pid,
            "permission_status": perm_status,
            "permission_expires_at": perm_expires_at,
            "permission_expired": perm_expired,
            "quote_id": row["quote_id"],
            "seller_id": row["seller_id"],
            "amount_paise": int(row["amount_paise"]),
            "mode": row["mode"],
            "reason_code": row["reason_code"],
            "risk_reason": row["risk_reason"],
            "risk_score": int(row["risk_score"]),
            "triggered_rules": json.loads(row["triggered_rules_json"]),
            "status": row["status"],
            "duration_seconds": int(row["duration_seconds"]),
            "started_at": int(row["started_at"]),
            "ends_at": int(row["ends_at"]),
            "remaining_seconds": rem,
            "completed_at": row["completed_at"],
            "cancelled_at": row["cancelled_at"],
            "cancel_reason": row["cancel_reason"],
            "approved_at": row["approved_at"],
            "approved_permission_id": row["approved_permission_id"],
            "requires_new_permission": bool(perm_expired and row["status"] in ("ACTIVE", "COMPLETED", "BLOCKED_EXPIRED")),
        }

    def sweep_timers(self) -> dict[str, Any]:
        """Authoritatively expire 5-min permissions & complete 15-min cooling periods using backend time."""
        now = self.clock.now_ts()
        events_to_broadcast: list[dict[str, Any]] = []
        expired_perms: list[str] = []
        completed_coolings: list[str] = []

        conn = self.open_conn()
        try:
            due_perms = conn.execute(
                "SELECT permission_id FROM permissions WHERE owner_id = ? AND status = 'ACTIVE' AND expires_at <= ?",
                (self.settings.owner_id, now),
            ).fetchall()
            due_coolings = conn.execute(
                "SELECT cooling_id, tx_id, permission_id FROM cooling_periods WHERE owner_id = ? AND status = 'ACTIVE' AND ends_at <= ?",
                (self.settings.owner_id, now),
            ).fetchall()
            if not due_perms and not due_coolings:
                return {"expired_permissions": [], "completed_coolings": [], "server_time": now}

            with immediate_tx(conn):
                for pr in due_perms:
                    pid = str(pr["permission_id"])
                    cur = conn.execute(
                        """
                        UPDATE permissions
                        SET status = 'EXPIRED', expired_at = ?
                        WHERE permission_id = ? AND owner_id = ? AND status = 'ACTIVE' AND expires_at <= ?
                        """,
                        (now, pid, self.settings.owner_id, now),
                    )
                    if cur.rowcount == 1:
                        expired_perms.append(pid)
                        ev = self.audit.append_event_in_tx(
                            conn,
                            event_type="PERMISSION_EXPIRED",
                            owner_id=self.settings.owner_id,
                            actor="system_clock",
                            entity_type="permission",
                            entity_id=pid,
                            outcome="EXPIRED",
                            reason_code=ReasonCode.EXPIRED.value,
                            created_at=now,
                            details={"note": "Strict 5-minute Digital Payment Time Lock expired."},
                        )
                        events_to_broadcast.append(ev)

                for cr in due_coolings:
                    cid = str(cr["cooling_id"])
                    perm_exp = False
                    if cr["permission_id"]:
                        pr_row = conn.execute(
                            "SELECT status, expires_at FROM permissions WHERE permission_id = ?",
                            (cr["permission_id"],),
                        ).fetchone()
                        if pr_row is not None:
                            perm_exp = (pr_row["status"] == "EXPIRED") or (now >= int(pr_row["expires_at"]))
                    cur = conn.execute(
                        """
                        UPDATE cooling_periods
                        SET status = 'COMPLETED', completed_at = ?, updated_at = ?
                        WHERE cooling_id = ? AND owner_id = ? AND status = 'ACTIVE' AND ends_at <= ?
                        """,
                        (now, now, cid, self.settings.owner_id, now),
                    )
                    if cur.rowcount == 1:
                        completed_coolings.append(cid)
                        ev = self.audit.append_event_in_tx(
                            conn,
                            event_type="COOLING_PERIOD_COMPLETED",
                            owner_id=self.settings.owner_id,
                            actor="system_clock",
                            entity_type="cooling_period",
                            entity_id=cid,
                            outcome="COMPLETED",
                            reason_code=ReasonCode.OK.value,
                            created_at=now,
                            details={
                                "tx_id": cr["tx_id"],
                                "permission_id": cr["permission_id"],
                                "original_permission_expired": perm_exp,
                                "auto_executed": False,
                                "note": "Cooling completed. Fresh owner approval required before execution.",
                            },
                        )
                        events_to_broadcast.append(ev)
        finally:
            conn.close()

        if expired_perms:
            self._set_oled_override(
                "BLOCKED_EXPIRED",
                "PAYMENT BLOCKED",
                "Permission expired.",
                ttl_seconds=60,
            )
        for ev in events_to_broadcast:
            self._broadcast_event(ev)
        return {
            "expired_permissions": expired_perms,
            "completed_coolings": completed_coolings,
            "server_time": now,
        }

    def get_timelock_status(self) -> dict[str, Any]:
        self.sweep_timers()
        now = self.clock.now_ts()
        perms = self.list_permissions()
        active = [p for p in perms if p["status"] == "ACTIVE" and p["remaining_seconds"] > 0]
        active.sort(key=lambda p: p["expires_at"])
        primary = active[0] if active else None
        return {
            "server_time": now,
            "strict_max_seconds": STRICT_TIME_LOCK_MAX_S,
            "active_count": len(active),
            "primary_active": primary,
            "active_permissions": active,
            "recent_expired": [p for p in perms if p["status"] == "EXPIRED"][:10],
            "ai_can_modify_timer": False,
        }

    def list_cooling_periods(self) -> list[dict[str, Any]]:
        self.sweep_timers()
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            perm_rows = conn.execute(
                "SELECT permission_id, status, expires_at FROM permissions WHERE owner_id = ?",
                (self.settings.owner_id,),
            ).fetchall()
            pmap = {str(r["permission_id"]): (str(r["status"]), int(r["expires_at"])) for r in perm_rows}
            rows = conn.execute(
                "SELECT * FROM cooling_periods WHERE owner_id = ? ORDER BY started_at DESC LIMIT 40",
                (self.settings.owner_id,),
            ).fetchall()
            return [c for r in rows if (c := self._cooling_from_row(r, now=now, perm_status_map=pmap)) is not None]
        finally:
            conn.close()

    def get_cooling_period(self, cooling_id: str) -> dict[str, Any]:
        self.sweep_timers()
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            row = conn.execute(
                "SELECT * FROM cooling_periods WHERE cooling_id = ? AND owner_id = ?",
                (cooling_id, self.settings.owner_id),
            ).fetchone()
            if row is None:
                raise ServiceError(ReasonCode.NOT_FOUND, f"Cooling period {cooling_id} not found.", 404)
            perm_rows = conn.execute(
                "SELECT permission_id, status, expires_at FROM permissions WHERE owner_id = ?",
                (self.settings.owner_id,),
            ).fetchall()
            pmap = {str(r["permission_id"]): (str(r["status"]), int(r["expires_at"])) for r in perm_rows}
            item = self._cooling_from_row(row, now=now, perm_status_map=pmap)
            assert item is not None
            return item
        finally:
            conn.close()

    def cancel_cooling_period(self, cooling_id: str, *, reason: str = "Owner cancelled payment during cooling period.") -> dict[str, Any]:
        self.sweep_timers()
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                row = conn.execute(
                    "SELECT * FROM cooling_periods WHERE cooling_id = ? AND owner_id = ?",
                    (cooling_id, self.settings.owner_id),
                ).fetchone()
                if row is None:
                    raise ServiceError(ReasonCode.NOT_FOUND, f"Cooling period {cooling_id} not found.", 404)
                if row["status"] in ("CANCELLED", "CONSUMED"):
                    raise ServiceError(ReasonCode.INVALID_INPUT, f"Cooling period already {row['status']}.", 409)
                conn.execute(
                    """
                    UPDATE cooling_periods
                    SET status = 'CANCELLED', cancelled_at = ?, cancel_reason = ?, updated_at = ?
                    WHERE cooling_id = ?
                    """,
                    (now, reason, now, cooling_id),
                )
                conn.execute(
                    """
                    UPDATE transactions
                    SET status = 'CANCELLED', reason_code = ?, explanation = ?, decided_at = ?
                    WHERE tx_id = ?
                    """,
                    (ReasonCode.COOLING_CANCELLED.value, reason, now, row["tx_id"]),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="COOLING_PERIOD_CANCELLED",
                    owner_id=self.settings.owner_id,
                    actor=self.settings.owner_id,
                    entity_type="cooling_period",
                    entity_id=cooling_id,
                    outcome="CANCELLED",
                    reason_code=ReasonCode.COOLING_CANCELLED.value,
                    created_at=now,
                    details={"tx_id": row["tx_id"], "reason": reason},
                )
                self._seal_receipt_for_tx_in_tx(conn, tx_id=row["tx_id"], event=ev, now=now)
            self._broadcast_event(ev)
            return self.get_cooling_period(cooling_id)
        finally:
            conn.close()

    def approve_cooling_period(self, cooling_id: str, *, permission_id: str | None = None) -> dict[str, Any]:
        """Fresh owner approval after 15-min cooling completes. Never bypasses cooling or expired 5-min permissions."""
        self.sweep_timers()
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            row = conn.execute(
                "SELECT * FROM cooling_periods WHERE cooling_id = ? AND owner_id = ?",
                (cooling_id, self.settings.owner_id),
            ).fetchone()
            if row is None:
                raise ServiceError(ReasonCode.NOT_FOUND, f"Cooling period {cooling_id} not found.", 404)
            if row["status"] == "ACTIVE":
                rem = max(0, int(row["ends_at"]) - now)
                raise ServiceError(
                    ReasonCode.COOLING_PERIOD_ACTIVE,
                    f"Cooling period is still active ({rem // 60:02d}:{rem % 60:02d} remaining). Cannot bypass or shorten cooling period.",
                    409,
                )
            if row["status"] not in ("COMPLETED", "BLOCKED_EXPIRED"):
                raise ServiceError(ReasonCode.INVALID_INPUT, f"Cooling period cannot be approved in status {row['status']}.", 409)

            tx_row = conn.execute("SELECT * FROM transactions WHERE tx_id = ?", (row["tx_id"],)).fetchone()
            if tx_row is None:
                raise ServiceError(ReasonCode.NOT_FOUND, "Underlying transaction not found.", 404)

            target_perm_id = permission_id or row["permission_id"]

            res_dict, ev, oled_info = self._finalize_payment_atomic(
                conn=conn,
                tx_id=row["tx_id"],
                caller_id=tx_row["caller_id"],
                idempotency_key=tx_row["idempotency_key"],
                client_request_id=tx_row["client_request_id"],
                quote_id=row["quote_id"],
                mode=row["mode"],
                task_id=tx_row["task_id"],
                permission_id=target_perm_id,
                agent_mode=tx_row["agent_mode"],
                untrusted_excerpt=tx_row["untrusted_excerpt"],
                existing_tx_row=True,
                cooling_override_completed=True,
                skip_receipt_if_blocked=True,
            )

            with immediate_tx(conn):
                if res_dict["status"] == "PAID":
                    conn.execute(
                        """
                        UPDATE cooling_periods
                        SET status = 'CONSUMED', approved_at = ?, approved_permission_id = ?, updated_at = ?
                        WHERE cooling_id = ?
                        """,
                        (now, target_perm_id, now, cooling_id),
                    )
                elif res_dict["reason_code"] == ReasonCode.EXPIRED.value:
                    conn.execute(
                        """
                        UPDATE cooling_periods
                        SET status = 'BLOCKED_EXPIRED', updated_at = ?
                        WHERE cooling_id = ?
                        """,
                        (now, cooling_id),
                    )

            if oled_info is not None:
                self.transport.send_result(
                    oled_info["target_id"],
                    res_dict["tx_id"],
                    oled_info["outcome"],
                    oled_info["debit_paise"],
                    oled_info["reason"],
                )
            if ev is not None:
                self._broadcast_event(ev, {"cooling_id": cooling_id, "tx_id": res_dict["tx_id"], "status": res_dict["status"]})

            return {
                "cooling": self.get_cooling_period(cooling_id),
                "transaction": res_dict,
            }
        finally:
            conn.close()

    def recover_incomplete_transactions(self, *, trigger_source: str = "MANUAL") -> dict[str, Any]:
        """Inspect incomplete transactions against the real simulated bank ledger on startup/restart.

        - Debit confirmed in ledger_entries -> restore as PAID (SUCCESS_RESTORED) without debiting again.
        - No debit confirmed -> mark PENDING_RECONCILIATION without auto-retrying or debiting.
        - Uncertain / conflicting -> mark UNRESOLVED (UNCERTAIN_DO_NOT_RETRY) without auto-retrying.
        """
        now = self.clock.now_ts()
        conn = self.open_conn()
        logs_created: list[dict[str, Any]] = []
        ev_list: list[dict[str, Any]] = []
        recovery_event_id = f"rec_{random_id_hex()[:12]}"
        restored = 0
        pending_rec = 0
        uncertain = 0

        try:
            incomplete = conn.execute(
                """
                SELECT * FROM transactions
                WHERE owner_id = ?
                  AND (
                    status IN ('PROCESSING', 'REQUESTED')
                    OR (status = 'UNRESOLVED' AND recovery_status IS NULL)
                  )
                ORDER BY issued_at ASC, rowid ASC
                """,
                (self.settings.owner_id,),
            ).fetchall()

            if incomplete:
                self._set_oled_override(
                    "RECOVERY_CHECKING",
                    "RECOVERY MODE",
                    "Checking transaction...",
                    ttl_seconds=30,
                )

            if not incomplete and trigger_source == "STARTUP":
                return {
                    "recovery_event_id": None,
                    "trigger_source": trigger_source,
                    "inspected_count": 0,
                    "restored_success_count": 0,
                    "pending_reconciliation_count": 0,
                    "uncertain_count": 0,
                    "logs": [],
                    "summary": "No incomplete transactions detected on startup.",
                }

            with immediate_tx(conn):
                conn.execute(
                    """
                    INSERT INTO recovery_events (
                        recovery_event_id, owner_id, trigger_source, inspected_count,
                        restored_success_count, pending_reconciliation_count, uncertain_count,
                        summary, created_at
                    ) VALUES (?, ?, ?, 0, 0, 0, 0, 'Inspecting incomplete transactions...', ?)
                    """,
                    (recovery_event_id, self.settings.owner_id, trigger_source, now),
                )

                for tx in incomplete:
                    tx_id = str(tx["tx_id"])
                    prev_status = str(tx["status"])
                    eval_obj = json.loads(tx["evaluated_json"] or "{}")
                    flagged_uncertain = bool(eval_obj.get("uncertain_ledger")) or tx["ledger_check_status"] == "UNCERTAIN"

                    ldg_by_tx = conn.execute(
                        "SELECT * FROM ledger_entries WHERE tx_id = ?", (tx_id,)
                    ).fetchone()
                    ldg_by_quote = (
                        conn.execute(
                            "SELECT * FROM ledger_entries WHERE quote_id = ?", (tx["quote_id"],)
                        ).fetchone()
                        if tx["quote_id"]
                        else None
                    )

                    log_id = f"rlog_{random_id_hex()[:12]}"

                    if ldg_by_tx is not None and not flagged_uncertain:
                        # CASE A: Debit ALREADY CONFIRMED for this exact tx_id -> restore SUCCESS, NO duplicate debit!
                        restored += 1
                        ledger_status = "DEBIT_CONFIRMED"
                        recovered_status = "SUCCESS_RESTORED"
                        ledger_ref = str(ldg_by_tx["ledger_ref"])
                        amt = int(ldg_by_tx["amount_paise"])
                        reason_text = (
                            f"System restart detected. Ledger debit {ledger_ref} confirmed for {format_inr_paise(amt)}. "
                            "Restored as SUCCESS without debiting again."
                        )
                        conn.execute(
                            """
                            UPDATE transactions
                            SET status = 'PAID',
                                reason_code = 'APPROVED',
                                explanation = ?,
                                debited_paise = ?,
                                balance_before_paise = ?,
                                balance_after_paise = ?,
                                ledger_ref = ?,
                                ledger_check_status = 'DEBIT_CONFIRMED',
                                recovery_status = 'SUCCESS_RESTORED',
                                recovered_at = ?,
                                decided_at = COALESCE(decided_at, ?)
                            WHERE tx_id = ?
                            """,
                            (
                                f"PAYGUARD RECOVERY MODE: {reason_text}",
                                amt,
                                int(ldg_by_tx["balance_before_paise"]),
                                int(ldg_by_tx["balance_after_paise"]),
                                ledger_ref,
                                now,
                                int(ldg_by_tx["committed_at"]),
                                tx_id,
                            ),
                        )
                        conn.execute(
                            "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                            (now, tx["caller_id"], tx["idempotency_key"]),
                        )
                        ev = self.audit.append_event_in_tx(
                            conn,
                            event_type="PAYMENT_RECOVERED_SUCCESS",
                            owner_id=self.settings.owner_id,
                            actor="recovery_engine",
                            entity_type="transaction",
                            entity_id=tx_id,
                            outcome="SUCCESS_RESTORED",
                            reason_code=ReasonCode.RECOVERY_RESTORED.value,
                            created_at=now,
                            details={
                                "previous_status": prev_status,
                                "ledger_status": ledger_status,
                                "ledger_ref": ledger_ref,
                                "amount_paise": amt,
                                "duplicate_debit": False,
                            },
                        )
                        if not tx["receipt_id"]:
                            self._seal_receipt_for_tx_in_tx(conn, tx_id=tx_id, event=ev, now=now)
                    elif flagged_uncertain or (ldg_by_quote is not None and str(ldg_by_quote["tx_id"]) != tx_id):
                        # CASE B: Outcome is uncertain / conflicting -> NEVER auto-retry!
                        uncertain += 1
                        ledger_status = "UNCERTAIN"
                        recovered_status = "UNCERTAIN_DO_NOT_RETRY"
                        ledger_ref = str(ldg_by_quote["ledger_ref"]) if ldg_by_quote is not None else None
                        reason_text = (
                            "Ledger outcome is uncertain or conflicts with another transaction. "
                            "Automatic retry disabled to prevent duplicate debits."
                        )
                        conn.execute(
                            """
                            UPDATE transactions
                            SET status = 'UNRESOLVED',
                                reason_code = ?,
                                explanation = ?,
                                ledger_check_status = 'UNCERTAIN',
                                recovery_status = 'UNCERTAIN_DO_NOT_RETRY',
                                recovered_at = ?,
                                decided_at = ?
                            WHERE tx_id = ?
                            """,
                            (ReasonCode.UNRESOLVED_COMMIT.value, reason_text, now, now, tx_id),
                        )
                        conn.execute(
                            "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                            (now, tx["caller_id"], tx["idempotency_key"]),
                        )
                        ev = self.audit.append_event_in_tx(
                            conn,
                            event_type="PAYMENT_RECOVERY_UNCERTAIN",
                            owner_id=self.settings.owner_id,
                            actor="recovery_engine",
                            entity_type="transaction",
                            entity_id=tx_id,
                            outcome="UNCERTAIN_DO_NOT_RETRY",
                            reason_code=ReasonCode.UNRESOLVED_COMMIT.value,
                            created_at=now,
                            details={"previous_status": prev_status, "ledger_status": ledger_status, "auto_retry": False},
                        )
                    else:
                        # CASE C: No ledger debit occurred -> mark safe reconciliation (do NOT auto-debit!)
                        pending_rec += 1
                        ledger_status = "NO_DEBIT"
                        recovered_status = "PENDING_RECONCILIATION"
                        ledger_ref = None
                        reason_text = (
                            "No debit found in simulated bank ledger after interruption. "
                            "Marked for safe reconciliation; no automatic retry performed."
                        )
                        conn.execute(
                            """
                            UPDATE transactions
                            SET status = 'PENDING_RECONCILIATION',
                                reason_code = ?,
                                explanation = ?,
                                debited_paise = 0,
                                ledger_check_status = 'NO_DEBIT',
                                recovery_status = 'PENDING_RECONCILIATION',
                                recovered_at = ?,
                                decided_at = ?
                            WHERE tx_id = ?
                            """,
                            (ReasonCode.PENDING_RECONCILIATION.value, reason_text, now, now, tx_id),
                        )
                        conn.execute(
                            "UPDATE idempotency_keys SET status = 'COMPLETED', updated_at = ? WHERE caller_id = ? AND operation = 'submit_payment' AND idem_key = ?",
                            (now, tx["caller_id"], tx["idempotency_key"]),
                        )
                        ev = self.audit.append_event_in_tx(
                            conn,
                            event_type="PAYMENT_RECOVERY_NO_DEBIT",
                            owner_id=self.settings.owner_id,
                            actor="recovery_engine",
                            entity_type="transaction",
                            entity_id=tx_id,
                            outcome="PENDING_RECONCILIATION",
                            reason_code=ReasonCode.PENDING_RECONCILIATION.value,
                            created_at=now,
                            details={"previous_status": prev_status, "ledger_status": ledger_status, "auto_retry": False},
                        )

                    conn.execute(
                        """
                        INSERT INTO recovery_audit_logs (
                            log_id, recovery_event_id, tx_id, owner_id, amount_paise,
                            seller_id, previous_status, ledger_status, recovered_status,
                            ledger_ref, recovery_reason, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            log_id,
                            recovery_event_id,
                            tx_id,
                            self.settings.owner_id,
                            tx["requested_amount_paise"],
                            tx["requested_seller_id"],
                            prev_status,
                            ledger_status,
                            recovered_status,
                            ledger_ref,
                            reason_text,
                            now,
                        ),
                    )
                    ev_list.append(ev)
                    logs_created.append(
                        {
                            "log_id": log_id,
                            "recovery_event_id": recovery_event_id,
                            "tx_id": tx_id,
                            "amount_paise": int(tx["requested_amount_paise"] or 0),
                            "seller_id": tx["requested_seller_id"],
                            "previous_status": prev_status,
                            "ledger_status": ledger_status,
                            "recovered_status": recovered_status,
                            "ledger_ref": ledger_ref,
                            "recovery_reason": reason_text,
                            "created_at": now,
                        }
                    )

                summary = (
                    f"Inspected {len(incomplete)} incomplete transaction(s): "
                    f"{restored} restored as SUCCESS, {pending_rec} pending reconciliation, {uncertain} uncertain."
                    if incomplete
                    else "Recovery check completed: no incomplete transactions found."
                )
                conn.execute(
                    """
                    UPDATE recovery_events
                    SET inspected_count = ?, restored_success_count = ?,
                        pending_reconciliation_count = ?, uncertain_count = ?, summary = ?
                    WHERE recovery_event_id = ?
                    """,
                    (len(incomplete), restored, pending_rec, uncertain, summary, recovery_event_id),
                )
        finally:
            conn.close()

        if incomplete:
            self._set_oled_override(
                "RECOVERY_DONE",
                "RECOVERY COMPLETED",
                "No duplicate debit.",
                ttl_seconds=90,
            )
        for ev in ev_list:
            self._broadcast_event(ev)

        return {
            "recovery_event_id": recovery_event_id,
            "trigger_source": trigger_source,
            "inspected_count": len(incomplete),
            "restored_success_count": restored,
            "pending_reconciliation_count": pending_rec,
            "uncertain_count": uncertain,
            "logs": logs_created,
            "summary": summary,
        }

    def resolve_pending_reconciliation(self, tx_id: str, *, note: str = "Owner acknowledged and closed without retrying.") -> dict[str, Any]:
        """Safely close a PENDING_RECONCILIATION or UNRESOLVED transaction WITHOUT debiting or retrying."""
        now = self.clock.now_ts()
        conn = self.open_conn()
        try:
            with immediate_tx(conn):
                tx = conn.execute(
                    "SELECT * FROM transactions WHERE tx_id = ? AND owner_id = ?",
                    (tx_id, self.settings.owner_id),
                ).fetchone()
                if tx is None:
                    raise ServiceError(ReasonCode.NOT_FOUND, "Transaction not found.", 404)
                if tx["status"] not in ("PENDING_RECONCILIATION", "UNRESOLVED"):
                    raise ServiceError(ReasonCode.INVALID_INPUT, f"Transaction is in status {tx['status']}, not awaiting reconciliation.", 409)
                conn.execute(
                    """
                    UPDATE transactions
                    SET status = 'CANCELLED', reason_code = 'CANCELLED', explanation = ?, decided_at = ?
                    WHERE tx_id = ?
                    """,
                    (note, now, tx_id),
                )
                ev = self.audit.append_event_in_tx(
                    conn,
                    event_type="RECONCILIATION_CLOSED",
                    owner_id=self.settings.owner_id,
                    actor=self.settings.owner_id,
                    entity_type="transaction",
                    entity_id=tx_id,
                    outcome="CANCELLED",
                    reason_code=ReasonCode.CANCELLED.value,
                    created_at=now,
                    details={"previous_status": tx["status"], "note": note, "debited_paise": 0},
                )
                if not tx["receipt_id"]:
                    self._seal_receipt_for_tx_in_tx(conn, tx_id=tx_id, event=ev, now=now)
            self._broadcast_event(ev)
            return self.get_transaction(tx_id)
        finally:
            conn.close()

    def get_recovery_status(self) -> dict[str, Any]:
        conn = self.open_conn()
        try:
            events = conn.execute(
                "SELECT * FROM recovery_events WHERE owner_id = ? ORDER BY created_at DESC LIMIT 20",
                (self.settings.owner_id,),
            ).fetchall()
            logs = conn.execute(
                "SELECT * FROM recovery_audit_logs WHERE owner_id = ? ORDER BY created_at DESC LIMIT 50",
                (self.settings.owner_id,),
            ).fetchall()
            incomplete = conn.execute(
                """
                SELECT tx_id, requested_amount_paise, requested_seller_id, status, ledger_check_status,
                       recovery_status, recovered_at, issued_at, explanation
                FROM transactions
                WHERE owner_id = ? AND status IN ('PROCESSING', 'REQUESTED', 'PENDING_RECONCILIATION', 'UNRESOLVED')
                ORDER BY issued_at DESC LIMIT 30
                """,
                (self.settings.owner_id,),
            ).fetchall()
            return {
                "server_time": self.clock.now_ts(),
                "incomplete_count": len(incomplete),
                "incomplete_transactions": [dict(r) for r in incomplete],
                "events": [dict(e) for e in events],
                "audit_logs": [dict(l) for l in logs],
                "latest_log": dict(logs[0]) if logs else None,
            }
        finally:
            conn.close()

    def oled_display_state(self) -> dict[str, Any] | None:
        """Return highest-priority OLED status message for 128x64 ESP32 displays."""
        now = self.clock.now_ts()
        with self._oled_lock:
            ov = dict(self._oled_status_override) if self._oled_status_override else None
        if ov and now < int(ov["until_ts"]):
            if ov["mode"] in ("RECOVERY_CHECKING", "RECOVERY_DONE", "BLOCKED_EXPIRED"):
                return {"mode": ov["mode"], "line1": ov["line1"], "line2": ov["line2"]}

        # Check active cooling period (higher priority than time lock)
        coolings = self.list_cooling_periods()
        active_cool = next((c for c in coolings if c["status"] == "ACTIVE" and c["remaining_seconds"] > 0), None)
        if active_cool is not None:
            rem = int(active_cool["remaining_seconds"])
            return {
                "mode": "COOLING",
                "line1": "COOLING PERIOD ACTIVE",
                "line2": f"Remaining: {rem // 60:02d}:{rem % 60:02d}",
                "remaining_seconds": rem,
            }

        # Check active 5-minute time lock permission
        perms = self.list_permissions()
        active_perm = next((p for p in perms if p["status"] == "ACTIVE" and p["remaining_seconds"] > 0), None)
        if active_perm is not None:
            rem = int(active_perm["remaining_seconds"])
            return {
                "mode": "TIME_LOCK",
                "line1": "TIME LOCK ACTIVE",
                "line2": f"Remaining: {rem // 60:02d}:{rem % 60:02d}",
                "remaining_seconds": rem,
            }

        return None
