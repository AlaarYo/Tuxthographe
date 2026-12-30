package fr.tuxthographe.android.core

import java.security.MessageDigest
import kotlin.math.max
import kotlin.math.round

data class KeyHealthStatus(
    val status: String, // "healthy" | "cooldown_rpm" | "cooldown_daily" | "auth_invalid"
    val remainingS: Double = 0.0,
    val kind: String = "",
)

/**
 * Pool multi-clés API thread-safe avec distinction RPM (60 s) vs limite journalière (3 600 s) vs auth (1 800 s).
 * Miroir exact de `tuxthographe/core/key_pool.py`.
 */
class KeyPoolManager(
    private val rpmCooldownS: Double = 60.0,
    private val dailyCooldownS: Double = 3600.0,
    private val authCooldownS: Double = 1800.0,
    private val clockSec: () -> Double = { System.nanoTime() / 1_000_000_000.0 },
) {
    private val lock = Any()
    // (provider, keyFingerprint) -> (expiresAtSec, kind)
    private val cooldowns = mutableMapOf<Pair<String, String>, Pair<Double, String>>()

    fun getAvailableKeys(provider: String, keys: List<String>): List<Pair<Int, String>> {
        val pid = provider.trim().lowercase()
        val now = clockSec()
        val available = mutableListOf<Pair<Int, String>>()
        synchronized(lock) {
            keys.forEachIndexed { idx, rawKey ->
                val clean = rawKey.trim()
                if (clean.isEmpty()) return@forEachIndexed
                val fp = keyFingerprint(clean)
                val entry = cooldowns[pid to fp]
                if (entry != null) {
                    if (now < entry.first) return@forEachIndexed
                    cooldowns.remove(pid to fp)
                }
                available.add(idx to clean)
            }
        }
        return available
    }

    fun markQuotaError(
        provider: String,
        key: String,
        statusCode: Int,
        message: String,
        retryAfterS: Double? = null,
    ): Pair<String, Double> {
        val (kind, ttlS) = classifyQuotaKind(
            statusCode = statusCode,
            message = message,
            retryAfterS = retryAfterS,
            rpmCooldownS = rpmCooldownS,
            dailyCooldownS = dailyCooldownS,
            authCooldownS = authCooldownS,
        )
        if (kind.isEmpty() || ttlS <= 0.0) return "" to 0.0
        val pid = provider.trim().lowercase()
        val fp = keyFingerprint(key)
        val expires = clockSec() + ttlS
        synchronized(lock) {
            cooldowns[pid to fp] = expires to kind
        }
        return kind to ttlS
    }

    fun markSuccess(provider: String, key: String) {
        val pid = provider.trim().lowercase()
        val fp = keyFingerprint(key)
        synchronized(lock) {
            cooldowns.remove(pid to fp)
        }
    }

    fun getKeyStatus(provider: String, key: String): KeyHealthStatus {
        val pid = provider.trim().lowercase()
        val fp = keyFingerprint(key)
        val now = clockSec()
        synchronized(lock) {
            val entry = cooldowns[pid to fp] ?: return KeyHealthStatus("healthy")
            val remaining = entry.first - now
            if (remaining <= 0.0) {
                cooldowns.remove(pid to fp)
                return KeyHealthStatus("healthy")
            }
            val status = when (entry.second) {
                "rpm" -> "cooldown_rpm"
                "daily" -> "cooldown_daily"
                "auth" -> "auth_invalid"
                else -> "cooldown_rpm"
            }
            val rounded = round(remaining * 10.0) / 10.0
            return KeyHealthStatus(status = status, remainingS = rounded, kind = entry.second)
        }
    }

    fun countKeysInCooldown(): Int {
        val now = clockSec()
        synchronized(lock) {
            val expired = cooldowns.filterValues { it.first <= now }.keys.toList()
            expired.forEach { cooldowns.remove(it) }
            return cooldowns.size
        }
    }

    fun resetProvider(provider: String? = null) {
        synchronized(lock) {
            if (provider == null) {
                cooldowns.clear()
                return
            }
            val pid = provider.trim().lowercase()
            val toRemove = cooldowns.keys.filter { it.first == pid }
            toRemove.forEach { cooldowns.remove(it) }
        }
    }

    fun resetAuthErrors() {
        synchronized(lock) {
            val toRemove = cooldowns.filterValues { it.second == "auth" }.keys.toList()
            toRemove.forEach { cooldowns.remove(it) }
        }
    }

    companion object {
        private val DAILY_QUOTA_TOKENS = listOf(
            "perday",
            "per_day",
            "per day",
            "daily",
            "rpd",
            "tpd",
            "generate_requests_per_model_per_day",
            "insufficient_quota",
            "credit balance",
            "billing",
            "exceeded your current quota",
            "quota exceeded for the day",
        )

        private val AUTH_ERROR_TOKENS = listOf(
            "api_key_invalid",
            "api key not valid",
            "authentication_error",
            "invalid x-api-key",
            "invalid api key",
            "permission_error",
            "unauthenticated",
            "unauthorized",
        )

        fun keyFingerprint(key: String): String {
            val clean = key.trim()
            if (clean.isEmpty()) return "empty"
            val digest = MessageDigest.getInstance("SHA-256").digest(clean.toByteArray(Charsets.UTF_8))
            return digest.take(8).joinToString("") { "%02x".format(it) }
        }

        fun classifyQuotaKind(
            statusCode: Int,
            message: String,
            retryAfterS: Double? = null,
            rpmCooldownS: Double = 60.0,
            dailyCooldownS: Double = 3600.0,
            authCooldownS: Double = 1800.0,
        ): Pair<String, Double> {
            val low = message.lowercase()
            if (statusCode == 401 || statusCode == 403 || AUTH_ERROR_TOKENS.any { low.contains(it) }) {
                return "auth" to authCooldownS
            }
            if (statusCode == 402 || low.contains("credit balance") || low.contains("billing")) {
                return "daily" to max(retryAfterS ?: 0.0, dailyCooldownS)
            }
            val isQuota = statusCode == 429 || listOf(
                "429", "resource_exhausted", "rate_limit", "rate limit", "insufficient_quota", "quota",
            ).any { low.contains(it) }
            if (!isQuota) return "" to 0.0
            if (DAILY_QUOTA_TOKENS.any { low.contains(it) }) {
                return "daily" to max(retryAfterS ?: 0.0, dailyCooldownS)
            }
            return "rpm" to max(retryAfterS ?: 0.0, rpmCooldownS)
        }
    }
}
