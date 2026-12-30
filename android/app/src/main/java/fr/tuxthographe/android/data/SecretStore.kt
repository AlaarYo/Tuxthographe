package fr.tuxthographe.android.data

import android.content.Context
import android.os.UserManager
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import fr.tuxthographe.android.core.LlmCommon
import org.json.JSONArray
import java.security.KeyStore
import java.util.concurrent.ConcurrentHashMap
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

interface ApiKeyStore {
    fun getApiKeys(provider: String): List<String>
    fun getApiKey(provider: String): String = getApiKeys(provider).firstOrNull().orEmpty()
    fun setApiKeys(provider: String, plainKeys: List<String>)
    fun setApiKey(provider: String, plainKey: String) {
        val clean = plainKey.trim()
        if (clean.isEmpty()) {
            setApiKeys(provider, emptyList())
        } else {
            val rest = getApiKeys(provider).drop(1).filter { it != clean }
            setApiKeys(provider, listOf(clean) + rest)
        }
    }
    fun addApiKey(provider: String, plainKey: String): Boolean {
        val clean = plainKey.trim()
        if (clean.isEmpty()) return false
        val current = getApiKeys(provider)
        if (clean in current) return false
        setApiKeys(provider, current + clean)
        return true
    }
    fun removeApiKeyAt(provider: String, index: Int) {
        val current = getApiKeys(provider).toMutableList()
        if (index in current.indices) {
            current.removeAt(index)
            setApiKeys(provider, current)
        }
    }
    fun hasApiKey(provider: String): Boolean = getApiKeys(provider).isNotEmpty()
    fun getKeyCounts(): Map<String, Int> = LlmCommon.PROVIDER_ORDER.associateWith { getApiKeys(it).size }
    fun getAllConfiguredFlags(): Map<String, Boolean> = LlmCommon.PROVIDER_ORDER.associateWith { hasApiKey(it) }
    fun getAllSecrets(): List<String> = LlmCommon.PROVIDER_ORDER.flatMap { getApiKeys(it) }.distinct()
    fun mergeImportedKeys(pools: Map<String, List<String>>, merge: Boolean = true): Int {
        var added = 0
        pools.forEach { (rawPid, incoming) ->
            val pid = LlmCommon.normalizeProviderId(rawPid)
            val cleaned = incoming.map { it.trim() }.filter { it.isNotEmpty() }.distinct()
            if (!merge) {
                setApiKeys(pid, cleaned)
                added += cleaned.size
            } else {
                cleaned.forEach { k ->
                    if (addApiKey(pid, k)) added++
                }
            }
        }
        return added
    }
}

class InMemoryApiKeyStore(initial: Map<String, List<String>> = emptyMap()) : ApiKeyStore {
    private val map = ConcurrentHashMap<String, List<String>>()

    init {
        initial.forEach { (k, v) ->
            val pid = LlmCommon.normalizeProviderId(k)
            val cleaned = v.map { it.trim() }.filter { it.isNotEmpty() }.distinct()
            if (cleaned.isNotEmpty()) map[pid] = cleaned
        }
    }

    override fun getApiKeys(provider: String): List<String> =
        map[LlmCommon.normalizeProviderId(provider)].orEmpty()

    override fun setApiKeys(provider: String, plainKeys: List<String>) {
        val pid = LlmCommon.normalizeProviderId(provider)
        val cleaned = plainKeys.map { it.trim() }.filter { it.isNotEmpty() }.distinct()
        if (cleaned.isEmpty()) map.remove(pid) else map[pid] = cleaned
    }
}

/**
 * Stockage chiffré des pools multi-clés API via Android Keystore (AES-256-GCM) avec cache mémoire
 * et garde Direct Boot (`UserManager.isUserUnlocked`).
 * Migre automatiquement l'ancien format mono-clé `enc_key_<pid>` vers `enc_keys_pool_<pid>`.
 */
class SecretStore(private val context: Context) : ApiKeyStore {
    private val appContext = context.applicationContext
    private val cache = ConcurrentHashMap<String, List<String>>()
    private val keyLock = Any()
    private val writeLock = Any()

    private fun isUnlocked(): Boolean {
        return try {
            val um = appContext.getSystemService(Context.USER_SERVICE) as? UserManager
            um?.isUserUnlocked != false
        } catch (_: Exception) {
            true
        }
    }

    private fun prefs() = appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    private fun getOrCreateKey(): SecretKey = synchronized(keyLock) {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        val existing = ks.getKey(KEY_ALIAS, null) as? SecretKey
        if (existing != null) return existing

        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
        val spec = KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        generator.init(spec)
        return generator.generateKey()
    }

