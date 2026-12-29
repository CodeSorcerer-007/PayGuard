package com.payguard.android

import com.payguard.android.data.PayGuardApiException
import com.payguard.android.data.RemotePayGuardRepository
import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class RemotePayGuardApiTest {
    private lateinit var server: MockWebServer

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    @Test
    fun sendsBearerAuthAndIdempotencyKeyAndParsesErrors() = runTest {
        server.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setBody("""{"role":"owner","caller_id":"owner01","owner_id":"owner01"}""")
        )
        server.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setBody(
                    """
                    {
                      "tx_id":"tx_1",
                      "status":"PAID",
                      "reason_code":"APPROVED",
                      "explanation":"Paid",
                      "debited_paise":75000
                    }
                    """.trimIndent()
                )
        )
        server.enqueue(
            MockResponse()
                .setResponseCode(409)
                .setBody("""{"reason_code":"STOPPED","detail":"Emergency Stop active."}""")
        )

        val repo = RemotePayGuardRepository(server.url("/").toString(), "pg_own_testtoken123")
        val me = repo.me()
        assertEquals("owner", me.role)
        val req1 = server.takeRequest()
        assertEquals("Bearer pg_own_testtoken123", req1.getHeader("Authorization"))
        assertEquals("/api/auth/me", req1.path)

        val tx = repo.submitTransaction(quoteId = "qt_abc", idempotencyKey = "idem-xyz-1")
        assertEquals("PAID", tx.status)
        val req2 = server.takeRequest()
        assertEquals("POST", req2.method)
        assertEquals("idem-xyz-1", req2.getHeader("Idempotency-Key"))
        assertEquals("Bearer pg_own_testtoken123", req2.getHeader("Authorization"))

        var caught: PayGuardApiException? = null
        try {
            repo.stop()
        } catch (e: PayGuardApiException) {
            caught = e
        }
        assertTrue(caught != null)
        assertEquals(409, caught?.statusCode)
        assertEquals("STOPPED", caught?.reasonCode)
        assertEquals("Emergency Stop active.", caught?.message)
    }
}
