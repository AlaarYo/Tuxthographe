package fr.tuxthographe.android.ui

import android.content.Intent
import android.os.Bundle
import android.view.View
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.databinding.ActivityProcessTextFastBinding
import fr.tuxthographe.android.llm.RouteOutcome
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/**
 * Action native Android `ACTION_PROCESS_TEXT` ("Tux : Corriger").
 * Zéro permission requise, 100 % compatible avec Gboard dans WhatsApp, Gmail, SMS, Chrome, Discord...
 * Remplace la sélection sur place via `setResult(RESULT_OK, ...)`.
 */
class ProcessTextFastActivity : AppCompatActivity() {

    private lateinit var binding: ActivityProcessTextFastBinding
    private var activeJob: Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityProcessTextFastBinding.inflate(layoutInflater)
        setContentView(binding.root)
        val baseLeft = binding.rootScrim.paddingLeft
        val baseTop = binding.rootScrim.paddingTop
        val baseRight = binding.rootScrim.paddingRight
        val baseBottom = binding.rootScrim.paddingBottom
        ViewCompat.setOnApplyWindowInsetsListener(binding.rootScrim) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime())
            v.setPadding(baseLeft + bars.left, baseTop + bars.top, baseRight + bars.right, baseBottom + bars.bottom)
            insets
        }

        val rawText = intent?.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)?.toString().orEmpty()
        val isReadOnly = intent?.getBooleanExtra(Intent.EXTRA_PROCESS_TEXT_READONLY, false) ?: false
        val sourcePkg = callingPackage ?: referrer?.host.orEmpty()
        val sourceLabel = UiHelpers.resolveAppLabel(this, sourcePkg)

        binding.btnCancelClose.setOnClickListener {
            activeJob?.cancel()
            setResult(RESULT_CANCELED)
            finish()
        }

        if (rawText.isBlank()) {
            UiHelpers.showToast(this, "Aucun texte sélectionné.")
            finish()
            return
        }

        val app = application as TuxApplication
        binding.tvStatusSubtitle.text = if (sourceLabel.isNotBlank()) {
            "App : $sourceLabel"
        } else {
            "Correction rapide"
        }

        activeJob = lifecycleScope.launch {
            when (val outcome = app.llmRouter.process(rawText, modeName = "fast", sourcePackage = sourcePkg, sourceAppLabel = sourceLabel)) {
                is RouteOutcome.Success -> {
                    val corrected = outcome.result.text
                    UiHelpers.performSuccessFeedback(this@ProcessTextFastActivity)
                    if (!isReadOnly) {
                        val resultIntent = Intent().putExtra(Intent.EXTRA_PROCESS_TEXT, corrected)
                        setResult(RESULT_OK, resultIntent)
                        val note = "✓ Corrigé · ${outcome.result.latencyMs} ms · ${outcome.context.profileLabel}"
                        UiHelpers.showToast(this@ProcessTextFastActivity, note)
                        finish()
                    } else {
                        UiHelpers.copyToClipboard(this@ProcessTextFastActivity, "Tuxthographe", corrected)
                        showReadOnlyResult(corrected, "${outcome.result.latencyMs} ms · copié dans le presse-papier")
                    }
                }
                is RouteOutcome.Skipped -> {
                    UiHelpers.showToast(this@ProcessTextFastActivity, outcome.reason)
                    setResult(RESULT_CANCELED)
                    finish()
                }
                is RouteOutcome.Failure -> {
                    UiHelpers.performErrorFeedback(this@ProcessTextFastActivity)
                    showError(outcome.userMessage)
                }
            }
        }
    }

    private fun showReadOnlyResult(text: String, subtitle: String) {
        binding.progressSpinner.visibility = View.GONE
        binding.tvStatusTitle.text = "Texte corrigé (lecture seule)"
        binding.tvStatusSubtitle.text = subtitle
        binding.tvResultPreview.visibility = View.VISIBLE
        binding.tvResultPreview.text = text
        binding.btnCopy.visibility = View.VISIBLE
        binding.btnCopy.setOnClickListener {
            UiHelpers.copyToClipboard(this, "Tuxthographe", text)
            UiHelpers.showToast(this, "Copié !")
        }
        binding.btnCancelClose.text = "Fermer"
    }

    private fun showError(message: String) {
        binding.progressSpinner.visibility = View.GONE
        binding.tvStatusTitle.text = "Erreur Tuxthographe"
        binding.tvStatusSubtitle.text = "Impossible de corriger ce texte"
        binding.tvResultPreview.visibility = View.VISIBLE
        binding.tvResultPreview.text = message
        binding.btnCancelClose.text = "Fermer"
    }

    override fun onDestroy() {
        activeJob?.cancel()
        super.onDestroy()
    }
}
