package fr.tuxthographe.android.core

import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.security.SecureRandom
import java.util.Base64
import java.util.concurrent.TimeUnit
import java.util.zip.Deflater
import java.util.zip.Inflater
import javax.crypto.AEADBadTagException
import javax.crypto.Cipher
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.PBEKeySpec
import javax.crypto.spec.SecretKeySpec

open class QrTransferException(message: String, cause: Throwable? = null) : RuntimeException(message, cause)
class QrFormatException(message: String, cause: Throwable? = null) : QrTransferException(message, cause)
class QrAuthException(message: String, cause: Throwable? = null) : QrTransferException(message, cause)

data class ImportedKeysPayload(
    val version: Int = 1,
    val activeProvider: String = LlmCommon.PROVIDER_GEMINI,
    val providerApiKeyPools: Map<String, List<String>> = emptyMap(),
    val openaiBaseUrl: String = "",
)

data class ImportedBundlePayload(
    val keys: ImportedKeysPayload,
    val portableConfigJson: String,
)

/**
 * Crypto QR compacte 100 % interopérable avec `tuxthographe/core/qr_transfer.py` (Python).
 * Format : `TUX1:<base64url_nopad(flags[1] || salt[16] || nonce[12] || ciphertext || tag[16])>`
 * KDF : PBKDF2-HMAC-SHA256 (300 000 itérations), chiffrement : AES-256-GCM, AAD = prefixTag + flags.
 * Utilise `java.util.Base64` (compatible API 26+ et tests JUnit JVM).
 */
object QrCrypto {
    const val QR_PREFIX = "TUX1:"
    const val BUNDLE_PREFIX = "TUXBUNDLE1:"
    const val LAN_QR_PREFIX = "TUXLAN1:"

    const val PBKDF2_ITERATIONS = 300_000
    const val SALT_LEN = 16
    const val NONCE_LEN = 12
    const val KEY_LEN_BITS = 256
    const val TAG_LEN_BYTES = 16
    const val TAG_LEN_BITS = 128

    const val FLAG_RAW: Byte = 0x00
    const val FLAG_ZLIB: Byte = 0x01
    private const val MAX_DECOMPRESSED_BYTES = 2 * 1024 * 1024
    private const val DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"

    private val PIN_REGEX = Regex("^\\d{6}$")
    private val PROV_TO_SHORT = mapOf(
        LlmCommon.PROVIDER_GEMINI to "g",
        LlmCommon.PROVIDER_CLAUDE to "c",
        LlmCommon.PROVIDER_OPENAI_COMPAT to "o",
    )
    private val SHORT_TO_PROV = PROV_TO_SHORT.entries.associate { (k, v) -> v to k }

    fun validatePin(pin: String?): String {
        val clean = pin.orEmpty().trim()
        if (!PIN_REGEX.matches(clean)) {
            throw QrFormatException("Le code PIN doit contenir exactement 6 chiffres.")
        }
        return clean
    }

    private fun deriveKey(pin: String, salt: ByteArray, iterations: Int): SecretKeySpec {
        val spec = PBEKeySpec(pin.toCharArray(), salt, iterations, KEY_LEN_BITS)
        val factory = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
        val derived = factory.generateSecret(spec).encoded
        spec.clearPassword()
        return SecretKeySpec(derived, "AES")
    }

    private fun compressZlib(data: ByteArray): ByteArray {
        val deflater = Deflater(Deflater.BEST_COMPRESSION)
        deflater.setInput(data)
        deflater.finish()
        val out = ByteArrayOutputStream(data.size)
        val buf = ByteArray(1024)
        while (!deflater.finished()) {
            val count = deflater.deflate(buf)
            out.write(buf, 0, count)
        }
        deflater.end()
        return out.toByteArray()
    }

