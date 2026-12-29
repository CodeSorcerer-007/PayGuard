package com.payguard.android.crypto

import java.math.BigDecimal
import java.math.BigInteger
import java.security.MessageDigest
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull

/**
 * RFC 8785 (JCS) canonical JSON, strict JSON parsing, SHA-256, and INR paise utilities.
 * Byte-for-byte compatible with payguard/canonical.py.
 */
object CanonicalJson {
    const val MAX_PAISE: Long = 100_000_000_00L // ₹10 crore demo upper bound
    private val DECIMAL_RUPEE_REGEX = Regex("""^\d+(?:\.\d{1,2})?$""")
    private val CANONICAL_UINT_REGEX = Regex("""^(?:0|[1-9]\d*)$""")

    class CanonicalException(message: String) : IllegalArgumentException(message)

    sealed class Value {
        data object Null : Value()
        data class Bool(val value: Boolean) : Value()
        data class IntVal(val value: BigInteger) : Value()
        data class Str(val value: String) : Value()
        data class Arr(val items: List<Value>) : Value()
        data class Obj(val entries: Map<String, Value>) : Value()

        fun asObjOrNull(): Map<String, Value>? = (this as? Obj)?.entries
        fun asArrOrNull(): List<Value>? = (this as? Arr)?.items
        fun asStrOrNull(): String? = (this as? Str)?.value
        fun asLongOrNull(): Long? = (this as? IntVal)?.value?.let {
            if (it >= BigInteger.valueOf(Long.MIN_VALUE) && it <= BigInteger.valueOf(Long.MAX_VALUE)) it.toLong() else null
        }
        fun asBoolOrNull(): Boolean? = (this as? Bool)?.value
    }

    fun fromJsonElement(el: JsonElement): Value = when (el) {
        is JsonNull -> Value.Null
        is JsonObject -> Value.Obj(el.mapValues { fromJsonElement(it.value) })
        is JsonArray -> Value.Arr(el.map { fromJsonElement(it) })
        is JsonPrimitive -> {
            if (el.isString) {
                Value.Str(el.content)
            } else {
                val b = el.booleanOrNull
                if (b != null) {
                    Value.Bool(b)
                } else {
                    val content = el.content
                    if (content.contains('.') || content.contains('e') || content.contains('E')) {
                        throw CanonicalException("Floating-point value forbidden in PayGuard canonical JSON: $content")
                    }
                    try {
                        Value.IntVal(BigInteger(content))
                    } catch (e: NumberFormatException) {
                        throw CanonicalException("Invalid numeric value in canonical JSON: $content")
                    }
                }
            }
        }
    }

    fun toJsonElement(value: Value): JsonElement = when (value) {
        is Value.Null -> JsonNull
        is Value.Bool -> JsonPrimitive(value.value)
        is Value.IntVal -> JsonPrimitive(value.value)
        is Value.Str -> JsonPrimitive(value.value)
        is Value.Arr -> JsonArray(value.items.map { toJsonElement(it) })
        is Value.Obj -> JsonObject(value.entries.mapValues { toJsonElement(it.value) })
    }

    fun escapeString(value: String): String {
        val sb = StringBuilder(value.length + 2)
        sb.append('"')
        for (ch in value) {
            val code = ch.code
            when {
                ch == '"' -> sb.append("\\\"")
                ch == '\\' -> sb.append("\\\\")
                code == 0x08 -> sb.append("\\b")
                code == 0x0C -> sb.append("\\f")
                code == 0x0A -> sb.append("\\n")
                code == 0x0D -> sb.append("\\r")
                code == 0x09 -> sb.append("\\t")
                code < 0x20 -> sb.append(String.format("\\u%04x", code))
                else -> sb.append(ch)
            }
        }
        sb.append('"')
        return sb.toString()
    }

    fun encode(value: Value): String = buildString {
        appendCanonical(this, value)
    }

    fun encodeBytes(value: Value): ByteArray = encode(value).toByteArray(Charsets.UTF_8)

    fun encodeElementBytes(el: JsonElement): ByteArray = encodeBytes(fromJsonElement(el))

    private fun appendCanonical(sb: StringBuilder, value: Value) {
        when (value) {
            is Value.Null -> sb.append("null")
            is Value.Bool -> sb.append(if (value.value) "true" else "false")
            is Value.IntVal -> sb.append(value.value.toString())
            is Value.Str -> sb.append(escapeString(value.value))
            is Value.Arr -> {
                sb.append('[')
                value.items.forEachIndexed { idx, item ->
                    if (idx > 0) sb.append(',')
                    appendCanonical(sb, item)
                }
                sb.append(']')
            }
            is Value.Obj -> {
                sb.append('{')
                // JVM String.compareTo compares UTF-16 code units, matching RFC 8785 §3.2.3.
                val sortedKeys = value.entries.keys.sortedWith { a, b -> compareUtf16(a, b) }
                sortedKeys.forEachIndexed { idx, k ->
                    if (idx > 0) sb.append(',')
                    sb.append(escapeString(k))
                    sb.append(':')
                    appendCanonical(sb, value.entries.getValue(k))
                }
                sb.append('}')
            }
        }
    }

