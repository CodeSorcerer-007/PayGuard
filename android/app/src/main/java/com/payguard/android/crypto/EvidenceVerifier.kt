package com.payguard.android.crypto

import com.payguard.android.model.VerifyCheck
import com.payguard.android.model.VerifyFailure
import com.payguard.android.model.VerifyReport
import java.math.BigInteger
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * Pure Kotlin offline verifier for PAYGUARD_EVIDENCE_V1 bundles.
 * Mirrors payguard/verify.py so verification works on Android 100% offline with zero server calls.
 */
object EvidenceVerifier {
    private const val GENESIS_HASH = "0000000000000000000000000000000000000000000000000000000000000000"

    fun verifyJsonStrings(
        evidenceJson: String,
        trustJson: String,
        checkpointJson: String? = null,
        alterAmountPlusOneRupee: Boolean = false,
    ): VerifyReport {
        val rawEvidence = CanonicalJson.parseStrict(evidenceJson)
        val evidence = if (alterAmountPlusOneRupee) tamperPlusOneRupee(rawEvidence) else rawEvidence
        val trust = CanonicalJson.parseStrict(trustJson)
        val checkpoint = checkpointJson?.takeIf { it.isNotBlank() }?.let { CanonicalJson.parseStrict(it) }
        return verify(evidence, trust, checkpoint)
    }

    fun tamperPlusOneRupee(evidence: CanonicalJson.Value): CanonicalJson.Value {
        val root = evidence.asObjOrNull()?.toMutableMap() ?: return evidence
        val hundred = BigInteger.valueOf(100L)

        (root["receipt"]?.asObjOrNull())?.let { rcp ->
            val rcpMut = rcp.toMutableMap()
            (rcpMut["body"]?.asObjOrNull())?.let { body ->
                val bMut = body.toMutableMap()
                (bMut["actual_total_paise"] as? CanonicalJson.Value.IntVal)?.let {
                    bMut["actual_total_paise"] = CanonicalJson.Value.IntVal(it.value.add(hundred))
                }
                (bMut["debited_paise"] as? CanonicalJson.Value.IntVal)?.let {
                    if (it.value > BigInteger.ZERO) {
                        bMut["debited_paise"] = CanonicalJson.Value.IntVal(it.value.add(hundred))
                    }
                }
                rcpMut["body"] = CanonicalJson.Value.Obj(bMut)
            }
            root["receipt"] = CanonicalJson.Value.Obj(rcpMut)
        }

        (root["quote"]?.asObjOrNull())?.let { q ->
            val qMut = q.toMutableMap()
            (qMut["body"]?.asObjOrNull())?.let { body ->
                val bMut = body.toMutableMap()
                (bMut["total_paise"] as? CanonicalJson.Value.IntVal)?.let {
                    bMut["total_paise"] = CanonicalJson.Value.IntVal(it.value.add(hundred))
                }
                qMut["body"] = CanonicalJson.Value.Obj(bMut)
            }
            root["quote"] = CanonicalJson.Value.Obj(qMut)
        }
        return CanonicalJson.Value.Obj(root)
    }