    private fun decompressZlib(data: ByteArray): ByteArray {
        val inflater = Inflater()
        inflater.setInput(data)
        val out = ByteArrayOutputStream()
        val buf = ByteArray(1024)
        try {
            while (!inflater.finished()) {
                val count = inflater.inflate(buf)
                if (count == 0) {
                    if (inflater.needsInput() || inflater.needsDictionary()) {
                        throw QrFormatException("Flux compressé zlib incomplet.")
                    }
                    break
                }
                if (out.size() + count > MAX_DECOMPRESSED_BYTES) {
                    throw QrFormatException("Charge compressée trop volumineuse.")
                }
                out.write(buf, 0, count)
            }
            return out.toByteArray()
        } catch (e: QrFormatException) {
            throw e
        } catch (e: Exception) {
            throw QrFormatException("Décompression zlib impossible.", e)
        } finally {
            inflater.end()
        }
    }

    private fun encryptEnvelope(
        payloadBytes: ByteArray,
        pin: String,
        prefix: String,
        aadTag: ByteArray,
        salt: ByteArray? = null,
        nonce: ByteArray? = null,
        iterations: Int = PBKDF2_ITERATIONS,
    ): String {
        val cleanPin = validatePin(pin)
        val rng = SecureRandom()
        val saltBytes = salt ?: ByteArray(SALT_LEN).also { rng.nextBytes(it) }
        val nonceBytes = nonce ?: ByteArray(NONCE_LEN).also { rng.nextBytes(it) }
        if (saltBytes.size != SALT_LEN) throw QrFormatException("Taille de sel invalide.")
        if (nonceBytes.size != NONCE_LEN) throw QrFormatException("Taille de nonce invalide.")

        val compressed = compressZlib(payloadBytes)
        val flags: Byte
        val body: ByteArray
        if (compressed.size < payloadBytes.size) {
            flags = FLAG_ZLIB
            body = compressed
        } else {
            flags = FLAG_RAW
            body = payloadBytes
        }

        val key = deriveKey(cleanPin, saltBytes, iterations)
        val aad = ByteArray(aadTag.size + 1)
        System.arraycopy(aadTag, 0, aad, 0, aadTag.size)
        aad[aadTag.size] = flags

        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key, GCMParameterSpec(TAG_LEN_BITS, nonceBytes))
        cipher.updateAAD(aad)
        val ctAndTag = cipher.doFinal(body)

        val frame = ByteArray(1 + SALT_LEN + NONCE_LEN + ctAndTag.size)
        frame[0] = flags
        System.arraycopy(saltBytes, 0, frame, 1, SALT_LEN)
        System.arraycopy(nonceBytes, 0, frame, 1 + SALT_LEN, NONCE_LEN)
        System.arraycopy(ctAndTag, 0, frame, 1 + SALT_LEN + NONCE_LEN, ctAndTag.size)