    private fun compareUtf16(a: String, b: String): Int {
        val len = minOf(a.length, b.length)
        for (i in 0 until len) {
            val ca = a[i].code
            val cb = b[i].code
            if (ca != cb) return ca - cb
        }
        return a.length - b.length
    }

    /**
     * Strict recursive-descent JSON parser rejecting duplicate keys, NaN/Infinity, and floats.
     */
    fun parseStrict(raw: String): Value {
        val parser = StrictParser(raw)
        val result = parser.parseValue()
        parser.skipWhitespace()
        if (!parser.eof()) {
            throw CanonicalException("Unexpected trailing characters at index ${parser.pos}")
        }
        return result
    }

    private class StrictParser(private val s: String) {
        var pos = 0

        fun eof(): Boolean = pos >= s.length

        fun skipWhitespace() {
            while (pos < s.length && (s[pos] == ' ' || s[pos] == '\n' || s[pos] == '\r' || s[pos] == '\t')) {
                pos++
            }
        }

        fun parseValue(): Value {
            skipWhitespace()
            if (eof()) throw CanonicalException("Unexpected end of JSON input")
            return when (s[pos]) {
                '{' -> parseObject()
                '[' -> parseArray()
                '"' -> Value.Str(parseString())
                't' -> parseLiteral("true", Value.Bool(true))
                'f' -> parseLiteral("false", Value.Bool(false))
                'n' -> parseLiteral("null", Value.Null)
                '-', in '0'..'9' -> parseNumber()
                else -> throw CanonicalException("Unexpected character '${s[pos]}' at index $pos")
            }
        }

        private fun parseLiteral(literal: String, value: Value): Value {
            if (!s.startsWith(literal, pos)) {
                throw CanonicalException("Invalid literal at index $pos")
            }
            pos += literal.length
            return value
        }

        private fun parseObject(): Value.Obj {
            pos++ // '{'
            val map = LinkedHashMap<String, Value>()
            skipWhitespace()
            if (!eof() && s[pos] == '}') {
                pos++
                return Value.Obj(map)
            }
            while (true) {
                skipWhitespace()
                if (eof() || s[pos] != '"') throw CanonicalException("Expected object key string at $pos")
                val key = parseString()
                if (map.containsKey(key)) throw CanonicalException("Duplicate JSON object key rejected: '$key'")
                skipWhitespace()
                if (eof() || s[pos] != ':') throw CanonicalException("Expected ':' after key '$key' at $pos")
                pos++
                val v = parseValue()
                map[key] = v
                skipWhitespace()
                if (eof()) throw CanonicalException("Unterminated JSON object")
                when (s[pos]) {
                    ',' -> pos++
                    '}' -> {
                        pos++
                        return Value.Obj(map)
                    }
                    else -> throw CanonicalException("Expected ',' or '}' in object at $pos")
                }
            }
        }

        private fun parseArray(): Value.Arr {
            pos++ // '['
            val list = ArrayList<Value>()
            skipWhitespace()
            if (!eof() && s[pos] == ']') {
                pos++
                return Value.Arr(list)
            }
            while (true) {
                list.add(parseValue())
                skipWhitespace()
                if (eof()) throw CanonicalException("Unterminated JSON array")
                when (s[pos]) {
                    ',' -> pos++
                    ']' -> {
                        pos++
                        return Value.Arr(list)
                    }
                    else -> throw CanonicalException("Expected ',' or ']' in array at $pos")
                }
            }
        }

        private fun parseString(): String {
            pos++ // '"'
            val sb = StringBuilder()
            while (pos < s.length) {
                val ch = s[pos++]
                when {
                    ch == '"' -> return sb.toString()
                    ch == '\\' -> {
                        if (eof()) throw CanonicalException("Unterminated escape sequence")
                        when (val esc = s[pos++]) {
                            '"' -> sb.append('"')
                            '\\' -> sb.append('\\')
                            '/' -> sb.append('/')
                            'b' -> sb.append('\b')
                            'f' -> sb.append('\u000C')
                            'n' -> sb.append('\n')
                            'r' -> sb.append('\r')
                            't' -> sb.append('\t')
                            'u' -> {
                                if (pos + 4 > s.length) throw CanonicalException("Incomplete unicode escape")
                                val hex = s.substring(pos, pos + 4)
                                pos += 4
                                val code = hex.toIntOrNull(16) ?: throw CanonicalException("Invalid unicode escape: \\u$hex")
                                sb.append(code.toChar())
                            }
                            else -> throw CanonicalException("Invalid escape '\\$esc'")
                        }
                    }
                    ch.code < 0x20 -> throw CanonicalException("Unescaped control character in JSON string")
                    else -> sb.append(ch)
                }
            }
            throw CanonicalException("Unterminated JSON string")
        }

