"""PG2 wire protocol and legacy v1 payload parser/formatter.

Single source of truth matching protocol/PG2_PROTOCOL.md and firmware/lib/pg2_core/.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from payguard.canonical import is_canonical_uint, sha256_hex
from payguard.clock import is_valid_yyyymmdd

MAX_FRAME_LEN = 1024

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_ENV_RE = re.compile(r"^[a-z0-9_-]{1,16}$")
_UPPER_CODE_RE = re.compile(r"^[A-Z0-9_]{2,16}$")
_STATION_RE = re.compile(r"^[A-Z]{2,8}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_HEX128_RE = re.compile(r"^[0-9a-f]{128}$")
_HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:/\-]+$")
_PRINTABLE_ASCII_RE = re.compile(r"^[\x20-\x7e]*$")


class ProtocolError(ValueError):
    """Raised when a PG2 or v1 frame/payload violates the wire grammar."""


@dataclass(frozen=True)
class PG2Payload:
    mode: Literal["LIMIT", "EXACT"]
    environment: str
    key_fingerprint: str
    owner: str
    agent: str
    id: str
    nonce: str
    generation: int
    purpose: str
    seller: str
    destination_ref: str
    origin: str
    destination: str
    travel_date: str
    passengers: int
    currency: str
    amount_paise: int
    uses: int
    quote_sha256: str  # "-" for LIMIT, 64-char lowercase hex for EXACT
    issued_at: int
    review_by: int
    expires_at: int

    def to_ascii(self) -> str:
        text = "|".join(
            [
                "PG2",
                self.mode,
                self.environment,
                self.key_fingerprint,
                self.owner,
                self.agent,
                self.id,
                self.nonce,
                str(self.generation),
                self.purpose,
                self.seller,
                self.destination_ref,
                self.origin,
                self.destination,
                self.travel_date,
                str(self.passengers),
                self.currency,
                str(self.amount_paise),
                str(self.uses),
                self.quote_sha256,
                str(self.issued_at),
                str(self.review_by),
                str(self.expires_at),
            ]
        )
        # Re-validate invariants on serialization.
        parse_pg2_payload(text)
        return text

    def to_bytes(self) -> bytes:
        return self.to_ascii().encode("ascii")

    def digest_hex(self) -> str:
        return sha256_hex(self.to_bytes())


def parse_pg2_payload(text: str) -> PG2Payload:
    """Strictly parse and validate the exact 23-field PG2 signed ASCII payload."""
    if not isinstance(text, str):
        raise ProtocolError("Payload must be a string.")
    if len(text) > MAX_FRAME_LEN:
        raise ProtocolError("Payload exceeds maximum length.")
    if not _PRINTABLE_ASCII_RE.match(text):
        raise ProtocolError("Payload contains non-printable or non-ASCII bytes.")
    if any(ch.isspace() for ch in text):
        raise ProtocolError("Payload must not contain whitespace.")

    parts = text.split("|")
    if len(parts) != 23:
        raise ProtocolError(f"PG2 payload must have exactly 23 fields, got {len(parts)}.")

    (
        version,
        mode,
        env,
        key_fp,
        owner,
        agent,
        pid,
        nonce,
        gen_s,
        purpose,
        seller,
        dest_ref,
        origin,
        destination,
        travel_date,
        pax_s,
        currency,
        amount_s,
        uses_s,
        quote_hash,
        issued_s,
        review_s,
        expires_s,
    ) = parts

    if version != "PG2":
        raise ProtocolError(f"Unsupported version prefix: {version!r}")
    if mode not in ("LIMIT", "EXACT"):
        raise ProtocolError(f"Invalid mode: {mode!r}")
    if not _ENV_RE.match(env):
        raise ProtocolError(f"Invalid environment: {env!r}")
    if not _HEX64_RE.match(key_fp):
        raise ProtocolError("key_fingerprint must be 64 lowercase hex chars.")
    for label, val in (("owner", owner), ("agent", agent), ("id", pid), ("nonce", nonce), ("seller", seller), ("destination_ref", dest_ref)):
        if not _ID_RE.match(val):
            raise ProtocolError(f"Invalid {label}: {val!r}")
    if not _UPPER_CODE_RE.match(purpose):
        raise ProtocolError(f"Invalid purpose: {purpose!r}")
    if not _STATION_RE.match(origin) or not _STATION_RE.match(destination):
        raise ProtocolError("origin and destination must be uppercase 2-8 char station codes.")
    if not is_valid_yyyymmdd(travel_date):
        raise ProtocolError(f"Invalid travel_date YYYYMMDD: {travel_date!r}")
    if currency != "INR":
        raise ProtocolError(f"Unsupported currency: {currency!r}")

    for label, raw in (
        ("generation", gen_s),
        ("passengers", pax_s),
        ("amount_paise", amount_s),
        ("uses", uses_s),
        ("issued_at", issued_s),
        ("review_by", review_s),
        ("expires_at", expires_s),
    ):
        if not is_canonical_uint(raw):
            raise ProtocolError(f"Field {label} must be a canonical unsigned integer: {raw!r}")

    generation = int(gen_s)
    passengers = int(pax_s)
    amount_paise = int(amount_s)
    uses = int(uses_s)
    issued_at = int(issued_s)
    review_by = int(review_s)
    expires_at = int(expires_s)

    if generation < 1:
        raise ProtocolError("generation must be >= 1.")
    if passengers < 1 or passengers > 50:
        raise ProtocolError("passengers out of bounds.")
    if amount_paise < 1 or amount_paise > 100_000_000_00:
        raise ProtocolError("amount_paise out of bounds.")
    if uses < 1 or uses > 100:
        raise ProtocolError("uses out of bounds.")
    if review_by < issued_at:
        raise ProtocolError("review_by must be >= issued_at.")
    if expires_at < review_by:
        raise ProtocolError("expires_at must be >= review_by.")

    if mode == "LIMIT":
        if quote_hash != "-":
            raise ProtocolError("LIMIT payload must set quote_sha256 to '-'.")
    else:
        if not _HEX64_RE.match(quote_hash):
            raise ProtocolError("EXACT payload must set quote_sha256 to 64 lowercase hex chars.")
        if uses != 1:
            raise ProtocolError("EXACT payload must have uses=1.")

    return PG2Payload(
        mode=mode,  # type: ignore[arg-type]
        environment=env,
        key_fingerprint=key_fp,
        owner=owner,
        agent=agent,
        id=pid,
        nonce=nonce,
        generation=generation,
        purpose=purpose,
        seller=seller,
        destination_ref=dest_ref,
        origin=origin,
        destination=destination,
        travel_date=travel_date,
        passengers=passengers,
        currency=currency,
        amount_paise=amount_paise,
        uses=uses,
        quote_sha256=quote_hash,
        issued_at=issued_at,
        review_by=review_by,
        expires_at=expires_at,
    )


@dataclass(frozen=True)
class V1Payload:
    """Legacy 7-field v1 grant payload retained for regression testing only."""

    grant_id: str
    purpose: str
    amount_paise: int
    seller: str
    uses: int
    expires_at: int

    def to_ascii(self) -> str:
        return f"v1|{self.grant_id}|{self.purpose}|{self.amount_paise}|{self.seller}|{self.uses}|{self.expires_at}"


def parse_v1_payload(text: str) -> V1Payload:
    """Parse legacy v1|id|purpose|amount_paise|seller|uses|expires_at (regression only)."""
    if not isinstance(text, str) or not _PRINTABLE_ASCII_RE.match(text) or any(c.isspace() for c in text):
        raise ProtocolError("Malformed v1 payload bytes.")
    parts = text.split("|")
    if len(parts) != 7 or parts[0] != "v1":
        raise ProtocolError("v1 payload must have exactly 7 fields prefixed with 'v1'.")
    _, gid, purpose, amount_s, seller, uses_s, expires_s = parts
    if not _ID_RE.match(gid) or not _UPPER_CODE_RE.match(purpose) or not _ID_RE.match(seller):
        raise ProtocolError("Invalid identifier field in v1 payload.")
    if not (is_canonical_uint(amount_s) and is_canonical_uint(uses_s) and is_canonical_uint(expires_s)):
        raise ProtocolError("Numeric fields in v1 payload must be canonical unsigned integers.")
    amount_paise = int(amount_s)
    uses = int(uses_s)
    expires_at = int(expires_s)
    if amount_paise < 1 or uses < 1:
        raise ProtocolError("v1 amount_paise and uses must be >= 1.")
    return V1Payload(
        grant_id=gid,
        purpose=purpose,
        amount_paise=amount_paise,
        seller=seller,
        uses=uses,
        expires_at=expires_at,
    )


@dataclass(frozen=True)
class PG2Frame:
    verb: str
    fields: dict[str, str]
    raw_payload: str | None = None


def parse_frame_line(raw_line: bytes) -> PG2Frame | None:
    """Parse one LF-terminated frame (tolerating single trailing CR).

    Returns None for non-PG2 boot/log noise lines. Raises ProtocolError on malformed PG2 frames.
    """
    if raw_line.endswith(b"\n"):
        raw_line = raw_line[:-1]
    if raw_line.endswith(b"\r"):
        raw_line = raw_line[:-1]
    if b"\r" in raw_line or b"\n" in raw_line or b"\x00" in raw_line:
        raise ProtocolError("Frame contains embedded CR, LF, or NUL.")
    if len(raw_line) > MAX_FRAME_LEN:
        raise ProtocolError(f"Frame exceeds {MAX_FRAME_LEN} byte limit.")
    try:
        text = raw_line.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ProtocolError("Frame contains non-ASCII bytes.") from exc
    if not text.startswith("PG2 "):
        # Ignore ESP32 ROM boot messages or unrelated logs safely.
        return None
    if not _PRINTABLE_ASCII_RE.match(text):
        raise ProtocolError("Frame contains control characters.")

    tokens = text.split(" ")
    if len(tokens) < 2 or not tokens[1] or not tokens[1].isupper():
        raise ProtocolError("Missing or invalid PG2 verb.")
    verb = tokens[1]

    if verb == "PRESENT":
        if len(tokens) != 3:
            raise ProtocolError("PRESENT frame must have exactly one payload token.")
        payload_text = tokens[2]
        # Validate immediately.
        parse_pg2_payload(payload_text)
        return PG2Frame(verb="PRESENT", fields={}, raw_payload=payload_text)

    fields: dict[str, str] = {}
    for tok in tokens[2:]:
        if "=" not in tok:
            raise ProtocolError(f"Invalid key=value token in {verb}: {tok!r}")
        k, v = tok.split("=", 1)
        if not k or not v or k in fields:
            raise ProtocolError(f"Duplicate or empty field in {verb}: {tok!r}")
        if not _TOKEN_RE.match(v):
            raise ProtocolError(f"Invalid characters in field {k}={v!r}")
        fields[k] = v
    return PG2Frame(verb=verb, fields=fields)


def format_frame(verb: str, fields: dict[str, str | int] | None = None, *, payload: str | None = None) -> bytes:
    """Format a PG2 LF-terminated frame obeying MAX_FRAME_LEN."""
    if payload is not None:
        if verb != "PRESENT":
            raise ProtocolError("payload argument is only valid for PRESENT.")
        parse_pg2_payload(payload)
        line = f"PG2 PRESENT {payload}"
    else:
        parts = ["PG2", verb]
        for k, v in (fields or {}).items():
            s = str(v)
            if not _TOKEN_RE.match(s):
                raise ProtocolError(f"Unsafe frame field value for {k}: {s!r}")
            parts.append(f"{k}={s}")
        line = " ".join(parts)
    raw = line.encode("ascii")
    if len(raw) > MAX_FRAME_LEN:
        raise ProtocolError(f"Formatted frame exceeds {MAX_FRAME_LEN} bytes.")
    return raw + b"\n"


class LineReassembler:
    """Bounded LF-line reassembler handling partial reads and oversized noise safely."""

    def __init__(self, max_len: int = MAX_FRAME_LEN) -> None:
        self._buf = bytearray()
        self._discarding = False
        self._max_len = max_len

    def feed(self, chunk: bytes) -> list[tuple[bytes | None, ProtocolError | None]]:
        events: list[tuple[bytes | None, ProtocolError | None]] = []
        for b in chunk:
            if b == 0x0A:  # LF
                if self._discarding:
                    self._discarding = False
                    self._buf.clear()
                    events.append((None, ProtocolError(f"Oversized frame exceeded {self._max_len} bytes.")))
                else:
                    line = bytes(self._buf)
                    self._buf.clear()
                    events.append((line, None))
            else:
                if self._discarding:
                    continue
                if len(self._buf) >= self._max_len:
                    self._buf.clear()
                    self._discarding = True
                else:
                    self._buf.append(b)
        return events
