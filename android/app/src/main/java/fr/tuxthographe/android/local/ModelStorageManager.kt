package fr.tuxthographe.android.local

import android.content.Context
import android.os.Environment
import android.os.StatFs
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.util.Locale

/**
 * Gestionnaire de stockage POSIX natif (`getExternalFilesDirs(null)` uniquement — jamais SAF `content://`).
 * Permet de choisir entre Stockage interne et Carte SD amovible avec espace libre mesuré via `StatFs`.
 */
data class StorageVolumeInfo(
    val id: String,
    val label: String,
    val path: String,
    val isRemovableSd: Boolean,
    val freeBytes: Long,
    val totalBytes: Long,
) {
    val displayLabel: String
        get() = "$label (${ModelStorageManager.formatBytes(freeBytes)} libre)"
}

object ModelStorageManager {
    const val MODELS_SUBDIR = "models"
    const val DEFAULT_SAFETY_MARGIN_BYTES = 150L * 1024L * 1024L
    const val SD_CARD_HONEST_NOTE =
        "Carte SD : libère la mémoire du téléphone, premier chargement un peu plus lent, vitesse identique ensuite."

    fun formatBytes(bytes: Long): String {
        val safe = bytes.coerceAtLeast(0L)
        return when {
            safe >= 1024L * 1024L * 1024L -> String.format(Locale.FRANCE, "%.1f Go", safe / (1024.0 * 1024.0 * 1024.0))
            safe >= 1024L * 1024L -> String.format(Locale.FRANCE, "%.0f Mo", safe / (1024.0 * 1024.0))
            safe >= 1024L -> String.format(Locale.FRANCE, "%.0f Ko", safe / 1024.0)
            else -> "$safe o"
        }
    }

    fun hasEnoughSpace(
        freeBytes: Long,
        requiredBytes: Long,
        safetyMarginBytes: Long = DEFAULT_SAFETY_MARGIN_BYTES,
    ): Boolean {
        return freeBytes >= (requiredBytes.coerceAtLeast(0L) + safetyMarginBytes.coerceAtLeast(0L))
    }

    fun discoverVolumes(context: Context): List<StorageVolumeInfo> {
        val result = mutableListOf<StorageVolumeInfo>()
        val extDirs = try {
            context.getExternalFilesDirs(null).filterNotNull()
        } catch (_: Exception) {
            emptyList()
        }
        extDirs.forEachIndexed { idx, base ->
            val modelsDir = File(base, MODELS_SUBDIR)
            val removable = try {
                Environment.isExternalStorageRemovable(base)
            } catch (_: Exception) {
                idx > 0
            }
            val (freeBytes, totalBytes) = measureFsBytes(base)
            val label = if (removable) {
                if (idx > 1) "Carte SD #$idx" else "Carte SD"
            } else {
                "Stockage interne"
            }
            result.add(
                StorageVolumeInfo(
                    id = if (removable) "sd_$idx" else "internal",
                    label = label,
                    path = modelsDir.absolutePath,
                    isRemovableSd = removable,
                    freeBytes = freeBytes,
                    totalBytes = totalBytes,
                )
            )
        }
        if (result.isEmpty()) {
            val fallback = File(context.filesDir, MODELS_SUBDIR)
            val (freeBytes, totalBytes) = measureFsBytes(context.filesDir)
            result.add(
                StorageVolumeInfo(
                    id = "internal",
                    label = "Stockage interne",
                    path = fallback.absolutePath,
                    isRemovableSd = false,
                    freeBytes = freeBytes,
                    totalBytes = totalBytes,
                )
            )
        }
        return result
    }

    fun measureFsBytes(dir: File): Pair<Long, Long> {
        return try {
            if (!dir.exists()) dir.mkdirs()
            val stat = StatFs(dir.absolutePath)
            stat.availableBytes to stat.totalBytes
        } catch (_: Exception) {
            0L to 0L
        }
    }

    fun resolveActiveModelsDir(context: Context, configuredDir: String): File {
        val allowedRoots = buildList {
            discoverVolumes(context).forEach { vol ->
                if (vol.path.isNotBlank()) add(File(vol.path))
            }
            add(File(context.filesDir, MODELS_SUBDIR))
        }.mapNotNull { root ->
            try { root.canonicalFile } catch (_: Exception) { null }
        }
        val clean = configuredDir.trim()
        if (clean.isNotEmpty()) {
            val candidate = try {
                File(clean).canonicalFile
            } catch (_: Exception) {
                null
            }
            val isAllowed = candidate != null && allowedRoots.any { root ->
                candidate == root || candidate.path.startsWith(root.path + File.separator)
            }
            if (isAllowed && (candidate.exists() || candidate.mkdirs())) {
                return candidate
            }
        }
        val first = discoverVolumes(context).firstOrNull()?.path
        val dir = if (!first.isNullOrBlank()) File(first) else File(context.filesDir, MODELS_SUBDIR)
        dir.mkdirs()
        return dir
    }

