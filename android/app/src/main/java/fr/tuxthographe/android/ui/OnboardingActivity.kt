package fr.tuxthographe.android.ui

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.text.Editable
import android.text.TextWatcher
import android.view.View
import android.view.inputmethod.InputMethodManager
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import androidx.work.WorkInfo
import fr.tuxthographe.android.BuildConfig
import fr.tuxthographe.android.R
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.core.AiHelpPromptBuilder
import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.databinding.ActivityOnboardingBinding
import fr.tuxthographe.android.ime.DefaultImeDetector
import fr.tuxthographe.android.ime.ImeSafetyGuard
import fr.tuxthographe.android.llm.RouteOutcome
import fr.tuxthographe.android.local.LocalModelCatalog
import fr.tuxthographe.android.local.LocalModelEntry
import fr.tuxthographe.android.local.ModelDownloadScheduler
import fr.tuxthographe.android.local.ModelDownloadWorker
import fr.tuxthographe.android.local.ModelStorageManager
import fr.tuxthographe.android.local.NetworkProbe
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/**
 * Tutoriel interactif 4 étapes (premier lancement + relançable) avec :
 * - Choix explicite du mode d'utilisation Android (`6.6`) : compagnon / clavier complet (futur) / minimaliste ;
 * - Raccourci scanner QR du PC dès l'étape 1 ;
 * - Google Gemini et Anthropic Claude côte à côte à l'étape 2 (`Q5.3`) + sauvegarde immédiate ;
 * - Activation du clavier compagnon sans jamais le mettre par défaut ;
 * - Essai en vrai + lien Aide (mon IA) ouvrant le sélecteur Android (`Q4.2`).
 */
class OnboardingActivity : AppCompatActivity() {

    private lateinit var binding: ActivityOnboardingBinding
    private lateinit var app: TuxApplication
    private var currentStep = 1
    private var initialTryText = ""
    private var lastErrorCode = ""
    private var suppressingKeyWatchers = false
    private var gramObserveJob: Job? = null
    private var pendingClipboardKey: String = ""
    private var pendingClipboardPreset: String = ""
    private var dismissedClipboardKeyHash: Int = 0

