"""Standalone offline PayGuard evidence verifier.

Usage:
  python -m payguard.verify evidence.json --trust trusted-public.json [--checkpoint checkpoint.json]

Runs completely offline with the API server stopped using only the provided files and PyNaCl.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from payguard.canonical import (
    CanonicalError,
    canonical_json_bytes,
    format_inr_paise,
    sha256_hex,
    strict_json_loads,
)
from payguard.crypto import fingerprint_pubkey_hex, verify_signature, verify_tagged_object
from payguard.protocol import ProtocolError, parse_pg2_payload

GENESIS_HASH = "0" * 64


def verify_evidence(
    evidence: dict[str, Any],
    trust: dict[str, Any],
    checkpoint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Independently verify evidence, signatures, field bindings, chain integrity, and checkpoint."""
    checks: list[dict[str, Any]] = []
    signed_facts: list[str] = []
    server_accounted_facts: list[str] = []
    unverifiable: list[str] = []
    failures: list[dict[str, Any]] = []

    def record(name: str, ok: bool, detail: str, expected: Any = None, actual: Any = None, category: str = "crypto") -> None:
        item = {
            "check": name,
            "status": "PASS" if ok else "FAIL",
            "detail": detail,
            "expected": expected,
            "actual": actual,
            "category": category,
        }
        checks.append(item)
        if not ok:
            failures.append(item)

    if evidence.get("format") != "PAYGUARD_EVIDENCE_V1":
        record("format", False, "Unsupported evidence format.", "PAYGUARD_EVIDENCE_V1", evidence.get("format"))
        return _build_report(evidence, checks, signed_facts, server_accounted_facts, unverifiable, failures)

    if trust.get("format") != "PAYGUARD_TRUST_V1":
        record("trust_format", False, "Unsupported trust bundle format.", "PAYGUARD_TRUST_V1", trust.get("format"))
        return _build_report(evidence, checks, signed_facts, server_accounted_facts, unverifiable, failures)

    trusted_server_key = (trust.get("server_receipt_key") or {}).get("pubkey_hex")
    trusted_signers = trust.get("signers") or {}
    trusted_merchants = trust.get("merchants") or {}

    if not trusted_server_key:
        record("trusted_server_key", False, "Trust bundle missing server_receipt_key.pubkey_hex.", "64hex", None)
        return _build_report(evidence, checks, signed_facts, server_accounted_facts, unverifiable, failures)

    # 1. Verify receipt signature & digest using ONLY trusted server receipt key (never trusting embedded key alone)
    rcp = evidence.get("receipt") or {}
    rcp_body = rcp.get("body")
    rcp_sig = rcp.get("signature_hex", "")
    rcp_sha_claimed = rcp.get("receipt_sha256", "")
    embedded_srv_pk = rcp.get("server_receipt_pubkey")

    if not isinstance(rcp_body, dict):
        record("receipt_body", False, "Receipt body missing or invalid.", "object", type(rcp_body).__name__)
        return _build_report(evidence, checks, signed_facts, server_accounted_facts, unverifiable, failures)

    if embedded_srv_pk and embedded_srv_pk != trusted_server_key:
        record(
            "receipt_key_trusted",
            False,
            "Evidence embedded a server receipt key that does not match the trusted public bundle.",
            trusted_server_key,
            embedded_srv_pk,
        )
    else:
        record("receipt_key_trusted", True, "Receipt key matches trusted bundle.", trusted_server_key[:12], (embedded_srv_pk or trusted_server_key)[:12])

    computed_rcp_sha = sha256_hex(canonical_json_bytes(rcp_body))
    rcp_sha_ok = computed_rcp_sha == rcp_sha_claimed
    record(
        "receipt_sha256",
        rcp_sha_ok,
        "Receipt SHA-256 matches canonical body." if rcp_sha_ok else "Receipt body was modified after sealing.",
        rcp_sha_claimed,
        computed_rcp_sha,
    )

    rcp_sig_ok = verify_tagged_object(trusted_server_key, "RECEIPT_V1", rcp_body, rcp_sig)
    record(
        "receipt_signature",
        rcp_sig_ok,
        "Server receipt Ed25519 signature valid." if rcp_sig_ok else "Server receipt signature verification failed (body tampered or wrong key).",
        "valid_ed25519",
        "valid" if rcp_sig_ok else "invalid",
    )
    if rcp_sig_ok and rcp_sha_ok:
        signed_facts.append("Server receipt signature over outcome, decision trace, timestamps, and event hash.")

    # 2. Verify hash chain integrity
    events = evidence.get("events")
    target_seq = rcp_body.get("event_seq")
    target_event_hash = rcp_body.get("event_hash")
    found_target_event = None
    chain_ok = True
    prev_hash = GENESIS_HASH
    expected_seq = 1

    if not isinstance(events, list) or len(events) == 0:
        record("event_chain_present", False, "Event chain is empty or missing.", ">=1 event", 0)
        chain_ok = False
    else:
        for idx, entry in enumerate(events):
            body = entry.get("body") if isinstance(entry, dict) else None
            claimed_hash = entry.get("event_hash") if isinstance(entry, dict) else None
            if not isinstance(body, dict) or not isinstance(claimed_hash, str):
                record(f"event_{idx}_structure", False, f"Malformed event entry at index {idx}.", "dict(body,event_hash)", str(type(entry)))
                chain_ok = False
                break
            seq = body.get("seq")
            if seq != expected_seq:
                record(
                    "event_chain_order",
                    False,
                    f"Missing or out-of-order event sequence (interior deletion or gap detected).",
                    expected_seq,
                    seq,
                )
                chain_ok = False
                break
            if body.get("prev_hash") != prev_hash:
                record(
                    "event_chain_link",
                    False,
                    f"Broken prev_hash link at event seq {seq}.",
                    prev_hash,
                    body.get("prev_hash"),
                )
                chain_ok = False
                break
            try:
                computed_ev_hash = sha256_hex(canonical_json_bytes(body))
            except CanonicalError as exc:
                record("event_canonical", False, f"Canonical JSON failure at seq {seq}: {exc}")
                chain_ok = False
                break
            if computed_ev_hash != claimed_hash:
                record(
                    "event_hash",
                    False,
                    f"Event seq {seq} body does not match its recorded event_hash.",
                    claimed_hash,
                    computed_ev_hash,
                )
                chain_ok = False
                break
            if seq == target_seq:
                found_target_event = entry
            prev_hash = computed_ev_hash
            expected_seq += 1

        if chain_ok:
            record("event_chain_integrity", True, f"All {len(events)} ordered events form an unbroken SHA-256 chain from genesis.", len(events), len(events))

    # Bind receipt to event
    if found_target_event is not None:
        ev_match = found_target_event["event_hash"] == target_event_hash
        record(
            "receipt_event_binding",
            ev_match,
            "Receipt event_hash matches chain event." if ev_match else "Receipt event_hash does not match chain event.",
            found_target_event["event_hash"],
            target_event_hash,
        )
    else:
        record("receipt_event_binding", False, f"Target event seq {target_seq} not found in exported chain.", target_seq, None)

    # 3. Verify checkpoint (independent external checkpoint preferred; else embedded checkpoint with warning)
    active_checkpoint = checkpoint if checkpoint is not None else evidence.get("checkpoint")
    if checkpoint is None:
        unverifiable.append(
            "No independent external --checkpoint file was supplied; a locally rewritten or truncated chain may escape detection."
        )
    if isinstance(active_checkpoint, dict) and active_checkpoint.get("type") == "CHECKPOINT_V1":
        chk_body = active_checkpoint.get("body") or {}
        chk_sig = active_checkpoint.get("signature_hex", "")
        chk_sig_ok = verify_tagged_object(trusted_server_key, "CHECKPOINT_V1", chk_body, chk_sig)
        record(
            "checkpoint_signature",
            chk_sig_ok,
            "Checkpoint Ed25519 signature valid." if chk_sig_ok else "Checkpoint signature invalid.",
            "valid_ed25519",
            "valid" if chk_sig_ok else "invalid",
        )
        if chk_sig_ok and isinstance(events, list) and chain_ok and len(events) > 0:
            chk_seq = chk_body.get("head_seq")
            chk_hash = chk_body.get("head_hash")
            # Ensure chain covers at least through checkpoint head (detects truncated tail!)
            matching = [e for e in events if e["body"].get("seq") == chk_seq]
            if not matching:
                record(
                    "checkpoint_coverage",
                    False,
                    "Exported chain is truncated or missing the retained checkpoint head event.",
                    chk_seq,
                    events[-1]["body"].get("seq"),
                )
            elif matching[0]["event_hash"] != chk_hash:
                record(
                    "checkpoint_head_hash",
                    False,
                    "Chain hash at checkpoint seq does not match retained checkpoint.",
                    chk_hash,
                    matching[0]["event_hash"],
                )
            else:
                record("checkpoint_coverage", True, f"Chain matches retained checkpoint at seq {chk_seq}.", chk_hash[:12], matching[0]["event_hash"][:12])
                signed_facts.append(f"Signed checkpoint anchored at sequence {chk_seq}.")
    else:
        record("checkpoint_present", False, "No valid CHECKPOINT_V1 provided.", "CHECKPOINT_V1", type(active_checkpoint).__name__)

    # 4. Verify seller quote signature & arithmetic
    quote_block = evidence.get("quote") or {}
    quote_verified = False
    q_body: dict[str, Any] | None = None
    if quote_block.get("available"):
        q_body = quote_block.get("body")
        q_seller = quote_block.get("seller_id") or (q_body or {}).get("seller_id")
        q_sig = quote_block.get("signature_hex", "")
        q_sha_claimed = quote_block.get("quote_sha256", "")
        merchant_entry = trusted_merchants.get(q_seller)
        if not merchant_entry:
            record("quote_seller_trusted", False, f"Seller '{q_seller}' not found in trusted public registry.", "registered_seller", q_seller)
        else:
            m_pk = merchant_entry.get("pubkey_hex", "")
            q_sha_comp = sha256_hex(canonical_json_bytes(q_body)) if isinstance(q_body, dict) else ""
            q_sha_ok = q_sha_comp == q_sha_claimed
            record("quote_sha256", q_sha_ok, "Quote digest matches canonical body." if q_sha_ok else "Quote body modified.", q_sha_claimed, q_sha_comp)
            q_sig_ok = isinstance(q_body, dict) and verify_tagged_object(m_pk, "QUOTE_V1", q_body, q_sig)
            record(
                "quote_signature",
                q_sig_ok,
                f"Seller '{q_seller}' quote Ed25519 signature valid." if q_sig_ok else f"Seller '{q_seller}' quote signature invalid.",
                "valid_ed25519",
                "valid" if q_sig_ok else "invalid",
            )
            if isinstance(q_body, dict):
                base_p = q_body.get("base_fare_paise")
                fees_p = q_body.get("fees_paise")
                tot_p = q_body.get("total_paise")
                arith_ok = (
                    isinstance(base_p, int)
                    and not isinstance(base_p, bool)
                    and isinstance(fees_p, int)
                    and not isinstance(fees_p, bool)
                    and isinstance(tot_p, int)
                    and not isinstance(tot_p, bool)
                    and base_p + fees_p == tot_p
                    and tot_p > 0
                )
                record("quote_arithmetic", arith_ok, "Quote base + fees equals total.", (base_p + fees_p) if isinstance(base_p, int) and isinstance(fees_p, int) else None, tot_p)
                if q_sig_ok and q_sha_ok and arith_ok:
                    quote_verified = True
                    signed_facts.append(f"Merchant '{q_seller}' signed quote {q_body.get('quote_id')} for {format_inr_paise(tot_p, ascii_prefix=True)}.")
                    # Cross-check receipt amount matches quote total when debited
                    if rcp_body.get("status") == "PAID":
                        amt_match = rcp_body.get("debited_paise") == tot_p and rcp_body.get("actual_total_paise") == tot_p
                        record(
                            "receipt_quote_amount_binding",
                            amt_match,
                            "Receipt debited amount matches signed quote total." if amt_match else "Receipt debited amount disagrees with signed quote total.",
                            tot_p,
                            rcp_body.get("debited_paise"),
                        )
    else:
        unverifiable.append("No seller quote was included in this evidence file.")

    # 5. Verify device authorisation (PG2 payload + Ed25519 signature + eligibility at decision time)
    auth_block = evidence.get("authorisation") or {}
    if auth_block.get("available"):
        payload_ascii = auth_block.get("payload_ascii", "")
        sig_hex = auth_block.get("signature_hex", "")
        fp = auth_block.get("key_fingerprint", "")
        signer_entry = trusted_signers.get(fp)
        if not signer_entry:
            record(
                "signer_key_trusted",
                False,
                f"Authorisation key fingerprint {fp[:12]}... is NOT in the trusted public bundle (untrusted key).",
                list(trusted_signers.keys()),
                fp,
            )
        else:
            signer_pk = signer_entry.get("pubkey_hex", "")
            pk_fp_ok = False
            try:
                pk_fp_ok = fingerprint_pubkey_hex(signer_pk) == fp
            except ValueError:
                pk_fp_ok = False
            record("signer_fingerprint_match", pk_fp_ok, "Trusted signer pubkey hashes to claimed fingerprint.", fp[:12], signer_pk[:12])

            try:
                parsed = parse_pg2_payload(payload_ascii)
                record("pg2_payload_parse", True, "PG2 23-field ASCII payload grammar valid.", "PG2 23 fields", "valid")
                sig_ok = verify_signature(signer_pk, parsed.to_bytes(), sig_hex)
                record(
                    "signer_signature",
                    sig_ok,
                    f"PayGuard Key ({signer_entry.get('role')}) Ed25519 signature valid." if sig_ok else "PayGuard Key signature verification failed.",
                    "valid_ed25519",
                    "valid" if sig_ok else "invalid",
                )
                if sig_ok and pk_fp_ok:
                    signed_facts.append(
                        f"Enrolled signer ({signer_entry.get('role')}, {fp[:12]}...) signed {parsed.mode} for "
                        f"{parsed.seller}/{parsed.destination_ref}, {parsed.origin}->{parsed.destination}, "
                        f"{format_inr_paise(parsed.amount_paise, ascii_prefix=True)}, uses={parsed.uses}."
                    )

                # Historical eligibility check at decision_time (so expired permissions still verify historically!)
                decided_at = rcp_body.get("decided_at")
                if rcp_body.get("status") == "PAID":
                    if isinstance(decided_at, int) and not isinstance(decided_at, bool):
                        within_time = decided_at < parsed.expires_at
                        record("eligible_at_decision_time", within_time, "Decision timestamp was before permission expiry.", f"<{parsed.expires_at}", decided_at)
                    if quote_verified and q_body is not None:
                        seller_ok = q_body["seller_id"] == parsed.seller
                        record("binding_seller", seller_ok, "Paid seller matches signed seller.", parsed.seller, q_body["seller_id"])
                        dest_ok = q_body["destination_ref"] == parsed.destination_ref
                        record("binding_destination_ref", dest_ok, "Destination ref matches signed destination ref.", parsed.destination_ref, q_body["destination_ref"])
                        purpose_ok = q_body["product_type"] == parsed.purpose
                        record("binding_purpose", purpose_ok, "Product type matches signed purpose.", parsed.purpose, q_body["product_type"])
                        route_ok = q_body["origin"] == parsed.origin and q_body["destination"] == parsed.destination
                        record("binding_route", route_ok, "Route matches signed itinerary.", f"{parsed.origin}->{parsed.destination}", f"{q_body['origin']}->{q_body['destination']}")
                        date_ok = q_body["travel_date"] == parsed.travel_date
                        record("binding_date", date_ok, "Travel date matches signed date.", parsed.travel_date, q_body["travel_date"])
                        pax_ok = q_body["passengers"] == parsed.passengers
                        record("binding_passengers", pax_ok, "Passenger count matches signed count.", parsed.passengers, q_body["passengers"])
                        amt_ok = q_body["total_paise"] <= parsed.amount_paise
                        record("binding_amount_ceiling", amt_ok, "Quote total within signed ceiling.", f"<={parsed.amount_paise}", q_body["total_paise"])
                        if parsed.mode == "EXACT":
                            qh_ok = quote_block.get("quote_sha256") == parsed.quote_sha256
                            record("binding_exact_quote_sha256", qh_ok, "EXACT quote SHA-256 matches signed payload.", parsed.quote_sha256[:12], str(quote_block.get("quote_sha256"))[:12])
                            ea_ok = q_body["total_paise"] == parsed.amount_paise
                            record("binding_exact_amount", ea_ok, "EXACT quote total equals signed amount.", parsed.amount_paise, q_body["total_paise"])
                    if signer_entry.get("role") == "simulator":
                        unverifiable.append("Signature was produced by an isolated software simulator key, not a physical ESP32 board.")
            except ProtocolError as exc:
                record("pg2_payload_parse", False, f"Malformed PG2 payload: {exc}", "PG2 23 fields", "malformed")
    else:
        if rcp_body.get("status") == "PAID":
            record("authorisation_present", False, "PAID receipt is missing a signed device authorisation.", "available=True", False)
        else:
            unverifiable.append("No device authorisation proof applies (attempt was refused before signing or without a grant).")

    # 6. Consistency checks on server-accounted ledger facts
    ledger_block = evidence.get("ledger") or {}
    if ledger_block.get("debited"):
        deb_p = ledger_block.get("amount_paise")
        bal_b = ledger_block.get("balance_before_paise")
        bal_a = ledger_block.get("balance_after_paise")
        bal_ok = (
            isinstance(deb_p, int)
            and isinstance(bal_b, int)
            and isinstance(bal_a, int)
            and bal_b - deb_p == bal_a
            and rcp_body.get("debited_paise") == deb_p
            and rcp_body.get("ledger_ref") == ledger_block.get("ledger_ref")
        )
        record("ledger_receipt_consistency", bal_ok, "Ledger debit matches receipt amount and balance arithmetic.", deb_p, rcp_body.get("debited_paise"), category="server_accounted")
        server_accounted_facts.append(
            f"Server ledger ref {ledger_block.get('ledger_ref')} debited {format_inr_paise(deb_p or 0, ascii_prefix=True)} "
            f"(balance {format_inr_paise(bal_b or 0, ascii_prefix=True)} -> {format_inr_paise(bal_a or 0, ascii_prefix=True)})."
        )
    else:
        zero_ok = rcp_body.get("debited_paise") == 0 and ledger_block.get("amount_paise") == 0
        record("ledger_zero_debit", zero_ok, "Explicit zero debit recorded.", 0, rcp_body.get("debited_paise"), category="server_accounted")
        server_accounted_facts.append("Server ledger records explicit zero debit (INR 0.00).")

    server_accounted_facts.append(
        "Server-enforced daily IST cap, remaining balance, policy snapshot, and authoritative wall clock rely on host accounting."
    )

    return _build_report(evidence, checks, signed_facts, server_accounted_facts, unverifiable, failures)


