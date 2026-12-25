package fr.tuxthographe.android

import fr.tuxthographe.android.updater.AppUpdater
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AppUpdaterTest {
    @Test
    fun parsesLanManifestAndResolvesRelativeApkUrl() {
        val json = """
            {
              "versionCode": 4,
              "versionName": "0.3.1-android-test",
              "apkUrl": "tuxthographe-android.apk",
              "builtAt": "2026-12-24T21:00:00Z",
              "changelog": "Fix bulle Gboard"
            }
        """.trimIndent()
        val info = AppUpdater.parseLanManifest(
            manifestUrl = "http://192.168.1.25:8765/manifest.json",
            json = json,
            currentVersionCode = 2,
            currentVersionName = "0.3.0-android-test",
        )
        assertEquals("http://192.168.1.25:8765/tuxthographe-android.apk", info.apkUrl)
        assertTrue(info.isUpdateAvailable)
        assertEquals(4, info.versionCode)
    }

    @Test
    fun parsesGitHubReleasesAndSkipsDraftsOrReleasesWithoutApk() {
        val json = """
            [
              {"tag_name": "desktop-v0.3", "draft": false, "assets": [{"name": "tux.zip", "browser_download_url": "https://example.com/tux.zip"}]},
              {"tag_name": "android-v0.4", "draft": true, "assets": [{"name": "app.apk", "browser_download_url": "https://example.com/draft.apk"}]},
              {
                "tag_name": "android-v0.3.2",
                "draft": false,
                "body": "Améliorations\nversionCode: 5",
                "published_at": "2026-12-24T20:00:00Z",
                "assets": [{"name": "Tuxthographe-android-debug.apk", "browser_download_url": "https://example.com/Tuxthographe-android-debug.apk"}]
              }
            ]
        """.trimIndent()
        val info = AppUpdater.parseGitHubReleases(json, currentVersionCode = 5, currentVersionName = "0.3.2")
        assertNotNull(info)
        assertEquals("android-v0.3.2", info!!.versionName)
        assertEquals(5, info.versionCode)
        assertEquals("https://example.com/Tuxthographe-android-debug.apk", info.apkUrl)
        assertFalse(info.isUpdateAvailable)
    }

    @Test
    fun selectsStandardOrBulleApkBasedOnEdition() {
        val json = """
            [
              {
                "tag_name": "android-v0.3.1",
                "draft": false,
                "body": "versionCode: 9",
                "assets": [
                  {"name": "Tuxthographe-android-bulle-debug.apk", "browser_download_url": "https://example.com/bulle.apk"},
                  {"name": "Tuxthographe-android-debug.apk", "browser_download_url": "https://example.com/standard.apk"}
                ]
              }
            ]
        """.trimIndent()
        val std = AppUpdater.parseGitHubReleases(json, currentVersionCode = 8, currentVersionName = "0.3.0", preferBulleEdition = false)
        val bulle = AppUpdater.parseGitHubReleases(json, currentVersionCode = 8, currentVersionName = "0.3.0", preferBulleEdition = true)
        assertEquals("https://example.com/standard.apk", std!!.apkUrl)
        assertTrue(std.isUpdateAvailable)
        assertEquals("https://example.com/bulle.apk", bulle!!.apkUrl)
        assertTrue(bulle.isUpdateAvailable)
    }
}
