package fr.tuxthographe.android.ui

import android.accessibilityservice.AccessibilityServiceInfo
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.pm.PackageManager
import android.provider.Settings
import android.view.accessibility.AccessibilityManager
import android.view.inputmethod.InputMethodManager
import android.widget.Toast
import fr.tuxthographe.android.ime.TuxQuickImeService
import fr.tuxthographe.android.service.TuxAccessibilityService

object UiHelpers {
    fun copyToClipboard(context: Context, label: String, text: String) {
        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText(label, text))
    }

    fun readClipboardText(context: Context): String {
        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val clip = cm.primaryClip ?: return ""
        if (clip.itemCount == 0) return ""
        return clip.getItemAt(0).coerceToText(context)?.toString().orEmpty()
    }

    fun resolveAppLabel(context: Context, packageName: String?): String {
        if (packageName.isNullOrBlank()) return ""
        return try {
            val pm = context.packageManager
            val appInfo = pm.getApplicationInfo(packageName, 0)
            pm.getApplicationLabel(appInfo).toString()
        } catch (_: PackageManager.NameNotFoundException) {
            ""
        } catch (_: Exception) {
            ""
        }
    }

    fun isAccessibilityServiceEnabled(context: Context): Boolean {
        val am = context.getSystemService(Context.ACCESSIBILITY_SERVICE) as AccessibilityManager
        val enabled = am.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_ALL_MASK)
        val expectedClass = TuxAccessibilityService::class.java.name
        if (enabled.any {
                it.resolveInfo?.serviceInfo?.packageName == context.packageName &&
                    it.resolveInfo?.serviceInfo?.name == expectedClass
            }
        ) {
            return true
        }
        return try {
            val flat = Settings.Secure.getString(
                context.contentResolver,
                Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
            ).orEmpty()
            flat.contains("${context.packageName}/$expectedClass") ||
                flat.contains("${context.packageName}/.service.TuxAccessibilityService")
        } catch (_: Exception) {
            false
        }
    }

    fun isCompanionImeEnabled(context: Context): Boolean {
        return try {
            val imm = context.getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
            val expectedClass = TuxQuickImeService::class.java.name
            imm.enabledInputMethodList.any {
                it.packageName == context.packageName && (
                    it.serviceName == expectedClass ||
                        it.serviceName.endsWith(".TuxQuickImeService") ||
                        it.id.contains(context.packageName)
                    )
            }
        } catch (_: Exception) {
            false
        }
    }

    fun showToast(context: Context, message: String, longDuration: Boolean = false) {
        Toast.makeText(
            context.applicationContext,
            message,
            if (longDuration) Toast.LENGTH_LONG else Toast.LENGTH_SHORT,
        ).show()
    }
}