        private fun parseNumber(): Value.IntVal {
            val start = pos
            if (s[pos] == '-') pos++
            if (eof() || s[pos] !in '0'..'9') throw CanonicalException("Invalid number at $start")
            if (s[pos] == '0') {
                pos++
                if (!eof() && s[pos] in '0'..'9') throw CanonicalException("Leading zero not allowed in JSON number at $start")
            } else {
                while (!eof() && s[pos] in '0'..'9') pos++
            }
            if (!eof() && (s[pos] == '.' || s[pos] == 'e' || s[pos] == 'E')) {
                throw CanonicalException("Floating-point number rejected in strict JSON at $start")
            }
            val token = s.substring(start, pos)
            return Value.IntVal(BigInteger(token))
        }
    }

    fun sha256Hex(data: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(data)
        return digest.toHexLower()
    }

    fun isCanonicalUint(text: String): Boolean = CANONICAL_UINT_REGEX.matches(text)

    fun validatePaise(value: Long, allowZero: Boolean = false): Long {
        if (allowZero) {
            require(value >= 0L) { "Amount cannot be negative." }
        } else {
            require(value > 0L) { "Amount must be positive." }
        }
        require(value <= MAX_PAISE) { "Amount exceeds maximum allowed demo value." }
        return value
    }

    fun parseInrToPaise(raw: String, allowZero: Boolean = false): Long {
        var cleaned = raw.trim()
        if (cleaned.startsWith("₹")) {
            cleaned = cleaned.substring(1).trim()
        } else if (cleaned.uppercase().startsWith("INR")) {
            cleaned = cleaned.substring(3).trim()
        }
        cleaned = cleaned.replace(",", "")
        require(DECIMAL_RUPEE_REGEX.matches(cleaned)) {
            "Invalid INR amount format (max 2 decimal places, non-negative): '$raw'"
        }
        val dec = BigDecimal(cleaned)
        val paise = dec.multiply(BigDecimal(100)).longValueExact()
        return validatePaise(paise, allowZero = allowZero)
    }

    private fun groupIndian(integerPart: String): String {
        if (integerPart.length <= 3) return integerPart
        val last3 = integerPart.takeLast(3)
        var rest = integerPart.dropLast(3)
        val groups = ArrayList<String>()
        while (rest.length > 2) {
            groups.add(rest.takeLast(2))
            rest = rest.dropLast(2)
        }
        if (rest.isNotEmpty()) groups.add(rest)
        groups.reverse()
        return groups.joinToString(",") + "," + last3
    }

    fun formatInrPaise(
        paise: Long,
        trimZeroPaise: Boolean = false,
        asciiPrefix: Boolean = false,
    ): String {
        val sign = if (paise < 0L) "-" else ""
        val abs = kotlin.math.abs(paise)
        val rupees = abs / 100L
        val rem = abs % 100L
        val grouped = groupIndian(rupees.toString())
        val prefix = if (asciiPrefix) "INR " else "₹"
        return if (trimZeroPaise && rem == 0L) {
            "$sign$prefix$grouped"
        } else {
            "$sign$prefix$grouped.${rem.toString().padStart(2, '0')}"
        }
    }

    fun formatAsciiInrPaise(paise: Long): String =
        formatInrPaise(paise, trimZeroPaise = false, asciiPrefix = true)
}

fun ByteArray.toHexLower(): String {
    val chars = CharArray(size * 2)
    val hex = "0123456789abcdef"
    for (i in indices) {
        val v = this[i].toInt() and 0xFF
        chars[i * 2] = hex[v ushr 4]
        chars[i * 2 + 1] = hex[v and 0x0F]
    }
    return String(chars)
}

fun String.hexToBytesStrict(): ByteArray {
    require(length % 2 == 0) { "Hex string must have even length" }
    val out = ByteArray(length / 2)
    for (i in out.indices) {
        val hi = Character.digit(this[i * 2], 16)
        val lo = Character.digit(this[i * 2 + 1], 16)
        require(hi >= 0 && lo >= 0) { "Invalid hex character" }
        out[i] = ((hi shl 4) or lo).toByte()
    }
    return out
}
