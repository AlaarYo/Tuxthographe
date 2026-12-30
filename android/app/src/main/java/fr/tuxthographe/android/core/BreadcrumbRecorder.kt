package fr.tuxthographe.android.core

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * Enregistreur circulaire thread-safe de fil d'Ariane (max 40 événements sanitisés).
 */
class BreadcrumbRecorder(private val maxEntries: Int = MAX_BREADCRUMBS) {
    private val lock = Any()
    private val items = ArrayDeque<String>(maxEntries)

    fun record(event: String, extraSecrets: Collection<String> = emptyList()) {
        val clean = TelemetrySanitizer.sanitizeString(event.trim(), extraSecrets).take(220)
        if (clean.isEmpty()) return
        val ts = utcTimeString()
        val line = "[$ts] $clean"
        synchronized(lock) {
            if (items.size >= maxEntries) {
                items.removeFirst()
            }
            items.addLast(line)
        }
    }

    fun snapshot(): List<String> = synchronized(lock) { items.toList() }

    fun clear() = synchronized(lock) { items.clear() }

    private fun utcTimeString(): String {
        val sdf = SimpleDateFormat("HH:mm:ss", Locale.US)
        sdf.timeZone = TimeZone.getTimeZone("UTC")
        return sdf.format(Date())
    }

    companion object {
        const val MAX_BREADCRUMBS = 40
    }
}
