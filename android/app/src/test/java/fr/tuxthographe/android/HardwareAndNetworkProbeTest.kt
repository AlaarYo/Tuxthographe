package fr.tuxthographe.android

import fr.tuxthographe.android.local.HardwareProbe
import fr.tuxthographe.android.local.ModelStorageManager
import fr.tuxthographe.android.local.NetworkProbe
import fr.tuxthographe.android.local.NetworkState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.file.Files

class HardwareAndNetworkProbeTest {
    @Test
    fun hardwareRecommendationMatrixMatchesThreeTiers() {
        val phone4gb = HardwareProbe.evaluate(ramTotalMb = 4096, ramAvailableMb = 1800, isArm64 = true)
        assertEquals(HardwareProbe.TIER_CLASSIQUE, phone4gb.recommendedTier)
        assertFalse(phone4gb.canRunHeavyLocalAi)
        assertTrue(phone4gb.summaryFr.contains("sans IA"))

        val phoneArmv7 = HardwareProbe.evaluate(ramTotalMb = 8192, ramAvailableMb = 4096, isArm64 = false)
        assertEquals(HardwareProbe.TIER_CLASSIQUE, phoneArmv7.recommendedTier)
        assertFalse(phoneArmv7.canRunHeavyLocalAi)

        val phoneLowRam = HardwareProbe.evaluate(ramTotalMb = 6144, ramAvailableMb = 2500, isArm64 = true, isLowRamDevice = true)
        assertEquals(HardwareProbe.TIER_CLASSIQUE, phoneLowRam.recommendedTier)
        assertFalse(phoneLowRam.canRunHeavyLocalAi)

        // Téléphone 6 Go nominal (≈ 5,5 Go réels mesurés sur M2101K6G) -> classé classique pour éviter le LMK
        val phone6gbReal = HardwareProbe.evaluate(ramTotalMb = 5500, ramAvailableMb = 1700, isArm64 = true, hasVulkan = true)
        assertEquals(HardwareProbe.TIER_CLASSIQUE, phone6gbReal.recommendedTier)
        assertFalse(phone6gbReal.canRunHeavyLocalAi)

        val phone8gb = HardwareProbe.evaluate(ramTotalMb = 8192, ramAvailableMb = 4500, isArm64 = true, hasVulkan = true)
        assertEquals(HardwareProbe.TIER_EQUILIBRE, phone8gb.recommendedTier)
        assertTrue(phone8gb.canRunHeavyLocalAi)
        assertTrue(phone8gb.summaryFr.contains("équilibrée"))

        val phone8gbTight = HardwareProbe.evaluate(ramTotalMb = 8192, ramAvailableMb = 1500, isArm64 = true, hasVulkan = true)
        assertTrue(phone8gbTight.summaryFr.contains("mémoire libre faible"))

        val phone12gb = HardwareProbe.evaluate(ramTotalMb = 12288, ramAvailableMb = 7200, isArm64 = true, hasVulkan = true)
        assertEquals(HardwareProbe.TIER_PUISSANT, phone12gb.recommendedTier)
        assertTrue(phone12gb.canRunHeavyLocalAi)
        assertTrue(phone12gb.summaryFr.contains("puissante"))

        val overridden = HardwareProbe.evaluate(
            ramTotalMb = 12288,
            ramAvailableMb = 7200,
            isArm64 = true,
            overrideTier = HardwareProbe.TIER_EQUILIBRE,
        )
        assertEquals(HardwareProbe.TIER_PUISSANT, overridden.recommendedTier)
        assertEquals(HardwareProbe.TIER_EQUILIBRE, overridden.effectiveTier)
        assertTrue(overridden.summaryFr.contains("choix manuel"))
    }