    private val qrScanLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { res ->
        if (res.resultCode == Activity.RESULT_OK) {
            val content = res.data?.getStringExtra(QrScannerActivity.EXTRA_QR_CONTENT).orEmpty()
            if (content.isNotBlank()) {
                QrImportHelper.promptPinAndImport(this, content) {
                    val cfg = app.configRepo.loadConfig()
                    suppressingKeyWatchers = true
                    binding.etWizGeminiKey.setText(app.secretStore.getApiKey(LlmCommon.PROVIDER_GEMINI))
                    binding.etWizClaudeKey.setText(app.secretStore.getApiKey(LlmCommon.PROVIDER_CLAUDE))
                    if (cfg.openaiBaseUrl.contains("groq.com")) {
                        binding.etWizGroqKey.setText(app.secretStore.getApiKey(LlmCommon.PROVIDER_OPENAI_COMPAT))
                    } else if (cfg.openaiBaseUrl.contains("mistral.ai")) {
                        binding.etWizMistralKey.setText(app.secretStore.getApiKey(LlmCommon.PROVIDER_OPENAI_COMPAT))
                    }
                    suppressingKeyWatchers = false
                    binding.tvWizKeyStatus.text = "Enregistré ✓ — clés importées depuis ton PC"
                    val nextStep = if (cfg.androidUsageMode == AppConfig.USAGE_MODE_MINIMALIST) 4 else 3
                    goToStep(nextStep)
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        app = application as TuxApplication
        val cfg = app.configRepo.loadConfig()
        applySelectedTheme(cfg.themeMode)
        super.onCreate(savedInstanceState)
        binding = ActivityOnboardingBinding.inflate(layoutInflater)
        setContentView(binding.root)

        val topPad = binding.wizardTopBar.paddingTop
        val botPad = binding.wizardBottomBar.paddingBottom
        ViewCompat.setOnApplyWindowInsetsListener(binding.root) { _, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime())
            binding.wizardTopBar.setPadding(
                binding.wizardTopBar.paddingLeft,
                topPad + bars.top,
                binding.wizardTopBar.paddingRight,
                binding.wizardTopBar.paddingBottom,
            )
            binding.wizardBottomBar.setPadding(
                binding.wizardBottomBar.paddingLeft,
                binding.wizardBottomBar.paddingTop,
                binding.wizardBottomBar.paddingRight,
                botPad + bars.bottom,
            )
            insets
        }

        initialTryText = binding.etWizTryInput.text?.toString().orEmpty()
        currentStep = savedInstanceState?.getInt(STATE_STEP, 1)?.coerceIn(1, 4) ?: 1
        restoreFields(cfg)
        bindActions()
        goToStep(currentStep)
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putInt(STATE_STEP, currentStep)
        super.onSaveInstanceState(outState)
    }

    private fun applySelectedTheme(themeMode: String) {
        setTheme(UiHelpers.resolveThemeResId(themeMode, UiHelpers.isSystemDarkMode(this)))
    }

    private fun restoreFields(cfg: AppConfig) {
        when {
            cfg.isFullKeyboardMode() -> binding.rbModeFullFuture.isChecked = true
            cfg.androidUsageMode == AppConfig.USAGE_MODE_MINIMALIST -> binding.rbModeMinimalist.isChecked = true
            else -> binding.rbModeCompanion.isChecked = true
        }
        if (cfg.keyboardLayout == AppConfig.LAYOUT_QWERTY) {
            binding.rbWizQwerty.isChecked = true
        } else {
            binding.rbWizAzerty.isChecked = true
        }
        if (cfg.routingPolicy == AppConfig.POLICY_PRIVATE_STRICT) {
            binding.rbEngineOffline.isChecked = true
        } else {
            binding.rbEngineOnline.isChecked = true
        }
        val compatKey = app.secretStore.getApiKey(LlmCommon.PROVIDER_OPENAI_COMPAT)
        val compatBase = cfg.openaiBaseUrl.lowercase()
        when {
            compatBase.contains("mistral.ai") -> binding.etWizMistralKey.setText(compatKey)
            compatBase.contains("groq.com") || compatKey.startsWith("gsk_") -> binding.etWizGroqKey.setText(compatKey)
            else -> binding.etWizOtherKey.setText(compatKey)
        }
        binding.etWizGeminiKey.setText(app.secretStore.getApiKey(LlmCommon.PROVIDER_GEMINI))
        binding.etWizClaudeKey.setText(app.secretStore.getApiKey(LlmCommon.PROVIDER_CLAUDE))
    }

    private fun bindActions() {
        binding.btnWizardContrast.setOnClickListener {
            val cfg = app.configRepo.loadConfig()
            val nextTheme = if (cfg.themeMode == AppConfig.THEME_HIGH_CONTRAST) {
                AppConfig.THEME_SYSTEM
            } else {
                AppConfig.THEME_HIGH_CONTRAST
            }
            app.configRepo.saveConfig(cfg.copy(themeMode = nextTheme))
            recreate()
        }
        binding.btnWizardHelpAi.setOnClickListener { openAiHelp() }
        binding.btnWizCantFindKeyboard.setOnClickListener { openAiHelp("Je ne trouve pas le bouton pour changer de clavier et ouvrir Tuxthographe.") }
        binding.btnWizardSkip.setOnClickListener { finishWizard() }
        binding.btnWizardScanQr.setOnClickListener {
            qrScanLauncher.launch(Intent(this, QrScannerActivity::class.java))
        }

        // Sauvegarde immédiate des choix de l'étape 1
        binding.rgUsageMode.setOnCheckedChangeListener { _, checkedId ->
            val mode = when (checkedId) {
                R.id.rbModeFullFuture -> AppConfig.USAGE_MODE_FULL_KEYBOARD
                R.id.rbModeMinimalist -> AppConfig.USAGE_MODE_MINIMALIST
                else -> AppConfig.USAGE_MODE_COMPANION_IME
            }
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(androidUsageMode = mode))
        }
        binding.rgWizLayout.setOnCheckedChangeListener { _, checkedId ->
            val layout = if (checkedId == R.id.rbWizQwerty) AppConfig.LAYOUT_QWERTY else AppConfig.LAYOUT_AZERTY
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(keyboardLayout = layout))
        }
        binding.rgEngineChoice.setOnCheckedChangeListener { _, checkedId ->
            val policy = if (checkedId == R.id.rbEngineOffline) {
                AppConfig.POLICY_PRIVATE_STRICT
            } else {
                AppConfig.POLICY_AUTO
            }
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(routingPolicy = policy))
        }

