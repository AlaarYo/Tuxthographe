package fr.tuxthographe.android.ui

import android.content.Intent
import android.text.InputFilter
import android.text.InputType
import android.widget.EditText
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.core.QrAuthException
import fr.tuxthographe.android.core.QrCrypto
import fr.tuxthographe.android.core.QrTransferException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

object QrImportHelper {
    fun promptPinAndImport(
        activity: AppCompatActivity,
        qrText: String,
        onImported: (addedKeys: Int) -> Unit,
    ) {
        val pinInput = EditText(activity).apply {
            hint = "Code à 6 chiffres"
            inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_VARIATION_PASSWORD
            filters = arrayOf(InputFilter.LengthFilter(6))
        }
        MaterialAlertDialogBuilder(activity)
            .setTitle("Déverrouiller le transfert")
            .setMessage("Saisis le code à 6 chiffres affiché sur ton ordinateur.")
            .setView(pinInput)
            .setPositiveButton("Importer") { _, _ ->
                val pin = pinInput.text?.toString()?.trim().orEmpty()
                if (!pin.matches(Regex("^\\d{6}$"))) {
                    UiHelpers.showToast(activity, "Le code doit contenir exactement 6 chiffres.", longDuration = true)
                    return@setPositiveButton
                }
                executeImport(activity, qrText, pin, onImported)
            }
            .setNegativeButton("Annuler", null)
            .show()
    }

    private fun executeImport(
        activity: AppCompatActivity,
        qrText: String,
        pin: String,
        onImported: (addedKeys: Int) -> Unit,
    ) {
        val app = activity.application as TuxApplication
        activity.lifecycleScope.launch {
            val result = withContext(Dispatchers.IO) {
                try {
                    if (qrText.startsWith(QrCrypto.LAN_QR_PREFIX)) {
                        val bundle = QrCrypto.fetchAndDecryptLanSync(qrText, pin)
                        val added = app.secretStore.mergeImportedKeys(bundle.keys.providerApiKeyPools, merge = true)
                        val current = app.configRepo.loadConfig()
                        val importedCfg = AppConfig.importFromJson(bundle.portableConfigJson).config
                        val updated = current.applyProviderDefaults(bundle.keys.activeProvider).copy(
                            openaiBaseUrl = bundle.keys.openaiBaseUrl.ifBlank { current.openaiBaseUrl },
                            personalDictionary = importedCfg.personalDictionary.ifEmpty { current.personalDictionary },
                            naturalStyleEnabled = importedCfg.naturalStyleEnabled,
                        )
                        app.configRepo.saveConfig(updated)
                        Result.success(added)
                    } else {
                        val keys = QrCrypto.decryptKeysPayload(qrText, pin)
                        val added = app.secretStore.mergeImportedKeys(keys.providerApiKeyPools, merge = true)
                        val current = app.configRepo.loadConfig()
                        val updated = current.applyProviderDefaults(keys.activeProvider).let {
                            if (keys.openaiBaseUrl.isNotBlank()) it.copy(openaiBaseUrl = keys.openaiBaseUrl) else it
                        }
                        app.configRepo.saveConfig(updated)
                        Result.success(added)
                    }
                } catch (ce: CancellationException) {
                    throw ce
                } catch (exc: Exception) {
                    Result.failure(exc)
                }
            }
            result.onSuccess { added ->
                UiHelpers.performSuccessFeedback(activity)
                val msg = if (added > 0) {
                    "$added clé(s) importée(s) et chiffrée(s) sur ton téléphone !"
                } else {
                    "Transfert réussi (tes clés étaient déjà présentes)."
                }
                UiHelpers.showToast(activity, msg, longDuration = true)
                onImported(added)
            }.onFailure { exc ->
                UiHelpers.performErrorFeedback(activity)
                val friendly = when (exc) {
                    is QrAuthException -> "Code PIN incorrect ou code QR altéré."
                    is QrTransferException -> exc.message.orEmpty()
                    else -> "Import impossible : ${exc.message.orEmpty()}"
                }
                UiHelpers.showToast(activity, friendly, longDuration = true)
            }
        }
    }

    fun launchAiHelpShareSheet(
        activity: AppCompatActivity,
        prompt: String,
    ) {
        val sendIntent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_SUBJECT, "Aide Tuxthographe")
            putExtra(Intent.EXTRA_TEXT, prompt)
        }
        val chooser = Intent.createChooser(sendIntent, "Choisir ton application d'IA")
        try {
            activity.startActivity(chooser)
        } catch (_: Exception) {
            UiHelpers.copyToClipboard(activity, "Aide Tuxthographe", prompt)
            UiHelpers.showToast(activity, "Message d'aide copié — colle-le dans ton IA.", longDuration = true)
        }
    }
}
