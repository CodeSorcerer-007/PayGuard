package com.payguard.android.security

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

enum class ConnectionMode {
    SANDBOX,
    REMOTE,
}

data class SavedConnectionConfig(
    val mode: ConnectionMode = ConnectionMode.SANDBOX,
    val baseUrl: String = "http://10.0.2.2:8000",
    val bearerToken: String = "",
)

/**
 * Encrypts the PayGuard bearer token at rest with an Android Keystore AES-256-GCM key.
 * Uses only platform APIs (no deprecated security-crypto dependency).
 */
class SecureTokenStore(context: Context) {
    private val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun load(): SavedConnectionConfig {
        val modeRaw = prefs.getString(KEY_MODE, ConnectionMode.SANDBOX.name)
        val mode = runCatching { ConnectionMode.valueOf(modeRaw ?: "") }.getOrDefault(ConnectionMode.SANDBOX)
        val baseUrl = prefs.getString(KEY_URL, "http://10.0.2.2:8000") ?: "http://10.0.2.2:8000"
        val encToken = prefs.getString(KEY_TOKEN_ENC, null)
        val token = if (!encToken.isNullOrBlank()) decrypt(encToken).orEmpty() else ""
        return SavedConnectionConfig(mode = mode, baseUrl = baseUrl, bearerToken = token)
    }

    fun save(config: SavedConnectionConfig) {
        val editor = prefs.edit()
            .putString(KEY_MODE, config.mode.name)
            .putString(KEY_URL, config.baseUrl.trim().trimEnd('/'))
        if (config.bearerToken.isBlank()) {
            editor.remove(KEY_TOKEN_ENC)
        } else {
            editor.putString(KEY_TOKEN_ENC, encrypt(config.bearerToken.trim()))
        }
        editor.apply()
    }

    fun clearToken() {
        prefs.edit().remove(KEY_TOKEN_ENC).apply()
    }

    private fun getOrCreateKey(): SecretKey {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        val existing = ks.getKey(KEY_ALIAS, null) as? SecretKey
        if (existing != null) return existing
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
        gen.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return gen.generateKey()
    }

    private fun encrypt(plaintext: String): String {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        val iv = cipher.iv
        val ciphertext = cipher.doFinal(plaintext.toByteArray(Charsets.UTF_8))
        val packed = ByteArray(1 + iv.size + ciphertext.size)
        packed[0] = iv.size.toByte()
        System.arraycopy(iv, 0, packed, 1, iv.size)
        System.arraycopy(ciphertext, 0, packed, 1 + iv.size, ciphertext.size)
        return Base64.encodeToString(packed, Base64.NO_WRAP)
    }

    private fun decrypt(encoded: String): String? = runCatching {
        val packed = Base64.decode(encoded, Base64.NO_WRAP)
        val ivLen = packed[0].toInt() and 0xFF
        val iv = packed.copyOfRange(1, 1 + ivLen)
        val ciphertext = packed.copyOfRange(1 + ivLen, packed.size)
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(128, iv))
        String(cipher.doFinal(ciphertext), Charsets.UTF_8)
    }.getOrNull()

    private companion object {
        const val PREFS_NAME = "payguard_connection_secure"
        const val KEY_MODE = "mode"
        const val KEY_URL = "base_url"
        const val KEY_TOKEN_ENC = "bearer_token_gcm"
        const val KEY_ALIAS = "payguard_token_aes256_gcm"
        const val ANDROID_KEYSTORE = "AndroidKeyStore"
        const val TRANSFORMATION = "AES/GCM/NoPadding"
    }
}
