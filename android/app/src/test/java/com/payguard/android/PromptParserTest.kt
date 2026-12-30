package com.payguard.android

import com.payguard.android.model.PromptParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PromptParserTest {

    @Test
    fun parsesDynamicUnderAndUpToAmountsAndReplacesRulePreservingValue() {
        val under200 = PromptParser.parse("Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹200.")
        assertEquals(20_000L, under200.basePaise)
        assertEquals(19_999L, under200.limitPaise)
        assertFalse(under200.inclusive)
        assertTrue(under200.hasExplicitRule)

        val upTo1500 = PromptParser.parse("Book one bus ticket for up to ₹1,500.")
        assertEquals(150_000L, upTo1500.basePaise)
        assertEquals(150_000L, upTo1500.limitPaise)
        assertTrue(upTo1500.inclusive)

        assertEquals(
            "Book one bus ticket for up to ₹200.",
            PromptParser.replaceRule("Book one bus ticket for under ₹200.", nextInclusive = true, basePaise = 20_000L),
        )
        assertEquals(
            "Book one bus ticket for under ₹1,500.",
            PromptParser.replaceRule("Book one bus ticket for up to ₹1,500.", nextInclusive = false, basePaise = 150_000L),
        )
    }
}
