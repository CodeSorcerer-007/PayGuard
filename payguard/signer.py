"""Hardware (pySerial PG2) and isolated Simulator signing transports."""

from __future__ import annotations

import collections
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from payguard.canonical import format_ascii_inr_paise
from payguard.clock import Clock, format_ist_short, format_travel_date_display
from payguard.crypto import (
    build_identity_record,
    build_recovery_record,
    fingerprint_pubkey_hex,
    load_or_create_seed_file,
    pubkey_hex,
    random_id_hex,
    sign_bytes,
    verify_signature,
)
from payguard.protocol import (
    LineReassembler,
    PG2Payload,
    ProtocolError,
    format_frame,
    parse_frame_line,
    parse_pg2_payload,
)


@dataclass
class PendingPromptView:
    challenge_id: str
    target_id: str
    payload_ascii: str
    digest_hex: str
    mode: str
    inclusive_limit: bool
    pages: list[list[str]]
    pages_viewed: int
    issued_at: int
    review_by: int
    expires_at: int
    status: str = "DISPLAYED"


@dataclass
class SignerSnapshot:
    mode: Literal["serial", "simulator"]
    role: str
    online: bool
    port: str | None
    firmware_version: str
    display_profile: str
    display_state: str  # ok | unverified | fault | none
    display_verified: bool
    stopped: bool
    key_mismatch: bool
    observed_pubkey_hex: str | None
    observed_fingerprint: str | None
    enrolled_pubkey_hex: str | None
    enrolled_fingerprint: str | None
    last_seen_monotonic: float | None
    last_ack_frame: str | None
    boot_id: str | None
    state: str  # offline | unpaired | ready | reviewing | signed_awaiting | stopped | fault | recovery
    pending: PendingPromptView | None
    last_error: str | None
    observed_events: list[dict[str, Any]] = field(default_factory=list)
    physical_inputs: list[dict[str, Any]] = field(default_factory=list)


def render_oled_pages(payload: PG2Payload, *, inclusive_limit: bool = False) -> list[list[str]]:
    """Build deterministic OLED display lines matching firmware/lib/pg2_core/pg2_format.cpp."""
    amt = format_ascii_inr_paise(payload.amount_paise)
    limit_tag = "MAX " if inclusive_limit else "<= "
    if payload.mode == "LIMIT":
        page1 = [
            f"LIMIT  1/3  {payload.purpose}",
            f"{limit_tag}{amt}",
            f"TO: {payload.seller}",
            f"{payload.origin} -> {payload.destination}",
        ]
    else:
        page1 = [
            f"EXACT  1/3  {payload.purpose}",
            f"PAY {amt}",
            f"TO: {payload.seller}",
            f"{payload.origin} -> {payload.destination}",
        ]
    page2 = [
        f"{payload.mode}  2/3  DETAILS",
        f"DATE: {format_travel_date_display(payload.travel_date)}",
        f"PAX: {payload.passengers}  USES: {payload.uses}",
        f"EXP: {format_ist_short(payload.expires_at)}",
    ]
    page3_extra = (
        f"QH: {payload.quote_sha256[:12]}"
        if payload.mode == "EXACT"
        else f"DEST: {payload.destination_ref}"
    )
    page3 = [
        f"{payload.mode}  3/3  VERIFY",
        f"AGT: {payload.agent}  G{payload.generation}",
        page3_extra,
        f"REF: {payload.id[:8]}  FP:{payload.key_fingerprint[:6]}",
    ]
    return [page1, page2, page3]


class SignerCallbacks:
    """Host callbacks invoked by transports on device events (never holding DB tx across waits)."""

    def on_displayed(self, challenge_id: str, digest_hex: str, pages_total: int, pages_viewed: int) -> None:
        pass

    def on_signed(self, challenge_id: str, digest_hex: str, sig_hex: str) -> None:
        pass

    def on_rejected(self, challenge_id: str, digest_hex: str, reason: str) -> None:
        pass

    def on_expired(self, challenge_id: str, digest_hex: str) -> None:
        pass

    def on_device_stop(self, event_id: str, gen: int, source: str) -> None:
        pass

    def on_recovered(self, nonce_hex: str, gen: int, fp: str, sig_hex: str) -> None:
        pass

    def on_device_state_change(self, event_type: str, reason_code: str, detail: str, observed_fp: str | None = None) -> None:
        pass


class SignerTransport:
    """Abstract transport interface implemented by SerialSignerTransport and SimulatorSignerTransport."""

    mode: Literal["serial", "simulator"]

    def start(self) -> None:
        raise NotImplementedError

    def stop_transport(self) -> None:
        raise NotImplementedError

    def set_callbacks(self, callbacks: SignerCallbacks) -> None:
        raise NotImplementedError

    def set_enrolled_pin(self, pubkey_hex_val: str | None, fingerprint: str | None) -> None:
        raise NotImplementedError

    def snapshot(self) -> SignerSnapshot:
        raise NotImplementedError

    def present(self, challenge_id: str, payload_ascii: str, *, inclusive_limit: bool) -> tuple[bool, str]:
        raise NotImplementedError

    def cancel(self, challenge_id: str, digest_hex: str) -> None:
        raise NotImplementedError

    def send_result(self, target_id: str, tx_id: str, outcome: str, debit_paise: int, reason: str) -> None:
        raise NotImplementedError

    def send_status(self, mode: str, line1: str, line2: str) -> None:
        """Optional non-authorising idle OLED status notification (Time Lock / Cooling / Recovery)."""

    def send_stop(self, event_id: str, generation: int) -> None:
        raise NotImplementedError

    def request_recovery(self, nonce_hex: str, generation: int) -> tuple[bool, str]:
        raise NotImplementedError

    def tick(self) -> None:
        """Periodic maintenance (heartbeat / stale detection / deadline check)."""


