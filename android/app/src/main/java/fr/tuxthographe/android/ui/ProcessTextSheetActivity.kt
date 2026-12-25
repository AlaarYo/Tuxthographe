package fr.tuxthographe.android.ui

import android.content.Intent
import android.os.Bundle
import android.view.View
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import com.google.android.material.chip.Chip
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.core.ContextResolver
import fr.tuxthographe.android.databinding.ActivityProcessTextSheetBinding
import fr.tuxthographe.android.llm.RouteOutcome
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/**
 * Feuille superposée pour `ACTION_PROCESS_TEXT` ("Tux : Modes…") et `ACTION_SEND` (Partager).
 * Permet de choisir le profil et le mode (Corriger / Reformuler), d'éditer le résultat,
 * puis de remplacer sur place ou copier.
 */
class ProcessTextSheetActivity : AppCompatActivity() {

    private lateinit var binding: ActivityProcessTextSheetBinding
    private var activeJob: Job? = null
    private var canReplaceInPlace = false
    private var sourcePkg = ""
    private var sourceLabel = ""
    private var selectedProfileId = "default"
    private var lastModeName = "fast"

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityProcessTextSheetBinding.inflate(layoutInflater)
        setContentView(binding.root)
        val baseLeft = binding.sheetScrim.paddingLeft
        val baseTop = binding.sheetScrim.paddingTop
        val baseRight = binding.sheetScrim.paddingRight
        val baseBottom = binding.sheetScrim.paddingBottom
        ViewCompat.setOnApplyWindowInsetsListener(binding.sheetScrim) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime())
            v.setPadding(baseLeft + bars.left, baseTop + bars.top, baseRight + bars.right, baseBottom + bars.bottom)
            insets
        }

        val app = application as TuxApplication
        val config = app.configRepo.loadConfig()

        val incomingText = when (intent?.action) {
            Intent.ACTION_PROCESS_TEXT -> {
                val readOnly = intent.getBooleanExtra(Intent.EXTRA_PROCESS_TEXT_READONLY, false)
                canReplaceInPlace = !readOnly
                intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)?.toString().orEmpty()
            }
            Intent.ACTION_SEND -> {
                canReplaceInPlace = false
                intent.getStringExtra(Intent.EXTRA_TEXT).orEmpty()
            }
            else -> ""
        }

        sourcePkg = callingPackage ?: referrer?.host.orEmpty()
        sourceLabel = UiHelpers.resolveAppLabel(this, sourcePkg)
        val detectedCtx = ContextResolver.buildContext(sourcePkg, sourceLabel, config.profiles)
        selectedProfileId = detectedCtx.profileId

        binding.tvSheetSource.text = if (sourceLabel.isNotBlank()) {
            "$sourceLabel · profil auto : ${detectedCtx.profileLabel}"
        } else {
            "Profil : ${detectedCtx.profileLabel}"
        }
        binding.etSheetText.setText(incomingText)

        // Peuple les chips de profil
        config.profiles.forEach { profile ->
            val chip = Chip(this).apply {
                id = View.generateViewId()
                text = profile.label
                isCheckable = true
                isChecked = profile.id == selectedProfileId
                setOnClickListener { selectedProfileId = profile.id }
            }
            binding.chipGroupProfiles.addView(chip)
        }

        binding.btnSheetClose.setOnClickListener {
            activeJob?.cancel()
            setResult(RESULT_CANCELED)
            finish()
        }
        binding.sheetScrim.setOnClickListener {
            activeJob?.cancel()
            setResult(RESULT_CANCELED)
            finish()
        }
        // Empêche la fermeture quand on clique sur la carte elle-même (seul le scrim ferme).
        binding.btnModeFast.setOnClickListener { runMode("fast") }
        binding.btnModeReformulate.setOnClickListener { runMode("reformulate") }
        binding.btnSheetRetry.setOnClickListener { runMode(lastModeName) }
        binding.btnSheetCopy.setOnClickListener {
            val out = binding.etSheetResult.text?.toString().orEmpty()
            if (out.isNotBlank()) {
                UiHelpers.copyToClipboard(this, "Tuxthographe", out)
                UiHelpers.showToast(this, "Texte copié !")
            }
        }
        binding.btnSheetReplace.setOnClickListener {
            val out = binding.etSheetResult.text?.toString().orEmpty()
            if (canReplaceInPlace && out.isNotEmpty()) {
                setResult(RESULT_OK, Intent().putExtra(Intent.EXTRA_PROCESS_TEXT, out))
                UiHelpers.performSuccessFeedback(this)
                UiHelpers.showToast(this, "✓ Remplacé")
                finish()
            } else if (out.isNotEmpty()) {
                UiHelpers.copyToClipboard(this, "Tuxthographe", out)
                UiHelpers.showToast(this, "Copié !")
                finish()
            }
        }
    }

    private fun runMode(modeName: String) {
        val input = binding.etSheetText.text?.toString().orEmpty()
        if (input.isBlank()) {
            UiHelpers.showToast(this, "Ajoute d'abord du texte.")
            return
        }
        lastModeName = modeName
        activeJob?.cancel()
        binding.sheetProgress.visibility = View.VISIBLE
        binding.btnModeFast.isEnabled = false
        binding.btnModeReformulate.isEnabled = false
        binding.tvSheetMeta.visibility = View.GONE

        val app = application as TuxApplication
        activeJob = lifecycleScope.launch {
            val outcome = app.llmRouter.process(
                text = input,
                modeName = modeName,
                sourcePackage = sourcePkg,
                sourceAppLabel = sourceLabel,
                overrideProfileId = selectedProfileId,
            )
            binding.sheetProgress.visibility = View.GONE
            binding.btnModeFast.isEnabled = true
            binding.btnModeReformulate.isEnabled = true
            when (outcome) {
                is RouteOutcome.Success -> {
                    UiHelpers.performSuccessFeedback(this@ProcessTextSheetActivity)
                    binding.tilSheetResult.visibility = View.VISIBLE
                    binding.etSheetResult.setText(outcome.result.text)
                    binding.layoutApplyActions.visibility = View.VISIBLE
                    binding.btnSheetReplace.visibility = if (canReplaceInPlace) View.VISIBLE else View.GONE
                    binding.tvSheetMeta.visibility = View.VISIBLE
                    val extra = if (outcome.result.fallbackNote.isNotBlank()) " · ${outcome.result.fallbackNote}" else ""
                    binding.tvSheetMeta.text =
                        "${outcome.result.model} · ${outcome.result.latencyMs} ms · " +
                            "${outcome.result.inputTokens}/${outcome.result.outputTokens} jetons$extra"
                }
                is RouteOutcome.Skipped -> {
                    binding.tvSheetMeta.visibility = View.VISIBLE
                    binding.tvSheetMeta.text = outcome.reason
                }
                is RouteOutcome.Failure -> {
                    UiHelpers.performErrorFeedback(this@ProcessTextSheetActivity)
                    binding.tvSheetMeta.visibility = View.VISIBLE
                    binding.tvSheetMeta.text = "Erreur : ${outcome.userMessage}"
                }
            }
        }
    }

    override fun onDestroy() {
        activeJob?.cancel()
        super.onDestroy()
    }
}
