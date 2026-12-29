package com.payguard.android

import com.payguard.android.crypto.EvidenceVerifier
import com.payguard.android.crypto.Pg2Protocol
import com.payguard.android.data.LocalSandboxRepository
import com.payguard.android.model.PermissionCreateRequest
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LocalSandboxRepositoryTest {
    private val json = Json { prettyPrint = false }

    @Test
    fun enforcesThreePageReviewWrongSellerBlockAndVerifiedProof() = runTest {
        val repo = LocalSandboxRepository()
        val tomorrow = Pg2Protocol.tomorrowIst().first
        repo.createPermission(
            PermissionCreateRequest(
                travelDate = tomorrow,
                amountPaise = 79_999L,
                inclusiveLimit = false,
                uses = 1,
            )
        )

        // Cannot approve before reading all 3 OLED pages
        val earlyApprove = repo.simulatorAction("approve")
        assertFalse(earlyApprove.ok)

        assertTrue(repo.simulatorAction("details").ok)
        assertTrue(repo.simulatorAction("details").ok)
        assertTrue(repo.simulatorAction("approve").ok)

        val offers = repo.searchTickets()
        val otherOffer = offers.first { it.sellerId == "other_demo" }
        val redbusOffer = offers.first { it.sellerId == "redbus_demo" }

        // Wrong seller blocked and leaves permission intact
        val blocked = repo.submitTransaction(otherOffer.quoteId, agentMode = "COMPROMISED_SIM")
        assertEquals("BLOCKED", blocked.status)
        assertEquals("SELLER_NOT_ALLOWED", blocked.reasonCode)
        assertEquals(0L, blocked.debitedPaise)
        assertEquals(1_000_000L, repo.snapshot().policy.balancePaise)

        // Approved seller succeeds once
        val paid = repo.submitTransaction(redbusOffer.quoteId, agentMode = "SCRIPTED")
        assertEquals("PAID", paid.status)
        assertEquals(75_000L, paid.debitedPaise)
        assertEquals(925_000L, repo.snapshot().policy.balancePaise)
        assertTrue(repo.snapshot().invariant.balanceInvariantOk)

        // Exported evidence passes offline Ed25519 verification & fails on +₹1 tamper
        val ev = json.encodeToString(JsonObject.serializer(), repo.exportEvidence(paid.txId))
        val trust = json.encodeToString(JsonObject.serializer(), repo.trustBundle())
        assertTrue(EvidenceVerifier.verifyJsonStrings(ev, trust).valid)
        assertFalse(EvidenceVerifier.verifyJsonStrings(ev, trust, alterAmountPlusOneRupee = true).valid)

        // Replay blocked
        val replay = repo.simulateOnTx(paid.txId, "replay")
        assertEquals("BLOCKED", replay.status)
        assertEquals("REPLAY_DETECTED", replay.reasonCode)
    }

    @Test
    fun enforcesStrictBoundaryFeeOverrunAndTwentyWayConcurrency() = runTest {
        val repo = LocalSandboxRepository()
        val tomorrow = Pg2Protocol.tomorrowIst().first
        repo.createPermission(PermissionCreateRequest(travelDate = tomorrow, amountPaise = 79_999L, inclusiveLimit = false, uses = 3))
        repo.simulatorAction("details")
        repo.simulatorAction("details")
        repo.simulatorAction("approve")

        val feeRes = repo.runScenario("fee_overrun_810")
        assertEquals("FEE_EXCEEDS_LIMIT", feeRes["reason_code"]?.jsonPrimitive?.content)

        val b800 = repo.runScenario("boundary_80000_strict")
        assertEquals("LIMIT_EXCEEDED", b800["reason_code"]?.jsonPrimitive?.content)

        val b799 = repo.runScenario("boundary_79999")
        assertEquals("PAID", b799["status"]?.jsonPrimitive?.content)

        val race = repo.runScenario("parallel_race_20")
        assertEquals(1, race["paid_count"]?.jsonPrimitive?.int)
        assertEquals(19, race["rejected_count"]?.jsonPrimitive?.int)
        assertEquals(1, race["ledger_debit_count"]?.jsonPrimitive?.int)
        assertTrue(race["balance_invariant_ok"]!!.jsonPrimitive.boolean)

        val retries = repo.runScenario("parallel_retries_20")
        assertEquals(1, retries["unique_operations"]?.jsonPrimitive?.int)
        assertEquals(1, retries["ledger_debit_count"]?.jsonPrimitive?.int)
    }

    @Test
    fun emergencyStopBlocksAndRequiresRecoveryHold() = runTest {
        val repo = LocalSandboxRepository()
        val tomorrow = Pg2Protocol.tomorrowIst().first
        repo.createPermission(PermissionCreateRequest(travelDate = tomorrow, amountPaise = 79_999L, uses = 1))
        repo.simulatorAction("details")
        repo.simulatorAction("details")
        repo.simulatorAction("approve")

        val stopped = repo.stop("Test stop")
        assertTrue(stopped.stopped)
        assertTrue(repo.snapshot().policy.stopped)
        assertEquals("REVOKED", repo.snapshot().permissions.first().status)

        val offer = repo.searchTickets().first { it.sellerId == "redbus_demo" }
        val tx = repo.submitTransaction(offer.quoteId)
        assertEquals("STOPPED", tx.reasonCode)

        val resume = repo.resume()
        assertEquals("awaiting_key_hold", resume.status)
        assertTrue(repo.snapshot().policy.stopped) // still stopped until physical hold!

        val hold = repo.simulatorAction("recover_hold")
        assertTrue(hold.ok)
        assertFalse(repo.snapshot().policy.stopped)
    }
}