class SimulatorSignerTransport(SignerTransport):
    """Isolated software signer enforcing the exact same PG2 rules and requiring explicit actions.

    Never auto-approves at runtime. Tests and the local simulator CLI drive explicit actions.
    """

    mode: Literal["simulator"] = "simulator"

    def __init__(
        self,
        *,
        clock: Clock,
        keys_dir: Path,
        firmware_version: str = "0.1.0-sim",
    ) -> None:
        self._clock = clock
        self._sk = load_or_create_seed_file(keys_dir / "simulator_signer.seed")
        self._pubkey = pubkey_hex(self._sk.verify_key)
        self._fp = fingerprint_pubkey_hex(self._pubkey)
        self._fw = firmware_version
        self._lock = threading.Lock()
        self._callbacks = SignerCallbacks()
        self._enrolled_pk: str | None = None
        self._enrolled_fp: str | None = None
        self._online = True
        self._display_verified = True
        self._display_state = "ok"
        self._stopped = False
        self._stop_event_id: str | None = None
        self._boot_id = f"sim_{random_id_hex()[:6]}"
        self._state = "ready"
        self._last_ack_frame = "PG2 READY"
        self._last_error: str | None = None
        self._pending: PendingPromptView | None = None
        self._recovery_nonce: str | None = None
        self._recovery_gen: int = 1
        self._last_result_banner: list[str] | None = None
        self._events: collections.deque[dict[str, Any]] = collections.deque(maxlen=40)
        self._inputs: collections.deque[dict[str, Any]] = collections.deque(maxlen=30)

        # Simulated key substitution (ESP32 B swap) state
        self._alt_sk = load_or_create_seed_file(keys_dir / "simulator_board_b.seed")
        self._using_board_b = False
        self._key_mismatch = False

    @property
    def default_pubkey_hex(self) -> str:
        return self._pubkey

    @property
    def default_fingerprint(self) -> str:
        return self._fp

    @property
    def board_b_fingerprint(self) -> str:
        return fingerprint_pubkey_hex(pubkey_hex(self._alt_sk.verify_key))

    def _active_sk(self) -> Any:
        return self._alt_sk if self._using_board_b else self._sk

    def _active_pk(self) -> str:
        return pubkey_hex(self._active_sk().verify_key)

    def _active_fp(self) -> str:
        return fingerprint_pubkey_hex(self._active_pk())

    def _log_obs(self, frame: str, direction: str = "in") -> None:
        self._events.appendleft(
            {
                "ts": self._clock.now_ts(),
                "direction": direction,
                "frame": frame[:160],
            }
        )

    def _log_input(self, button: str, note: str) -> None:
        self._inputs.appendleft(
            {
                "ts": self._clock.now_ts(),
                "button": button,
                "note": note,
            }
        )

    def start(self) -> None:
        with self._lock:
            self._online = True
            self._log_obs(f"PG2 READY proto=PG2 role=simulator fw={self._fw} fp={self._active_fp()[:12]} stopped={int(self._stopped)} display={self._display_state}")
            self._check_identity_pin_locked()

    def stop_transport(self) -> None:
        pass

    def set_callbacks(self, callbacks: SignerCallbacks) -> None:
        with self._lock:
            self._callbacks = callbacks

    def set_enrolled_pin(self, pubkey_hex_val: str | None, fingerprint: str | None) -> None:
        with self._lock:
            self._enrolled_pk = pubkey_hex_val
            self._enrolled_fp = fingerprint
            self._check_identity_pin_locked()

    def _check_identity_pin_locked(self) -> None:
        active_fp = self._active_fp()
        if self._enrolled_fp is None:
            self._key_mismatch = False
            self._state = "stopped" if self._stopped else "unpaired"
            return
        if active_fp != self._enrolled_fp:
            self._key_mismatch = True
            self._state = "fault"
            self._last_error = f"DEVICE_KEY_MISMATCH: expected {self._enrolled_fp[:12]}..., got {active_fp[:12]}..."
        else:
            self._key_mismatch = False
            self._last_error = None
            if self._stopped:
                self._state = "stopped"
            elif self._display_state != "ok" or not self._display_verified:
                self._state = "fault"
            elif self._pending is not None:
                self._state = "reviewing"
            else:
                self._state = "ready"

    def snapshot(self) -> SignerSnapshot:
        with self._lock:
            active_pk = self._active_pk()
            active_fp = self._active_fp()
            return SignerSnapshot(
                mode="simulator",
                role="identity_test" if self._using_board_b else "simulator",
                online=self._online,
                port="sim://isolated",
                firmware_version=self._fw,
                display_profile="sim_128x64_oled",
                display_state=self._display_state,
                display_verified=self._display_verified,
                stopped=self._stopped,
                key_mismatch=self._key_mismatch,
                observed_pubkey_hex=active_pk if self._online else None,
                observed_fingerprint=active_fp if self._online else None,
                enrolled_pubkey_hex=self._enrolled_pk,
                enrolled_fingerprint=self._enrolled_fp,
                last_seen_monotonic=self._clock.monotonic() if self._online else None,
                last_ack_frame=self._last_ack_frame,
                boot_id=self._boot_id,
                state="offline" if not self._online else self._state,
                pending=self._pending,
                last_error=self._last_error,
                observed_events=list(self._events),
                physical_inputs=list(self._inputs),
            )

    def present(self, challenge_id: str, payload_ascii: str, *, inclusive_limit: bool) -> tuple[bool, str]:
        cb: SignerCallbacks
        digest: str
        pages_total: int
        with self._lock:
            if not self._online:
                return False, "DEVICE_OFFLINE"
            if self._key_mismatch or self._using_board_b:
                return False, "DEVICE_KEY_MISMATCH"
            if self._stopped:
                return False, "STOPPED"
            if not self._display_verified or self._display_state != "ok":
                return False, "DISPLAY_UNVERIFIED"
            if self._pending is not None:
                return False, "SIGNER_BUSY"
            try:
                parsed = parse_pg2_payload(payload_ascii)
            except ProtocolError:
                return False, "INVALID_INPUT"
            if parsed.key_fingerprint != self._active_fp():
                return False, "KEY_MISMATCH"
            pages = render_oled_pages(parsed, inclusive_limit=inclusive_limit)
            digest = parsed.digest_hex()
            pages_total = len(pages)
            self._pending = PendingPromptView(
                challenge_id=challenge_id,
                target_id=parsed.id,
                payload_ascii=payload_ascii,
                digest_hex=digest,
                mode=parsed.mode,
                inclusive_limit=inclusive_limit,
                pages=pages,
                pages_viewed=1,
                issued_at=parsed.issued_at,
                review_by=parsed.review_by,
                expires_at=parsed.expires_at,
                status="DISPLAYED",
            )
            self._state = "reviewing"
            self._last_ack_frame = f"PG2 DISPLAYED id={parsed.id[:8]} pages=1/{pages_total}"
            self._log_obs(f"PG2 PRESENT {parsed.mode} {parsed.id[:8]} {parsed.seller} {format_ascii_inr_paise(parsed.amount_paise)}", direction="out")
            self._log_obs(f"PG2 DISPLAYED id={parsed.id[:8]} digest={digest[:12]} pages={pages_total} pages_viewed=1")
            cb = self._callbacks
        cb.on_displayed(challenge_id, digest, pages_total, 1)
        return True, "OK"

    def cancel(self, challenge_id: str, digest_hex: str) -> None:
        with self._lock:
            if self._pending and self._pending.challenge_id == challenge_id:
                self._pending = None
                self._last_ack_frame = f"PG2 CANCEL id={challenge_id[:8]}"
                self._log_obs(f"PG2 CANCEL id={challenge_id[:8]} digest={digest_hex[:12]}", direction="out")
                if not self._stopped and not self._key_mismatch and self._display_verified:
                    self._state = "ready"

    def send_result(self, target_id: str, tx_id: str, outcome: str, debit_paise: int, reason: str) -> None:
        with self._lock:
            self._last_ack_frame = f"PG2 RESULT id={target_id[:8]} outcome={outcome} debit={debit_paise}"
            self._last_result_banner = [
                f"RESULT: {outcome}",
                f"DEBIT: {format_ascii_inr_paise(debit_paise)}",
                f"REASON: {reason}",
                f"TX: {tx_id[:12]}",
            ]
            self._log_obs(
                f"PG2 RESULT id={target_id[:8]} tx_id={tx_id[:10]} outcome={outcome} debit_paise={debit_paise} reason={reason}",
                direction="out",
            )
            if not self._stopped and self._pending is None and not self._key_mismatch and self._display_verified:
                self._state = "ready"

    def send_status(self, mode: str, line1: str, line2: str) -> None:
        with self._lock:
            self._last_result_banner = [line1[:25], line2[:25]]
            self._log_obs(f"PG2 STATUS mode={mode} l1={line1[:22]} l2={line2[:22]}", direction="out")

    def send_stop(self, event_id: str, generation: int) -> None:
        with self._lock:
            self._stopped = True
            self._stop_event_id = event_id
            self._pending = None
            self._recovery_nonce = None
            self._state = "stopped"
            self._last_ack_frame = f"PG2 STOPPED event_id={event_id[:8]} gen={generation}"
            self._log_obs(f"PG2 STOP event_id={event_id[:8]} gen={generation}", direction="out")
            self._log_obs(f"PG2 STOPPED event_id={event_id[:8]} gen={generation} latched=1 source=host")

    def request_recovery(self, nonce_hex: str, generation: int) -> tuple[bool, str]:
        with self._lock:
            if not self._online:
                return False, "DEVICE_OFFLINE"
            if self._key_mismatch:
                return False, "DEVICE_KEY_MISMATCH"
            if self._pending is not None:
                return False, "SIGNER_BUSY"
            self._recovery_nonce = nonce_hex
            self._recovery_gen = generation
            self._state = "recovery"
            self._last_ack_frame = f"PG2 RECOVER nonce={nonce_hex[:8]}"
            self._log_obs(f"PG2 RECOVER nonce={nonce_hex[:12]} gen={generation}", direction="out")
            return True, "OK"

    # --- Explicit simulator button actions (CLI / local simulator window / pytest) ---

    def sim_press_details(self) -> dict[str, Any]:
        cb: SignerCallbacks | None = None
        cid = ""
        digest = ""
        pages_total = 0
        pages_viewed = 0
        with self._lock:
            if self._pending is None:
                self._log_input("DETAILS", "Viewed device identity page")
                return {"action": "identity", "fingerprint": self._active_fp()}
            if self._pending.pages_viewed < len(self._pending.pages):
                self._pending.pages_viewed += 1
            cid = self._pending.challenge_id
            digest = self._pending.digest_hex
            pages_total = len(self._pending.pages)
            pages_viewed = self._pending.pages_viewed
            self._last_ack_frame = f"PG2 DISPLAYED id={cid[:8]} pages={pages_viewed}/{pages_total}"
            self._log_input("DETAILS", f"Paged to {pages_viewed}/{pages_total}")
            self._log_obs(f"PG2 DISPLAYED id={cid[:8]} digest={digest[:12]} pages={pages_total} pages_viewed={pages_viewed}")
            cb = self._callbacks
        cb.on_displayed(cid, digest, pages_total, pages_viewed)
        return {"action": "paged", "pages_viewed": pages_viewed, "pages_total": pages_total}

    def sim_press_approve(self, *, require_all_pages: bool = True) -> tuple[bool, str]:
        cb: SignerCallbacks
        cid: str
        digest: str
        sig: str
        with self._lock:
            if not self._online:
                return False, "DEVICE_OFFLINE"
            if self._key_mismatch or self._using_board_b:
                return False, "DEVICE_KEY_MISMATCH"
            if self._stopped:
                return False, "STOPPED"
            if not self._display_verified or self._display_state != "ok":
                return False, "DISPLAY_UNVERIFIED"
            if self._pending is None:
                return False, "CHALLENGE_NOT_PENDING"
            if self._clock.now_ts() >= self._pending.review_by:
                expired = self._pending
                self._pending = None
                self._state = "ready"
                self._log_obs(f"PG2 EXPIRED id={expired.target_id[:8]} digest={expired.digest_hex[:12]}")
                cb = self._callbacks
                cid, digest = expired.challenge_id, expired.digest_hex
                expired_flag = True
            else:
                expired_flag = False
                if require_all_pages and self._pending.pages_viewed < len(self._pending.pages):
                    return False, f"Review all {len(self._pending.pages)} OLED pages with Details before Approve."
                parsed = parse_pg2_payload(self._pending.payload_ascii)
                sig = sign_bytes(self._active_sk(), parsed.to_bytes())
                cid = self._pending.challenge_id
                digest = self._pending.digest_hex
                target_id = self._pending.target_id
                self._pending = None
                self._state = "signed_awaiting"
                self._last_ack_frame = f"PG2 SIGNED id={target_id[:8]}"
                self._log_input("APPROVE", f"Signed {parsed.mode} {target_id[:8]}")
                self._log_obs(f"PG2 SIGNED id={target_id[:8]} digest={digest[:12]} sig={sig[:16]}...")
                cb = self._callbacks
        if expired_flag:
            cb.on_expired(cid, digest)
            return False, "EXPIRED"
        cb.on_signed(cid, digest, sig)
        return True, sig

    def sim_press_reject(self, reason: str = "USER_REJECT") -> bool:
        with self._lock:
            if self._pending is None:
                return False
            p = self._pending
            self._pending = None
            self._state = "stopped" if self._stopped else "ready"
            self._last_ack_frame = f"PG2 REJECTED id={p.target_id[:8]}"
            self._log_input("REJECT", f"Rejected {p.target_id[:8]}")
            self._log_obs(f"PG2 REJECTED id={p.target_id[:8]} digest={p.digest_hex[:12]} reason={reason}")
            cb = self._callbacks
        cb.on_rejected(p.challenge_id, p.digest_hex, reason)
        return True

    def sim_press_stop(self, generation: int) -> str:
        event_id = f"stp_{random_id_hex()[:12]}"
        with self._lock:
            self._stopped = True
            self._stop_event_id = event_id
            self._pending = None
            self._recovery_nonce = None
            self._state = "stopped"
            self._last_ack_frame = f"PG2 STOPPED event_id={event_id[:8]} source=device"
            self._log_input("STOP", "GPIO25 Stop latched globally")
            self._log_obs(f"PG2 STOPPED event_id={event_id[:8]} gen={generation} latched=1 source=device")
            cb = self._callbacks
        cb.on_device_stop(event_id, generation, "device")
        return event_id

    def sim_hold_details_recover(self) -> tuple[bool, str]:
        with self._lock:
            if not self._online:
                return False, "DEVICE_OFFLINE"
            if self._key_mismatch or self._using_board_b:
                return False, "DEVICE_KEY_MISMATCH"
            if self._recovery_nonce is None:
                return False, "No active recovery request from owner."
            nonce = self._recovery_nonce
            gen = self._recovery_gen
            rec = build_recovery_record(
                key_fingerprint=self._active_fp(),
                generation=gen,
                nonce_hex=nonce,
            )
            sig = sign_bytes(self._active_sk(), rec)
            self._recovery_nonce = None
            self._stopped = False
            self._state = "ready"
            self._last_ack_frame = f"PG2 RECOVERED nonce={nonce[:8]}"
            self._log_input("DETAILS_HOLD_2S", "Physical recovery confirmed")
            self._log_obs(f"PG2 RECOVERED nonce={nonce[:12]} gen={gen} fp={self._active_fp()[:12]} sig={sig[:16]}...")
            cb = self._callbacks
            fp = self._active_fp()
        cb.on_recovered(nonce, gen, fp, sig)
        return True, sig

    def sim_set_board_b_swap(self, swapped: bool) -> None:
        with self._lock:
            self._using_board_b = swapped
            self._pending = None
            self._boot_id = f"simB_{random_id_hex()[:5]}" if swapped else f"simA_{random_id_hex()[:5]}"
            self._check_identity_pin_locked()
            fp = self._active_fp()
            cb = self._callbacks
            if swapped:
                self._log_obs(f"PG2 READY role=identity_test fp={fp[:12]} (swapped board B)")
            else:
                self._log_obs(f"PG2 READY role=simulator fp={fp[:12]} (reattached board A)")
        if swapped and self._key_mismatch:
            cb.on_device_state_change(
                "DEVICE_KEY_MISMATCH",
                "DEVICE_KEY_MISMATCH",
                f"Swapped device fingerprint {fp[:12]}... does not match pinned {self._enrolled_fp[:12] if self._enrolled_fp else 'none'}...",
                observed_fp=fp,
            )
        elif not swapped:
            cb.on_device_state_change("DEVICE_REATTACHED", "OK", f"Enrolled key {fp[:12]}... reattached.", observed_fp=fp)

    def sim_set_fault(self, *, online: bool = True, display_state: str = "ok", display_verified: bool = True) -> None:
        with self._lock:
            self._online = online
            self._display_state = display_state
            self._display_verified = display_verified
            self._pending = None
            if not online:
                self._state = "offline"
                self._last_error = "DEVICE_OFFLINE: USB link removed or heartbeat stale."
                self._log_obs("USB disconnected (simulated)")
            elif not display_verified or display_state != "ok":
                self._state = "fault"
                self._last_error = "DISPLAY_UNVERIFIED: OLED I2C fault or unconfirmed profile."
                self._log_obs(f"Display state={display_state} verified={display_verified}")
            else:
                self._check_identity_pin_locked()
            cb = self._callbacks
        if not online:
            cb.on_device_state_change("DEVICE_OFFLINE", "DEVICE_OFFLINE", "USB disconnected or heartbeat stale.")
        elif not display_verified or display_state != "ok":
            cb.on_device_state_change("DISPLAY_UNVERIFIED", "DISPLAY_UNVERIFIED", "Display unverified or I2C fault.")

    def tick(self) -> None:
        cb: SignerCallbacks | None = None
        cid = ""
        digest = ""
        with self._lock:
            if self._pending is not None and self._clock.now_ts() >= self._pending.review_by:
                p = self._pending
                self._pending = None
                self._state = "stopped" if self._stopped else "ready"
                self._log_obs(f"PG2 EXPIRED id={p.target_id[:8]} digest={p.digest_hex[:12]}")
                cid, digest, cb = p.challenge_id, p.digest_hex, self._callbacks
        if cb is not None:
            cb.on_expired(cid, digest)


