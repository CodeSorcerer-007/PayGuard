package com.payguard.android

import com.payguard.android.crypto.CanonicalJson
import com.payguard.android.crypto.EvidenceVerifier
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Cross-platform cryptographic vector test verifying real Python-generated PayGuard artifacts
 * (samples/evidence.json, samples/trusted-public.json, samples/checkpoint.json) entirely offline.
 */
class EvidenceVerifierTest {
    private fun loadSample(name: String): String =
        javaClass.classLoader!!.getResourceAsStream("samples/$name")!!
            .bufferedReader(Charsets.UTF_8)
            .use { it.readText() }

    @Test
    fun verifiesPythonGeneratedEvidenceBundleOffline() {
        val evidence = loadSample("evidence.json")
        val trust = loadSample("trusted-public.json")
        val checkpoint = loadSample("checkpoint.json")

        val report = EvidenceVerifier.verifyJsonStrings(evidence, trust, checkpoint)
        assertTrue("Expected valid report, firstFailure=${report.firstFailure}", report.valid)
        assertEquals("AUTHORISED_PURCHASE", report.recordKind)
        assertEquals("PAID", report.status)
        assertEquals(75_000L, report.debitedPaise)
        assertEquals(0, report.failureCount)
        assertTrue(report.checks.size >= 15)
        assertTrue(report.signedFacts.any { it.contains("redbus_demo") })
    }

    @Test
    fun detectsPlusOneRupeeTampering() {
        val evidence = loadSample("evidence.json")
        val trust = loadSample("trusted-public.json")
        val checkpoint = loadSample("checkpoint.json")

        val report = EvidenceVerifier.verifyJsonStrings(
            evidenceJson = evidence,
            trustJson = trust,
            checkpointJson = checkpoint,
            alterAmountPlusOneRupee = true,
        )
        assertFalse(report.valid)
        assertNotNull(report.firstFailure)
        assertTrue(report.failureCount >= 1)
    }

    @Test
    fun rejectsUntrustedServerKey() {
        val evidence = loadSample("evidence.json")
        val trust = loadSample("trusted-public.json")
            .replace(
                "b7ee732a6347cd8c5af50fe317484b21657c6e24ac084ad48dac9de4c3a6e923",
                "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            )
        val report = EvidenceVerifier.verifyJsonStrings(evidence, trust)
        assertFalse(report.valid)
        assertEquals("receipt_key_trusted", report.firstFailure?.check)
    }

    @Test
    fun rejectsBrokenEventChainLink() {
        val raw = CanonicalJson.parseStrict(loadSample("evidence.json")).asObjOrNull()!!.toMutableMap()
        val events = raw["events"]!!.asArrOrNull()!!.toMutableList()
        val second = events[1].asObjOrNull()!!.toMutableMap()
        val body = second["body"]!!.asObjOrNull()!!.toMutableMap()
        body["prev_hash"] = CanonicalJson.Value.Str("f".repeat(64))
        second["body"] = CanonicalJson.Value.Obj(body)
        events[1] = CanonicalJson.Value.Obj(second)
        raw["events"] = CanonicalJson.Value.Arr(events)

        val trust = CanonicalJson.parseStrict(loadSample("trusted-public.json"))
        val report = EvidenceVerifier.verify(CanonicalJson.Value.Obj(raw), trust, null)
        assertFalse(report.valid)
        assertEquals("event_chain_link", report.firstFailure?.check)
    }
}
