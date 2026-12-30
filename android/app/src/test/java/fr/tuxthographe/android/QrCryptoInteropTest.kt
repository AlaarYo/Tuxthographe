package fr.tuxthographe.android

import fr.tuxthographe.android.core.QrAuthException
import fr.tuxthographe.android.core.QrCrypto
import fr.tuxthographe.android.core.QrFormatException
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test
import java.io.File

class QrCryptoInteropTest {
    private fun loadPythonTestVector(): JSONObject {
        val candidates = listOf(
            File("../tests/fixtures/qr_crypto_test_vector.json"),
            File("../../tests/fixtures/qr_crypto_test_vector.json"),
            File("tests/fixtures/qr_crypto_test_vector.json"),
        )
        val file = candidates.firstOrNull { it.exists() }
            ?: error("Vecteur qr_crypto_test_vector.json introuvable depuis ${File(".").absolutePath}")
        return JSONObject(file.readText(Charsets.UTF_8))
    }

    @Test
    fun decryptsExactPythonGeneratedTestVector() {
        val vec = loadPythonTestVector()
        val qrString = vec.getString("qr_string")
        val pin = vec.getString("pin")
        val expected = vec.getJSONObject("expected")

        // Vérifie que rien n'est en clair dans la chaîne QR
        assertFalse(qrString.contains("FAKE_GEMINI_INTEROP_KEY_01"))
        assertFalse(qrString.contains("FAKE_CLAUDE_INTEROP_KEY_02"))

        val decoded = QrCrypto.decryptKeysPayload(qrString, pin)
        assertEquals(expected.getString("active_provider"), decoded.activeProvider)
        assertEquals(listOf("FAKE_GEMINI_INTEROP_KEY_01"), decoded.providerApiKeyPools["gemini"])
        assertEquals(listOf("FAKE_CLAUDE_INTEROP_KEY_02"), decoded.providerApiKeyPools["claude"])
        assertEquals(listOf("FAKE_OPENAI_INTEROP_KEY_03"), decoded.providerApiKeyPools["openai_compatible"])
    }

    @Test(expected = QrAuthException::class)
    fun rejectsWrongPin() {
        val vec = loadPythonTestVector()
        QrCrypto.decryptKeysPayload(vec.getString("qr_string"), "000000")
    }

    @Test(expected = QrAuthException::class)
    fun rejectsTamperedPayload() {
        val vec = loadPythonTestVector()
        val raw = vec.getString("qr_string")
        val last = raw.last()
        val flipped = if (last == 'A') 'B' else 'A'
        QrCrypto.decryptKeysPayload(raw.dropLast(1) + flipped, vec.getString("pin"))
    }

    @Test(expected = QrFormatException::class)
    fun rejectsInvalidPinFormat() {
        QrCrypto.validatePin("12ab")
    }

    @Test
    fun roundTripEncryptDecryptMatches() {
        val pools = mapOf(
            "gemini" to listOf("FAKE_GEM_1", "FAKE_GEM_2"),
            "claude" to listOf("FAKE_CLAUDE_1"),
        )
        val qr = QrCrypto.encryptKeysPayload(
            activeProvider = "claude",
            keyPools = pools,
            pin = "739154",
            iterations = 5_000,
        )
        val out = QrCrypto.decryptKeysPayload(qr, "739154", iterations = 5_000)
        assertEquals("claude", out.activeProvider)
        assertEquals(listOf("FAKE_GEM_1", "FAKE_GEM_2"), out.providerApiKeyPools["gemini"])
        assertEquals(listOf("FAKE_CLAUDE_1"), out.providerApiKeyPools["claude"])
    }
}
