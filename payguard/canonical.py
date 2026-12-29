"""RFC 8785 (JCS) canonical JSON, strict JSON parsing, SHA-256, and INR paise utilities."""

from __future__ import annotations

import hashlib
import json
import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any

MAX_PAISE = 100_000_000_00  # ₹10 crore upper safety bound for synthetic demo
_DECIMAL_RUPEE_RE = re.compile(r"^\d+(?:\.\d{1,2})?$")
_CANONICAL_UINT_RE = re.compile(r"^(?:0|[1-9]\d*)$")


class CanonicalError(ValueError):
    """Raised when JSON cannot be strictly parsed or canonicalised under RFC 8785."""


def _escape_jcs_string(value: str) -> str:
    out = ['"']
    for ch in value:
        code = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif code == 0x08:
            out.append("\\b")
        elif code == 0x0C:
            out.append("\\f")
        elif code == 0x0A:
            out.append("\\n")
        elif code == 0x0D:
            out.append("\\r")
        elif code == 0x09:
            out.append("\\t")
        elif code < 0x20:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _jcs_encode(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CanonicalError("Non-finite float is forbidden in canonical JSON.")
        raise CanonicalError("Floating-point values are forbidden in PayGuard canonical JSON; use integer paise.")
    if isinstance(value, str):
        return _escape_jcs_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_jcs_encode(item) for item in value) + "]"
    if isinstance(value, dict):
        for k in value:
            if not isinstance(k, str):
                raise CanonicalError("Object keys must be strings in canonical JSON.")
        # RFC 8785 §3.2.3: sort lexicographically by UTF-16 code units.
        keys = sorted(value.keys(), key=lambda s: s.encode("utf-16-be"))
        parts = [f"{_escape_jcs_string(k)}:{_jcs_encode(value[k])}" for k in keys]
        return "{" + ",".join(parts) + "}"
    raise CanonicalError(f"Unsupported type for canonical JSON: {type(value).__name__}")


def canonical_json_bytes(value: Any) -> bytes:
    """Return RFC 8785 canonical JSON UTF-8 bytes (rejecting floats and non-JSON types)."""
    return _jcs_encode(value).encode("utf-8")


def canonical_json_str(value: Any) -> str:
    return _jcs_encode(value)


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, val in pairs:
        if key in obj:
            raise CanonicalError(f"Duplicate JSON object key rejected: {key!r}")
        obj[key] = val
    return obj


def _reject_constant(val: str) -> Any:
    raise CanonicalError(f"Invalid JSON constant rejected: {val}")


def _reject_float(val: str) -> Any:
    raise CanonicalError(f"Floating-point number rejected in strict JSON: {val}")


def strict_json_loads(raw: str | bytes, *, allow_floats: bool = False) -> Any:
    """Parse JSON while rejecting duplicate keys, NaN/Infinity, and (by default) floats."""
    if isinstance(raw, bytes):
        text = raw.decode("utf-8")
    else:
        text = raw
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_duplicate_keys,
            parse_constant=_reject_constant,
            parse_float=None if allow_floats else _reject_float,
        )
    except CanonicalError:
        raise
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise CanonicalError(f"Malformed JSON: {exc}") from exc


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_canonical_uint(text: str) -> bool:
    return bool(_CANONICAL_UINT_RE.match(text))


def validate_paise(value: Any, *, allow_zero: bool = False) -> int:
    """Strictly validate integer paise, rejecting booleans, floats, strings, negatives, and huge values."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("Amount must be an integer number of paise (not bool or float).")
    if allow_zero:
        if value < 0:
            raise ValueError("Amount cannot be negative.")
    else:
        if value <= 0:
            raise ValueError("Amount must be positive.")
    if value > MAX_PAISE:
        raise ValueError("Amount exceeds maximum allowed demo value.")
    return value


def parse_inr_to_paise(raw: str | int, *, allow_zero: bool = False) -> int:
    """Parse a user-supplied INR decimal string exactly once into integer paise.

    Rejects booleans, floats, negative values, sub-paise (>2 decimal places),
    scientific notation, and malformed input.
    """
    if isinstance(raw, bool):
        raise ValueError("Boolean is not a valid currency amount.")
    if isinstance(raw, float):
        raise ValueError("Floating-point amount rejected; supply exact string or integer paise.")
    if isinstance(raw, int):
        return validate_paise(raw * 100, allow_zero=allow_zero)
    if not isinstance(raw, str):
        raise ValueError("Amount must be a decimal string.")
    cleaned = raw.strip()
    if cleaned.startswith("₹"):
        cleaned = cleaned[1:].strip()
    elif cleaned.upper().startswith("INR"):
        cleaned = cleaned[3:].strip()
    cleaned = cleaned.replace(",", "")
    if not _DECIMAL_RUPEE_RE.match(cleaned):
        raise ValueError(f"Invalid INR amount format (max 2 decimal places, non-negative): {raw!r}")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal amount: {raw!r}") from exc
    paise = int((dec * 100).to_integral_exact())
    return validate_paise(paise, allow_zero=allow_zero)


def _group_indian(integer_part: str) -> str:
    if len(integer_part) <= 3:
        return integer_part
    last3 = integer_part[-3:]
    rest = integer_part[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return ",".join(groups) + "," + last3


def format_inr_paise(paise: int, *, trim_zero_paise: bool = False, ascii_prefix: bool = False) -> str:
    """Format integer paise using Indian numbering conventions."""
    if isinstance(paise, bool) or not isinstance(paise, int):
        raise ValueError("paise must be an int")
    sign = "-" if paise < 0 else ""
    abs_p = abs(paise)
    rupees, rem = divmod(abs_p, 100)
    grouped = _group_indian(str(rupees))
    prefix = "INR " if ascii_prefix else "₹"
    if trim_zero_paise and rem == 0:
        return f"{sign}{prefix}{grouped}"
    return f"{sign}{prefix}{grouped}.{rem:02d}"


def format_ascii_inr_paise(paise: int) -> str:
    """Safe ASCII OLED currency format (always 2 decimals, e.g. 'INR 799.99')."""
    return format_inr_paise(paise, trim_zero_paise=False, ascii_prefix=True)
