package fr.tuxthographe.android

import fr.tuxthographe.android.local.DownloadCancelledException
import fr.tuxthographe.android.local.DownloadPausedException
import fr.tuxthographe.android.local.GrammalecteEngine
import fr.tuxthographe.android.local.HardwareProbe
import fr.tuxthographe.android.local.InsufficientStorageException
import fr.tuxthographe.android.local.IntegrityCheckException
import fr.tuxthographe.android.local.LocalModelCatalog
import fr.tuxthographe.android.local.LocalModelEntry
import fr.tuxthographe.android.local.ModelDownloadCore
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.io.FileOutputStream
import java.nio.file.Files
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class LocalModelDownloadAndCatalogTest {
    private lateinit var server: MockWebServer
    private lateinit var tempDir: File

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
        tempDir = Files.createTempDirectory("tux_dl_test").toFile()
    }

    @After
    fun tearDown() {
        server.shutdown()
        tempDir.deleteRecursively()
    }

    private fun sha256(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    private fun makeEntry(
        bytes: ByteArray,
        expectedSha: String = sha256(bytes),
        filename: String = "test_model.litertlm",
    ): LocalModelEntry = LocalModelEntry(
        id = "test-model",
        tier = HardwareProbe.TIER_EQUILIBRE,
        name = "Test Model",
        description = "Modèle de test",
        engineKind = LocalModelCatalog.ENGINE_LOCAL_LLM,
        format = LocalModelCatalog.FORMAT_LITERTLM,
        url = server.url("/$filename").toString(),
        filename = filename,
        sizeBytes = bytes.size.toLong(),
        sha256 = expectedSha,
        minRamMb = 4096,
        requiresArm64 = true,
        recommended = true,
    )

    @Test
    fun parsesAndroidManifestAssetAndRespectsSimpleModeVisibility() {
        val assetFile = File("src/main/assets/android_models_manifest.json")
        assertTrue("android_models_manifest.json introuvable", assetFile.exists())
        val entries = LocalModelCatalog.parseManifestJson(assetFile.readText(Charsets.UTF_8))
        assertEquals(5, entries.size)
        entries.forEach { entry ->
            assertEquals(64, entry.sha256.length)
            assertTrue(entry.sizeBytes > 0L)
            assertTrue(entry.url.startsWith("https://"))
        }

        val simple4gb = LocalModelCatalog.visibleEntries(entries, advancedMode = false, canRunHeavyLocalAi = false)
        assertEquals(1, simple4gb.size)
        assertEquals("grammalecte-js-2.3", simple4gb.first().id)

        val simple8gb = LocalModelCatalog.visibleEntries(entries, advancedMode = false, canRunHeavyLocalAi = true)
        assertEquals(3, simple8gb.size)

        val adv = LocalModelCatalog.visibleEntries(entries, advancedMode = true, canRunHeavyLocalAi = false)
        assertEquals(5, adv.size)
    }

    @Test
    fun downloadsAndVerifiesSha256AndResumesWithHttp206() {
        val data = ByteArray(100_000) { (it * 31 % 251).toByte() }
        val splitAt = 40_000
        val partFile = File(tempDir, "test_model.litertlm.part")
        partFile.writeBytes(data.copyOfRange(0, splitAt))

        server.enqueue(
            MockResponse()
                .setResponseCode(206)
                .setHeader("Content-Range", "bytes $splitAt-${data.size - 1}/${data.size}")
                .setBody(Buffer().write(data.copyOfRange(splitAt, data.size)))
        )

        val core = ModelDownloadCore(freeBytesProvider = { 500L * 1024 * 1024 })
        val out = core.downloadModel(makeEntry(data), tempDir)
        assertTrue(out.exists())
        assertEquals(data.size.toLong(), out.length())
        assertEquals("bytes=$splitAt-", server.takeRequest().getHeader("Range"))
    }

    @Test
    fun pauseKeepsPartFileAndCancelDeletesPartFile() {
        val data = ByteArray(256_000) { (it % 127).toByte() }
        val entry = makeEntry(data)
        val partFile = File(tempDir, "${entry.filename}.part")

        server.enqueue(MockResponse().setResponseCode(200).setBody(Buffer().write(data)))
        val core = ModelDownloadCore(freeBytesProvider = { 500L * 1024 * 1024 })
        val paused = AtomicBoolean(true)
        var gotPause = false
        try {
            core.downloadModel(entry, tempDir, isPaused = { paused.get() })
        } catch (_: DownloadPausedException) {
            gotPause = true
        }
        assertTrue(gotPause)
        assertTrue(partFile.exists())

        server.enqueue(MockResponse().setResponseCode(200).setBody(Buffer().write(data)))
        var gotCancel = false
        try {
            core.downloadModel(entry, tempDir, isCancelled = { true })
        } catch (_: DownloadCancelledException) {
            gotCancel = true
        }
        assertTrue(gotCancel)
        assertFalse(partFile.exists())
    }

    @Test
    fun rejectsCorruptedSha256AndInsufficientDiskSpace() {
        val data = "hello corrupted model".toByteArray(Charsets.UTF_8)
        val badEntry = makeEntry(data, expectedSha = "0".repeat(64))
        server.enqueue(MockResponse().setResponseCode(200).setBody(Buffer().write(data)))
        val core = ModelDownloadCore(freeBytesProvider = { 500L * 1024 * 1024 })
        var integrityFailed = false
        try {
            core.downloadModel(badEntry, tempDir)
        } catch (_: IntegrityCheckException) {
            integrityFailed = true
        }
        assertTrue(integrityFailed)
        assertFalse(File(tempDir, "${badEntry.filename}.part").exists())

        val tightCore = ModelDownloadCore(freeBytesProvider = { 1024L })
        var noSpace = false
        try {
            tightCore.downloadModel(makeEntry(data), tempDir)
        } catch (_: InsufficientStorageException) {
            noSpace = true
        }
        assertTrue(noSpace)
    }

    @Test
    fun grammalecteExtractorBlocksZipSlip() {
        val evilZip = File(tempDir, "evil.xpi")
        ZipOutputStream(FileOutputStream(evilZip)).use { zos ->
            zos.putNextEntry(ZipEntry("../escape.js"))
            zos.write("alert(1)".toByteArray(Charsets.UTF_8))
            zos.closeEntry()
        }
        var blocked = false
        try {
            GrammalecteEngine.extractGrammalecteArchive(evilZip, tempDir)
        } catch (_: SecurityException) {
            blocked = true
        }
        assertTrue("Zip Slip aurait dû être bloqué", blocked)
    }

    @Test
    fun downloaderBlocksPathTraversalAndStorageRejectsNestedMove() {
        val evilEntry = makeEntry("data".toByteArray(), filename = "../escape.litertlm")
        val core = ModelDownloadCore(freeBytesProvider = { 500L * 1024 * 1024 })
        var traversalBlocked = false
        try {
            core.downloadModel(evilEntry, tempDir)
        } catch (_: SecurityException) {
            traversalBlocked = true
        }
        assertTrue("Path traversal sur entry.filename doit être bloqué", traversalBlocked)

        val nestedDst = File(tempDir, "subdir")
        val moveRes = fr.tuxthographe.android.local.ModelStorageManager.moveModelsDirectory(
            sourceDir = tempDir,
            targetDir = nestedDst,
            freeBytesProvider = { 500L * 1024 * 1024 },
        )
        assertTrue("Déplacement vers un sous-dossier imbriqué doit échouer", moveRes.isFailure)
    }
}
