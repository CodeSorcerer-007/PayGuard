package com.payguard.android.crypto

import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.ResolverStyle
import java.util.Locale

/**
 * PG2 wire payload parser/formatter and deterministic 3-page OLED formatter.
 * Matches protocol/PG2_PROTOCOL.md and payguard/protocol.py.
 */
object Pg2Protocol {
    const val MAX_FRAME_LEN = 1024

    private val ID_REGEX = Regex("""^[A-Za-z0-9_-]{1,64}$""")
    private val ENV_REGEX = Regex("""^[a-z0-9_-]{1,16}$""")
    private val UPPER_CODE_REGEX = Regex("""^[A-Z0-9_]{2,16}$""")
    private val STATION_REGEX = Regex("""^[A-Z]{2,8}$""")
    private val HEX64_REGEX = Regex("""^[0-9a-f]{64}$""")
    private val PRINTABLE_ASCII_REGEX = Regex("""^[\x20-\x7e]*$""")
    private val IST_ZONE = ZoneId.of("Asia/Kolkata")
    private val IST_SHORT_FMT = DateTimeFormatter.ofPattern("dd MMM, HH:mm 'IST'", Locale.ENGLISH)
    private val DATE_DISPLAY_FMT = DateTimeFormatter.ofPattern("dd MMM yyyy", Locale.ENGLISH)
    private val YYYYMMDD_FMT = DateTimeFormatter.ofPattern("uuuuMMdd", Locale.ENGLISH).withResolverStyle(ResolverStyle.STRICT)

    class ProtocolException(message: String) : IllegalArgumentException(message)

    data class Pg2Payload(
        val mode: String, // LIMIT | EXACT
        val environment: String,
        val keyFingerprint: String,
        val owner: String,
        val agent: String,
        val id: String,
        val nonce: String,
        val generation: Long,
        val purpose: String,
        val seller: String,
        val destinationRef: String,
        val origin: String,
        val destination: String,
        val travelDate: String,
        val passengers: Int,
        val currency: String,
        val amountPaise: Long,
        val uses: Int,
        val quoteSha256: String, // "-" for LIMIT, 64-char hex for EXACT
        val issuedAt: Long,
        val reviewBy: Long,
        val expiresAt: Long,
    ) {
        fun toAscii(): String {
            val text = listOf(
                "PG2",
                mode,
                environment,
                keyFingerprint,
                owner,
                agent,
                id,
                nonce,
                generation.toString(),
                purpose,
                seller,
                destinationRef,
                origin,
                destination,
                travelDate,
                passengers.toString(),
                currency,
                amountPaise.toString(),
                uses.toString(),
                quoteSha256,
                issuedAt.toString(),
                reviewBy.toString(),
                expiresAt.toString(),
            ).joinToString("|")
            parsePayload(text)
            return text
        }

        fun toBytes(): ByteArray = toAscii().toByteArray(Charsets.US_ASCII)

        fun digestHex(): String = CanonicalJson.sha256Hex(toBytes())
    }

    fun isValidYyyyMmDd(raw: String): Boolean {
        if (raw.length != 8 || !raw.all { it in '0'..'9' }) return false
        return try {
            LocalDate.parse(raw, YYYYMMDD_FMT)
            true
        } catch (_: Exception) {
            false
        }
    }