        val encoded = Base64.getUrlEncoder().withoutPadding().encodeToString(frame)
        return prefix + encoded
    }

    private fun decryptEnvelope(
        encodedText: String,
        pin: String,
        prefix: String,
        aadTag: ByteArray,
        iterations: Int = PBKDF2_ITERATIONS,
    ): ByteArray {
        val cleanPin = validatePin(pin)
        val raw = encodedText.trim()
        if (!raw.startsWith(prefix)) {
            throw QrFormatException("Préfixe QR invalide (attendu $prefix).")
        }
        val b64Body = raw.substring(prefix.length).trim()
        if (b64Body.isEmpty()) throw QrFormatException("Contenu QR vide.")

        val frame = try {
            Base64.getUrlDecoder().decode(b64Body)
        } catch (e: Exception) {
            throw QrFormatException("Encodage base64url invalide.", e)
        }

        val minLen = 1 + SALT_LEN + NONCE_LEN + TAG_LEN_BYTES
        if (frame.size < minLen) throw QrFormatException("Charge QR tronquée ou invalide.")

        val flags = frame[0]
        if (flags != FLAG_RAW && flags != FLAG_ZLIB) {
            throw QrFormatException("Indicateur de compression inconnu ($flags).")
        }

        val salt = frame.copyOfRange(1, 1 + SALT_LEN)
        val nonce = frame.copyOfRange(1 + SALT_LEN, 1 + SALT_LEN + NONCE_LEN)
        val ctAndTag = frame.copyOfRange(1 + SALT_LEN + NONCE_LEN, frame.size)

        val key = deriveKey(cleanPin, salt, iterations)
        val aad = ByteArray(aadTag.size + 1)
        System.arraycopy(aadTag, 0, aad, 0, aadTag.size)
        aad[aadTag.size] = flags

        val plaintext = try {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(TAG_LEN_BITS, nonce))
            cipher.updateAAD(aad)
            cipher.doFinal(ctAndTag)
        } catch (e: AEADBadTagException) {
            throw QrAuthException("Code PIN incorrect ou QR code altéré.", e)
        } catch (e: Exception) {
            throw QrAuthException("Code PIN incorrect ou QR code altéré.", e)
        }

        return if (flags == FLAG_ZLIB) decompressZlib(plaintext) else plaintext
    }

    fun encryptKeysPayload(
        activeProvider: String,
        keyPools: Map<String, List<String>>,
        pin: String,
        openaiBaseUrl: String = DEFAULT_OPENAI_BASE_URL,
        salt: ByteArray? = null,
        nonce: ByteArray? = null,
        iterations: Int = PBKDF2_ITERATIONS,
    ): String {
        val normAct = LlmCommon.normalizeProviderId(activeProvider)
        val compactKeys = JSONObject()
        keyPools.forEach { (rawPid, keys) ->
            val pid = LlmCommon.normalizeProviderId(rawPid)
            val shortPid = PROV_TO_SHORT[pid] ?: return@forEach
            val cleaned = keys.map { it.trim() }.filter { it.isNotEmpty() }
            if (cleaned.isNotEmpty()) {
                compactKeys.put(shortPid, JSONArray().apply { cleaned.forEach { put(it) } })
            }
        }
        val compact = JSONObject()
            .put("v", 1)
            .put("p", PROV_TO_SHORT[normAct] ?: "g")
            .put("k", compactKeys)
        val cleanUrl = openaiBaseUrl.trim()
        if (cleanUrl.isNotEmpty() && cleanUrl.trimEnd('/') != DEFAULT_OPENAI_BASE_URL.trimEnd('/')) {
            compact.put("u", cleanUrl)
        }
        return encryptEnvelope(
            payloadBytes = compact.toString().toByteArray(Charsets.UTF_8),
            pin = pin,
            prefix = QR_PREFIX,
            aadTag = "TUX1".toByteArray(Charsets.UTF_8),
            salt = salt,
            nonce = nonce,
            iterations = iterations,
        )
    }

    fun decryptKeysPayload(
        qrText: String,
        pin: String,
        iterations: Int = PBKDF2_ITERATIONS,
    ): ImportedKeysPayload {
        val plaintext = decryptEnvelope(
            encodedText = qrText,
            pin = pin,
            prefix = QR_PREFIX,
            aadTag = "TUX1".toByteArray(Charsets.UTF_8),
            iterations = iterations,
        )
        val compact = try {
            JSONObject(String(plaintext, Charsets.UTF_8))
        } catch (e: Exception) {
            throw QrFormatException("Contenu JSON invalide après déchiffrement.", e)
        }
        return expandCompactKeysJson(compact)
    }

    private fun expandCompactKeysJson(compact: JSONObject): ImportedKeysPayload {
        if (compact.optInt("v", -1) != 1) {
            throw QrFormatException("Version de schéma QR non prise en charge.")
        }
        val rawPools = compact.optJSONObject("k") ?: throw QrFormatException("Section clés absente du QR code.")
        val expanded = linkedMapOf<String, List<String>>()
        val iter = rawPools.keys()
        while (iter.hasNext()) {
            val shortPid = iter.next()
            val pid = SHORT_TO_PROV[shortPid] ?: continue
            val arr = rawPools.optJSONArray(shortPid) ?: continue
            val list = buildList {
                for (i in 0 until arr.length()) {
                    val v = arr.optString(i, "").trim()
                    if (v.isNotEmpty()) add(v)
                }
            }
            if (list.isNotEmpty()) expanded[pid] = list
        }
        val activeShort = compact.optString("p", "g")
        val activeProvider = SHORT_TO_PROV[activeShort] ?: LlmCommon.PROVIDER_GEMINI
        val openaiUrl = compact.optString("u", "").trim()
        return ImportedKeysPayload(
            version = 1,
            activeProvider = activeProvider,
            providerApiKeyPools = expanded,
            openaiBaseUrl = openaiUrl,
        )
    }

    fun decryptFullBundle(
        encryptedBundle: String,
        pin: String,
        iterations: Int = PBKDF2_ITERATIONS,
    ): ImportedBundlePayload {
        val plaintext = decryptEnvelope(
            encodedText = encryptedBundle,
            pin = pin,
            prefix = BUNDLE_PREFIX,
            aadTag = "TUXBUNDLE1".toByteArray(Charsets.UTF_8),
            iterations = iterations,
        )
        val root = try {
            JSONObject(String(plaintext, Charsets.UTF_8))
        } catch (e: Exception) {
            throw QrFormatException("Bundle JSON invalide après déchiffrement.", e)
        }
        if (root.optInt("schema_version", -1) != 1) {
            throw QrFormatException("Version de bundle LAN non prise en charge.")
        }
        val keysObj = root.optJSONObject("keys") ?: throw QrFormatException("Section clés absente du bundle.")
        val portableObj = root.optJSONObject("portable_config") ?: JSONObject()
        return ImportedBundlePayload(
            keys = expandCompactKeysJson(keysObj),
            portableConfigJson = portableObj.toString(),
        )
    }

    fun fetchAndDecryptLanSync(
        pairingUrlOrQr: String,
        pin: String,
        httpClient: OkHttpClient = defaultLanClient,
        iterations: Int = PBKDF2_ITERATIONS,
    ): ImportedBundlePayload {
        val raw = pairingUrlOrQr.trim()
        val url = if (raw.startsWith(LAN_QR_PREFIX)) raw.substring(LAN_QR_PREFIX.length).trim() else raw
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            throw QrFormatException("URL de synchronisation Wi-Fi invalide.")
        }
        if (httpClient === defaultLanClient && !PrivacyBlacklist.isLocalOpenAiUrl(url)) {
            throw QrFormatException("Synchronisation Wi-Fi refusée : l'adresse doit être sur le réseau local.")
        }
        val req = Request.Builder().url(url).get().build()
        val resp = httpClient.newCall(req).execute()
        val code = resp.code
        val maxBodyBytes = 2 * 1024 * 1024
        val body = resp.use { r ->
            val stream = r.body?.byteStream() ?: return@use ""
            val out = ByteArrayOutputStream()
            val buf = ByteArray(8192)
            var total = 0
            while (true) {
                val n = stream.read(buf)
                if (n <= 0) break
                total += n
                if (total > maxBodyBytes) {
                    throw QrFormatException("Réponse de synchronisation locale trop volumineuse.")
                }
                out.write(buf, 0, n)
            }
            out.toString("UTF-8")
        }
        if (code == 410) throw QrTransferException("Ce lien de synchronisation a expiré ou a déjà été utilisé.")
        if (code == 403) throw QrAuthException("Jeton de synchronisation invalide ou verrouillé.")
        if (code != 200) throw QrTransferException("Échec de synchronisation locale (HTTP $code).")
        val obj = try {
            JSONObject(body)
        } catch (e: Exception) {
            throw QrFormatException("Réponse JSON de synchronisation locale invalide.", e)
        }
        val enc = obj.optString("encrypted_bundle", "")
        return decryptFullBundle(enc, pin, iterations = iterations)
    }

    private val defaultLanClient: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .proxy(java.net.Proxy.NO_PROXY)
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(6, TimeUnit.SECONDS)
            .followRedirects(false)
            .build()
    }
}
