package fr.tuxthographe.android.ui

import android.accessibilityservice.AccessibilityServiceInfo
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.provider.Settings
import android.view.accessibility.AccessibilityManager
import android.view.inputmethod.InputMethodManager
import android.widget.Toast
import fr.tuxthographe.android.R
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.ime.TuxQuickImeService
import fr.tuxthographe.android.service.TuxAccessibilityService

object UiHelpers {
    fun isSystemDarkMode(context: Context): Boolean {
        return try {
            val mask = context.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK
            mask == Configuration.UI_MODE_NIGHT_YES
        } catch (_: Exception) {
            true
        }
    }

    fun resolveThemeResId(themeMode: String, isSystemDark: Boolean): Int {
        return when (themeMode) {
            AppConfig.THEME_LIGHT -> R.style.Theme_Tuxthographe_Light
            AppConfig.THEME_DARK -> R.style.Theme_Tuxthographe
            AppConfig.THEME_HIGH_CONTRAST -> R.style.Theme_Tuxthographe_HighContrast
            else -> if (isSystemDark) R.style.Theme_Tuxthographe else R.style.Theme_Tuxthographe_Light
        }
    }

    fun resolveThemeColor(context: Context, attrRes: Int, fallbackColorRes: Int): Int {
        val tv = android.util.TypedValue()
        return if (context.theme.resolveAttribute(attrRes, tv, true)) {
            if (tv.resourceId != 0) context.getColor(tv.resourceId) else tv.data
        } else {
            context.getColor(fallbackColorRes)
        }
    }

    fun performKeyTapFeedback(context: Context) {
        if (!isHapticEnabled(context)) return
        try {
            val vibrator = getVibrator(context) ?: return
            if (!vibrator.hasVibrator()) return
            val effect = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                VibrationEffect.createPredefined(VibrationEffect.EFFECT_TICK)
            } else {
                VibrationEffect.createOneShot(10L, VibrationEffect.DEFAULT_AMPLITUDE)
            }
            vibrator.vibrate(effect)
        } catch (_: Exception) {
        }
    }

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

    private fun isHapticEnabled(context: Context): Boolean {
        return try {
            (context.applicationContext as? TuxApplication)?.configRepo?.loadConfig()?.hapticFeedbackEnabled != false
        } catch (_: Exception) {
            true
        }
    }

    @Suppress("DEPRECATION")
    private fun getVibrator(context: Context): Vibrator? {
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                (context.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as? VibratorManager)?.defaultVibrator
            } else {
                context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
            }
        } catch (_: Exception) {
            null
        }
    }

    fun performSuccessFeedback(context: Context) {
        if (!isHapticEnabled(context)) return
        try {
            val vibrator = getVibrator(context) ?: return
            if (!vibrator.hasVibrator()) return
            val effect = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                VibrationEffect.createPredefined(VibrationEffect.EFFECT_CLICK)
            } else {
                VibrationEffect.createOneShot(25L, VibrationEffect.DEFAULT_AMPLITUDE)
            }
            vibrator.vibrate(effect)
        } catch (_: Exception) {
        }
    }

    fun performErrorFeedback(context: Context) {
        if (!isHapticEnabled(context)) return
        try {
            val vibrator = getVibrator(context) ?: return
            if (!vibrator.hasVibrator()) return
            val effect = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                VibrationEffect.createPredefined(VibrationEffect.EFFECT_DOUBLE_CLICK)
            } else {
                VibrationEffect.createWaveform(longArrayOf(0L, 25L, 45L, 25L), -1)
            }
            vibrator.vibrate(effect)
        } catch (_: Exception) {
        }
    }
}
