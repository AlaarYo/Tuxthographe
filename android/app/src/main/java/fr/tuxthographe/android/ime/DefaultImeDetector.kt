package fr.tuxthographe.android.ime

import android.content.Context
import android.provider.Settings

/**
 * Détecte si Tuxthographe a été défini par erreur comme clavier principal du téléphone
 * (alors qu'il s'agit d'un clavier compagnon sans touches alphabétiques).
 */
object DefaultImeDetector {
    fun isTuxDefaultInputMethod(defaultImeSetting: String?, appPackage: String): Boolean {
        val clean = defaultImeSetting.orEmpty().trim()
        val pkg = appPackage.trim()
        if (clean.isEmpty() || pkg.isEmpty()) return false
        val settingPkg = clean.substringBefore('/')
        if (settingPkg.equals(pkg, ignoreCase = true)) {
            val servicePart = clean.substringAfter('/', "")
            return servicePart.isEmpty() ||
                servicePart.contains("TuxQuickImeService", ignoreCase = true)
        }
        return false
    }

    fun isTuxDefaultNow(context: Context): Boolean {
        return try {
            val current = Settings.Secure.getString(
                context.contentResolver,
                Settings.Secure.DEFAULT_INPUT_METHOD,
            )
            isTuxDefaultInputMethod(current, context.packageName)
        } catch (_: Exception) {
            false
        }
    }
}
