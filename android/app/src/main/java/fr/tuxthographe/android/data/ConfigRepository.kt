package fr.tuxthographe.android.data

import android.content.Context
import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.HistoryEntry
import org.json.JSONArray

class ConfigRepository(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
    private val lock = Any()

    @Volatile
    private var cachedConfig: AppConfig? = null

    fun loadConfig(): AppConfig {
        cachedConfig?.let { return it }
        return synchronized(lock) {
            cachedConfig?.let { return@synchronized it }
            val raw = prefs.getString(KEY_CONFIG_JSON, null)
            val parsed = if (raw == null) {
                AppConfig()
            } else {
                try {
                    AppConfig.fromJson(raw)
                } catch (_: Exception) {
                    AppConfig()
                }
            }
            cachedConfig = parsed
            parsed
        }
    }

    fun saveConfig(config: AppConfig) = synchronized(lock) {
        cachedConfig = config
        prefs.edit().putString(KEY_CONFIG_JSON, config.toJson(includeDeviceLocalPaths = true).toString()).apply()
    }

    fun loadHistory(): List<HistoryEntry> = synchronized(lock) {
        val raw = prefs.getString(KEY_HISTORY_JSON, null) ?: return emptyList()
        return try {
            val arr = JSONArray(raw)
            buildList {
                for (i in 0 until arr.length()) {
                    val obj = arr.optJSONObject(i) ?: continue
                    add(HistoryEntry.fromJson(obj))
                }
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    fun addHistoryEntry(entry: HistoryEntry) = synchronized(lock) {
        val current = loadHistory().toMutableList()
        current.add(0, entry)
        val trimmed = current.take(MAX_HISTORY_ENTRIES)
        val arr = JSONArray()
        trimmed.forEach { arr.put(it.toJson()) }
        prefs.edit().putString(KEY_HISTORY_JSON, arr.toString()).apply()
    }

    fun clearHistory() = synchronized(lock) {
        prefs.edit().remove(KEY_HISTORY_JSON).apply()
    }

    companion object {
        private const val PREFS_NAME = "tux_config_store"
        private const val KEY_CONFIG_JSON = "config_json"
        private const val KEY_HISTORY_JSON = "history_json"
        private const val MAX_HISTORY_ENTRIES = 40
    }
}
