package fr.tuxthographe.android.ui

import android.os.Bundle
import android.view.View
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import com.google.android.material.chip.Chip
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.databinding.ActivityProcessTextSheetBinding
import fr.tuxthographe.android.llm.RouteOutcome
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/**
 * Fenêtre rapide lancée depuis la tuile des paramètres rapides (Quick Settings Tile).
 * Lit le presse-papier uniquement dans `onWindowFocusChanged(true)` (règle Android 10+).
 */
class QuickOverlayActivity : AppCompatActivity() {

    private lateinit var binding: ActivityProcessTextSheetBinding
    private var activeJob: Job? = null
    private var clipboardLoaded = false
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

        binding.tvSheetTitle.text = "Tuxthographe rapide"
        binding.tvSheetSource.text = "Lecture du presse-papier…"
        binding.btnSheetReplace.visibility = View.GONE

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

        binding.btnSheetClose.setOnClickListener { finish() }
        binding.sheetScrim.setOnClickListener { finish() }
        binding.btnModeFast.setOnClickListener { runMode("fast") }
        binding.btnModeReformulate.setOnClickListener { runMode("reformulate") }
        binding.btnSheetRetry.setOnClickListener { runMode(lastModeName) }
        binding.btnSheetCopy.setOnClickListener {
            val out = binding.etSheetResult.text?.toString().orEmpty()
            if (out.isNotBlank()) {
                UiHelpers.copyToClipboard(this, "Tuxthographe", out)
                UiHelpers.showToast(this, "Texte copié !")
                finish()
            }
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus && !clipboardLoaded) {
            clipboardLoaded = true
            val clipText = UiHelpers.readClipboardText(this)
            if (clipText.isNotBlank()) {
                binding.etSheetText.setText(clipText)
                binding.tvSheetSource.text = "Texte chargé depuis le presse-papier"
            } else {
                binding.tvSheetSource.text = "Presse-papier vide — colle ou saisis ton texte"
            }
        }
    }

    private fun runMode(modeName: String) {
        val input = binding.etSheetText.text?.toString().orEmpty()
        if (input.isBlank()) {
            UiHelpers.showToast(this, "Aucun texte à traiter.")
            return
        }
        lastModeName = modeName
        activeJob?.cancel()
        binding.sheetProgress.visibility = View.VISIBLE
        binding.btnModeFast.isEnabled = false
        binding.btnModeReformulate.isEnabled = false
        val app = application as TuxApplication
        activeJob = lifecycleScope.launch {
            val outcome = app.llmRouter.process(
                text = input,
                modeName = modeName,
                overrideProfileId = selectedProfileId,
            )
            binding.sheetProgress.visibility = View.GONE
            binding.btnModeFast.isEnabled = true
            binding.btnModeReformulate.isEnabled = true
            when (outcome) {
                is RouteOutcome.Success -> {
                    UiHelpers.performSuccessFeedback(this@QuickOverlayActivity)
                    binding.tilSheetResult.visibility = View.VISIBLE
                    binding.etSheetResult.setText(outcome.result.text)
                    binding.layoutApplyActions.visibility = View.VISIBLE
                    binding.tvSheetMeta.visibility = View.VISIBLE
                    binding.tvSheetMeta.text = "${outcome.result.model} · ${outcome.result.latencyMs} ms"
                }
                is RouteOutcome.Skipped -> {
                    binding.tvSheetMeta.visibility = View.VISIBLE
                    binding.tvSheetMeta.text = outcome.reason
                }
                is RouteOutcome.Failure -> {
                    UiHelpers.performErrorFeedback(this@QuickOverlayActivity)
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
