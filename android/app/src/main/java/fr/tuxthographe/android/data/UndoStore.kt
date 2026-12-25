package fr.tuxthographe.android.data

data class UndoSnapshot(
    val packageName: String,
    val originalText: String,
    val correctedText: String,
    val selectionOnly: Boolean = false,
    val timestampMs: Long = System.currentTimeMillis(),
)

object UndoStore {
    private val lock = Any()
    private var lastSnapshot: UndoSnapshot? = null
    private const val MAX_AGE_MS = 5 * 60 * 1000L

    fun save(
        packageName: String,
        originalText: String,
        correctedText: String,
        selectionOnly: Boolean = false,
    ) {
        synchronized(lock) {
            lastSnapshot = UndoSnapshot(
                packageName = packageName,
                originalText = originalText,
                correctedText = correctedText,
                selectionOnly = selectionOnly,
            )
        }
    }

    fun peekForPackage(packageName: String?): UndoSnapshot? = synchronized(lock) {
        val snap = lastSnapshot ?: return null
        if (System.currentTimeMillis() - snap.timestampMs > MAX_AGE_MS) {
            lastSnapshot = null
            return null
        }
        if (packageName.isNullOrBlank() || snap.packageName == packageName) snap else null
    }

    fun consumeForPackage(packageName: String?): UndoSnapshot? = synchronized(lock) {
        val snap = peekForPackage(packageName) ?: return null
        lastSnapshot = null
        snap
    }
}