    fun isModelInstalled(modelsDir: File, entry: LocalModelEntry): Boolean {
        return if (entry.format == LocalModelCatalog.FORMAT_GRAMMALECTE_XPI) {
            GrammalecteEngine.isInstalledIn(modelsDir)
        } else {
            val f = File(modelsDir, entry.filename)
            f.exists() && f.isFile && f.length() > 0L
        }
    }

    fun computeInstalledBytes(modelsDir: File): Long {
        if (!modelsDir.exists()) return 0L
        return modelsDir.walkTopDown()
            .filter { it.isFile }
            .sumOf { it.length() }
    }

    fun deleteModel(modelsDir: File, entry: LocalModelEntry): Boolean {
        var ok = true
        if (entry.format == LocalModelCatalog.FORMAT_GRAMMALECTE_XPI) {
            val gDir = File(modelsDir, GrammalecteEngine.GRAMMALECTE_SUBDIR)
            if (gDir.exists()) ok = gDir.deleteRecursively() && ok
        }
        val target = File(modelsDir, entry.filename)
        val part = File(modelsDir, "${entry.filename}.part")
        if (target.exists()) ok = target.delete() && ok
        if (part.exists()) ok = part.delete() && ok
        return ok
    }

    fun deleteAllModels(modelsDir: File): Boolean {
        if (!modelsDir.exists()) return true
        var ok = true
        modelsDir.listFiles()?.forEach { child ->
            ok = (if (child.isDirectory) child.deleteRecursively() else child.delete()) && ok
        }
        return ok
    }

    /**
     * Déplace atomiquement les fichiers et dossiers modèles de `sourceDir` vers `targetDir`.
     * Vérifie l'espace libre, copie via `.tmp` puis valide chaque taille avant de nettoyer la source.
     */
    fun moveModelsDirectory(
        sourceDir: File,
        targetDir: File,
        freeBytesProvider: (File) -> Long = { measureFsBytes(it).first },
        onProgress: (copiedBytes: Long, totalBytes: Long) -> Unit = { _, _ -> },
    ): Result<Int> {
        return runCatching {
            val srcCanonical = sourceDir.canonicalFile
            val dstCanonical = targetDir.canonicalFile
            if (srcCanonical == dstCanonical) return@runCatching 0
            if (dstCanonical.path.startsWith(srcCanonical.path + File.separator) ||
                srcCanonical.path.startsWith(dstCanonical.path + File.separator)
            ) {
                throw IllegalArgumentException("Impossible de déplacer les modèles vers un dossier imbriqué.")
            }
            if (!srcCanonical.exists()) return@runCatching 0
            dstCanonical.mkdirs()

            val files = srcCanonical.walkTopDown().filter { it.isFile }.toList()
            if (files.isEmpty()) return@runCatching 0

            val totalBytes = files.sumOf { it.length() }
            val freeBytes = freeBytesProvider(dstCanonical)
            if (!hasEnoughSpace(freeBytes, totalBytes, safetyMarginBytes = 32L * 1024L * 1024L)) {
                throw IllegalStateException(
                    "Espace insuffisant sur la destination (${formatBytes(freeBytes)} libre pour ${formatBytes(totalBytes)})."
                )
            }

            var copied = 0L
            val createdFiles = mutableListOf<Pair<File, File>>() // (source, dest)
            val buf = ByteArray(64 * 1024)
            try {
                for (srcFile in files) {
                    val rel = srcFile.relativeTo(srcCanonical).path
                    val dstFile = File(dstCanonical, rel)
                    dstFile.parentFile?.mkdirs()
                    val tmpFile = File(dstFile.parentFile, "${dstFile.name}.move.tmp")
                    FileInputStream(srcFile).use { input ->
                        FileOutputStream(tmpFile).use { output ->
                            while (true) {
                                val read = input.read(buf)
                                if (read <= 0) break
                                output.write(buf, 0, read)
                                copied += read
                                onProgress(copied, totalBytes)
                            }
                            output.fd.sync()
                        }
                    }
                    if (tmpFile.length() != srcFile.length()) {
                        tmpFile.delete()
                        throw IllegalStateException("Vérification de taille échouée pour ${srcFile.name}.")
                    }
                    if (dstFile.exists()) dstFile.delete()
                    if (!tmpFile.renameTo(dstFile)) {
                        tmpFile.delete()
                        throw IllegalStateException("Impossible de finaliser le déplacement de ${srcFile.name}.")
                    }
                    createdFiles.add(srcFile to dstFile)
                }
            } catch (exc: Exception) {
                // Nettoie les copies partielles en cas d'échec, sans jamais toucher à la source
                createdFiles.forEach { (_, dst) -> dst.delete() }
                throw exc
            }

            // Tout est vérifié : on nettoie la source
            createdFiles.forEach { (src, _) -> src.delete() }
            srcCanonical.walkBottomUp()
                .filter { it.isDirectory && it != srcCanonical && it.listFiles().isNullOrEmpty() }
                .forEach { it.delete() }
            createdFiles.size
        }
    }
}