    fun parsePayload(text: String): Pg2Payload {
        if (text.length > MAX_FRAME_LEN) throw ProtocolException("Payload exceeds maximum length.")
        if (!PRINTABLE_ASCII_REGEX.matches(text)) throw ProtocolException("Payload contains non-printable or non-ASCII bytes.")
        if (text.any { it.isWhitespace() }) throw ProtocolException("Payload must not contain whitespace.")

        val parts = text.split('|')
        if (parts.size != 23) throw ProtocolException("PG2 payload must have exactly 23 fields, got ${parts.size}.")

        val version = parts[0]
        val mode = parts[1]
        val env = parts[2]
        val keyFp = parts[3]
        val owner = parts[4]
        val agent = parts[5]
        val pid = parts[6]
        val nonce = parts[7]
        val genS = parts[8]
        val purpose = parts[9]
        val seller = parts[10]
        val destRef = parts[11]
        val origin = parts[12]
        val destination = parts[13]
        val travelDate = parts[14]
        val paxS = parts[15]
        val currency = parts[16]
        val amountS = parts[17]
        val usesS = parts[18]
        val quoteHash = parts[19]
        val issuedS = parts[20]
        val reviewS = parts[21]
        val expiresS = parts[22]

        if (version != "PG2") throw ProtocolException("Unsupported version prefix: '$version'")
        if (mode != "LIMIT" && mode != "EXACT") throw ProtocolException("Invalid mode: '$mode'")
        if (!ENV_REGEX.matches(env)) throw ProtocolException("Invalid environment: '$env'")
        if (!HEX64_REGEX.matches(keyFp)) throw ProtocolException("key_fingerprint must be 64 lowercase hex chars.")

        listOf(
            "owner" to owner,
            "agent" to agent,
            "id" to pid,
            "nonce" to nonce,
            "seller" to seller,
            "destination_ref" to destRef,
        ).forEach { (label, value) ->
            if (!ID_REGEX.matches(value)) throw ProtocolException("Invalid $label: '$value'")
        }

        if (!UPPER_CODE_REGEX.matches(purpose)) throw ProtocolException("Invalid purpose: '$purpose'")
        if (!STATION_REGEX.matches(origin) || !STATION_REGEX.matches(destination)) {
            throw ProtocolException("origin and destination must be uppercase 2-8 char station codes.")
        }
        if (!isValidYyyyMmDd(travelDate)) throw ProtocolException("Invalid travel_date YYYYMMDD: '$travelDate'")
        if (currency != "INR") throw ProtocolException("Unsupported currency: '$currency'")

        listOf(
            "generation" to genS,
            "passengers" to paxS,
            "amount_paise" to amountS,
            "uses" to usesS,
            "issued_at" to issuedS,
            "review_by" to reviewS,
            "expires_at" to expiresS,
        ).forEach { (label, raw) ->
            if (!CanonicalJson.isCanonicalUint(raw)) {
                throw ProtocolException("Field $label must be a canonical unsigned integer: '$raw'")
            }
        }

        val generation = genS.toLong()
        val passengers = paxS.toInt()
        val amountPaise = amountS.toLong()
        val uses = usesS.toInt()
        val issuedAt = issuedS.toLong()
        val reviewBy = reviewS.toLong()
        val expiresAt = expiresS.toLong()

        if (generation < 1L) throw ProtocolException("generation must be >= 1.")
        if (passengers !in 1..50) throw ProtocolException("passengers out of bounds.")
        if (amountPaise !in 1L..CanonicalJson.MAX_PAISE) throw ProtocolException("amount_paise out of bounds.")
        if (uses !in 1..100) throw ProtocolException("uses out of bounds.")
        if (reviewBy < issuedAt) throw ProtocolException("review_by must be >= issued_at.")
        if (expiresAt < reviewBy) throw ProtocolException("expires_at must be >= review_by.")

        if (mode == "LIMIT") {
            if (quoteHash != "-") throw ProtocolException("LIMIT payload must set quote_sha256 to '-'.")
        } else {
            if (!HEX64_REGEX.matches(quoteHash)) {
                throw ProtocolException("EXACT payload must set quote_sha256 to 64 lowercase hex chars.")
            }
            if (uses != 1) throw ProtocolException("EXACT payload must have uses=1.")
        }

        return Pg2Payload(
            mode = mode,
            environment = env,
            keyFingerprint = keyFp,
            owner = owner,
            agent = agent,
            id = pid,
            nonce = nonce,
            generation = generation,
            purpose = purpose,
            seller = seller,
            destinationRef = destRef,
            origin = origin,
            destination = destination,
            travelDate = travelDate,
            passengers = passengers,
            currency = currency,
            amountPaise = amountPaise,
            uses = uses,
            quoteSha256 = quoteHash,
            issuedAt = issuedAt,
            reviewBy = reviewBy,
            expiresAt = expiresAt,
        )
    }

    fun formatTravelDateDisplay(yyyymmdd: String): String = try {
        LocalDate.parse(yyyymmdd, YYYYMMDD_FMT).format(DATE_DISPLAY_FMT)
    } catch (_: Exception) {
        yyyymmdd
    }

    fun formatIstShort(epochSeconds: Long): String =
        Instant.ofEpochSecond(epochSeconds).atZone(IST_ZONE).format(IST_SHORT_FMT)

    fun tomorrowIst(): Pair<String, String> {
        val tomorrow = Instant.now().atZone(IST_ZONE).toLocalDate().plusDays(1)
        return tomorrow.format(YYYYMMDD_FMT) to tomorrow.format(DATE_DISPLAY_FMT)
    }

    fun renderOledPages(payload: Pg2Payload, inclusiveLimit: Boolean = false): List<List<String>> {
        val amt = CanonicalJson.formatAsciiInrPaise(payload.amountPaise)
        val limitTag = if (inclusiveLimit) "MAX " else "<= "
        val page1 = if (payload.mode == "LIMIT") {
            listOf(
                "LIMIT  1/3  ${payload.purpose}",
                "$limitTag$amt",
                "TO: ${payload.seller}",
                "${payload.origin} -> ${payload.destination}",
            )
        } else {
            listOf(
                "EXACT  1/3  ${payload.purpose}",
                "PAY $amt",
                "TO: ${payload.seller}",
                "${payload.origin} -> ${payload.destination}",
            )
        }
        val page2 = listOf(
            "${payload.mode}  2/3  DETAILS",
            "DATE: ${formatTravelDateDisplay(payload.travelDate)}",
            "PAX: ${payload.passengers}  USES: ${payload.uses}",
            "EXP: ${formatIstShort(payload.expiresAt)}",
        )
        val page3Extra = if (payload.mode == "EXACT") {
            "QH: ${payload.quoteSha256.take(12)}"
        } else {
            "DEST: ${payload.destinationRef}"
        }
        val page3 = listOf(
            "${payload.mode}  3/3  VERIFY",
            "AGT: ${payload.agent}  G${payload.generation}",
            page3Extra,
            "REF: ${payload.id.take(8)}  FP:${payload.keyFingerprint.take(6)}",
        )
        return listOf(page1, page2, page3)
    }
}
