package fr.tuxthographe.android

import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.local.GrammalecteEngine
import fr.tuxthographe.android.local.LocalModelCatalog
import fr.tuxthographe.android.local.ModelDownloadCore
import okhttp3.OkHttpClient
import okhttp3.Request
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.util.concurrent.TimeUnit

/**
 * Test réel **Grammalecte FR 2.3.0 dans QuickJS** (`quickjs-kt-jvm:1.0.0-alpha13`).
 * Télécharge et met en cache `grammalecte_fr-2.3.0.xpi` (SHA-256 vérifié) dans `build/test-cache/`.
 */
class GrammalecteQuickJsTest {
    private fun ensureCachedXpi(): File {
        val entry = LocalModelCatalog.grammalecteEntry(LocalModelCatalog.defaultEntries())
        val cacheDir = File("build/test-cache").apply { mkdirs() }
        val xpiFile = File(cacheDir, entry.filename)
        if (xpiFile.exists() && ModelDownloadCore.computeSha256Hex(xpiFile).equals(entry.sha256, ignoreCase = true)) {
            return xpiFile
        }
        val client = OkHttpClient.Builder()
            .connectTimeout(30, TimeUnit.SECONDS)
            .readTimeout(60, TimeUnit.SECONDS)
            .followRedirects(true)
            .build()
        val req = Request.Builder().url(entry.url).build()
        client.newCall(req).execute().use { resp ->
            check(resp.isSuccessful) { "Téléchargement XPI Grammalecte impossible (HTTP ${resp.code})" }
            val bytes = resp.body?.bytes() ?: error("Corps XPI vide")
            xpiFile.writeBytes(bytes)
        }
        val actualSha = ModelDownloadCore.computeSha256Hex(xpiFile)
        check(actualSha.equals(entry.sha256, ignoreCase = true)) {
            "SHA-256 Grammalecte invalide : $actualSha"
        }
        return xpiFile
    }

    @Test
    fun realGrammalecteRunsInQuickJsAndCorrectsFrenchCorpus() {
        val xpi = ensureCachedXpi()
        val modelsDir = Files.createTempDirectory("tux_gram_qjs").toFile()
        val engine = GrammalecteEngine { modelsDir }
        try {
            val extractStart = System.currentTimeMillis()
            GrammalecteEngine.extractGrammalecteArchive(xpi, modelsDir)
            val extractMs = System.currentTimeMillis() - extractStart
            assertTrue(GrammalecteEngine.isInstalledIn(modelsDir))

            // 1. Premier appel (charge QuickJS + dictionnaires)
            val warmRes = engine.correct("Je vait à la reunion demain svp.", modeName = "fast")
            assertEquals(LocalModelCatalog.ENGINE_CLASSIC_NO_AI, warmRes.engineKind)
            assertEquals(LlmCommon.PROVIDER_LOCAL_GRAMMALECTE, warmRes.provider)
            assertTrue(warmRes.fallbackNote.contains("sans IA"))
            assertTrue("reunion devrait être corrigé en réunion : ${warmRes.text}", warmRes.text.contains("réunion"))
            assertFalse("Réunion majuscule non souhaitée : ${warmRes.text}", warmRes.text.contains("Réunion"))
            assertTrue("Abréviation svp protégée : ${warmRes.text}", warmRes.text.contains("svp"))

            // 2. Mode reformulation : mention explicite "pas de reformulation possible"
            val refRes = engine.correct("Je suit content de te voir.", modeName = "reformulate")
            assertEquals(LocalModelCatalog.ENGINE_CLASSIC_NO_AI, refRes.engineKind)
            assertTrue(refRes.fallbackNote.contains("pas de reformulation"))

            // 3. Corpus français avec vraies fautes + éléments protégés
            val cases = listOf(
                "Je suit très content." to listOf("suis"),
                "Ils vont mangé ensemble ce soir." to listOf("manger"),
                "Il a oublier son téléphone sur la table." to listOf("oublié"),
                "Merci de regardé le lien https://example.com svp." to listOf("https://example.com", "svp"),
                "Teste `print('bonjour')` avec Tuxthographe." to listOf("`print('bonjour')`", "Tuxthographe"),
                "Ceci est une tres belle journée." to listOf("très"),
                "Nous avons recu votre message." to listOf("reçu"),
                "Je ne sais pas si cest possible." to listOf("c'est", "c’est"),
                "Il faut etre patient." to listOf("être"),
                "Les enfant jouent dans le jardin." to listOf("enfants"),
                "Tu peu venir demain ?" to listOf("peux"),
                "On se retrouve apres le travail." to listOf("après"),
            )
            var totalLatencyMs = 0L
            var passed = 0
            for ((input, expectedAny) in cases) {
                val r = engine.correct(input, modeName = "fast", personalDictionary = listOf("Tuxthographe"))
                totalLatencyMs += r.latencyMs
                val ok = expectedAny.any { r.text.contains(it) }
                println("GRAMMALECTE QJS: \"$input\" -> \"${r.text}\" (${r.latencyMs} ms) [${if (ok) "OK" else "NOTE"}]")
                if (ok) passed++
            }
            val avgMs = totalLatencyMs.toDouble() / cases.size
            val memMb = engine.getMemoryUsageBytes() / (1024.0 * 1024.0)
            println("GRAMMALECTE QJS SUMMARY: extract=${extractMs}ms warm=${warmRes.latencyMs}ms avg=${"%.1f".format(avgMs)}ms mem=${"%.1f".format(memMb)}Mo passed=$passed/${cases.size}")

            assertTrue("Au moins 10/12 phrases françaises corrigées (obtenu $passed/${cases.size})", passed >= 10)
            assertTrue("Mémoire QuickJS < 192 Mo (obtenu ${"%.1f".format(memMb)} Mo)", memMb < 192.0)

            // 4. unload() libère QuickJS sans fermer l'executor (permet une réutilisation après réinstallation)
            engine.unload()
            val afterUnload = engine.correct("Je suit de retour.", modeName = "fast")
            assertTrue("Correction après unload() doit réussir : ${afterUnload.text}", afterUnload.text.contains("suis"))
        } finally {
            engine.close()
            modelsDir.deleteRecursively()
        }
    }
}