    fun verify(
        evidenceVal: CanonicalJson.Value,
        trustVal: CanonicalJson.Value,
        checkpointVal: CanonicalJson.Value? = null,
    ): VerifyReport {
        val checks = ArrayList<VerifyCheck>()
        val signedFacts = ArrayList<String>()
        val serverAccountedFacts = ArrayList<String>()
        val unverifiable = ArrayList<String>()
        val failures = ArrayList<VerifyFailure>()

        fun record(
            name: String,
            ok: Boolean,
            detail: String,
            expected: String? = null,
            actual: String? = null,
            category: String = "crypto",
        ) {
            val status = if (ok) "PASS" else "FAIL"
            checks.add(VerifyCheck(name, status, detail, expected, actual, category))
            if (!ok) {
                failures.add(VerifyFailure(name, status, detail, expected, actual))
            }
        }

        val evidence = evidenceVal.asObjOrNull()
        val trust = trustVal.asObjOrNull()
        if (evidence == null || evidence["format"]?.asStrOrNull() != "PAYGUARD_EVIDENCE_V1") {
            record("format", false, "Unsupported evidence format.", "PAYGUARD_EVIDENCE_V1", evidence?.get("format")?.asStrOrNull())
            return buildReport(evidence, checks, signedFacts, serverAccountedFacts, unverifiable, failures)
        }
        if (trust == null || trust["format"]?.asStrOrNull() != "PAYGUARD_TRUST_V1") {
            record("trust_format", false, "Unsupported trust bundle format.", "PAYGUARD_TRUST_V1", trust?.get("format")?.asStrOrNull())
            return buildReport(evidence, checks, signedFacts, serverAccountedFacts, unverifiable, failures)
        }

        val trustedServerKey = trust["server_receipt_key"]?.asObjOrNull()?.get("pubkey_hex")?.asStrOrNull()
        val trustedSigners = trust["signers"]?.asObjOrNull() ?: emptyMap()
        val trustedMerchants = trust["merchants"]?.asObjOrNull() ?: emptyMap()

        if (trustedServerKey.isNullOrEmpty()) {
            record("trusted_server_key", false, "Trust bundle missing server_receipt_key.pubkey_hex.", "64hex", null)
            return buildReport(evidence, checks, signedFacts, serverAccountedFacts, unverifiable, failures)
        }

        // 1. Receipt key trust, SHA-256, and Ed25519 signature
        val rcp = evidence["receipt"]?.asObjOrNull() ?: emptyMap()
        val rcpBodyVal = rcp["body"]
        val rcpBody = rcpBodyVal?.asObjOrNull()
        val rcpSig = rcp["signature_hex"]?.asStrOrNull().orEmpty()
        val rcpShaClaimed = rcp["receipt_sha256"]?.asStrOrNull().orEmpty()
        val embeddedSrvPk = rcp["server_receipt_pubkey"]?.asStrOrNull()

        if (rcpBody == null) {
            record("receipt_body", false, "Receipt body missing or invalid.", "object", "missing")
            return buildReport(evidence, checks, signedFacts, serverAccountedFacts, unverifiable, failures)
        }

        if (!embeddedSrvPk.isNullOrEmpty() && embeddedSrvPk != trustedServerKey) {
            record(
                "receipt_key_trusted",
                false,
                "Evidence embedded a server receipt key that does not match the trusted public bundle.",
                trustedServerKey,
                embeddedSrvPk,
            )
        } else {
            record(
                "receipt_key_trusted",
                true,
                "Receipt key matches trusted bundle.",
                trustedServerKey.take(12),
                (embeddedSrvPk ?: trustedServerKey).take(12),
            )
        }

        val computedRcpSha = CanonicalJson.sha256Hex(CanonicalJson.encodeBytes(rcpBodyVal))
        val rcpShaOk = computedRcpSha == rcpShaClaimed
        record(
            "receipt_sha256",
            rcpShaOk,
            if (rcpShaOk) "Receipt SHA-256 matches canonical body." else "Receipt body was modified after sealing.",
            rcpShaClaimed,
            computedRcpSha,
        )

        val rcpSigOk = Ed25519Crypto.verifyTaggedObject(trustedServerKey, "RECEIPT_V1", rcpBodyVal, rcpSig)
        record(
            "receipt_signature",
            rcpSigOk,
            if (rcpSigOk) "Server receipt Ed25519 signature valid." else "Server receipt signature verification failed (body tampered or wrong key).",
            "valid_ed25519",
            if (rcpSigOk) "valid" else "invalid",
        )
        if (rcpSigOk && rcpShaOk) {
            signedFacts.add("Server receipt signature over outcome, decision trace, timestamps, and event hash.")
        }

        // 2. Hash chain integrity
        val events = evidence["events"]?.asArrOrNull()
        val targetSeq = rcpBody["event_seq"]?.asLongOrNull()
        val targetEventHash = rcpBody["event_hash"]?.asStrOrNull()
        var foundTargetEvent: Map<String, CanonicalJson.Value>? = null
        var chainOk = true
        var prevHash = GENESIS_HASH
        var expectedSeq = 1L

        if (events.isNullOrEmpty()) {
            record("event_chain_present", false, "Event chain is empty or missing.", ">=1 event", "0")
            chainOk = false
        } else {
            for ((idx, entryVal) in events.withIndex()) {
                val entry = entryVal.asObjOrNull()
                val bodyVal = entry?.get("body")
                val body = bodyVal?.asObjOrNull()
                val claimedHash = entry?.get("event_hash")?.asStrOrNull()
                if (body == null || claimedHash == null) {
                    record("event_${idx}_structure", false, "Malformed event entry at index $idx.", "dict(body,event_hash)", "malformed")
                    chainOk = false
                    break
                }
                val seq = body["seq"]?.asLongOrNull()
                if (seq != expectedSeq) {
                    record("event_chain_order", false, "Missing or out-of-order event sequence (interior deletion or gap detected).", expectedSeq.toString(), seq?.toString())
                    chainOk = false
                    break
                }
                if (body["prev_hash"]?.asStrOrNull() != prevHash) {
                    record("event_chain_link", false, "Broken prev_hash link at event seq $seq.", prevHash, body["prev_hash"]?.asStrOrNull())
                    chainOk = false
                    break
                }
                val computedEvHash = try {
                    CanonicalJson.sha256Hex(CanonicalJson.encodeBytes(bodyVal))
                } catch (e: CanonicalJson.CanonicalException) {
                    record("event_canonical", false, "Canonical JSON failure at seq $seq: ${e.message}")
                    chainOk = false
                    break
                }
                if (computedEvHash != claimedHash) {
                    record("event_hash", false, "Event seq $seq body does not match its recorded event_hash.", claimedHash, computedEvHash)
                    chainOk = false
                    break
                }
                if (seq == targetSeq) foundTargetEvent = entry
                prevHash = computedEvHash
                expectedSeq++
            }
            if (chainOk) {
                record("event_chain_integrity", true, "All ${events.size} ordered events form an unbroken SHA-256 chain from genesis.", events.size.toString(), events.size.toString())
            }
        }

        if (foundTargetEvent != null) {
            val evHash = foundTargetEvent["event_hash"]?.asStrOrNull()
            val evMatch = evHash == targetEventHash
            record(
                "receipt_event_binding",
                evMatch,
                if (evMatch) "Receipt event_hash matches chain event." else "Receipt event_hash does not match chain event.",
                evHash,
                targetEventHash,
            )
        } else {
            record("receipt_event_binding", false, "Target event seq $targetSeq not found in exported chain.", targetSeq?.toString(), null)
        }

        // 3. Checkpoint verification
        val activeChk = (checkpointVal ?: evidence["checkpoint"])?.asObjOrNull()
        if (checkpointVal == null) {
            unverifiable.add("No independent external checkpoint file was supplied; a locally rewritten or truncated chain may escape detection.")
        }
        if (activeChk != null && activeChk["type"]?.asStrOrNull() == "CHECKPOINT_V1") {
            val chkBodyVal = activeChk["body"] ?: CanonicalJson.Value.Null
            val chkBody = chkBodyVal.asObjOrNull() ?: emptyMap()
            val chkSig = activeChk["signature_hex"]?.asStrOrNull().orEmpty()
            val chkSigOk = Ed25519Crypto.verifyTaggedObject(trustedServerKey, "CHECKPOINT_V1", chkBodyVal, chkSig)
            record(
                "checkpoint_signature",
                chkSigOk,
                if (chkSigOk) "Checkpoint Ed25519 signature valid." else "Checkpoint signature invalid.",
                "valid_ed25519",
                if (chkSigOk) "valid" else "invalid",
            )
            if (chkSigOk && !events.isNullOrEmpty() && chainOk) {
                val chkSeq = chkBody["head_seq"]?.asLongOrNull()
                val chkHash = chkBody["head_hash"]?.asStrOrNull()
                val matching = events.mapNotNull { it.asObjOrNull() }.firstOrNull {
                    it["body"]?.asObjOrNull()?.get("seq")?.asLongOrNull() == chkSeq
                }
                when {
                    matching == null -> record(
                        "checkpoint_coverage",
                        false,
                        "Exported chain is truncated or missing the retained checkpoint head event.",
                        chkSeq?.toString(),
                        events.lastOrNull()?.asObjOrNull()?.get("body")?.asObjOrNull()?.get("seq")?.asLongOrNull()?.toString(),
                    )
                    matching["event_hash"]?.asStrOrNull() != chkHash -> record(
                        "checkpoint_head_hash",
                        false,
                        "Chain hash at checkpoint seq does not match retained checkpoint.",
                        chkHash,
                        matching["event_hash"]?.asStrOrNull(),
                    )
                    else -> {
                        record("checkpoint_coverage", true, "Chain matches retained checkpoint at seq $chkSeq.", chkHash?.take(12), matching["event_hash"]?.asStrOrNull()?.take(12))
                        signedFacts.add("Signed checkpoint anchored at sequence $chkSeq.")
                    }
                }
            }
        } else {
            record("checkpoint_present", false, "No valid CHECKPOINT_V1 provided.", "CHECKPOINT_V1", "missing")
        }

        // 4. Seller quote verification
        val quoteBlock = evidence["quote"]?.asObjOrNull() ?: emptyMap()
        var quoteVerified = false
        var qBody: Map<String, CanonicalJson.Value>? = null
        if (quoteBlock["available"]?.asBoolOrNull() == true) {
            val qBodyVal = quoteBlock["body"]
            qBody = qBodyVal?.asObjOrNull()
            val qSeller = quoteBlock["seller_id"]?.asStrOrNull() ?: qBody?.get("seller_id")?.asStrOrNull()
            val qSig = quoteBlock["signature_hex"]?.asStrOrNull().orEmpty()
            val qShaClaimed = quoteBlock["quote_sha256"]?.asStrOrNull().orEmpty()
            val merchantEntry = qSeller?.let { trustedMerchants[it]?.asObjOrNull() }
            if (merchantEntry == null) {
                record("quote_seller_trusted", false, "Seller '$qSeller' not found in trusted public registry.", "registered_seller", qSeller)
            } else {
                val mPk = merchantEntry["pubkey_hex"]?.asStrOrNull().orEmpty()
                val qShaComp = if (qBodyVal != null && qBody != null) CanonicalJson.sha256Hex(CanonicalJson.encodeBytes(qBodyVal)) else ""
                val qShaOk = qShaComp == qShaClaimed
                record("quote_sha256", qShaOk, if (qShaOk) "Quote digest matches canonical body." else "Quote body modified.", qShaClaimed, qShaComp)
                val qSigOk = qBodyVal != null && qBody != null && Ed25519Crypto.verifyTaggedObject(mPk, "QUOTE_V1", qBodyVal, qSig)
                record(
                    "quote_signature",
                    qSigOk,
                    if (qSigOk) "Seller '$qSeller' quote Ed25519 signature valid." else "Seller '$qSeller' quote signature invalid.",
                    "valid_ed25519",
                    if (qSigOk) "valid" else "invalid",
                )
                if (qBody != null) {
                    val baseP = qBody["base_fare_paise"]?.asLongOrNull()
                    val feesP = qBody["fees_paise"]?.asLongOrNull()
                    val totP = qBody["total_paise"]?.asLongOrNull()
                    val arithOk = baseP != null && feesP != null && totP != null && baseP + feesP == totP && totP > 0L
                    record("quote_arithmetic", arithOk, "Quote base + fees equals total.", if (baseP != null && feesP != null) (baseP + feesP).toString() else null, totP?.toString())
                    if (qSigOk && qShaOk && arithOk) {
                        quoteVerified = true
                        signedFacts.add("Merchant '$qSeller' signed quote ${qBody["quote_id"]?.asStrOrNull()} for ${CanonicalJson.formatAsciiInrPaise(totP)}.")
                        if (rcpBody["status"]?.asStrOrNull() == "PAID") {
                            val amtMatch = rcpBody["debited_paise"]?.asLongOrNull() == totP && rcpBody["actual_total_paise"]?.asLongOrNull() == totP
                            record(
                                "receipt_quote_amount_binding",
                                amtMatch,
                                if (amtMatch) "Receipt debited amount matches signed quote total." else "Receipt debited amount disagrees with signed quote total.",
                                totP.toString(),
                                rcpBody["debited_paise"]?.asLongOrNull()?.toString(),
                            )
                        }
                    }
                }
            }
        } else {
            unverifiable.add("No seller quote was included in this evidence file.")
        }

        // 5. Device authorisation (PG2 23-field payload + signature + binding)
        val authBlock = evidence["authorisation"]?.asObjOrNull() ?: emptyMap()
        if (authBlock["available"]?.asBoolOrNull() == true) {
            val payloadAscii = authBlock["payload_ascii"]?.asStrOrNull().orEmpty()
            val sigHex = authBlock["signature_hex"]?.asStrOrNull().orEmpty()
            val fp = authBlock["key_fingerprint"]?.asStrOrNull().orEmpty()
            val signerEntry = trustedSigners[fp]?.asObjOrNull()
            if (signerEntry == null) {
                record(
                    "signer_key_trusted",
                    false,
                    "Authorisation key fingerprint ${fp.take(12)}... is NOT in the trusted public bundle (untrusted key).",
                    trustedSigners.keys.joinToString(","),
                    fp,
                )
            } else {
                val signerPk = signerEntry["pubkey_hex"]?.asStrOrNull().orEmpty()
                val pkFpOk = try {
                    Ed25519Crypto.fingerprintPubkeyHex(signerPk) == fp
                } catch (_: Exception) {
                    false
                }
                record("signer_fingerprint_match", pkFpOk, "Trusted signer pubkey hashes to claimed fingerprint.", fp.take(12), signerPk.take(12))

                try {
                    val parsed = Pg2Protocol.parsePayload(payloadAscii)
                    record("pg2_payload_parse", true, "PG2 23-field ASCII payload grammar valid.", "PG2 23 fields", "valid")
                    val sigOk = Ed25519Crypto.verifySignature(signerPk, parsed.toBytes(), sigHex)
                    val role = signerEntry["role"]?.asStrOrNull().orEmpty()
                    record(
                        "signer_signature",
                        sigOk,
                        if (sigOk) "PayGuard Key ($role) Ed25519 signature valid." else "PayGuard Key signature verification failed.",
                        "valid_ed25519",
                        if (sigOk) "valid" else "invalid",
                    )
                    if (sigOk && pkFpOk) {
                        signedFacts.add(
                            "Enrolled signer ($role, ${fp.take(12)}...) signed ${parsed.mode} for " +
                                "${parsed.seller}/${parsed.destinationRef}, ${parsed.origin}->${parsed.destination}, " +
                                "${CanonicalJson.formatAsciiInrPaise(parsed.amountPaise)}, uses=${parsed.uses}."
                        )
                    }
                    if (rcpBody["status"]?.asStrOrNull() == "PAID") {
                        val decidedAt = rcpBody["decided_at"]?.asLongOrNull()
                        if (decidedAt != null) {
                            record(
                                "eligible_at_decision_time",
                                decidedAt < parsed.expiresAt,
                                "Decision timestamp was before permission expiry.",
                                "<${parsed.expiresAt}",
                                decidedAt.toString(),
                            )
                        }
                        if (quoteVerified && qBody != null) {
                            record("binding_seller", qBody["seller_id"]?.asStrOrNull() == parsed.seller, "Paid seller matches signed seller.", parsed.seller, qBody["seller_id"]?.asStrOrNull())
                            record("binding_destination_ref", qBody["destination_ref"]?.asStrOrNull() == parsed.destinationRef, "Destination ref matches signed destination ref.", parsed.destinationRef, qBody["destination_ref"]?.asStrOrNull())
                            record("binding_purpose", qBody["product_type"]?.asStrOrNull() == parsed.purpose, "Product type matches signed purpose.", parsed.purpose, qBody["product_type"]?.asStrOrNull())
                            val qRoute = "${qBody["origin"]?.asStrOrNull()}->${qBody["destination"]?.asStrOrNull()}"
                            val pRoute = "${parsed.origin}->${parsed.destination}"
                            record("binding_route", qRoute == pRoute, "Route matches signed itinerary.", pRoute, qRoute)
                            record("binding_date", qBody["travel_date"]?.asStrOrNull() == parsed.travelDate, "Travel date matches signed date.", parsed.travelDate, qBody["travel_date"]?.asStrOrNull())
                            record("binding_passengers", qBody["passengers"]?.asLongOrNull()?.toInt() == parsed.passengers, "Passenger count matches signed count.", parsed.passengers.toString(), qBody["passengers"]?.asLongOrNull()?.toString())
                            val qTotal = qBody["total_paise"]?.asLongOrNull() ?: Long.MAX_VALUE
                            record("binding_amount_ceiling", qTotal <= parsed.amountPaise, "Quote total within signed ceiling.", "<=${parsed.amountPaise}", qTotal.toString())
                            if (parsed.mode == "EXACT") {
                                val qHash = quoteBlock["quote_sha256"]?.asStrOrNull()
                                record("binding_exact_quote_sha256", qHash == parsed.quoteSha256, "EXACT quote SHA-256 matches signed payload.", parsed.quoteSha256.take(12), qHash?.take(12))
                                record("binding_exact_amount", qTotal == parsed.amountPaise, "EXACT quote total equals signed amount.", parsed.amountPaise.toString(), qTotal.toString())
                            }
                        }
                        if (role == "simulator") {
                            unverifiable.add("Signature was produced by an isolated software simulator key, not a physical ESP32 board.")
                        }
                    }
                } catch (e: Pg2Protocol.ProtocolException) {
                    record("pg2_payload_parse", false, "Malformed PG2 payload: ${e.message}", "PG2 23 fields", "malformed")
                }
            }
        } else {
            if (rcpBody["status"]?.asStrOrNull() == "PAID") {
                record("authorisation_present", false, "PAID receipt is missing a signed device authorisation.", "available=true", "false")
            } else {
                unverifiable.add("No device authorisation proof applies (attempt was refused before signing or without a grant).")
            }
        }

        // 6. Ledger consistency
        val ledgerBlock = evidence["ledger"]?.asObjOrNull() ?: emptyMap()
        if (ledgerBlock["debited"]?.asBoolOrNull() == true) {
            val debP = ledgerBlock["amount_paise"]?.asLongOrNull()
            val balB = ledgerBlock["balance_before_paise"]?.asLongOrNull()
            val balA = ledgerBlock["balance_after_paise"]?.asLongOrNull()
            val balOk = debP != null && balB != null && balA != null &&
                balB - debP == balA &&
                rcpBody["debited_paise"]?.asLongOrNull() == debP &&
                rcpBody["ledger_ref"]?.asStrOrNull() == ledgerBlock["ledger_ref"]?.asStrOrNull()
            record(
                "ledger_receipt_consistency",
                balOk,
                "Ledger debit matches receipt amount and balance arithmetic.",
                debP?.toString(),
                rcpBody["debited_paise"]?.asLongOrNull()?.toString(),
                category = "server_accounted",
            )
            serverAccountedFacts.add(
                "Server ledger ref ${ledgerBlock["ledger_ref"]?.asStrOrNull()} debited ${CanonicalJson.formatAsciiInrPaise(debP ?: 0L)} " +
                    "(balance ${CanonicalJson.formatAsciiInrPaise(balB ?: 0L)} -> ${CanonicalJson.formatAsciiInrPaise(balA ?: 0L)})."
            )
        } else {
            val zeroOk = rcpBody["debited_paise"]?.asLongOrNull() == 0L && ledgerBlock["amount_paise"]?.asLongOrNull() == 0L
            record("ledger_zero_debit", zeroOk, "Explicit zero debit recorded.", "0", rcpBody["debited_paise"]?.asLongOrNull()?.toString(), category = "server_accounted")
            serverAccountedFacts.add("Server ledger records explicit zero debit (INR 0.00).")
        }
        serverAccountedFacts.add("Server-enforced daily IST cap, remaining balance, policy snapshot, and authoritative wall clock rely on host accounting.")

        return buildReport(evidence, checks, signedFacts, serverAccountedFacts, unverifiable, failures)
    }

