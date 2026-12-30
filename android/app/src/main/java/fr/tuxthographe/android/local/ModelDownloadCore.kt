package fr.tuxthographe.android.local

import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/**
 * Cœur pur de téléchargement résilient (testable en JUnit avec `MockWebServer`).
 * - Reprise HTTP `Range` (`206` avec validation `Content-Range`, `416` si déjà complet)
 * - Fichier `.part` conservé en pause, supprimé en annulation ou hash invalide
 * - Contrôle d'espace libre avant départ
 * - Vérification SHA-256 obligatoire + extraction automatique pour Grammalecte `.xpi`
 */
data class DownloadProgress(
    val modelId: String,
    val bytesDownloaded: Long,
    val totalBytes: Long,
    val percent: Int,
    val speedBytesPerSec: Long,
    val etaSeconds: Long,
    val status: String,
) {
    companion object {
        const val STATUS_RUNNING = "running"
        const val STATUS_PAUSED = "paused"
        const val STATUS_CANCELLED = "cancelled"
        const val STATUS_VERIFYING = "verifying"
        const val STATUS_EXTRACTING = "extracting"
        const val STATUS_DONE = "done"
        const val STATUS_ERROR = "error"
    }
}

class DownloadPausedException(message: String = "Téléchargement mis en pause.") : RuntimeException(message)
class DownloadCancelledException(message: String = "Téléchargement annulé.") : RuntimeException(message)
class InsufficientStorageException(message: String) : RuntimeException(message)
class IntegrityCheckException(message: String) : RuntimeException(message)

