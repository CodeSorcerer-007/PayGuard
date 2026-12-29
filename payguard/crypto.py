"""Ed25519 cryptography helpers (PyNaCl) and domain-separated record builders."""

from __future__ import annotations

import os
import re
import secrets
from pathlib import Path
from typing import Any

from nacl.exceptions import BadSignatureError
from nacl.signing import SigningKey, VerifyKey

from payguard.canonical import canonical_json_bytes, sha256_hex

_LOWER_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
_LOWER_HEX_128 = re.compile(r"^[0-9a-f]{128}$")
_LOWER_HEX_32 = re.compile(r"^[0-9a-f]{32}$")


class CryptoError(ValueError):
    """Raised on invalid key/signature encodings or verification failure."""


def generate_keypair() -> tuple[SigningKey, VerifyKey]:
    sk = SigningKey.generate()
    return sk, sk.verify_key


def pubkey_hex(vk: VerifyKey) -> str:
    return bytes(vk).hex()


def fingerprint_pubkey_bytes(raw_pubkey: bytes) -> str:
    if len(raw_pubkey) != 32:
        raise CryptoError("Ed25519 public key must be exactly 32 bytes.")
    return sha256_hex(raw_pubkey)


def fingerprint_pubkey_hex(pk_hex: str) -> str:
    raw = decode_pubkey_hex(pk_hex)
    return fingerprint_pubkey_bytes(raw)


def decode_pubkey_hex(pk_hex: str) -> bytes:
    if not isinstance(pk_hex, str) or not _LOWER_HEX_64.match(pk_hex):
        raise CryptoError("Public key must be 64 lowercase hex characters.")
    return bytes.fromhex(pk_hex)


def decode_signature_hex(sig_hex: str) -> bytes:
    if not isinstance(sig_hex, str) or not _LOWER_HEX_128.match(sig_hex):
        raise CryptoError("Signature must be 128 lowercase hex characters.")
    return bytes.fromhex(sig_hex)


def random_id_hex() -> str:
    """128-bit cryptographic random lowercase hex identifier (32 chars)."""
    return secrets.token_hex(16)


def sign_bytes(sk: SigningKey, message: bytes) -> str:
    """Return detached 64-byte Ed25519 signature as 128 lowercase hex chars."""
    return sk.sign(message).signature.hex()


def verify_signature(pk_hex: str, message: bytes, sig_hex: str) -> bool:
    """Verify a detached Ed25519 signature over exact message bytes."""
    try:
        vk = VerifyKey(decode_pubkey_hex(pk_hex))
        sig = decode_signature_hex(sig_hex)
        vk.verify(message, sig)
        return True
    except (BadSignatureError, CryptoError, ValueError):
        return False


def build_identity_record(
    *,
    role: str,
    fw: str,
    key_fingerprint: str,
    stopped: bool,
    display_state: str,
    boot_id: str,
    challenge_hex: str,
) -> bytes:
    if not _LOWER_HEX_32.match(challenge_hex):
        raise CryptoError("Identity challenge must be 32 lowercase hex characters.")
    flag = "1" if stopped else "0"
    record = f"PG2_ID|{role}|{fw}|{key_fingerprint}|{flag}|{display_state}|{boot_id}|{challenge_hex}"
    return record.encode("ascii")


def build_recovery_record(
    *,
    key_fingerprint: str,
    generation: int,
    nonce_hex: str,
) -> bytes:
    if not _LOWER_HEX_64.match(key_fingerprint):
        raise CryptoError("key_fingerprint must be 64 lowercase hex characters.")
    if not _LOWER_HEX_32.match(nonce_hex):
        raise CryptoError("Recovery nonce must be 32 lowercase hex characters.")
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 1:
        raise CryptoError("generation must be a positive integer.")
    record = f"PG2_REC|{key_fingerprint}|{generation}|{nonce_hex}"
    return record.encode("ascii")


def canonical_tagged_bytes(type_tag: str, body: dict[str, Any]) -> bytes:
    """Build domain-tagged RFC 8785 canonical JSON bytes for quotes, receipts, checkpoints."""
    envelope = {"_type": type_tag, "body": body}
    return canonical_json_bytes(envelope)


def sign_tagged_object(sk: SigningKey, type_tag: str, body: dict[str, Any]) -> str:
    return sign_bytes(sk, canonical_tagged_bytes(type_tag, body))


def verify_tagged_object(pk_hex: str, type_tag: str, body: dict[str, Any], sig_hex: str) -> bool:
    try:
        msg = canonical_tagged_bytes(type_tag, body)
    except ValueError:
        return False
    return verify_signature(pk_hex, msg, sig_hex)


def load_or_create_seed_file(path: Path) -> SigningKey:
    """Load an existing 32-byte Ed25519 seed from a private local file, or generate once."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raw_hex = path.read_text(encoding="ascii").strip()
        if not _LOWER_HEX_64.match(raw_hex):
            raise CryptoError(f"Corrupt key seed file: {path}")
        return SigningKey(bytes.fromhex(raw_hex))
    sk = SigningKey.generate()
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, bytes(sk).hex().encode("ascii"))
    finally:
        os.close(fd)
    return sk
