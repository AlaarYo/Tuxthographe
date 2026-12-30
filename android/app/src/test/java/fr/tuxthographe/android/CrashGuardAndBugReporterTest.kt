package fr.tuxthographe.android

import fr.tuxthographe.android.core.BreadcrumbRecorder
import fr.tuxthographe.android.core.BugReportClient
import fr.tuxthographe.android.core.BugReporter
import fr.tuxthographe.android.core.CrashGuard
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File

class CrashGuardAndBugReporterTest {
    private lateinit var server: MockWebServer

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    @Test
    fun crashGuardWritesSanitizedV2JsonWithoutSecrets() {
        val dir = java.nio.file.Files.createTempDirectory("tux_crash_test_").toFile()
        try {
            val crumbs = BreadcrumbRecorder()
            crumbs.record("key used AIzaSyFakeKey12345678901234567890")
            val guard = CrashGuard(
                storageDir = dir,
                appVersion = "0.5.0-android-dev",
                platformSlug = "android",
                osDetail = "Android 15",
                breadcrumbs = crumbs,
                secretsProvider = { listOf("mySuperSecretToken42") },
            )
            val err = RuntimeException("boom sk-ant-api03-abcdef123456 and mySuperSecretToken42 at /home/alice/secret")
            val file = guard.writeCrash(err, threadName = "ime-worker")
            assertTrue(file.exists())
            assertTrue(guard.hasPendingCrash())
            val raw = file.readText(Charsets.UTF_8)
            assertFalse(raw.contains("AIzaSy"))
            assertFalse(raw.contains("sk-ant-"))
            assertFalse(raw.contains("mySuperSecretToken42"))
            assertFalse(raw.contains("/home/alice"))
            assertTrue(raw.contains("<USER_HOME>"))

            val json = guard.readPendingCrash()
            assertNotNull(json)
            assertEquals(2, json!!.getInt("schema_version"))
            assertEquals("crash", json.getString("type"))
            assertEquals("ime", json.getString("area"))
            assertFalse(json.has("reporter_contact")) // Q4.1 : 100 % anonyme
            guard.dismissPendingCrash()
            assertFalse(guard.hasPendingCrash())
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun enforcesStrict128KiBPayloadLimit() {
        val hugeStack = "at fr.tux.Class.method(File.kt:42)\n".repeat(8000)
        val payload = BugReporter.buildV2Payload(
            appVersion = "0.5.0-android-dev",
            summary = "Test cap",
            stacktrace = hugeStack,
        )
        val size = payload.toString().toByteArray(Charsets.UTF_8).size
        assertTrue("Payload $size > ${BugReporter.MAX_REPORT_BYTES}", size <= BugReporter.MAX_REPORT_BYTES)
    }

    @Test
    fun bugReportClientHandles201500AndEmptyUrlFallback() {
        val client = BugReportClient(appVersion = "0.5.0-android-dev")
        val payload = BugReporter.buildV2Payload(appVersion = "0.5.0-android-dev", summary = "Test send")

        // URL vide -> secours hors-ligne
        val offlineRes = client.sendReport("", payload)
        assertFalse(offlineRes.ok)
        assertTrue(offlineRes.offlineFallback)
        assertTrue(offlineRes.fallbackMarkdown.contains("Rapport Tuxthographe"))

        // HTTP 201
        server.enqueue(MockResponse().setResponseCode(201).setBody("""{"ok":true,"issue_number":42}"""))
        val okRes = client.sendReport(server.url("/report").toString(), payload)
        assertTrue(okRes.ok)
        assertEquals(42, okRes.issueNumber)

        // HTTP 500 -> secours hors-ligne
        server.enqueue(MockResponse().setResponseCode(500).setBody("err"))
        val errRes = client.sendReport(server.url("/report").toString(), payload)
        assertFalse(errRes.ok)
        assertTrue(errRes.offlineFallback)
    }

    @Test
    fun resolveWorkerUrlFallsBackToDefaultWorker() {
        assertEquals(BugReporter.DEFAULT_WORKER_URL, BugReporter.resolveWorkerUrl(""))
        assertEquals(BugReporter.DEFAULT_WORKER_URL, BugReporter.resolveWorkerUrl("   "))
        assertEquals("https://custom.example/report", BugReporter.resolveWorkerUrl("https://custom.example/report"))
    }
}
