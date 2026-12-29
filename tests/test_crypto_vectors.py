"""Known-answer cryptographic vectors (PG2 LIMIT + legacy v1) and canonical JSON / paise tests."""

from __future__ import annotations

import pytest

from payguard.canonical import (
    CanonicalError,
    canonical_json_bytes,
    format_ascii_inr_paise,
    format_inr_paise,
    parse_inr_to_paise,
    sha256_hex,
    strict_json_loads,
    validate_paise,
)
from payguard.crypto import verify_signature
from payguard.protocol import ProtocolError, parse_pg2_payload, parse_v1_payload


PG2_VECTOR = {
    "message_ascii": "PG2|LIMIT|demo|d7a079419cca1d7f56840c57c0a45a7c6b9ec7417866b75f2356a468908ec8c2|owner01|agent01|f1a960e7a64b4af79b3214e3fe157932|22d43d58d1fbf4239ea28e5d646d191b|1|BUS|redbus_demo|abc_v1|CHE|BLR|20261230|1|INR|79999|1|-|1798536600|1798536660|1798536900",
    "sha256_hex": "736185e3e2d1f587558b5dd8255b2baea367303c3eaf164976c48c5f342fec90",
    "public_key_hex": "6b96256518c8e0ae6ef0b1c15f3bb683de8889d9c539191934d9e3f25763cc8d",
    "signature_hex": "6f33063db4a7c64b246b5b240f6758de9c5d93f1c866226927f92298da7f9125b5b7d2e4d7862325d77c3629dbf642a750f0229cb4074e6317370218666b6705",
}

V1_VECTOR = {
    "message_ascii": "v1|m001|BUS|80000|redbus_demo|1|1798655399",
    "public_key_hex": "fce816b46edd48c1202d95a6817a379ccf9db339d1d5746cbfba5fdc185916ac",
    "signature_hex": "e2d6d3a035f5a819951685d654e4348522b81b3a5a84012e383d4a864685de44d176791c0cf4c77d31c7b488240cbde6081dbad1a6afe41a80ff505eb9259207",
}


def test_pg2_limit_vector_and_mutations():
    msg = PG2_VECTOR["message_ascii"].encode("ascii")
    assert sha256_hex(msg) == PG2_VECTOR["sha256_hex"]
    parsed = parse_pg2_payload(PG2_VECTOR["message_ascii"])
    assert parsed.to_ascii() == PG2_VECTOR["message_ascii"]
    assert parsed.amount_paise == 79999
    assert format_ascii_inr_paise(parsed.amount_paise) == "INR 799.99"
    assert verify_signature(PG2_VECTOR["public_key_hex"], msg, PG2_VECTOR["signature_hex"])

    # Every mutation must fail verification!
    mutations = [
        PG2_VECTOR["message_ascii"].replace("79999", "80000"),
        PG2_VECTOR["message_ascii"].replace("redbus_demo", "other_demo"),
        PG2_VECTOR["message_ascii"].replace("|LIMIT|", "|EXACT|"),
        PG2_VECTOR["message_ascii"].replace("22d43d58", "22d43d59"),
        PG2_VECTOR["message_ascii"].replace("|1|BUS|", "|2|BUS|"),
        PG2_VECTOR["message_ascii"].replace("1798536900", "1798536901"),
        PG2_VECTOR["message_ascii"] + "\n",
    ]
    for m in mutations:
        assert not verify_signature(PG2_VECTOR["public_key_hex"], m.encode("ascii"), PG2_VECTOR["signature_hex"])


def test_legacy_v1_vector_and_mutations():
    msg = V1_VECTOR["message_ascii"].encode("ascii")
    parsed = parse_v1_payload(V1_VECTOR["message_ascii"])
    assert parsed.amount_paise == 80000
    assert parsed.seller == "redbus_demo"
    assert verify_signature(V1_VECTOR["public_key_hex"], msg, V1_VECTOR["signature_hex"])

    assert not verify_signature(V1_VECTOR["public_key_hex"], msg + b"\n", V1_VECTOR["signature_hex"])
    assert not verify_signature(
        V1_VECTOR["public_key_hex"],
        V1_VECTOR["message_ascii"].replace("80000", "80001").encode("ascii"),
        V1_VECTOR["signature_hex"],
    )


def test_pg2_payload_rejects_malformed_inputs():
    with pytest.raises(ProtocolError):
        parse_pg2_payload("PG2|LIMIT|demo|too_short")
    with pytest.raises(ProtocolError):
        parse_pg2_payload(PG2_VECTOR["message_ascii"].replace("|79999|", "|079999|"))
    with pytest.raises(ProtocolError):
        parse_pg2_payload(PG2_VECTOR["message_ascii"].replace("INR", "USD"))
    with pytest.raises(ProtocolError):
        parse_pg2_payload(PG2_VECTOR["message_ascii"] + " ")


def test_canonical_json_and_strict_paise():
    assert canonical_json_bytes({"b": 1, "a": [2, {"d": 4, "c": 3}]}) == b'{"a":[2,{"c":3,"d":4}],"b":1}'
    with pytest.raises(CanonicalError):
        strict_json_loads('{"a": 1, "a": 2}')
    with pytest.raises(CanonicalError):
        strict_json_loads('{"a": 1.5}')
    with pytest.raises(CanonicalError):
        canonical_json_bytes({"a": 1.5})

    assert parse_inr_to_paise("799.99") == 79999
    assert parse_inr_to_paise("₹1,250.50") == 125050
    assert format_inr_paise(1000000) == "₹10,000.00"
    assert format_inr_paise(123456789) == "₹12,34,567.89"

    for bad in ("799.999", "-5", "1e2", "abc", True, 799.99, 0):
        with pytest.raises(ValueError):
            parse_inr_to_paise(bad)  # type: ignore[arg-type]
    for bad_p in (True, False, 1.5, -1, 0, "100"):
        with pytest.raises(ValueError):
            validate_paise(bad_p)