class SerialSignerTransport(SignerTransport):
    """Real USB serial PG2 bridge owning exactly one serial port (115200 8N1).

    Handles boot noise, partial LF-bounded reads, READY -> HELLO -> IDENTITY challenge-response,
    persistent key pinning (rejecting ESP32 B without overwriting A's pin), 1s PING/PONG probes
    with 3s stale threshold, Stop reconciliation preferring stopped, and deliberate recovery.
    Never falls back to the simulator on fault.
    """

    mode: Literal["serial"] = "serial"
    PING_INTERVAL_S = 1.0
    STALE_THRESHOLD_S = 3.0

    def __init__(
        self,
        *,
        clock: Clock,
        port: str,
        baud: int = 115200,
        serial_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._clock = clock
        self._port = port
        self._baud = baud
        self._serial_factory = serial_factory
        self._lock = threading.Lock()
        self._callbacks = SignerCallbacks()
        self._enrolled_pk: str | None = None
        self._enrolled_fp: str | None = None
        self._ser: Any = None
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._reassembler = LineReassembler()

        # Connection / identity state
        self._online = False
        self._role = "unknown"
        self._fw = "unknown"
        self._display_state = "unverified"
        self._display_verified = False
        self._stopped = False
        self._key_mismatch = False
        self._observed_pk: str | None = None
        self._observed_fp: str | None = None
        self._boot_id: str | None = None
        self._pending_hello_challenge: str | None = None
        self._identity_verified = False
        self._last_seen_mono: float | None = None
        self._last_ping_mono: float = 0.0
        self._ping_seq = 0
        self._last_ack_frame: str | None = None
        self._last_error: str | None = None
        self._state = "offline"
        self._pending: PendingPromptView | None = None
        self._id_to_challenge: dict[str, tuple[str, str]] = {}
        self._events: collections.deque[dict[str, Any]] = collections.deque(maxlen=60)
        self._inputs: collections.deque[dict[str, Any]] = collections.deque(maxlen=30)

    def _log_obs(self, frame: str, direction: str = "in") -> None:
        # Redact any unexpected long tokens
        safe = frame.replace("\r", "").replace("\n", "")[:200]
        self._events.appendleft({"ts": self._clock.now_ts(), "direction": direction, "frame": safe})

    def set_callbacks(self, callbacks: SignerCallbacks) -> None:
        with self._lock:
            self._callbacks = callbacks

    def set_enrolled_pin(self, pubkey_hex_val: str | None, fingerprint: str | None) -> None:
        with self._lock:
            self._enrolled_pk = pubkey_hex_val
            self._enrolled_fp = fingerprint
            if self._identity_verified and self._observed_fp:
                self._key_mismatch = (fingerprint is not None and self._observed_fp != fingerprint)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._io_loop, name="payguard-serial", daemon=True)
        self._thread.start()

    def stop_transport(self) -> None:
        self._stop_evt.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        with self._lock:
            if self._ser is not None:
                try:
                    self._ser.close()
                except Exception:
                    pass
                self._ser = None

    def _open_port(self) -> Any:
        if not self._port:
            raise OSError("PG_SERIAL_PORT is not configured.")
        if self._serial_factory is not None:
            return self._serial_factory(port=self._port, baudrate=self._baud, timeout=0.05)
        import serial  # type: ignore[import-untyped]

        ser = serial.Serial(
            port=self._port,
            baudrate=self._baud,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.05,
            write_timeout=0.5,
        )
        # On Linux/CP2102, opening the port does not always auto-reset an ESP32
        # whose prior PG2 HELLO session suppressed periodic PG2 READY frames.
        try:
            ser.dtr = False
            ser.rts = True
            time.sleep(0.1)
            ser.rts = False
            ser.reset_input_buffer()
        except Exception:
            pass
        return ser

    def _write_frame(self, raw: bytes) -> bool:
        with self._lock:
            ser = self._ser
            if ser is None:
                return False
            try:
                ser.write(raw)
                ser.flush()
                self._log_obs(raw.decode("ascii", errors="replace"), direction="out")
                return True
            except Exception as exc:
                self._mark_offline_locked(f"Serial write failed: {exc}")
                return False

    def _mark_offline_locked(self, reason: str) -> None:
        was_online = self._online
        self._online = False
        self._identity_verified = False
        self._pending_hello_challenge = None
        self._pending = None
        self._state = "offline"
        self._last_error = reason
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None
        if was_online:
            self._log_obs(f"OFFLINE: {reason}")

    def _io_loop(self) -> None:
        backoff = 0.5
        while not self._stop_evt.is_set():
            with self._lock:
                ser = self._ser
            if ser is None:
                try:
                    opened = self._open_port()
                    with self._lock:
                        self._ser = opened
                        self._last_error = None
                        self._reassembler = LineReassembler()
                        # Do NOT mark online solely because the port opened! Wait for PG2 READY + IDENTITY.
                        self._log_obs(f"Opened {self._port} @ {self._baud} (awaiting PG2 READY)")
                    backoff = 0.5
                except Exception as exc:
                    with self._lock:
                        self._last_error = f"Port unavailable: {exc}"
                        self._state = "offline"
                    self._stop_evt.wait(backoff)
                    backoff = min(backoff * 1.5, 5.0)
                    continue
            try:
                chunk = opened.read(256)
                if chunk:
                    self.feed_bytes(chunk)
                self.tick()
            except Exception as exc:
                with self._lock:
                    self._mark_offline_locked(f"Serial read failed: {exc}")
                cb = self._callbacks
                cb.on_device_state_change("DEVICE_OFFLINE", "DEVICE_OFFLINE", str(exc))
                self._stop_evt.wait(0.5)

    def feed_bytes(self, chunk: bytes) -> None:
        """Process raw incoming bytes (also directly callable by fake-serial unit tests)."""
        events = self._reassembler.feed(chunk)
        for line, err in events:
            if err is not None:
                with self._lock:
                    self._log_obs(f"FRAME_REJECTED: {err}")
                    self._last_error = str(err)
                continue
            if line is None:
                continue
            try:
                frame = parse_frame_line(line)
            except ProtocolError as exc:
                with self._lock:
                    self._log_obs(f"MALFORMED: {exc}")
                    self._last_error = str(exc)
                continue
            if frame is None:
                # Ignored boot/ROM noise line.
                continue
            self._handle_frame(frame.verb, frame.fields, line.decode("ascii", errors="replace"))

    def _handle_frame(self, verb: str, fields: dict[str, str], raw_text: str) -> None:
        cb: SignerCallbacks
        now_mono = self._clock.monotonic()
        notify_event: tuple[str, str, str, str | None] | None = None
        action: Callable[[SignerCallbacks], None] | None = None

        with self._lock:
            self._log_obs(raw_text, direction="in")
            self._last_seen_mono = now_mono
            self._last_ack_frame = raw_text[:80]
            cb = self._callbacks

            if verb == "READY":
                pk = fields.get("pubkey", "")
                fp = fields.get("fp", "")
                role = fields.get("role", "unknown")
                fw = fields.get("fw", "unknown")
                boot_id = fields.get("boot", "")
                stopped = fields.get("stopped") == "1"
                display = fields.get("display", "unverified")
                if self._boot_id and boot_id and boot_id != self._boot_id:
                    # Boot change invalidates prior session and pending challenges immediately.
                    self._identity_verified = False
                    self._pending = None
                    self._online = False
                    notify_event = ("DEVICE_REBOOTED", "DEVICE_OFFLINE", f"Boot ID changed {self._boot_id} -> {boot_id}", fp)
                self._role = role
                self._fw = fw
                self._boot_id = boot_id
                self._observed_pk = pk
                self._observed_fp = fp
                self._display_state = display
                self._display_verified = (display == "ok")
                if stopped:
                    self._stopped = True
                challenge = random_id_hex()
                self._pending_hello_challenge = challenge
                hello = format_frame("HELLO", {"challenge": challenge, "server_time": self._clock.now_ts()})
                if self._ser is not None:
                    try:
                        self._ser.write(hello)
                        self._ser.flush()
                        self._log_obs(hello.decode("ascii"), direction="out")
                    except Exception:
                        pass

            elif verb == "IDENTITY":
                ch = fields.get("challenge", "")
                sig = fields.get("sig", "")
                fp = fields.get("fp", "")
                role = fields.get("role", self._role)
                fw = fields.get("fw", self._fw)
                boot_id = fields.get("boot", self._boot_id or "")
                stopped_flag = fields.get("stopped") == "1"
                display = fields.get("display", "unverified")
                pk = self._observed_pk or ""

                if not self._pending_hello_challenge or ch != self._pending_hello_challenge:
                    self._last_error = "Unexpected or stale IDENTITY challenge."
                    return
                try:
                    computed_fp = fingerprint_pubkey_hex(pk)
                    rec = build_identity_record(
                        role=role,
                        fw=fw,
                        key_fingerprint=fp,
                        stopped=stopped_flag,
                        display_state=display,
                        boot_id=boot_id,
                        challenge_hex=ch,
                    )
                    sig_ok = (computed_fp == fp) and verify_signature(pk, rec, sig)
                except ValueError:
                    sig_ok = False
                if not sig_ok:
                    self._identity_verified = False
                    self._online = False
                    self._state = "fault"
                    self._last_error = "IDENTITY signature failed verification."
                    notify_event = ("IDENTITY_FAILED", "BAD_SIGNATURE", "Device failed HELLO identity challenge.", fp)
                else:
                    self._pending_hello_challenge = None
                    self._identity_verified = True
                    self._online = True
                    self._role = role
                    self._fw = fw
                    self._boot_id = boot_id
                    self._display_state = display
                    self._display_verified = (display == "ok")
                    if stopped_flag:
                        self._stopped = True
                    if self._enrolled_fp and fp != self._enrolled_fp:
                        self._key_mismatch = True
                        self._state = "fault"
                        self._last_error = f"DEVICE_KEY_MISMATCH: expected {self._enrolled_fp[:12]}..., got {fp[:12]}..."
                        notify_event = ("DEVICE_KEY_MISMATCH", "DEVICE_KEY_MISMATCH", self._last_error, fp)
                    else:
                        self._key_mismatch = False
                        self._last_error = None
                        self._state = "stopped" if self._stopped else ("unpaired" if not self._enrolled_fp else ("ready" if self._display_verified else "fault"))
                        notify_event = ("DEVICE_ONLINE", "OK", f"Verified {role} {fp[:12]}...", fp)

            elif verb == "PONG":
                stopped_flag = fields.get("stopped") == "1"
                display = fields.get("display", self._display_state)
                self._display_state = display
                self._display_verified = (display == "ok")
                if stopped_flag and not self._stopped:
                    self._stopped = True
                    self._state = "stopped"
                    self._pending = None
                    action = lambda c: c.on_device_stop(f"stp_{random_id_hex()[:12]}", 0, "device")

            elif verb == "DISPLAYED":
                tid = fields.get("id", "")
                digest = fields.get("digest", "")
                pages = int(fields.get("pages", "3")) if fields.get("pages", "").isdigit() else 3
                viewed = int(fields.get("pages_viewed", "1")) if fields.get("pages_viewed", "").isdigit() else 1
                mapped = self._id_to_challenge.get(tid)
                if mapped and mapped[1] == digest and self._pending and self._pending.challenge_id == mapped[0]:
                    self._pending.pages_viewed = max(self._pending.pages_viewed, viewed)
                    cid = mapped[0]
                    action = lambda c: c.on_displayed(cid, digest, pages, viewed)

            elif verb == "SIGNED":
                tid = fields.get("id", "")
                digest = fields.get("digest", "")
                sig = fields.get("sig", "")
                mapped = self._id_to_challenge.get(tid)
                if not mapped or mapped[1] != digest or self._pending is None or self._pending.challenge_id != mapped[0]:
                    # Ignore stale/duplicate/unmatched signature frame.
                    self._log_obs(f"IGNORED stale/duplicate SIGNED id={tid[:8]}")
                    return
                if not self._identity_verified or self._key_mismatch or self._stopped:
                    self._log_obs(f"IGNORED SIGNED while untrusted/stopped id={tid[:8]}")
                    return
                cid = mapped[0]
                self._pending = None
                self._state = "signed_awaiting"
                self._inputs.appendleft({"ts": self._clock.now_ts(), "button": "APPROVE", "note": f"Signed {tid[:8]}"})
                action = lambda c: c.on_signed(cid, digest, sig)

            elif verb == "REJECTED":
                tid = fields.get("id", "")
                digest = fields.get("digest", "")
                reason = fields.get("reason", "USER_REJECT")
                mapped = self._id_to_challenge.get(tid)
                if mapped and self._pending and self._pending.challenge_id == mapped[0]:
                    cid = mapped[0]
                    self._pending = None
                    self._state = "stopped" if self._stopped else "ready"
                    self._inputs.appendleft({"ts": self._clock.now_ts(), "button": "REJECT", "note": reason})
                    action = lambda c: c.on_rejected(cid, digest, reason)

            elif verb == "EXPIRED":
                tid = fields.get("id", "")
                digest = fields.get("digest", "")
                mapped = self._id_to_challenge.get(tid)
                if mapped and self._pending and self._pending.challenge_id == mapped[0]:
                    cid = mapped[0]
                    self._pending = None
                    self._state = "stopped" if self._stopped else "ready"
                    action = lambda c: c.on_expired(cid, digest)

            elif verb == "STOPPED":
                ev_id = fields.get("event_id", f"stp_{random_id_hex()[:12]}")
                gen = int(fields.get("gen", "0")) if fields.get("gen", "").isdigit() else 0
                source = fields.get("source", "device")
                self._stopped = True
                self._pending = None
                self._state = "stopped"
                self._inputs.appendleft({"ts": self._clock.now_ts(), "button": "STOP", "note": f"event={ev_id[:8]}"})
                ack = format_frame("STOP_ACK", {"event_id": ev_id})
                if self._ser is not None:
                    try:
                        self._ser.write(ack)
                        self._ser.flush()
                        self._log_obs(ack.decode("ascii"), direction="out")
                    except Exception:
                        pass
                action = lambda c: c.on_device_stop(ev_id, gen, source)

            elif verb == "RECOVERED":
                nonce = fields.get("nonce", "")
                gen = int(fields.get("gen", "0")) if fields.get("gen", "").isdigit() else 0
                fp = fields.get("fp", "")
                sig = fields.get("sig", "")
                self._inputs.appendleft({"ts": self._clock.now_ts(), "button": "DETAILS_HOLD_2S", "note": f"nonce={nonce[:8]}"})
                action = lambda c: c.on_recovered(nonce, gen, fp, sig)

        if notify_event is not None:
            cb.on_device_state_change(notify_event[0], notify_event[1], notify_event[2], observed_fp=notify_event[3])
        if action is not None:
            action(cb)

    def snapshot(self) -> SignerSnapshot:
        with self._lock:
            return SignerSnapshot(
                mode="serial",
                role=self._role,
                online=self._online and self._identity_verified,
                port=self._port or None,
                firmware_version=self._fw,
                display_profile="verified_hardware" if self._display_verified else self._display_state,
                display_state=self._display_state,
                display_verified=self._display_verified,
                stopped=self._stopped,
                key_mismatch=self._key_mismatch,
                observed_pubkey_hex=self._observed_pk,
                observed_fingerprint=self._observed_fp,
                enrolled_pubkey_hex=self._enrolled_pk,
                enrolled_fingerprint=self._enrolled_fp,
                last_seen_monotonic=self._last_seen_mono,
                last_ack_frame=self._last_ack_frame,
                boot_id=self._boot_id,
                state=self._state,
                pending=self._pending,
                last_error=self._last_error,
                observed_events=list(self._events),
                physical_inputs=list(self._inputs),
            )

    def present(self, challenge_id: str, payload_ascii: str, *, inclusive_limit: bool) -> tuple[bool, str]:
        with self._lock:
            if not (self._online and self._identity_verified):
                return False, "DEVICE_OFFLINE"
            if self._key_mismatch:
                return False, "DEVICE_KEY_MISMATCH"
            if self._role != "terminal":
                return False, "DEVICE_KEY_MISMATCH"
            if self._stopped:
                return False, "STOPPED"
            if not self._display_verified or self._display_state != "ok":
                return False, "DISPLAY_UNVERIFIED"
            if self._pending is not None:
                return False, "SIGNER_BUSY"
            parsed = parse_pg2_payload(payload_ascii)
            digest = parsed.digest_hex()
            pages = render_oled_pages(parsed, inclusive_limit=inclusive_limit)
            self._pending = PendingPromptView(
                challenge_id=challenge_id,
                target_id=parsed.id,
                payload_ascii=payload_ascii,
                digest_hex=digest,
                mode=parsed.mode,
                inclusive_limit=inclusive_limit,
                pages=pages,
                pages_viewed=0,
                issued_at=parsed.issued_at,
                review_by=parsed.review_by,
                expires_at=parsed.expires_at,
                status="SENT",
            )
            self._id_to_challenge[parsed.id] = (challenge_id, digest)
            self._state = "reviewing"
        raw = format_frame("PRESENT", payload=payload_ascii)
        if not self._write_frame(raw):
            return False, "DEVICE_OFFLINE"
        return True, "OK"

    def cancel(self, challenge_id: str, digest_hex: str) -> None:
        tid = None
        with self._lock:
            if self._pending and self._pending.challenge_id == challenge_id:
                tid = self._pending.target_id
                self._pending = None
                if not self._stopped and self._online:
                    self._state = "ready"
        if tid:
            self._write_frame(format_frame("CANCEL", {"id": tid, "digest": digest_hex}))

    def send_result(self, target_id: str, tx_id: str, outcome: str, debit_paise: int, reason: str) -> None:
        self._write_frame(
            format_frame(
                "RESULT",
                {
                    "id": target_id,
                    "tx_id": tx_id or "-",
                    "outcome": outcome,
                    "debit_paise": debit_paise,
                    "reason": reason,
                },
            )
        )

    def send_status(self, mode: str, line1: str, line2: str) -> None:
        def _tok(val: str, lim: int) -> str:
            cleaned = "".join(ch if ch.isalnum() or ch in ".:/-_" else "_" for ch in str(val or "-"))
            return (cleaned.strip("_") or "-")[:lim]

        self._write_frame(
            format_frame(
                "STATUS",
                {
                    "mode": _tok(mode, 20),
                    "l1": _tok(line1, 25),
                    "l2": _tok(line2, 25),
                },
            )
        )

    def send_stop(self, event_id: str, generation: int) -> None:
        with self._lock:
            self._stopped = True
            self._pending = None
            self._state = "stopped"
        self._write_frame(format_frame("STOP", {"event_id": event_id, "gen": generation}))

    def request_recovery(self, nonce_hex: str, generation: int) -> tuple[bool, str]:
        with self._lock:
            if not (self._online and self._identity_verified):
                return False, "DEVICE_OFFLINE"
            if self._key_mismatch:
                return False, "DEVICE_KEY_MISMATCH"
            if self._pending is not None:
                return False, "SIGNER_BUSY"
            self._state = "recovery"
        ok = self._write_frame(format_frame("RECOVER", {"nonce": nonce_hex, "gen": generation}))
        return (True, "OK") if ok else (False, "DEVICE_OFFLINE")

    def tick(self) -> None:
        now_mono = self._clock.monotonic()
        stale_cb: SignerCallbacks | None = None
        send_ping = False
        with self._lock:
            if self._ser is not None and self._identity_verified:
                if self._last_seen_mono is not None and (now_mono - self._last_seen_mono) >= self.STALE_THRESHOLD_S:
                    self._mark_offline_locked("Heartbeat stale (>=3s without response).")
                    stale_cb = self._callbacks
                elif (now_mono - self._last_ping_mono) >= self.PING_INTERVAL_S:
                    self._last_ping_mono = now_mono
                    self._ping_seq += 1
                    send_ping = True
                    seq = self._ping_seq
        if stale_cb is not None:
            stale_cb.on_device_state_change("DEVICE_OFFLINE", "DEVICE_OFFLINE", "Heartbeat stale (>=3s).")
        elif send_ping:
            self._write_frame(format_frame("PING", {"seq": seq, "server_time": self._clock.now_ts()}))