    @Test
    fun batterySaverRespectsChargingOsOnlyAndThreshold() {
        val low = HardwareProbe.evaluate(ramTotalMb = 8192, ramAvailableMb = 4000, isArm64 = true, batteryPct = 15, isCharging = false, powerSaveMode = false)
        assertTrue(HardwareProbe.isBatterySaverTriggered(low, enabled = true, osOnly = false, thresholdPct = 20))
        assertFalse(HardwareProbe.isBatterySaverTriggered(low, enabled = true, osOnly = true, thresholdPct = 20))
        assertFalse(HardwareProbe.isBatterySaverTriggered(low, enabled = false, osOnly = false, thresholdPct = 20))

        val charging = low.copy(isCharging = true, powerSaveMode = true)
        assertFalse(HardwareProbe.isBatterySaverTriggered(charging, enabled = true, osOnly = false, thresholdPct = 20))

        val osSave = low.copy(batteryPct = 60, powerSaveMode = true)
        assertTrue(HardwareProbe.isBatterySaverTriggered(osSave, enabled = true, osOnly = true, thresholdPct = 20))
    }

    @Test
    fun networkProbeDetectsMeteredAndCellularWarnings() {
        val wifi = NetworkState(isOnline = true, isMetered = false, transport = NetworkProbe.TRANSPORT_WIFI)
        assertFalse(NetworkProbe.shouldWarnOnDownload(wifi))
        assertTrue(NetworkProbe.describeForUser(wifi).contains("Wi-Fi illimité"))

        val cell = NetworkState(isOnline = true, isMetered = true, transport = NetworkProbe.TRANSPORT_CELLULAR)
        assertTrue(NetworkProbe.shouldWarnOnDownload(cell))
        assertTrue(NetworkProbe.describeForUser(cell).contains("4G"))

        val meteredWifi = NetworkState(isOnline = true, isMetered = true, transport = NetworkProbe.TRANSPORT_WIFI_METERED)
        assertTrue(NetworkProbe.shouldWarnOnDownload(meteredWifi))

        val offline = NetworkState(isOnline = false, isMetered = false, transport = NetworkProbe.TRANSPORT_OFFLINE)
        assertTrue(NetworkProbe.describeForUser(offline).contains("Hors-ligne"))
    }

    @Test
    fun storageManagerChecksSpaceMovesAtomicallyAndDeletesAll() {
        assertTrue(ModelStorageManager.hasEnoughSpace(freeBytes = 500L * 1024 * 1024, requiredBytes = 100L * 1024 * 1024))
        assertFalse(ModelStorageManager.hasEnoughSpace(freeBytes = 200L * 1024 * 1024, requiredBytes = 100L * 1024 * 1024))
        assertTrue(ModelStorageManager.SD_CARD_HONEST_NOTE.contains("premier chargement"))

        val src = Files.createTempDirectory("tux_src").toFile()
        val dst = Files.createTempDirectory("tux_dst").toFile()
        try {
            val nested = src.resolve("sub/model.bin")
            nested.parentFile?.mkdirs()
            val payload = ByteArray(1024) { (it % 127).toByte() }
            nested.writeBytes(payload)

            assertEquals(1024L, ModelStorageManager.computeInstalledBytes(src))

            // Échec propre si espace insuffisant (source intacte)
            val failMove = ModelStorageManager.moveModelsDirectory(
                sourceDir = src,
                targetDir = dst,
                freeBytesProvider = { 10L },
            )
            assertTrue(failMove.isFailure)
            assertTrue(nested.exists())

            // Déplacement réussi
            val okMove = ModelStorageManager.moveModelsDirectory(
                sourceDir = src,
                targetDir = dst,
                freeBytesProvider = { 500L * 1024 * 1024 },
            )
            assertTrue(okMove.isSuccess)
            assertEquals(1, okMove.getOrNull())
            assertFalse(nested.exists())
            assertTrue(dst.resolve("sub/model.bin").exists())
            assertEquals(payload.toList(), dst.resolve("sub/model.bin").readBytes().toList())

            assertTrue(ModelStorageManager.deleteAllModels(dst))
            assertEquals(0L, ModelStorageManager.computeInstalledBytes(dst))
        } finally {
            src.deleteRecursively()
            dst.deleteRecursively()
        }
    }
}