class ModelDownloadCore(
    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .followRedirects(true)
        .build(),
    private val freeBytesProvider: (File) -> Long = { ModelStorageManager.measureFsBytes(it).first },
) {
    fun downloadModel(
        entry: LocalModelEntry,
        modelsDir: File,
        isPaused: () -> Boolean = { false },
        isCancelled: () -> Boolean = { false },
        onProgress: (DownloadProgress) -> Unit = {},
    ): File {
        val rawFilename = entry.filename.trim()
        if (rawFilename.isEmpty() || rawFilename == "." || rawFilename == ".." ||
            rawFilename.contains('/') || rawFilename.contains('\\') || rawFilename.contains("..")
        ) {
            throw SecurityException("Nom de fichier de modèle invalide : ${entry.filename}")
        }
        modelsDir.mkdirs()
        val canonicalRoot = modelsDir.canonicalFile
        val finalFile = File(modelsDir, rawFilename)
        if (finalFile.canonicalFile.parentFile != canonicalRoot) {
            throw SecurityException("Chemin de modèle hors du dossier autorisé : ${entry.filename}")
        }
        val partFile = File(modelsDir, "$rawFilename.part")

        if (isCancelled()) {
            partFile.delete()
            throw DownloadCancelledException()
        }

        // Déjà téléchargé et hash valide ?
        if (entry.format == LocalModelCatalog.FORMAT_GRAMMALECTE_XPI && GrammalecteEngine.isInstalledIn(modelsDir)) {
            onProgress(DownloadProgress(entry.id, entry.sizeBytes, entry.sizeBytes, 100, 0L, 0L, DownloadProgress.STATUS_DONE))
            return File(modelsDir, GrammalecteEngine.GRAMMALECTE_SUBDIR)
        }
        if (finalFile.exists() && entry.sha256.length == 64 && computeSha256Hex(finalFile).equals(entry.sha256, ignoreCase = true)) {
            onProgress(DownloadProgress(entry.id, finalFile.length(), finalFile.length(), 100, 0L, 0L, DownloadProgress.STATUS_DONE))
            return finalFile
        }

        var existingBytes = if (partFile.exists()) partFile.length() else 0L
        if (entry.sizeBytes > 0L && existingBytes > entry.sizeBytes) {
            partFile.delete()
            existingBytes = 0L
        }

        val remainingNeeded = if (entry.sizeBytes > 0L) (entry.sizeBytes - existingBytes).coerceAtLeast(0L) else 10L * 1024L * 1024L
        val extraForExtract = if (entry.format == LocalModelCatalog.FORMAT_GRAMMALECTE_XPI) 25L * 1024L * 1024L else 0L
        val freeBytes = freeBytesProvider(modelsDir)
        if (!ModelStorageManager.hasEnoughSpace(freeBytes, remainingNeeded + extraForExtract)) {
            throw InsufficientStorageException(
                "Espace disque insuffisant (${ModelStorageManager.formatBytes(freeBytes)} libre, " +
                    "${ModelStorageManager.formatBytes(remainingNeeded + extraForExtract)} nécessaires)."
            )
        }

        val reqBuilder = Request.Builder().url(entry.url)
        if (existingBytes > 0L) {
            reqBuilder.header("Range", "bytes=$existingBytes-")
        }

        val startTimeNs = System.nanoTime()
        var sessionBytes = 0L
        var lastEmitMs = 0L
        var expectedTotal = entry.sizeBytes

        client.newCall(reqBuilder.build()).execute().use { resp ->
            when (resp.code) {
                200 -> {
                    // Serveur ignore Range : on repart proprement à 0
                    if (existingBytes > 0L) {
                        partFile.delete()
                        existingBytes = 0L
                    }
                    val contentLen = resp.header("Content-Length")?.toLongOrNull() ?: 0L
                    if (contentLen > 0L) expectedTotal = contentLen
                    streamIntoPart(resp, partFile, append = false, startOffset = 0L, expectedTotal = expectedTotal,
                        modelId = entry.id, startTimeNs = startTimeNs, isPaused = isPaused, isCancelled = isCancelled,
                        onProgress = onProgress,
                        onSessionBytes = { s, l -> sessionBytes = s; lastEmitMs = l },
                    )
                }
                206 -> {
                    val rangeHeader = resp.header("Content-Range").orEmpty()
                    val parsed = parseContentRange(rangeHeader)
                    if (parsed == null || parsed.first != existingBytes) {
                        throw IntegrityCheckException("Réponse Range invalide du serveur : $rangeHeader")
                    }
                    if (parsed.third > 0L) expectedTotal = parsed.third
                    streamIntoPart(resp, partFile, append = true, startOffset = existingBytes, expectedTotal = expectedTotal,
                        modelId = entry.id, startTimeNs = startTimeNs, isPaused = isPaused, isCancelled = isCancelled,
                        onProgress = onProgress,
                        onSessionBytes = { s, l -> sessionBytes = s; lastEmitMs = l },
                    )
                }
                416 -> {
                    // Déjà complet si la taille correspond
                    if (entry.sizeBytes > 0L && partFile.length() == entry.sizeBytes) {
                        // Continue vers la vérification SHA-256
                    } else {
                        partFile.delete()
                        throw IntegrityCheckException("Fichier partiel incohérent (HTTP 416) — relance le téléchargement.")
                    }
                }
                else -> {
                    throw RuntimeException("Téléchargement impossible (HTTP ${resp.code}).")
                }
            }
        }
        @Suppress("UNUSED_VARIABLE")
        val _unused = sessionBytes + lastEmitMs

        if (isCancelled()) {
            partFile.delete()
            throw DownloadCancelledException()
        }
        if (isPaused()) {
            throw DownloadPausedException()
        }

        val expectedSize = if (entry.sizeBytes > 0L) entry.sizeBytes else expectedTotal
        if (expectedSize > 0L && partFile.length() != expectedSize) {
            val actual = partFile.length()
            partFile.delete()
            throw IntegrityCheckException(
                "Téléchargement tronqué (${ModelStorageManager.formatBytes(actual)} reçus sur ${ModelStorageManager.formatBytes(expectedSize)})."
            )
        }

        onProgress(
            DownloadProgress(
                modelId = entry.id,
                bytesDownloaded = partFile.length(),
                totalBytes = maxOf(expectedTotal, partFile.length()),
                percent = 99,
                speedBytesPerSec = 0L,
                etaSeconds = 0L,
                status = DownloadProgress.STATUS_VERIFYING,
            )
        )

        if (entry.sha256.length == 64) {
            val actualSha = computeSha256Hex(partFile)
            if (!actualSha.equals(entry.sha256, ignoreCase = true)) {
                partFile.delete()
                throw IntegrityCheckException("Empreinte SHA-256 invalide : le fichier corrompu a été supprimé.")
            }
        }

        if (entry.format == LocalModelCatalog.FORMAT_GRAMMALECTE_XPI) {
            onProgress(
                DownloadProgress(
                    modelId = entry.id,
                    bytesDownloaded = partFile.length(),
                    totalBytes = partFile.length(),
                    percent = 99,
                    speedBytesPerSec = 0L,
                    etaSeconds = 0L,
                    status = DownloadProgress.STATUS_EXTRACTING,
                )
            )
            val extractedDir = GrammalecteEngine.extractGrammalecteArchive(partFile, modelsDir)
            partFile.delete()
            onProgress(
                DownloadProgress(entry.id, entry.sizeBytes, entry.sizeBytes, 100, 0L, 0L, DownloadProgress.STATUS_DONE)
            )
            return extractedDir
        }

        if (finalFile.exists()) finalFile.delete()
        if (!partFile.renameTo(finalFile)) {
            throw RuntimeException("Impossible d'enregistrer le modèle dans ${finalFile.absolutePath}.")
        }
        onProgress(
            DownloadProgress(entry.id, finalFile.length(), finalFile.length(), 100, 0L, 0L, DownloadProgress.STATUS_DONE)
        )
        return finalFile
    }

    private fun streamIntoPart(
        resp: okhttp3.Response,
        partFile: File,
        append: Boolean,
        startOffset: Long,
        expectedTotal: Long,
        modelId: String,
        startTimeNs: Long,
        isPaused: () -> Boolean,
        isCancelled: () -> Boolean,
        onProgress: (DownloadProgress) -> Unit,
        onSessionBytes: (Long, Long) -> Unit,
    ) {
        val body = resp.body ?: throw RuntimeException("Réponse vide du serveur de téléchargement.")
        var downloaded = startOffset
        var sessionBytes = 0L
        var lastEmitMs = 0L
        val buffer = ByteArray(64 * 1024)

        var cancelled = false
        try {
            body.byteStream().use { input ->
                FileOutputStream(partFile, append).use { output ->
                    while (true) {
                        if (isCancelled()) {
                            cancelled = true
                            throw DownloadCancelledException()
                        }
                        if (isPaused()) {
                            output.flush()
                            output.fd.sync()
                            throw DownloadPausedException()
                        }
                        val read = input.read(buffer)
                        if (read == -1) break
                        output.write(buffer, 0, read)
                        downloaded += read
                        sessionBytes += read

                        val nowMs = System.currentTimeMillis()
                        if (nowMs - lastEmitMs >= 200L) {
                            lastEmitMs = nowMs
                            val elapsedS = ((System.nanoTime() - startTimeNs) / 1_000_000_000.0).coerceAtLeast(0.05)
                            val speed = (sessionBytes / elapsedS).toLong().coerceAtLeast(0L)
                            val total = if (expectedTotal > 0L) expectedTotal else downloaded
                            val pct = if (total > 0L) ((downloaded * 100L) / total).toInt().coerceIn(0, 99) else 0
                            val eta = if (speed > 0L && total > downloaded) (total - downloaded) / speed else 0L
                            onProgress(DownloadProgress(modelId, downloaded, total, pct, speed, eta, DownloadProgress.STATUS_RUNNING))
                            onSessionBytes(sessionBytes, lastEmitMs)
                        }
                    }
                    output.fd.sync()
                }
            }
        } catch (exc: DownloadCancelledException) {
            partFile.delete()
            throw exc
        } finally {
            if (cancelled) partFile.delete()
        }
    }

    companion object {
        private val CONTENT_RANGE_RE = Regex("^bytes\\s+(\\d+)-(\\d+)/(\\d+|\\*)$", RegexOption.IGNORE_CASE)

        fun parseContentRange(header: String): Triple<Long, Long, Long>? {
            val m = CONTENT_RANGE_RE.matchEntire(header.trim()) ?: return null
            val start = m.groupValues[1].toLongOrNull() ?: return null
            val end = m.groupValues[2].toLongOrNull() ?: return null
            val total = m.groupValues[3].toLongOrNull() ?: -1L
            if (end < start) return null
            return Triple(start, end, total)
        }

        fun computeSha256Hex(file: File): String {
            val md = MessageDigest.getInstance("SHA-256")
            val buf = ByteArray(64 * 1024)
            FileInputStream(file).use { input ->
                while (true) {
                    val read = input.read(buf)
                    if (read <= 0) break
                    md.update(buf, 0, read)
                }
            }
            return md.digest().joinToString("") { "%02x".format(it) }
        }
    }
}
