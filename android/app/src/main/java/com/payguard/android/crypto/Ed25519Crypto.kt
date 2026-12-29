package com.payguard.android.crypto

import java.security.SecureRandom
import org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters
import org.bouncycastle.crypto.params.Ed25519PublicKeyParameters
import org.bouncycastle.crypto.signers.Ed25519Signer

/**
 * Ed25519 signing, verification, and domain-tagged canonical envelope helpers.
 * Uses BouncyCastle so Ed25519 works identically across Android API 26–35 and JVM unit tests.
 * Matches payguard/crypto.py byte-for-byte.
 */
object Ed25519Crypto {
    private val HEX64_REGEX = Regex("""^[0-9a-f]{64}$""")
    private val HEX128_REGEX = Regex("""^[0-9a-f]{128}$""")
    private val HEX32_REGEX = Regex("""^[0-9a-f]{32}$""")
    private val secureRandom = SecureRandom()

    data class KeyPair(
        val privateKey: Ed25519PrivateKeyParameters,
        val publicKey: Ed25519PublicKeyParameters,
    ) {
        val pubkeyHex: String get() = publicKey.encoded.toHexLower()
        val fingerprint: String get() = fingerprintPubkeyBytes(publicKey.encoded)
    }

    fun generateKeyPair(): KeyPair {
        val priv = Ed25519PrivateKeyParameters(secureRandom)
        return KeyPair(priv, priv.generatePublicKey())
    }

    fun keyPairFromSeedHex(seedHex: String): KeyPair {
        require(HEX64_REGEX.matches(seedHex)) { "Ed25519 seed must be 64 lowercase hex characters." }
        val priv = Ed25519PrivateKeyParameters(seedHex.hexToBytesStrict(), 0)
        return KeyPair(priv, priv.generatePublicKey())
    }

    fun randomIdHex(): String {
        val bytes = ByteArray(16)
        secureRandom.nextBytes(bytes)
        return bytes.toHexLower()
    }

    fun fingerprintPubkeyBytes(raw: ByteArray): String {
        require(raw.size == 32) { "Ed25519 public key must be exactly 32 bytes." }
        return CanonicalJson.sha256Hex(raw)
    }

    fun fingerprintPubkeyHex(pkHex: String): String {
        require(HEX64_REGEX.matches(pkHex)) { "Public key must be 64 lowercase hex characters." }
        return fingerprintPubkeyBytes(pkHex.hexToBytesStrict())
    }

    fun signBytes(privateKey: Ed25519PrivateKeyParameters, message: ByteArray): String {
        val signer = Ed25519Signer()
        signer.init(true, privateKey)
        signer.update(message, 0, message.size)
        return signer.generateSignature().toHexLower()
    }

    fun verifySignature(pubkeyHex: String, message: ByteArray, signatureHex: String): Boolean {
        if (!HEX64_REGEX.matches(pubkeyHex) || !HEX128_REGEX.matches(signatureHex)) {
            return false
        }
        return try {
            val pub = Ed25519PublicKeyParameters(pubkeyHex.hexToBytesStrict(), 0)
            val sig = signatureHex.hexToBytesStrict()
            val verifier = Ed25519Signer()
            verifier.init(false, pub)
            verifier.update(message, 0, message.size)
            verifier.verifySignature(sig)
        } catch (_: Exception) {
            false
        }
    }

    fun canonicalTaggedBytes(typeTag: String, body: CanonicalJson.Value): ByteArray {
        val envelope = CanonicalJson.Value.Obj(
            linkedMapOf(
                "_type" to CanonicalJson.Value.Str(typeTag),
                "body" to body,
            )
        )
        return CanonicalJson.encodeBytes(envelope)
    }

    fun signTaggedObject(privateKey: Ed25519PrivateKeyParameters, typeTag: String, body: CanonicalJson.Value): String =
        signBytes(privateKey, canonicalTaggedBytes(typeTag, body))

    fun verifyTaggedObject(
        pubkeyHex: String,
        typeTag: String,
        body: CanonicalJson.Value,
        signatureHex: String,
    ): Boolean = try {
        val msg = canonicalTaggedBytes(typeTag, body)
        verifySignature(pubkeyHex, msg, signatureHex)
    } catch (_: Exception) {
        false
    }

    fun buildRecoveryRecord(keyFingerprint: String, generation: Long, nonceHex: String): ByteArray {
        require(HEX64_REGEX.matches(keyFingerprint)) { "keyFingerprint must be 64 lowercase hex chars" }
        require(HEX32_REGEX.matches(nonceHex)) { "nonceHex must be 32 lowercase hex chars" }
        require(generation >= 1L) { "generation must be >= 1" }
        return "PG2_REC|$keyFingerprint|$generation|$nonceHex".toByteArray(Charsets.US_ASCII)
    }
}
