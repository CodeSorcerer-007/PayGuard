package com.payguard.android.model

import com.payguard.android.crypto.CanonicalJson

data class ParsedPrompt(
    val basePaise: Long,
    val inclusive: Boolean,
    val limitPaise: Long,
    val hasAmount: Boolean,
    val hasExplicitRule: Boolean,
)

object PromptParser {
    private val strictAmtRe = Regex(
        """\b(?:under|below|less\s+than)\s*(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)""",
        RegexOption.IGNORE_CASE,
    )
    private val inclAmtRe = Regex(
        """\b(?:up\s+to|upto|at\s+most|max(?:imum)?|within|<=)\s*(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)""",
        RegexOption.IGNORE_CASE,
    )
    private val plainCurRe = Regex(
        """(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)""",
        RegexOption.IGNORE_CASE,
    )
    private val plainNumRe = Regex("""\b(\d{2,6}(?:\.\d{1,2})?)\b""")

    private val strictClauseRe = Regex(
        """\b(?:under|below|less\s+than)\s*(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?""",
        RegexOption.IGNORE_CASE,
    )
    private val inclClauseRe = Regex(
        """\b(?:up\s+to|upto|at\s+most|max(?:imum)?|within|<=)\s*(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?""",
        RegexOption.IGNORE_CASE,
    )
    private val plainCurClauseRe = Regex(
        """(?:₹|rs\.?|inr)\s*[\d,]+(?:\.\d{1,2})?""",
        RegexOption.IGNORE_CASE,
    )

    private fun toPaise(raw: String): Long? {
        val cleaned = raw.replace(",", "").trim()
        if (cleaned.isEmpty()) return null
        return runCatching {
            val v = CanonicalJson.parseInrToPaise(cleaned)
            if (v > 0L) v else null
        }.getOrNull()
    }

    fun formatCompactInr(paise: Long): String =
        CanonicalJson.formatInrPaise(paise, trimZeroPaise = paise % 100L == 0L)

    fun parse(prompt: String, inclusiveFallback: Boolean = false): ParsedPrompt {
        strictAmtRe.find(prompt)?.groupValues?.getOrNull(1)?.let(::toPaise)?.let { base ->
            return ParsedPrompt(
                basePaise = base,
                inclusive = false,
                limitPaise = (base - 1L).coerceAtLeast(1L),
                hasAmount = true,
                hasExplicitRule = true,
            )
        }
        inclAmtRe.find(prompt)?.groupValues?.getOrNull(1)?.let(::toPaise)?.let { base ->
            return ParsedPrompt(
                basePaise = base,
                inclusive = true,
                limitPaise = base,
                hasAmount = true,
                hasExplicitRule = true,
            )
        }
        val plain = plainCurRe.find(prompt) ?: plainNumRe.find(prompt)
        plain?.groupValues?.getOrNull(1)?.let(::toPaise)?.let { base ->
            return ParsedPrompt(
                basePaise = base,
                inclusive = inclusiveFallback,
                limitPaise = if (inclusiveFallback) base else (base - 1L).coerceAtLeast(1L),
                hasAmount = true,
                hasExplicitRule = false,
            )
        }
        val fallbackBase = 80_000L
        return ParsedPrompt(
            basePaise = fallbackBase,
            inclusive = inclusiveFallback,
            limitPaise = if (inclusiveFallback) fallbackBase else fallbackBase - 1L,
            hasAmount = false,
            hasExplicitRule = false,
        )
    }

    fun replaceRule(prompt: String, nextInclusive: Boolean, basePaise: Long): String {
        val label = formatCompactInr(basePaise)
        val replacement = "${if (nextInclusive) "up to" else "under"} $label"
        return when {
            strictClauseRe.containsMatchIn(prompt) -> strictClauseRe.replaceFirst(prompt, replacement)
            inclClauseRe.containsMatchIn(prompt) -> inclClauseRe.replaceFirst(prompt, replacement)
            plainCurClauseRe.containsMatchIn(prompt) -> plainCurClauseRe.replaceFirst(prompt, replacement)
            prompt.isBlank() -> "Book one bus ticket from Chennai to Bengaluru tomorrow for $replacement."
            else -> "${prompt.trim().trimEnd('.')} for $replacement."
        }
    }
}
