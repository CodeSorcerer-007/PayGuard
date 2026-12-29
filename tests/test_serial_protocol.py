"""Serial PG2 transport tests using a fake port (fragmented reads, noise, replay, Stop, B swap, reconnect)."""

from __future__ import annotations

from payguard.clock import FrozenClock
from payguard.crypto import build_identity_record, fingerprint_pubkey_hex, generate_keypair, pubkey_hex, random_id_hex, sign_bytes
from payguard.protocol import LineReassembler, PG2Payload, format_frame
from payguard.signer import SerialSignerTransport, SignerCallbacks


class _FakeSerial:
    def __init__(self) -> None:
        self.written: list[bytes] = []
        self.closed = False

    def write(self, data: bytes) -> int:
        self.written.append(data)
        return len(data)

    def flush(self) -> None:
        pass

    def read(self, _n: int) -> bytes:
        return b""

    def close(self) -> None:
        self.closed = True


class _RecordingCallbacks(SignerCallbacks):
    def __init__(self) -> None:
        self.events: list[tuple] = []

    def on_signed(self, challenge_id: str, digest_hex: str, sig_hex: str) -> None:
        self.events.append(("signed", challenge_id, digest_hex, sig_hex))

    def on_rejected(self, challenge_id: str, digest_hex: str, reason: str) -> None:
        self.events.append(("rejected", challenge_id, digest_hex, reason))

    def on_device_stop(self, event_id: str, gen: int, source: str) -> None:
        self.events.append(("stop", event_id, gen, source))

    def on_device_state_change(self, event_type: str, reason_code: str, detail: str, observed_fp: str | None = None) -> None:
        self.events.append(("state", event_type, reason_code, observed_fp))


def test_line_reassembler_partial_and_oversized():
    r = LineReassembler(max_len=32)
    assert r.feed(b"PG2 PI") == []
    out = r.feed(b"NG seq=1\r\n")
    assert out == [(b"PG2 PING seq=1\r", None)]
    bad = r.feed(b"A" * 40 + b"\nPG2 OK\n")
    assert bad[0][1] is not None
    assert bad[1] == (b"PG2 OK", None)


def test_serial_handshake_pinning_board_b_and_stale_heartbeat():
    clock = FrozenClock(1798536600)
    fake = _FakeSerial()
    cb = _RecordingCallbacks()
    tr = SerialSignerTransport(clock=clock, port="FAKE0", serial_factory=lambda **_kw: fake)
    tr._ser = fake
    tr.set_callbacks(cb)

    sk_a, vk_a = generate_keypair()
    pk_a = pubkey_hex(vk_a)
    fp_a = fingerprint_pubkey_hex(pk_a)
    tr.set_enrolled_pin(pk_a, fp_a)

    # Boot ROM noise + fragmented READY frame
    ready = format_frame("READY", {"proto": "PG2", "role": "terminal", "fw": "0.1.0", "pubkey": pk_a, "fp": fp_a, "stopped": 0, "display": "ok", "boot": "b1"})
    tr.feed_bytes(b"ets Jun  8 2016 00:22:57\r\n")
    tr.feed_bytes(ready[:20])
    tr.feed_bytes(ready[20:])
    assert any(w.startswith(b"PG2 HELLO ") for w in fake.written)
    hello_line = [w for w in fake.written if w.startswith(b"PG2 HELLO ")][-1].decode("ascii")
    challenge = hello_line.split("challenge=")[1].split(" ")[0]

    # Device returns signed IDENTITY
    id_rec = build_identity_record(role="terminal", fw="0.1.0", key_fingerprint=fp_a, stopped=False, display_state="ok", boot_id="b1", challenge_hex=challenge)
    id_sig = sign_bytes(sk_a, id_rec)
    tr.feed_bytes(format_frame("IDENTITY", {"challenge": challenge, "role": "terminal", "fw": "0.1.0", "fp": fp_a, "stopped": 0, "display": "ok", "boot": "b1", "sig": id_sig}))
    assert tr.snapshot().online is True
    assert tr.snapshot().key_mismatch is False

    # Present a challenge and deliver duplicate SIGNED frames -> only 1 accepted!
    p = PG2Payload(
        mode="LIMIT", environment="demo", key_fingerprint=fp_a, owner="owner01", agent="agent01",
        id=random_id_hex(), nonce=random_id_hex(), generation=1, purpose="BUS", seller="redbus_demo",
        destination_ref="abc_v1", origin="CHE", destination="BLR", travel_date="20261230",
        passengers=1, currency="INR", amount_paise=79999, uses=1, quote_sha256="-",
        issued_at=1798536600, review_by=1798536660, expires_at=1798536900,
    )
    ok, _ = tr.present("chl_1", p.to_ascii(), inclusive_limit=False)
    assert ok
    sig_p = sign_bytes(sk_a, p.to_bytes())
    sig_frame = format_frame("SIGNED", {"id": p.id, "digest": p.digest_hex(), "sig": sig_p})
    tr.feed_bytes(sig_frame)
    tr.feed_bytes(sig_frame)  # duplicate!
    assert sum(1 for e in cb.events if e[0] == "signed") == 1

    # Physical STOPPED emits STOP_ACK
    tr.feed_bytes(format_frame("STOPPED", {"event_id": "stp_hw1", "gen": 2, "latched": 1, "source": "device"}))
    assert any(w.startswith(b"PG2 STOP_ACK ") for w in fake.written)
    assert tr.snapshot().stopped is True

    # Heartbeat stale >=3s marks offline
    clock.advance(4)
    tr.tick()
    assert tr.snapshot().online is False

    # Swap in ESP32 B (independent key) -> DEVICE_KEY_MISMATCH, pin A preserved!
    fake2 = _FakeSerial()
    tr._ser = fake2
    sk_b, vk_b = generate_keypair()
    pk_b = pubkey_hex(vk_b)
    fp_b = fingerprint_pubkey_hex(pk_b)
    tr.feed_bytes(format_frame("READY", {"proto": "PG2", "role": "identity_test", "fw": "0.1.0", "pubkey": pk_b, "fp": fp_b, "stopped": 0, "display": "none", "boot": "b2"}))
    hello_b = [w for w in fake2.written if w.startswith(b"PG2 HELLO ")][-1].decode("ascii")
    ch_b = hello_b.split("challenge=")[1].split(" ")[0]
    rec_b = build_identity_record(role="identity_test", fw="0.1.0", key_fingerprint=fp_b, stopped=False, display_state="none", boot_id="b2", challenge_hex=ch_b)
    tr.feed_bytes(format_frame("IDENTITY", {"challenge": ch_b, "role": "identity_test", "fw": "0.1.0", "fp": fp_b, "stopped": 0, "display": "none", "boot": "b2", "sig": sign_bytes(sk_b, rec_b)}))
    assert tr.snapshot().key_mismatch is True
    assert tr.snapshot().enrolled_fingerprint == fp_a
    assert any(e[0] == "state" and e[2] == "DEVICE_KEY_MISMATCH" for e in cb.events)