        // Étape 2 : Ordre gratuit & vie privée (Mistral → Gemini → Groq), puis section payante repliée (Claude / OpenAI)
        binding.btnWizOpenMistral.setOnClickListener { openUrl(LlmCommon.OPENAI_COMPAT_PRESETS.getValue("mistral").keyUrl) }
        binding.btnWizOpenGemini.setOnClickListener { openUrl("https://aistudio.google.com/apikey") }
        binding.btnWizOpenGroq.setOnClickListener { openUrl(LlmCommon.OPENAI_COMPAT_PRESETS.getValue("groq").keyUrl) }
        binding.btnWizOpenClaude.setOnClickListener { openUrl("https://console.anthropic.com/settings/keys") }
        binding.btnWizOpenOpenAi.setOnClickListener { openUrl(LlmCommon.OPENAI_COMPAT_PRESETS.getValue("openai").keyUrl) }
        binding.btnWizToggleOtherProvider.setOnClickListener {
            val isVisible = binding.layoutWizOtherProvider.visibility == View.VISIBLE
            binding.layoutWizOtherProvider.visibility = if (isVisible) View.GONE else View.VISIBLE
            binding.btnWizToggleOtherProvider.text = if (isVisible) {
                "Services payants (Claude / OpenAI — carte requise) ▾"
            } else {
                "Services payants (Claude / OpenAI — carte requise) ▴"
            }
        }

        binding.btnWizPasteMistral.setOnClickListener { pasteIntoField(binding.etWizMistralKey) }
        binding.btnWizPasteGemini.setOnClickListener { pasteIntoField(binding.etWizGeminiKey) }
        binding.btnWizPasteGroq.setOnClickListener { pasteIntoField(binding.etWizGroqKey) }
        binding.btnWizPasteClaude.setOnClickListener { pasteIntoField(binding.etWizClaudeKey) }
        binding.btnWizPasteOther.setOnClickListener { pasteIntoField(binding.etWizOtherKey) }

        binding.btnWizUseClipboardKey.setOnClickListener {
            applyDetectedClipboardKey()
        }
        binding.btnWizDismissClipboard.setOnClickListener {
            if (pendingClipboardKey.isNotEmpty()) {
                dismissedClipboardKeyHash = pendingClipboardKey.hashCode()
            }
            binding.cardWizClipboardDetected.visibility = View.GONE
        }

        attachAutoSaveKey(binding.etWizMistralKey, LlmCommon.PROVIDER_OPENAI_COMPAT, compatPreset = "mistral")
        attachAutoSaveKey(binding.etWizGeminiKey, LlmCommon.PROVIDER_GEMINI)
        attachAutoSaveKey(binding.etWizGroqKey, LlmCommon.PROVIDER_OPENAI_COMPAT, compatPreset = "groq")
        attachAutoSaveKey(binding.etWizClaudeKey, LlmCommon.PROVIDER_CLAUDE)
        attachAutoSaveKey(binding.etWizOtherKey, LlmCommon.PROVIDER_OPENAI_COMPAT, compatPreset = "openai")