    private fun encryptString(plain: String): String {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        val iv = cipher.iv
        val encrypted = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
        val combined = ByteArray(1 + iv.size + encrypted.size)
        combined[0] = iv.size.toByte()
        System.arraycopy(iv, 0, combined, 1, iv.size)
        System.arraycopy(encrypted, 0, combined, 1 + iv.size, encrypted.size)
        return Base64.encodeToString(combined, Base64.NO_WRAP)
    }

    private fun decryptString(encoded: String): String {
        val combined = Base64.decode(encoded, Base64.NO_WRAP)
        if (combined.size < 2) return ""
        val ivLen = combined[0].toInt() and 0xFF
        if (combined.size <= 1 + ivLen) return ""
        val iv = combined.copyOfRange(1, 1 + ivLen)
        val cipherText = combined.copyOfRange(1 + ivLen, combined.size)
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(128, iv))
        return String(cipher.doFinal(cipherText), Charsets.UTF_8)
    }

    override fun getApiKeys(provider: String): List<String> {
        val pid = LlmCommon.normalizeProviderId(provider)
        cache[pid]?.let { return it }
        if (!isUnlocked()) return emptyList()

        val sp = try {
            prefs()
        } catch (_: Exception) {
            return emptyList()
        }

        val poolEncoded = sp.getString(poolPrefKey(pid), null).orEmpty()
        if (poolEncoded.isNotEmpty()) {
            return try {
                val raw = decryptString(poolEncoded)
                val arr = JSONArray(raw)
                val parsed = buildList {
                    for (i in 0 until arr.length()) {
                        val k = arr.optString(i, "").trim()
                        if (k.isNotEmpty() && k !in this) add(k)
                    }
                }
                cache[pid] = parsed
                parsed
            } catch (_: Exception) {
                // Ne pas mettre en cache un échec transitoire de déchiffrement Keystore.
                emptyList()
            }
        }

        // Migration transparente depuis l'ancien format mono-clé v0.4
        val legacyEncoded = sp.getString(legacyPrefKey(pid), null).orEmpty()
        if (legacyEncoded.isEmpty()) {
            cache[pid] = emptyList()
            return emptyList()
        }
        val legacyPlain = try {
            decryptString(legacyEncoded).trim()
        } catch (_: Exception) {
            return emptyList()
        }
        val migrated = if (legacyPlain.isNotEmpty()) listOf(legacyPlain) else emptyList()
        if (migrated.isNotEmpty()) {
            setApiKeys(pid, migrated)
        } else {
            cache[pid] = emptyList()
        }
        return migrated
    }

    override fun setApiKey(provider: String, plainKey: String) = synchronized(writeLock) {
        super.setApiKey(provider, plainKey)
    }

    override fun addApiKey(provider: String, plainKey: String): Boolean = synchronized(writeLock) {
        super.addApiKey(provider, plainKey)
    }

    override fun removeApiKeyAt(provider: String, index: Int) = synchronized(writeLock) {
        super.removeApiKeyAt(provider, index)
    }

    override fun setApiKeys(provider: String, plainKeys: List<String>) = synchronized(writeLock) {
        val pid = LlmCommon.normalizeProviderId(provider)
        val cleaned = plainKeys.map { it.trim() }.filter { it.isNotEmpty() }.distinct()
        if (!isUnlocked()) {
            cache[pid] = cleaned
            return
        }
        val sp = try {
            prefs()
        } catch (_: Exception) {
            return
        }
        if (cleaned.isEmpty()) {
            cache[pid] = emptyList()
            sp.edit().remove(poolPrefKey(pid)).remove(legacyPrefKey(pid)).apply()
            return
        }
        try {
            val arr = JSONArray().apply { cleaned.forEach { put(it) } }
            val encoded = encryptString(arr.toString())
            sp.edit().putString(poolPrefKey(pid), encoded).remove(legacyPrefKey(pid)).apply()
            cache[pid] = cleaned
        } catch (_: Exception) {
            // Préserve les clés chiffrées existantes en cas d'erreur transitoire du Keystore (zéro perte).
        }
    }

    private fun poolPrefKey(pid: String): String = "enc_keys_pool_$pid"
    private fun legacyPrefKey(pid: String): String = "enc_key_$pid"

    companion object {
        private const val PREFS_NAME = "tux_secrets_store"
        private const val ANDROID_KEYSTORE = "AndroidKeyStore"
        private const val KEY_ALIAS = "tuxthographe_api_keys_v1"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
    }
}
