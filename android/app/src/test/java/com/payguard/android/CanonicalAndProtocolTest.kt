package com.payguard.android

import com.payguard.android.crypto.CanonicalJson
import com.payguard.android.crypto.Pg2Protocol
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class CanonicalAndProtocolTest {

    @Test
    fun canonicalJsonSortsKeysAndRejectsDuplicatesAndFloats() {
        val parsed = CanonicalJson.parseStrict("""{"z": 1, "a": {"d": true, "b": "hi\n"}}""")
        assertEquals("""{"a":{"b":"hi\n","d":true},"z":1}""", CanonicalJson.encode(parsed))

        assertThrows(CanonicalJson.CanonicalException::class.java) {
            CanonicalJson.parseStrict("""{"a": 1, "a": 2}""")
        }
        assertThrows(CanonicalJson.CanonicalException::class.java) {
            CanonicalJson.parseStrict("""{"amount": 750.0}""")
        }
        assertThrows(CanonicalJson.CanonicalException::class.java) {
            CanonicalJson.parseStrict("""{"x": 1e5}""")
        }
    }

    @Test
    fun inrFormattingAndParsingMatchesIndianGrouping() {
        assertEquals(79_999L, CanonicalJson.parseInrToPaise("₹799.99"))
        assertEquals(80_000L, CanonicalJson.parseInrToPaise("INR 800"))
        assertEquals(150_000L, CanonicalJson.parseInrToPaise("1,500.00"))
        assertEquals("₹10,000", CanonicalJson.formatInrPaise(1_000_000L, trimZeroPaise = true))
        assertEquals("₹1,23,456.78", CanonicalJson.formatInrPaise(12_345_678L))
        assertEquals("INR 799.99", CanonicalJson.formatAsciiInrPaise(79_999L))
        assertThrows(IllegalArgumentException::class.java) {
            CanonicalJson.parseInrToPaise("10.999")
        }
        assertThrows(IllegalArgumentException::class.java) {
            CanonicalJson.parseInrToPaise("-5")
        }
    }

    @Test
    fun pg2PayloadValidatesRealSampleAndRendersThreeOledPages() {
        val sampleAscii =
            "PG2|LIMIT|demo|74ecb3d42ddb21d98e562f571cc7ba133bb68d53bc3122f815946464eff2c4ce|owner01|agent01|" +
                "40f6d6a66b0616322225ef6b3fe2d479|6e48596d333c48534c1217940659dd0a|1|BUS|redbus_demo|abc_v1|" +
                "CHE|BLR|20261230|1|INR|79999|1|-|1798537808|1798537868|1798538108"
        val payload = Pg2Protocol.parsePayload(sampleAscii)
        assertEquals("LIMIT", payload.mode)
        assertEquals(79_999L, payload.amountPaise)
        assertEquals(sampleAscii, payload.toAscii())

        val pages = Pg2Protocol.renderOledPages(payload, inclusiveLimit = false)
        assertEquals(3, pages.size)
        assertTrue(pages[0][0].startsWith("LIMIT  1/3"))
        assertEquals("<= INR 799.99", pages[0][1])
        assertEquals("TO: redbus_demo", pages[0][2])
        assertTrue(pages[2][2].startsWith("DEST: abc_v1"))

        assertFalse(Pg2Protocol.isValidYyyyMmDd("20260230"))
        assertTrue(Pg2Protocol.isValidYyyyMmDd("20261230"))

        assertThrows(Pg2Protocol.ProtocolException::class.java) {
            Pg2Protocol.parsePayload(sampleAscii.replace("|-|", "|deadbeef|"))
        }
    }
}