    private fun buildReport(
        evidence: Map<String, CanonicalJson.Value>?,
        checks: List<VerifyCheck>,
        signedFacts: List<String>,
        serverAccountedFacts: List<String>,
        unverifiable: List<String>,
        failures: List<VerifyFailure>,
    ): VerifyReport {
        val rcpBody = evidence?.get("receipt")?.asObjOrNull()?.get("body")?.asObjOrNull()
        val txStatus = rcpBody?.get("status")?.asStrOrNull() ?: "UNKNOWN"
        val recordKind = when (txStatus) {
            "PAID" -> "AUTHORISED_PURCHASE"
            "BLOCKED", "REJECTED", "EXPIRED", "CANCELLED" -> "AUTHENTIC_REFUSAL_RECORD"
            else -> "OTHER"
        }
        return VerifyReport(
            valid = failures.isEmpty(),
            recordKind = recordKind,
            txId = rcpBody?.get("tx_id")?.asStrOrNull(),
            status = txStatus,
            reasonCode = rcpBody?.get("reason_code")?.asStrOrNull(),
            debitedPaise = rcpBody?.get("debited_paise")?.asLongOrNull() ?: 0L,
            firstFailure = failures.firstOrNull(),
            failureCount = failures.size,
            signedFacts = signedFacts,
            serverAccountedFacts = serverAccountedFacts,
            unverifiableOrDisclosed = unverifiable,
            checks = checks,
        )
    }

    /** Convenience helper to serialize a JsonObject back after canonical tampering. */
    fun alterJsonObjectPlusOneRupee(evidence: JsonObject): JsonObject {
        val raw = CanonicalJson.fromJsonElement(evidence)
        val tampered = tamperPlusOneRupee(raw)
        return CanonicalJson.toJsonElement(tampered) as? JsonObject ?: buildJsonObject { put("error", JsonPrimitive("tamper_failed")) }
    }
}