def _build_report(
    evidence: dict[str, Any],
    checks: list[dict[str, Any]],
    signed_facts: list[str],
    server_accounted_facts: list[str],
    unverifiable: list[str],
    failures: list[dict[str, Any]],
) -> dict[str, Any]:
    rcp_body = (evidence.get("receipt") or {}).get("body") or {}
    tx_status = rcp_body.get("status", "UNKNOWN")
    record_kind = (
        "AUTHORISED_PURCHASE"
        if tx_status == "PAID"
        else ("AUTHENTIC_REFUSAL_RECORD" if tx_status in ("BLOCKED", "REJECTED", "EXPIRED", "CANCELLED") else "OTHER")
    )
    return {
        "valid": len(failures) == 0,
        "record_kind": record_kind,
        "tx_id": rcp_body.get("tx_id"),
        "status": tx_status,
        "reason_code": rcp_body.get("reason_code"),
        "debited_paise": rcp_body.get("debited_paise", 0),
        "first_failure": failures[0] if failures else None,
        "failure_count": len(failures),
        "signed_facts": signed_facts,
        "server_accounted_facts": server_accounted_facts,
        "unverifiable_or_disclosed": unverifiable,
        "checks": checks,
    }


def _load_strict_json(path: Path) -> dict[str, Any]:
    data = strict_json_loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise CanonicalError(f"Expected JSON object in {path}")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m payguard.verify",
        description="Offline verifier for PayGuard JSON evidence bundles.",
    )
    parser.add_argument("evidence", type=Path, help="Path to exported evidence.json")
    parser.add_argument("--trust", type=Path, required=True, help="Path to trusted-public.json")
    parser.add_argument("--checkpoint", type=Path, default=None, help="Optional retained checkpoint.json")
    parser.add_argument("--json", action="store_true", help="Output structured JSON report")
    args = parser.parse_args(argv)

    try:
        evidence = _load_strict_json(args.evidence)
        trust = _load_strict_json(args.trust)
        chk = _load_strict_json(args.checkpoint) if args.checkpoint else None
    except (OSError, CanonicalError) as exc:
        print(f"VERIFICATION ERROR: {exc}", file=sys.stderr)
        return 2

    report = verify_evidence(evidence, trust, chk)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        verdict = "VALID" if report["valid"] else "INVALID"
        print(f"PayGuard Offline Verification: {verdict}")
        print(f"Record kind : {report['record_kind']}")
        print(f"Transaction : {report['tx_id']} ({report['status']} / {report['reason_code']})")
        print(f"Debited     : {format_inr_paise(report['debited_paise'], ascii_prefix=True)}")
        if report["first_failure"]:
            ff = report["first_failure"]
            print(f"First fail  : [{ff['check']}] {ff['detail']}")
            print(f"  expected  : {ff['expected']}")
            print(f"  actual    : {ff['actual']}")
        print("Signed facts:")
        for line in report["signed_facts"]:
            print(f"  + {line}")
        print("Server-accounted facts:")
        for line in report["server_accounted_facts"]:
            print(f"  * {line}")
        if report["unverifiable_or_disclosed"]:
            print("Disclosed / unverifiable:")
            for line in report["unverifiable_or_disclosed"]:
                print(f"  ? {line}")
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
