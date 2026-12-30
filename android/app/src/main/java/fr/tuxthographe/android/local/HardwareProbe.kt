package fr.tuxthographe.android.local

import android.app.ActivityManager
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.BatteryManager
import android.os.Build
import android.os.PowerManager
import kotlin.math.roundToInt

/**
 * Sonde matériel Android (RAM, ABI ARM64, Vulkan, batterie, mode économie).
 * La logique de recommandation sur 3 paliers est 100 % pure et testable en JUnit.
 */
data class HardwareProfile(
    val ramTotalMb: Long,
    val ramAvailableMb: Long,
    val isArm64: Boolean,
    val hasVulkan: Boolean,
    val isLowRamDevice: Boolean,
    val batteryPct: Int,
    val isCharging: Boolean,
    val powerSaveMode: Boolean,
    val recommendedTier: String,
    val effectiveTier: String,
    val canRunHeavyLocalAi: Boolean,
    val summaryFr: String,
)

object HardwareProbe {
    const val TIER_CLASSIQUE = "classique"
    const val TIER_EQUILIBRE = "equilibre"
    const val TIER_PUISSANT = "puissant"

    val VALID_TIERS: Set<String> = setOf(TIER_CLASSIQUE, TIER_EQUILIBRE, TIER_PUISSANT)

    fun recommendTier(
        ramTotalMb: Long,
        isArm64: Boolean,
        isLowRamDevice: Boolean = false,
    ): String {
        if (isLowRamDevice || !isArm64 || ramTotalMb < 6_500L) return TIER_CLASSIQUE
        if (ramTotalMb >= 10_000L) return TIER_PUISSANT
        return TIER_EQUILIBRE
    }

    fun evaluate(
        ramTotalMb: Long,
        ramAvailableMb: Long,
        isArm64: Boolean,
        hasVulkan: Boolean = false,
        isLowRamDevice: Boolean = false,
        batteryPct: Int = 100,
        isCharging: Boolean = false,
        powerSaveMode: Boolean = false,
        overrideTier: String = "",
    ): HardwareProfile {
        val recommended = recommendTier(ramTotalMb, isArm64, isLowRamDevice)
        val normOverride = overrideTier.trim().lowercase()
        val effective = if (normOverride in VALID_TIERS) normOverride else recommended
        val canRunHeavy = isArm64 && !isLowRamDevice && ramTotalMb >= 6_500L

        val ramTotalGb = (ramTotalMb / 1024.0 * 10.0).roundToInt() / 10.0
        val ramFreeGb = (ramAvailableMb.coerceAtLeast(0L) / 1024.0 * 10.0).roundToInt() / 10.0
        val archLabel = if (isArm64) "64 bits" else "32 bits"
        val gpuLabel = if (hasVulkan) " · accélération graphique" else ""
        val tierLabel = when (effective) {
            TIER_PUISSANT -> "IA locale puissante recommandée"
            TIER_EQUILIBRE -> "IA locale équilibrée recommandée"
            else -> "correction classique sans IA recommandée"
        }
        val extraOverride = if (normOverride in VALID_TIERS && normOverride != recommended) {
            " (choix manuel)"
        } else {
            ""
        }
        val lowFreeNote = if (canRunHeavy && ramAvailableMb in 1L..1_799L) {
            " (mémoire libre faible)"
        } else {
            ""
        }
        val summary = "Téléphone détecté : $ramTotalGb Go RAM ($ramFreeGb Go libre), $archLabel$gpuLabel → $tierLabel$extraOverride$lowFreeNote."
        return HardwareProfile(
            ramTotalMb = ramTotalMb.coerceAtLeast(0L),
            ramAvailableMb = ramAvailableMb.coerceAtLeast(0L),
            isArm64 = isArm64,
            hasVulkan = hasVulkan,
            isLowRamDevice = isLowRamDevice,
            batteryPct = batteryPct.coerceIn(0, 100),
            isCharging = isCharging,
            powerSaveMode = powerSaveMode,
            recommendedTier = recommended,
            effectiveTier = effective,
            canRunHeavyLocalAi = canRunHeavy,
            summaryFr = summary,
        )
    }

    fun isBatterySaverTriggered(
        profile: HardwareProfile,
        enabled: Boolean,
        osOnly: Boolean,
        thresholdPct: Int,
    ): Boolean {
        if (!enabled) return false
        if (profile.isCharging) return false
        if (profile.powerSaveMode) return true
        if (osOnly) return false
        return profile.batteryPct <= thresholdPct.coerceIn(5, 50)
    }

    fun probe(context: Context, overrideTier: String = ""): HardwareProfile {
        val am = context.getSystemService(Context.ACTIVITY_SERVICE) as? ActivityManager
        val memInfo = ActivityManager.MemoryInfo()
        var totalMb = 4_096L
        var availMb = 1_536L
        var isLowRam = false
        if (am != null) {
            am.getMemoryInfo(memInfo)
            totalMb = (memInfo.totalMem / (1024L * 1024L)).coerceAtLeast(512L)
            availMb = (memInfo.availMem / (1024L * 1024L)).coerceAtLeast(0L)
            isLowRam = am.isLowRamDevice
        }

        val isArm64 = try {
            Build.SUPPORTED_64_BIT_ABIS.any { it.equals("arm64-v8a", ignoreCase = true) }
        } catch (_: Exception) {
            false
        }

        val hasVulkan = try {
            context.packageManager.hasSystemFeature(PackageManager.FEATURE_VULKAN_HARDWARE_LEVEL, 0)
        } catch (_: Exception) {
            false
        }

        var batteryPct = 100
        var isCharging = false
        try {
            val batteryIntent = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
            if (batteryIntent != null) {
                val level = batteryIntent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
                val scale = batteryIntent.getIntExtra(BatteryManager.EXTRA_SCALE, -1)
                if (level >= 0 && scale > 0) {
                    batteryPct = ((level * 100f) / scale.toFloat()).roundToInt().coerceIn(0, 100)
                }
                val status = batteryIntent.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
                isCharging = status == BatteryManager.BATTERY_STATUS_CHARGING ||
                    status == BatteryManager.BATTERY_STATUS_FULL
            }
        } catch (_: Exception) {
        }

        val powerSave = try {
            val pm = context.getSystemService(Context.POWER_SERVICE) as? PowerManager
            pm?.isPowerSaveMode == true
        } catch (_: Exception) {
            false
        }

        return evaluate(
            ramTotalMb = totalMb,
            ramAvailableMb = availMb,
            isArm64 = isArm64,
            hasVulkan = hasVulkan,
            isLowRamDevice = isLowRam,
            batteryPct = batteryPct,
            isCharging = isCharging,
            powerSaveMode = powerSave,
            overrideTier = overrideTier,
        )
    }
}
