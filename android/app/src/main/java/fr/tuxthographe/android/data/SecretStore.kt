package fr.tuxthographe.android.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import fr.tuxthographe.android.core.LlmCommon
import java.security.KeyStore
import java.util.concurrent.ConcurrentHashMap
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Stockage chiffré des clés API via Android Keystore (AES-256-GCM) avec cache mémoire.
 * Aucune clé n'est stockée en clair sur disque.
 */
class SecretStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
    private val cache = ConcurrentHashMap<String, String>()

    private fun getOrCreateKey(): SecretKey {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        val existing = ks.getKey(KEY_ALIAS, null) as? SecretKey
        if (existing != null) return existing

        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
        val spec = KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        generator.init(spec)
        return generator.generateKey()
    }

    fun setApiKey(provider: String, plainKey: String) {
        val pid = LlmCommon.normalizeProviderId(provider)
        val clean = plainKey.trim()
        if (clean.isEmpty()) {
            cache[pid] = ""
            prefs.edit().remove(prefKey(pid)).apply()
            return
        }
        try {
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
            val iv = cipher.iv
            val encrypted = cipher.doFinal(clean.toByteArray(Charsets.UTF_8))
            val combined = ByteArray(1 + iv.size + encrypted.size)
            combined[0] = iv.size.toByte()
            System.arraycopy(iv, 0, combined, 1, iv.size)
            System.arraycopy(encrypted, 0, combined, 1 + iv.size, encrypted.size)
            val encoded = Base64.encodeToString(combined, Base64.NO_WRAP)
            cache[pid] = clean
            prefs.edit().putString(prefKey(pid), encoded).apply()
        } catch (_: Exception) {
            // If keystore was invalidated, refuse silently to store plaintext.
            cache[pid] = ""
            prefs.edit().remove(prefKey(pid)).apply()
        }
    }

    fun getApiKey(provider: String): String {
        val pid = LlmCommon.normalizeProviderId(provider)
        cache[pid]?.let { return it }
        val encoded = prefs.getString(prefKey(pid), null).orEmpty()
        if (encoded.isEmpty()) {
            cache[pid] = ""
            return ""
        }
        val decrypted = try {
            val combined = Base64.decode(encoded, Base64.NO_WRAP)
            if (combined.size < 2) ""
            else {
                val ivLen = combined[0].toInt() and 0xFF
                if (combined.size <= 1 + ivLen) ""
                else {
                    val iv = combined.copyOfRange(1, 1 + ivLen)
                    val cipherText = combined.copyOfRange(1 + ivLen, combined.size)
                    val cipher = Cipher.getInstance(TRANSFORMATION)
                    cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(128, iv))
                    String(cipher.doFinal(cipherText), Charsets.UTF_8)
                }
            }
        } catch (_: Exception) {
            ""
        }
        cache[pid] = decrypted
        return decrypted
    }

    fun hasApiKey(provider: String): Boolean = getApiKey(provider).isNotBlank()

    fun getAllConfiguredFlags(): Map<String, Boolean> =
        LlmCommon.PROVIDER_ORDER.associateWith { hasApiKey(it) }

    fun getAllSecrets(): List<String> =
        LlmCommon.PROVIDER_ORDER.mapNotNull { pid -> getApiKey(pid).takeIf { it.isNotBlank() } }

    private fun prefKey(pid: String): String = "enc_key_$pid"

    companion object {
        private const val PREFS_NAME = "tux_secrets_store"
        private const val ANDROID_KEYSTORE = "AndroidKeyStore"
        private const val KEY_ALIAS = "tuxthographe_api_keys_v1"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
    }
}
