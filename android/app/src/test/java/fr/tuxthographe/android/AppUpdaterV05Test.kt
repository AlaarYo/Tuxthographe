package fr.tuxthographe.android

import fr.tuxthographe.android.updater.AppUpdater
import fr.tuxthographe.android.updater.SemVer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class AppUpdaterV05Test {
    @Test
    fun semVerOrderingAndNoDowngrade() {
        assertTrue(SemVer.isNewerVersion("0.5.0", "0.5.0-android-dev"))
        assertTrue(SemVer.isNewerVersion("v0.6.0", "0.5.0"))
        assertTrue(SemVer.isNewerVersion("0.5.0-beta.2", "0.5.0-beta.1"))
        assertFalse(SemVer.isNewerVersion("0.4.0", "0.5.0"))
        assertFalse(SemVer.isNewerVersion("0.5.0", "0.5.0"))
        assertTrue(SemVer.isNewerVersion("0.5.0-202612271315", "0.5.0-202612271314"))
        assertNull(SemVer.parse("not-a-version"))
    }

    @Test
    fun bulleEditionSuffixDoesNotTriggerFalseUpdateLoop() {
        assertFalse(
            AppUpdater.isUpdateAvailable(
                remoteVersionCode = 15,
                remoteVersionName = "v0.5.0",
                currentVersionCode = 15,
                currentVersionName = "0.5.0-bulle",
            )
        )
        assertTrue(
            AppUpdater.isUpdateAvailable(
                remoteVersionCode = 16,
                remoteVersionName = "v0.5.1",
                currentVersionCode = 15,
                currentVersionName = "0.5.0-bulle",
            )
        )
    }

    @Test
    fun respectsIgnoredVersionAndPrereleaseFilter() {
        val json = """
            [
              {
                "tag_name": "android-v0.6.0-beta.1",
                "prerelease": true,
                "draft": false,
                "body": "versionCode: 20",
                "assets": [{"name": "Tuxthographe-standard.apk", "browser_download_url": "https://example.com/beta.apk"}]
              },
              {
                "tag_name": "android-v0.5.1",
                "prerelease": false,
                "draft": false,
                "body": "versionCode: 16",
                "assets": [
                  {"name": "Tuxthographe-standard.apk", "browser_download_url": "https://example.com/stable.apk"},
                  {"name": "SHA256SUMS.txt", "browser_download_url": "https://example.com/SHA256SUMS.txt"}
                ]
              }
            ]
        """.trimIndent()
        val stable = AppUpdater.parseGitHubReleases(json, currentVersionCode = 14, currentVersionName = "0.5.0-android-dev", includePrereleases = false)
        assertNotNull(stable)
        assertEquals("android-v0.5.1", stable!!.versionName)
        assertTrue(stable.isUpdateAvailable)
        assertEquals("https://example.com/SHA256SUMS.txt", stable.sha256SumsUrl)

        val withBeta = AppUpdater.parseGitHubReleases(json, currentVersionCode = 14, currentVersionName = "0.5.0-android-dev", includePrereleases = true)
        assertEquals("android-v0.6.0-beta.1", withBeta!!.versionName)

        val ignored = AppUpdater.parseGitHubReleases(json, currentVersionCode = 14, currentVersionName = "0.5.0-android-dev", ignoredVersion = "android-v0.5.1")
        assertFalse(ignored!!.isUpdateAvailable)
    }

    @Test
    fun parsesAndVerifiesSha256Sums() {
        val tmp = File.createTempFile("tux_sha_", ".apk")
        try {
            tmp.writeText("hello tux apk", Charsets.UTF_8)
            val realHash = AppUpdater.computeFileSha256(tmp)
            val sumsText = "$realHash  Tuxthographe-standard.apk\n0000000000000000000000000000000000000000000000000000000000000000  other.apk\n"
            val parsed = AppUpdater.parseSha256Sums(sumsText)
            assertEquals(realHash, parsed["Tuxthographe-standard.apk"])
            assertTrue(AppUpdater.verifyFileSha256(tmp, realHash))
            assertFalse(AppUpdater.verifyFileSha256(tmp, "f".repeat(64)))
        } finally {
            tmp.delete()
        }
    }

    @Test
    fun semverEqualsIgnoresBuildMetadata() {
        val a = SemVer.parse("1.0.0+build.1")
        val b = SemVer.parse("1.0.0+build.2")
        assertEquals(a, b)
        assertEquals(a.hashCode(), b.hashCode())
        assertEquals(0, a!!.compareTo(b!!))
    }
}