        binding.btnWizTestMistral.setOnClickListener {
            val key = binding.etWizMistralKey.text?.toString()?.trim().orEmpty()
            testProviderKey(LlmCommon.PROVIDER_OPENAI_COMPAT, key, compatPreset = "mistral")
        }
        binding.btnWizTestGemini.setOnClickListener {
            val key = binding.etWizGeminiKey.text?.toString()?.trim().orEmpty()
            testProviderKey(LlmCommon.PROVIDER_GEMINI, key)
        }
        binding.btnWizTestGroq.setOnClickListener {
            val key = binding.etWizGroqKey.text?.toString()?.trim().orEmpty()
            testProviderKey(LlmCommon.PROVIDER_OPENAI_COMPAT, key, compatPreset = "groq")
        }
        binding.btnWizTestClaude.setOnClickListener {
            val key = binding.etWizClaudeKey.text?.toString()?.trim().orEmpty()
            testProviderKey(LlmCommon.PROVIDER_CLAUDE, key)
        }

        // Étape 3 : Activer Tuxthographe (et définir par défaut uniquement en mode clavier complet Q6.5)
        binding.btnWizOpenImeSettings.setOnClickListener {
            startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))
        }
        binding.btnWizSetDefaultIme.setOnClickListener {
            val imm = getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager
            imm.showInputMethodPicker()
        }

        // Étape 4 : Détection live de correction via IME ou bouton direct
        binding.etWizTryInput.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
            override fun afterTextChanged(s: Editable?) {
                val now = s?.toString().orEmpty().trim()
                if (now.isNotEmpty() && now != initialTryText.trim()) {
                    binding.tvWizTrySuccess.visibility = View.VISIBLE
                    binding.tvWizTrySuccess.text = "✓ Bravo, le texte a bien été corrigé !"
                }
            }
        })
        binding.btnWizDirectTest.setOnClickListener { runStep4DirectTest() }
        binding.btnWizInstallGrammalecte.setOnClickListener { installGrammalecteFromWizard() }

        binding.btnWizPrev.setOnClickListener {
            val cfg = app.configRepo.loadConfig()
            val prev = when {
                currentStep == 4 && cfg.androidUsageMode == AppConfig.USAGE_MODE_MINIMALIST -> 2
                else -> (currentStep - 1).coerceAtLeast(1)
            }
            goToStep(prev)
        }
        binding.btnWizNext.setOnClickListener {
            if (currentStep >= 4) {
                finishWizard()
                return@setOnClickListener
            }
            val cfg = app.configRepo.loadConfig()
            val next = when {
                currentStep == 2 && cfg.androidUsageMode == AppConfig.USAGE_MODE_MINIMALIST -> 4
                else -> (currentStep + 1).coerceAtMost(4)
            }
            goToStep(next)
        }
    }

    private fun pasteIntoField(editText: com.google.android.material.textfield.TextInputEditText) {
        val clip = UiHelpers.readClipboardText(this).trim()
        if (clip.isEmpty()) {
            UiHelpers.showToast(this, "Le presse-papier est vide.")
            return
        }
        editText.setText(clip)
        editText.setSelection(clip.length)
        binding.cardWizClipboardDetected.visibility = View.GONE
    }

    private fun checkClipboardForApiKey() {
        val cfg = app.configRepo.loadConfig()
        if (currentStep != 2 || cfg.routingPolicy == AppConfig.POLICY_PRIVATE_STRICT) {
            binding.cardWizClipboardDetected.visibility = View.GONE
            return
        }
        val clip = UiHelpers.readClipboardText(this).trim()
        if (clip.length < 12 || clip.contains('\n') || clip.contains(' ')) return
        if (clip.hashCode() == dismissedClipboardKeyHash) return
        val detected = LlmCommon.detectProviderFromApiKey(clip) ?: return
        val preset = LlmCommon.detectCompatPresetFromApiKey(clip).orEmpty()
        // Ne pas proposer une clé déjà enregistrée
        if (app.secretStore.getApiKeys(detected).contains(clip)) return
        pendingClipboardKey = clip
        pendingClipboardPreset = preset
        val name = when {
            preset == "groq" -> "Groq"
            detected == LlmCommon.PROVIDER_GEMINI -> "Gemini"
            detected == LlmCommon.PROVIDER_CLAUDE -> "Claude"
            else -> "OpenAI / compatible"
        }
        val masked = "${clip.take(4)}••••${clip.takeLast(3)}"
        binding.tvWizClipboardHint.text = "Clé $name détectée ($masked) dans ton presse-papier"
        binding.cardWizClipboardDetected.visibility = View.VISIBLE
    }

    private fun applyDetectedClipboardKey() {
        val key = pendingClipboardKey
        if (key.isBlank()) return
        val detected = LlmCommon.detectProviderFromApiKey(key) ?: return
        binding.cardWizClipboardDetected.visibility = View.GONE
        when {
            pendingClipboardPreset == "groq" -> binding.etWizGroqKey.setText(key)
            detected == LlmCommon.PROVIDER_GEMINI -> binding.etWizGeminiKey.setText(key)
            detected == LlmCommon.PROVIDER_CLAUDE -> {
                binding.layoutWizOtherProvider.visibility = View.VISIBLE
                binding.etWizClaudeKey.setText(key)
            }
            else -> {
                binding.layoutWizOtherProvider.visibility = View.VISIBLE
                binding.etWizOtherKey.setText(key)
            }
        }
    }

    private fun attachAutoSaveKey(
        editText: com.google.android.material.textfield.TextInputEditText,
        provider: String,
        compatPreset: String = "",
    ) {
        editText.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
            override fun afterTextChanged(s: Editable?) {
                if (suppressingKeyWatchers) return
                val raw = s?.toString()?.trim().orEmpty()
                if (raw.isEmpty()) return
                val detected = LlmCommon.detectProviderFromApiKey(raw) ?: provider
                val effectivePreset = LlmCommon.detectCompatPresetFromApiKey(raw) ?: compatPreset
                app.secretStore.setApiKey(detected, raw)
                val cfg = if (detected == LlmCommon.PROVIDER_OPENAI_COMPAT && effectivePreset.isNotBlank()) {
                    app.configRepo.loadConfig().applyOpenAiCompatPreset(effectivePreset, forceModels = true)
                } else {
                    app.configRepo.loadConfig().applyProviderDefaults(detected, rawKey = raw)
                }
                app.configRepo.saveConfig(cfg)
                val label = when {
                    detected == LlmCommon.PROVIDER_OPENAI_COMPAT && effectivePreset.isNotBlank() ->
                        LlmCommon.OPENAI_COMPAT_PRESETS[effectivePreset]?.shortLabel ?: LlmCommon.getProviderLabel(detected, short = true)
                    else -> LlmCommon.getProviderLabel(detected, short = true)
                }
                binding.tvWizKeyStatus.text = "Enregistré ✓ ($label, clé chiffrée)"
            }
        })
    }

    private fun testProviderKey(provider: String, key: String, compatPreset: String = "") {
        if (key.isBlank()) {
            binding.tvWizKeyStatus.text = "Colle d'abord une clé avant de tester."
            return
        }
        val effectivePreset = LlmCommon.detectCompatPresetFromApiKey(key) ?: compatPreset
        app.secretStore.setApiKey(provider, key)
        val cfg = if (provider == LlmCommon.PROVIDER_OPENAI_COMPAT && effectivePreset.isNotBlank()) {
            app.configRepo.loadConfig().applyOpenAiCompatPreset(effectivePreset, forceModels = true)
        } else {
            app.configRepo.loadConfig().applyProviderDefaults(provider, rawKey = key)
        }
        app.configRepo.saveConfig(cfg)
        val model = cfg.fastMode.model
        val baseUrl = if (provider == LlmCommon.PROVIDER_OPENAI_COMPAT) cfg.openaiBaseUrl else null
        binding.tvWizKeyStatus.text = "Vérification en cours…"
        lifecycleScope.launch {
            val (ok, msg) = app.llmRouter.testConnection(provider, model, tempKey = key, tempBaseUrl = baseUrl)
            binding.tvWizKeyStatus.text = if (ok) "Enregistré ✓ — $msg" else msg
        }
    }

    private fun runStep4DirectTest() {
        val text = binding.etWizTryInput.text?.toString().orEmpty()
        if (text.isBlank()) return
        binding.btnWizDirectTest.isEnabled = false
        lifecycleScope.launch {
            val outcome = app.llmRouter.process(text, modeName = "fast", sourcePackage = packageName, sourceAppLabel = "Tutoriel")
            binding.btnWizDirectTest.isEnabled = true
            when (outcome) {
                is RouteOutcome.Success -> {
                    binding.etWizTryInput.setText(outcome.result.text)
                    binding.tvWizTrySuccess.visibility = View.VISIBLE
                    binding.tvWizTrySuccess.text = "✓ Essai réussi (${outcome.result.latencyMs} ms) !"
                }
                is RouteOutcome.Skipped -> {
                    binding.tvWizTrySuccess.visibility = View.VISIBLE
                    binding.tvWizTrySuccess.text = outcome.reason
                }
                is RouteOutcome.Failure -> {
                    lastErrorCode = outcome.errorCode
                    binding.tvWizTrySuccess.visibility = View.VISIBLE
                    binding.tvWizTrySuccess.text = outcome.userMessage
                }
            }
        }
    }

    private fun goToStep(step: Int) {
        currentStep = step.coerceIn(1, 4)
        binding.pbWizardStep.progress = currentStep
        binding.tvWizardStepLabel.text = "Étape $currentStep / 4"
        binding.stepWelcome.visibility = if (currentStep == 1) View.VISIBLE else View.GONE
        binding.stepKeys.visibility = if (currentStep == 2) View.VISIBLE else View.GONE
        binding.stepKeyboard.visibility = if (currentStep == 3) View.VISIBLE else View.GONE
        binding.stepTry.visibility = if (currentStep == 4) View.VISIBLE else View.GONE
        binding.btnWizPrev.isEnabled = currentStep > 1
        binding.btnWizNext.text = if (currentStep == 4) "Commencer" else "Suivant"

        val cfg = app.configRepo.loadConfig()
        if (currentStep == 2) {
            val offline = cfg.routingPolicy == AppConfig.POLICY_PRIVATE_STRICT
            binding.layoutOnlineKeysContainer.visibility = if (offline) View.GONE else View.VISIBLE
            binding.layoutWizOfflineCard.visibility = if (offline) View.VISIBLE else View.GONE
            if (offline) {
                val hw = app.probeHardware()
                val installed = app.grammalecteEngine.isInstalled()
                binding.tvWizOfflineNotice.text =
                    "${hw.summaryFr}\n\n" +
                        "Grammalecte (~7 Mo) corrige l'orthographe et la grammaire sans IA ni compte."
                binding.btnWizInstallGrammalecte.visibility = if (installed) View.GONE else View.VISIBLE
                binding.tvWizOfflineStatus.text = if (installed) "✓ Grammalecte est déjà installé." else ""
            }
        } else if (currentStep == 3) {
            refreshKeyboardStepStatus()
        } else if (currentStep == 4) {
            binding.tvWizTryInstructions.text = when {
                cfg.androidUsageMode == AppConfig.USAGE_MODE_MINIMALIST ->
                    "Touche le bouton ci-dessous pour vérifier que la correction fonctionne."
                cfg.isFullKeyboardMode() ->
                    "Touche le champ ci-dessous pour ouvrir le clavier complet Tuxthographe, modifie un mot puis touche « Corriger » au-dessus des lettres."
                else ->
                    "Touche la phrase ci-dessous, appuie sur le bouton ⌨ de ton clavier, choisis « Tuxthographe » puis « Corriger »."
            }
        }
    }

    private fun installGrammalecteFromWizard() {
        val gram = LocalModelCatalog.grammalecteEntry(LocalModelCatalog.loadFromAssets(this))
        val dir = ModelStorageManager.resolveActiveModelsDir(this, app.configRepo.loadConfig().localModelsDir)
        val net = app.probeNetwork()
        if (!net.isOnline) {
            binding.tvWizOfflineStatus.text = "Connecte-toi à internet pour télécharger Grammalecte (~7 Mo)."
            return
        }
        if (NetworkProbe.shouldWarnOnDownload(net)) {
            com.google.android.material.dialog.MaterialAlertDialogBuilder(this)
                .setTitle("Connexion mobile détectée")
                .setMessage("Grammalecte pèse environ 7 Mo. Attendre un Wi-Fi illimité ou télécharger maintenant ?")
                .setPositiveButton("Attendre le Wi-Fi") { _, _ ->
                    ModelDownloadScheduler.enqueue(this, gram, dir, allowMetered = false)
                    observeGrammalecteDownload(gram)
                    binding.tvWizOfflineStatus.text = "Programmé dès le retour d'un Wi-Fi illimité ✓"
                }
                .setNeutralButton("Télécharger") { _, _ ->
                    ModelDownloadScheduler.enqueue(this, gram, dir, allowMetered = true)
                    observeGrammalecteDownload(gram)
                    binding.tvWizOfflineStatus.text = "Téléchargement de Grammalecte démarré…"
                }
                .setNegativeButton("Annuler", null)
                .show()
        } else {
            ModelDownloadScheduler.enqueue(this, gram, dir, allowMetered = false)
            observeGrammalecteDownload(gram)
            binding.tvWizOfflineStatus.text = "Téléchargement de Grammalecte démarré…"
        }
    }

    private fun observeGrammalecteDownload(gram: LocalModelEntry) {
        gramObserveJob?.cancel()
        gramObserveJob = lifecycleScope.launch {
            ModelDownloadScheduler.observeDownload(this@OnboardingActivity, gram.id).collect { infos ->
                val info = infos.firstOrNull() ?: return@collect
                when (info.state) {
                    WorkInfo.State.ENQUEUED -> {
                        binding.tvWizOfflineStatus.text = "En attente d'un Wi-Fi illimité…"
                    }
                    WorkInfo.State.RUNNING -> {
                        val pct = info.progress.getInt(ModelDownloadWorker.KEY_PERCENT, 0)
                        binding.tvWizOfflineStatus.text = "Téléchargement de Grammalecte : $pct %"
                    }
                    WorkInfo.State.SUCCEEDED -> {
                        binding.btnWizInstallGrammalecte.visibility = View.GONE
                        binding.tvWizOfflineStatus.text = "✓ Grammalecte installé et prêt !"
                    }
                    WorkInfo.State.FAILED, WorkInfo.State.CANCELLED -> {
                        val err = info.outputData.getString(ModelDownloadWorker.KEY_ERROR).orEmpty()
                        binding.tvWizOfflineStatus.text = err.ifBlank { "Téléchargement interrompu — tu peux réessayer." }
                    }
                    else -> Unit
                }
            }
        }
    }

    private fun refreshKeyboardStepStatus() {
        val cfg = app.configRepo.loadConfig()
        val isFull = cfg.isFullKeyboardMode()
        val enabled = UiHelpers.isCompanionImeEnabled(this)
        val isDefault = DefaultImeDetector.isTuxDefaultNow(this)
        if (isFull) {
            binding.tvWizKeyboardTitle.text = "Définir Tuxthographe comme clavier par défaut"
            binding.tvWizKeyboardDesc.text =
                "Deux gestes rapides :\n1. Active l'interrupteur « Tuxthographe » dans les réglages claviers.\n2. Choisis « Tuxthographe » comme clavier principal ci-dessous."
            binding.btnWizOpenImeSettings.text = "1. Activer Tuxthographe dans les réglages"
            binding.btnWizSetDefaultIme.visibility = View.VISIBLE
            binding.layoutWizKeyboardLayoutPicker.visibility = View.VISIBLE
            binding.tvWizImeState.text = when {
                enabled && isDefault -> "✓ 1. Activé · ✓ 2. Clavier par défaut prêt !"
                enabled -> "✓ 1. Activé · 2. Touche le bouton ci-dessous pour le définir par défaut"
                else -> "1. Pas encore activé · 2. Clavier par défaut en attente"
            }
        } else {
            binding.tvWizKeyboardTitle.text = "Activer la barre d'aide Tuxthographe"
            binding.tvWizKeyboardDesc.text =
                "Active simplement l'interrupteur « Tuxthographe » — garde ton clavier habituel (Gboard, Samsung…) comme clavier principal !"
            binding.btnWizOpenImeSettings.text = "Ouvrir les réglages claviers"
            binding.btnWizSetDefaultIme.visibility = View.GONE
            binding.layoutWizKeyboardLayoutPicker.visibility = View.GONE
            binding.tvWizImeState.text = if (enabled) {
                "État : ✓ Barre d'aide activée"
            } else {
                "État : pas encore activé"
            }
        }
        binding.tvWizDefaultImeAlert.visibility =
            if (ImeSafetyGuard.shouldShowDefaultImeDangerBanner(isDefault, isFull)) View.VISIBLE else View.GONE
        binding.tvWizSamsungTip.visibility =
            if (!isFull && ImeSafetyGuard.isSamsungDevice(Build.MANUFACTURER)) View.VISIBLE else View.GONE
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus && currentStep == 3) refreshKeyboardStepStatus()
    }

    override fun onResume() {
        super.onResume()
        if (currentStep == 2) checkClipboardForApiKey()
        if (currentStep == 3) refreshKeyboardStepStatus()
    }

    private fun openAiHelp(question: String = "") {
        val cfg = app.configRepo.loadConfig()
        val prompt = AiHelpPromptBuilder.buildPrompt(
            appVersion = BuildConfig.VERSION_NAME,
            androidRelease = Build.VERSION.RELEASE ?: "?",
            activeProvider = cfg.activeProvider,
            routingPolicy = cfg.routingPolicy,
            usageMode = cfg.androidUsageMode,
            imeEnabled = UiHelpers.isCompanionImeEnabled(this),
            imeIsDefault = DefaultImeDetector.isTuxDefaultNow(this),
            isOnline = app.isNetworkOnline(),
            isMetered = app.isNetworkMetered(),
            currentScreen = "Tutoriel étape $currentStep",
            lastErrorCode = lastErrorCode,
            userQuestion = question,
            extraSecrets = app.secretStore.getAllSecrets(),
        )
        QrImportHelper.launchAiHelpShareSheet(this, prompt)
    }

    private fun openUrl(url: String) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        } catch (_: Exception) {
            UiHelpers.showToast(this, "Impossible d'ouvrir le navigateur.")
        }
    }

    private fun finishWizard() {
        val cfg = app.configRepo.loadConfig()
        app.configRepo.saveConfig(cfg.copy(wizardCompleted = true))
        startActivity(Intent(this, MainActivity::class.java))
        finish()
    }

    companion object {
        private const val STATE_STEP = "wizard_current_step"
    }
}
