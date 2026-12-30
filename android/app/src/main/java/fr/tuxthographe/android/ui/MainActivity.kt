package fr.tuxthographe.android.ui

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.text.Editable
import android.text.TextWatcher
import android.view.LayoutInflater
import android.view.View
import android.view.inputmethod.InputMethodManager
import android.widget.ArrayAdapter
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import com.google.android.material.button.MaterialButton
import com.google.android.material.chip.Chip
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.textfield.TextInputEditText
import androidx.work.WorkInfo
import fr.tuxthographe.android.BuildConfig
import fr.tuxthographe.android.R
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.core.AiHelpPromptBuilder
import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.AppDefaults
import fr.tuxthographe.android.core.BugReporter
import fr.tuxthographe.android.core.ContextProfile
import fr.tuxthographe.android.core.KeyPoolManager
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.core.PrivacyBlacklist
import fr.tuxthographe.android.core.SimpleModePolicy
import fr.tuxthographe.android.core.TelemetrySanitizer
import fr.tuxthographe.android.databinding.ActivityMainBinding
import fr.tuxthographe.android.ime.DefaultImeDetector
import fr.tuxthographe.android.ime.ImeSafetyGuard
import fr.tuxthographe.android.llm.RouteOutcome
import fr.tuxthographe.android.local.DownloadProgress
import fr.tuxthographe.android.local.GrammalecteEngine
import fr.tuxthographe.android.local.HardwareProbe
import fr.tuxthographe.android.local.LocalModelCatalog
import fr.tuxthographe.android.local.LocalModelEntry
import fr.tuxthographe.android.local.ModelDownloadScheduler
import fr.tuxthographe.android.local.ModelDownloadWorker
import fr.tuxthographe.android.local.ModelStorageManager
import fr.tuxthographe.android.local.NetworkProbe
import fr.tuxthographe.android.local.StorageVolumeInfo
import fr.tuxthographe.android.updater.AppUpdater
import fr.tuxthographe.android.updater.ReleaseInfo
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var app: TuxApplication
    private lateinit var updater: AppUpdater
    private lateinit var historyAdapter: HistoryAdapter

    private var sandboxProfileId: String = "chat"
    private var lastSandboxOriginal: String = ""
    private var editingProvider: String = LlmCommon.PROVIDER_GEMINI
    private var editingCompatPreset: String = "mistral"
    private var pendingClipboardApiKey: String = ""
    private var pendingClipboardApiPreset: String = ""
    private var dismissedApiClipboardHash: Int = 0
    private var pendingReleaseInfo: ReleaseInfo? = null
    private var lastErrorCode: String = ""
    private var historyFilter: String = "all" // "all" | "fast" | "reformulate"
    private var historySearchQuery: String = ""
    private var currentTabName: String = "Accueil"

    private var suppressingCallbacks = false
    private val profileViews = mutableListOf<ProfileEditorRef>()
    private var localCatalog: List<LocalModelEntry> = emptyList()
    private var storageVolumes: List<StorageVolumeInfo> = emptyList()
    private var pendingMoveTargetVolume: StorageVolumeInfo? = null
    private var gramObserveJob: Job? = null
    private var llmObserveJob: Job? = null
    private var observedLlmModelId: String = ""
    private val lastWorkStateByModelId = mutableMapOf<String, WorkInfo.State>()

    private data class ProfileEditorRef(
        val id: String,
        val label: String,
        val etKeywords: TextInputEditText,
        val etInstruction: TextInputEditText,
    )

    private val importJsonLauncher = registerForActivityResult(
        ActivityResultContracts.OpenDocument()
    ) { uri ->
        if (uri != null) handleImportConfig(uri)
    }

    private val exportJsonLauncher = registerForActivityResult(
        ActivityResultContracts.CreateDocument("application/json")
    ) { uri ->
        if (uri != null) handleExportConfig(uri)
    }

    private val qrScanLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { res ->
        if (res.resultCode == Activity.RESULT_OK) {
            val content = res.data?.getStringExtra(QrScannerActivity.EXTRA_QR_CONTENT).orEmpty()
            if (content.isNotBlank()) {
                QrImportHelper.promptPinAndImport(this, content) {
                    refreshAllUi()
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        app = application as TuxApplication
        val cfg = app.configRepo.loadConfig()
        applySelectedTheme(cfg.themeMode)
        super.onCreate(savedInstanceState)

        // Lancement auto du tutoriel 4 étapes si premier démarrage (et aucune clé configurée)
        if (!cfg.wizardCompleted && !intent.getBooleanExtra(EXTRA_SKIP_WIZARD_REDIRECT, false)) {
            startActivity(Intent(this, OnboardingActivity::class.java))
            finish()
            return
        }

        updater = AppUpdater(this)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        applyEdgeToEdgeInsets()

        binding.tvHeaderVersion.text = "v${BuildConfig.VERSION_NAME} · ${getString(R.string.simple_mode_subtitle)}"

        setupBottomNav()
        setupHomeTab()
        setupApiTab()
        setupHistoryTab()
        setupSettingsTab()

        refreshAllUi()
        scheduleSilentUpdateCheck()
    }

    private fun applySelectedTheme(themeMode: String) {
        setTheme(UiHelpers.resolveThemeResId(themeMode, UiHelpers.isSystemDarkMode(this)))
    }

    private fun applyEdgeToEdgeInsets() {
        val headerBaseTop = binding.headerBar.paddingTop
        val navBaseBottom = binding.bottomNav.paddingBottom
        val rootBaseBottom = binding.root.paddingBottom
        ViewCompat.setOnApplyWindowInsetsListener(binding.root) { v, insets ->
            val sysBars = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            )
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            binding.headerBar.setPadding(
                binding.headerBar.paddingLeft,
                headerBaseTop + sysBars.top,
                binding.headerBar.paddingRight,
                binding.headerBar.paddingBottom,
            )
            binding.bottomNav.setPadding(
                binding.bottomNav.paddingLeft,
                binding.bottomNav.paddingTop,
                binding.bottomNav.paddingRight,
                navBaseBottom + sysBars.bottom,
            )
            val imeExtra = (ime.bottom - sysBars.bottom).coerceAtLeast(0)
            v.setPadding(v.paddingLeft, v.paddingTop, v.paddingRight, rootBaseBottom + imeExtra)
            insets
        }
    }

    override fun onResume() {
        super.onResume()
        if (!::binding.isInitialized) return
        refreshDefaultImeBanner()
        refreshCrashBanner()
        refreshIntegrationStatuses()
        refreshHeaderBadge()
        refreshHistory()
        checkClipboardForApiKeyInMain()
    }

    private fun setupBottomNav() {
        binding.bottomNav.setOnItemSelectedListener { item ->
            binding.tabHome.visibility = if (item.itemId == R.id.nav_home) View.VISIBLE else View.GONE
            binding.tabApi.visibility = if (item.itemId == R.id.nav_api) View.VISIBLE else View.GONE
            binding.tabHistory.visibility = if (item.itemId == R.id.nav_history) View.VISIBLE else View.GONE
            binding.tabSettings.visibility = if (item.itemId == R.id.nav_settings) View.VISIBLE else View.GONE
            currentTabName = when (item.itemId) {
                R.id.nav_api -> "Moteur & Clés"
                R.id.nav_history -> "Historique"
                R.id.nav_settings -> "Réglages"
                else -> "Accueil"
            }
            if (item.itemId == R.id.nav_history) refreshHistory()
            true
        }
    }

    private fun setupHomeTab() {
        binding.btnRestoreDefaultKeyboard.setOnClickListener {
            val imm = getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager
            imm.showInputMethodPicker()
        }
        binding.btnCrashBannerSend.setOnClickListener { showBugReportDialog(fromPendingCrash = true) }
        binding.btnCrashBannerDismiss.setOnClickListener {
            app.crashGuard.dismissPendingCrash()
            binding.cardCrashBanner.visibility = View.GONE
        }
        binding.btnUpdateBannerInstall.setOnClickListener {
            val info = pendingReleaseInfo ?: return@setOnClickListener
            confirmAndDownloadUpdate(info)
        }
        binding.btnUpdateBannerLater.setOnClickListener {
            binding.cardUpdateBanner.visibility = View.GONE
        }
        binding.btnUpdateBannerIgnore.setOnClickListener {
            val info = pendingReleaseInfo ?: return@setOnClickListener
            val cfg = app.configRepo.loadConfig()
            app.configRepo.saveConfig(cfg.copy(ignoredUpdateVersion = info.versionName))
            binding.cardUpdateBanner.visibility = View.GONE
            UiHelpers.showToast(this, "Version ${info.versionName} ignorée.")
        }

        binding.btnSandboxFast.setOnClickListener { runSandbox("fast") }
        binding.btnSandboxReform.setOnClickListener { runSandbox("reformulate") }
        binding.btnSandboxCopy.setOnClickListener {
            val out = binding.tvSandboxOutput.text?.toString().orEmpty()
            if (out.isNotBlank()) {
                UiHelpers.copyToClipboard(this, "Tuxthographe", out)
                UiHelpers.showToast(this, "Résultat copié !")
            }
        }
        binding.btnSandboxUndo.setOnClickListener {
            if (lastSandboxOriginal.isNotBlank()) {
                binding.etSandboxInput.setText(lastSandboxOriginal)
                binding.tvSandboxOutput.visibility = View.GONE
                binding.btnSandboxCopy.visibility = View.GONE
                binding.btnSandboxUndo.visibility = View.GONE
                binding.tvSandboxMeta.text = "↩ Texte d'origine restauré"
            }
        }

        binding.switchImeAutoReturn.setOnCheckedChangeListener { _, checked ->
            if (suppressingCallbacks) return@setOnCheckedChangeListener
            val cfg = app.configRepo.loadConfig()
            app.configRepo.saveConfig(cfg.copy(imeAutoReturnToPrevious = checked))
        }
        binding.btnOpenImeSettings.setOnClickListener {
            startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))
        }
        binding.btnHomeSetDefaultKeyboard.setOnClickListener {
            val imm = getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager
            imm.showInputMethodPicker()
        }
        binding.chipGroupKeyboardLayout.setOnCheckedStateChangeListener { _, checkedIds ->
            if (suppressingCallbacks) return@setOnCheckedStateChangeListener
            val layout = if (checkedIds.firstOrNull() == R.id.chipLayoutQwerty) {
                AppConfig.LAYOUT_QWERTY
            } else {
                AppConfig.LAYOUT_AZERTY
            }
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(keyboardLayout = layout))
        }
        binding.btnKeyboardStyle.setOnClickListener {
            val choices = fr.tuxthographe.android.ime.TuxKeyboardStyles.ALL_CHOICES
            val current = app.configRepo.loadConfig().keyboardStyle
            val currentIdx = choices.indexOfFirst { it.first == current }.coerceAtLeast(0)
            com.google.android.material.dialog.MaterialAlertDialogBuilder(this)
                .setTitle("Style du clavier & barre Tux")
                .setSingleChoiceItems(choices.map { it.second }.toTypedArray(), currentIdx) { dialog, which ->
                    val chosen = choices[which].first
                    app.configRepo.saveConfig(app.configRepo.loadConfig().copy(keyboardStyle = chosen))
                    binding.btnKeyboardStyle.text = "Style du clavier : ${choices[which].second}"
                    dialog.dismiss()
                }
                .setNegativeButton("Fermer", null)
                .show()
        }
        binding.btnHomeScanQr.setOnClickListener {
            qrScanLauncher.launch(Intent(this, QrScannerActivity::class.java))
        }
        binding.btnHomeReviewTutorial.setOnClickListener {
            startActivity(Intent(this, OnboardingActivity::class.java))
        }

        binding.switchBubbleDirectFast.setOnCheckedChangeListener { _, checked ->
            if (suppressingCallbacks) return@setOnCheckedChangeListener
            val cfg = app.configRepo.loadConfig()
            app.configRepo.saveConfig(cfg.copy(bubbleDirectTapFast = checked))
        }
        binding.btnConfigureBubble.setOnClickListener {
            if (BuildConfig.HAS_BUBBLE) showBubbleSetupDialog() else showBubbleEditionInfoDialog()
        }
        if (!BuildConfig.HAS_BUBBLE) {
            binding.switchBubbleDirectFast.visibility = View.GONE
            binding.tvBubbleDescription.text =
                "Édition standard sans bulle (compatible installation directe). Branche en USB pour l'édition Bulle."
            binding.btnConfigureBubble.text = "Comment l'obtenir ?"
        }
    }

    private fun runSandbox(modeName: String) {
        val input = binding.etSandboxInput.text?.toString().orEmpty()
        if (input.isBlank()) {
            UiHelpers.showToast(this, "Saisis un texte à tester.")
            return
        }
        lastSandboxOriginal = input
        binding.pbSandbox.visibility = View.VISIBLE
        binding.btnSandboxFast.isEnabled = false
        binding.btnSandboxReform.isEnabled = false
        lifecycleScope.launch {
            val outcome = app.llmRouter.process(
                text = input,
                modeName = modeName,
                sourcePackage = packageName,
                sourceAppLabel = "Zone d'essai",
                overrideProfileId = sandboxProfileId,
            )
            binding.pbSandbox.visibility = View.GONE
            binding.btnSandboxFast.isEnabled = true
            binding.btnSandboxReform.isEnabled = true
            when (outcome) {
                is RouteOutcome.Success -> {
                    UiHelpers.performSuccessFeedback(this@MainActivity)
                    binding.tvSandboxMeta.visibility = View.VISIBLE
                    binding.tvSandboxMeta.setTextColor(UiHelpers.resolveThemeColor(this@MainActivity, R.attr.tuxStatusInfo, R.color.tux_sky_400))
                    binding.tvSandboxOutput.visibility = View.VISIBLE
                    binding.btnSandboxCopy.visibility = View.VISIBLE
                    binding.btnSandboxUndo.visibility = View.VISIBLE
                    val extra = if (outcome.result.fallbackNote.isNotBlank()) " · ${outcome.result.fallbackNote}" else ""
                    val adv = app.configRepo.loadConfig().advancedMode
                    binding.tvSandboxMeta.text = if (adv) {
                        "${outcome.result.model} · ${outcome.result.latencyMs} ms · ${outcome.result.inputTokens}/${outcome.result.outputTokens} jetons$extra"
                    } else {
                        "✓ Prêt$extra"
                    }
                    binding.tvSandboxOutput.text = outcome.result.text
                    refreshHistory()
                }
                is RouteOutcome.Skipped -> {
                    binding.tvSandboxMeta.visibility = View.VISIBLE
                    binding.tvSandboxMeta.setTextColor(UiHelpers.resolveThemeColor(this@MainActivity, R.attr.tuxStatusInfo, R.color.tux_sky_400))
                    binding.tvSandboxMeta.text = outcome.reason
                }
                is RouteOutcome.Failure -> {
                    lastErrorCode = outcome.errorCode
                    UiHelpers.performErrorFeedback(this@MainActivity)
                    binding.tvSandboxMeta.visibility = View.VISIBLE
                    binding.tvSandboxMeta.setTextColor(UiHelpers.resolveThemeColor(this@MainActivity, R.attr.tuxStatusError, R.color.tux_rose_400))
                    binding.tvSandboxMeta.text = outcome.userMessage
                }
            }
        }
    }

    private fun setupApiTab() {
        val powerLabels = LlmCommon.POWER_LEVELS.map { it.second }
        val powerAdapter = ArrayAdapter(this, android.R.layout.simple_dropdown_item_1line, powerLabels)
        binding.actFastPower.setAdapter(powerAdapter)
        binding.actReformPower.setAdapter(powerAdapter)

        binding.btnApiScanQr.setOnClickListener {
            qrScanLauncher.launch(Intent(this, QrScannerActivity::class.java))
        }

        binding.chipGroupRoutingPolicy.setOnCheckedStateChangeListener { _, checkedIds ->
            if (suppressingCallbacks) return@setOnCheckedStateChangeListener
            val policy = when (checkedIds.firstOrNull()) {
                R.id.chipPolicyCloud -> AppConfig.POLICY_CLOUD_FIRST
                R.id.chipPolicyOffline -> AppConfig.POLICY_PRIVATE_STRICT
                R.id.chipPolicyLocalFirst -> AppConfig.POLICY_LOCAL_FIRST
                else -> AppConfig.POLICY_AUTO
            }
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(routingPolicy = policy))
            refreshHeaderBadge()
        }

        setupLocalAiCard()

        binding.chipGroupProviders.setOnCheckedStateChangeListener { _, checkedIds ->
            if (suppressingCallbacks) return@setOnCheckedStateChangeListener
            val checked = checkedIds.firstOrNull()
            val (newProvider, newPreset) = when (checked) {
                R.id.chipProviderMistral -> LlmCommon.PROVIDER_OPENAI_COMPAT to "mistral"
                R.id.chipProviderGroq -> LlmCommon.PROVIDER_OPENAI_COMPAT to "groq"
                R.id.chipProviderClaude -> LlmCommon.PROVIDER_CLAUDE to ""
                R.id.chipProviderOpenAi -> LlmCommon.PROVIDER_OPENAI_COMPAT to "openai"
                else -> LlmCommon.PROVIDER_GEMINI to ""
            }
            if (newProvider != editingProvider || (newProvider == LlmCommon.PROVIDER_OPENAI_COMPAT && newPreset != editingCompatPreset)) {
                val updated = if (newProvider == LlmCommon.PROVIDER_OPENAI_COMPAT && newPreset.isNotBlank()) {
                    app.configRepo.loadConfig().applyOpenAiCompatPreset(newPreset, forceModels = true)
                } else {
                    app.configRepo.loadConfig().applyProviderDefaults(newProvider)
                }
                app.configRepo.saveConfig(updated)
                editingProvider = newProvider
                if (newPreset.isNotBlank()) editingCompatPreset = newPreset
                loadApiTabFields(updated)
                refreshHeaderBadge()
            }
        }

        binding.btnOpenProviderKeySite.setOnClickListener {
            val url = resolveCurrentProviderKeyUrl()
            try {
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
            } catch (_: Exception) {
                UiHelpers.showToast(this, "Impossible d'ouvrir le navigateur.")
            }
        }

        binding.btnPasteApiKey.setOnClickListener {
            val clip = UiHelpers.readClipboardText(this).trim()
            if (clip.isEmpty()) {
                UiHelpers.showToast(this, "Le presse-papier est vide.")
                return@setOnClickListener
            }
            binding.etApiKey.setText(clip)
            binding.etApiKey.setSelection(clip.length)
            binding.cardApiClipboardDetected.visibility = View.GONE
        }

        binding.btnApiUseClipboardKey.setOnClickListener {
            val key = pendingClipboardApiKey
            if (key.isBlank()) return@setOnClickListener
            binding.cardApiClipboardDetected.visibility = View.GONE
            val detected = LlmCommon.detectProviderFromApiKey(key) ?: editingProvider
            if (detected == LlmCommon.PROVIDER_OPENAI_COMPAT && pendingClipboardApiPreset.isNotBlank()) {
                editingCompatPreset = pendingClipboardApiPreset
            }
            editingProvider = detected
            binding.etApiKey.setText(key)
            binding.etApiKey.setSelection(key.length)
        }
        binding.btnApiDismissClipboard.setOnClickListener {
            if (pendingClipboardApiKey.isNotEmpty()) {
                dismissedApiClipboardHash = pendingClipboardApiKey.hashCode()
            }
            binding.cardApiClipboardDetected.visibility = View.GONE
        }

        binding.btnAddKeyToPool.setOnClickListener {
            val raw = binding.etApiKey.text?.toString()?.trim().orEmpty()
            if (raw.isEmpty()) {
                UiHelpers.showToast(this, "Colle d'abord une clé API.")
                return@setOnClickListener
            }
            val detected = LlmCommon.detectProviderFromApiKey(raw) ?: editingProvider
            val detectedPreset = LlmCommon.detectCompatPresetFromApiKey(raw)
                ?: if (detected == LlmCommon.PROVIDER_OPENAI_COMPAT) editingCompatPreset else ""
            val added = app.secretStore.addApiKey(detected, raw)
            editingProvider = detected
            if (detectedPreset.isNotBlank()) editingCompatPreset = detectedPreset
            val updated = if (detected == LlmCommon.PROVIDER_OPENAI_COMPAT && detectedPreset.isNotBlank()) {
                app.configRepo.loadConfig().applyOpenAiCompatPreset(detectedPreset, forceModels = true)
            } else {
                app.configRepo.loadConfig().applyProviderDefaults(detected, rawKey = raw)
            }
            app.configRepo.saveConfig(updated)
            binding.etApiKey.setText("")
            loadApiTabFields(updated)
            refreshHeaderBadge()
            val label = if (detected == LlmCommon.PROVIDER_OPENAI_COMPAT && detectedPreset.isNotBlank()) {
                LlmCommon.OPENAI_COMPAT_PRESETS[detectedPreset]?.shortLabel ?: LlmCommon.getProviderLabel(detected, short = true)
            } else {
                LlmCommon.getProviderLabel(detected, short = true)
            }
            UiHelpers.showToast(
                this,
                if (added) "Enregistré ✓ Clé $label ajoutée (chiffrée)." else "Cette clé est déjà enregistrée.",
            )
        }

        binding.btnTestConnection.setOnClickListener {
            val typedKey = binding.etApiKey.text?.toString()?.trim().orEmpty()
            val targetProvider = if (typedKey.isNotEmpty()) {
                LlmCommon.detectProviderFromApiKey(typedKey) ?: editingProvider
            } else {
                editingProvider
            }
            val detectedPreset = LlmCommon.detectCompatPresetFromApiKey(typedKey)
                ?: if (targetProvider == LlmCommon.PROVIDER_OPENAI_COMPAT) editingCompatPreset else ""
            val typedBase = if (targetProvider == LlmCommon.PROVIDER_OPENAI_COMPAT && detectedPreset.isNotBlank() && typedKey.startsWith("gsk_")) {
                LlmCommon.OPENAI_COMPAT_PRESETS.getValue("groq").baseUrl
            } else {
                binding.etOpenAiBaseUrl.text?.toString()?.trim().orEmpty()
            }
            val model = when {
                targetProvider == LlmCommon.PROVIDER_OPENAI_COMPAT && detectedPreset.isNotBlank() && typedKey.startsWith("gsk_") ->
                    LlmCommon.OPENAI_COMPAT_PRESETS.getValue("groq").defaultFastModel
                targetProvider == editingProvider -> binding.actFastModel.text?.toString()?.trim().orEmpty()
                else -> LlmCommon.defaultModelsForProvider(targetProvider).first
            }
            binding.tvApiTestResult.visibility = View.VISIBLE
            binding.tvApiTestResult.text = "Vérification en cours…"
            lifecycleScope.launch {
                val (ok, msg) = app.llmRouter.testConnection(
                    provider = targetProvider,
                    model = model,
                    tempKey = typedKey.ifEmpty { null },
                    tempBaseUrl = typedBase.ifEmpty { null },
                )
                if (ok && typedKey.isNotEmpty()) {
                    app.secretStore.addApiKey(targetProvider, typedKey)
                    val updated = if (targetProvider == LlmCommon.PROVIDER_OPENAI_COMPAT && detectedPreset.isNotBlank()) {
                        app.configRepo.loadConfig().applyOpenAiCompatPreset(detectedPreset, forceModels = true)
                    } else {
                        app.configRepo.loadConfig().applyProviderDefaults(targetProvider, rawKey = typedKey)
                    }
                    app.configRepo.saveConfig(updated)
                    editingProvider = targetProvider
                    if (detectedPreset.isNotBlank()) editingCompatPreset = detectedPreset
                    binding.etApiKey.setText("")
                    loadApiTabFields(updated)
                    refreshHeaderBadge()
                }
                binding.tvApiTestResult.text = if (ok) "Enregistré ✓ — $msg" else "Erreur — $msg"
            }
        }

        binding.switchAutoProviderFallback.setOnCheckedChangeListener { _, checked ->
            if (suppressingCallbacks) return@setOnCheckedChangeListener
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(autoProviderFallback = checked))
        }

        binding.btnLoadModels.setOnClickListener {
            val typedBase = binding.etOpenAiBaseUrl.text?.toString()?.trim().orEmpty()
            binding.tvApiTestResult.visibility = View.VISIBLE
            binding.tvApiTestResult.text = "Chargement des modèles…"
            lifecycleScope.launch {
                val res = app.llmRouter.listModels(
                    provider = editingProvider,
                    tempBaseUrl = typedBase.ifEmpty { null },
                )
                res.onSuccess { models ->
                    val merged = (models + LlmCommon.presetModelsForProvider(editingProvider)).distinct()
                    val adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_dropdown_item_1line, merged)
                    binding.actFastModel.setAdapter(adapter)
                    binding.actReformModel.setAdapter(adapter)
                    binding.tvApiTestResult.text = "${models.size} modèles chargés."
                }.onFailure { exc ->
                    binding.tvApiTestResult.text = app.llmRouter.formatProviderError(editingProvider, exc)
                }
            }
        }

        binding.btnApplyNaturalPrompt.setOnClickListener {
            val updated = app.configRepo.loadConfig().applyNaturalReformulatePrompt()
            app.configRepo.saveConfig(updated)
            binding.etReformPrompt.setText(updated.reformulateMode.systemPrompt)
            binding.switchNaturalStyle.isChecked = true
            UiHelpers.showToast(this, "Nouveau prompt naturel appliqué ✓")
        }

        binding.btnResetPrompts.setOnClickListener {
            binding.etFastPrompt.setText(AppDefaults.DEFAULT_FAST_PROMPT)
            binding.etReformPrompt.setText(AppDefaults.DEFAULT_REFORMULATE_PROMPT)
            UiHelpers.showToast(this, "Prompts par défaut restaurés (touche Enregistrer).")
        }

        binding.btnSaveApiModes.setOnClickListener { saveApiAndModes() }
    }

    private fun refreshKeyPoolList(provider: String) {
        binding.containerKeyPoolList.removeAllViews()
        val keys = app.secretStore.getApiKeys(provider)
        if (keys.isEmpty()) {
            val emptyTv = TextView(this).apply {
                text = "Aucune clé enregistrée pour ce service."
                setTextColor(getColor(R.color.tux_text_secondary))
                textSize = 12f
            }
            binding.containerKeyPoolList.addView(emptyTv)
            return
        }
        keys.forEachIndexed { idx, key ->
            val health = app.keyPoolManager.getKeyStatus(provider, key)
            val statusTxt = when (health.status) {
                "cooldown_rpm" -> "⏳ Pause (${health.remainingS.toInt()} s)"
                "cooldown_daily" -> "⏳ Quota jour atteint"
                "auth_invalid" -> "✕ Refusée"
                else -> "● Prête"
            }
            val masked = if (key.length > 8) "${key.take(4)}••••${key.takeLast(4)}" else "••••"
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = android.view.Gravity.CENTER_VERTICAL
                setPadding(0, 6, 0, 6)
            }
            val labelTv = TextView(this).apply {
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                text = "Clé #${idx + 1} ($masked) — $statusTxt"
                textSize = 12f
            }
            val delBtn = MaterialButton(this, null, com.google.android.material.R.attr.borderlessButtonStyle).apply {
                text = "Retirer"
                minHeight = dpToPx(48)
                contentDescription = "Retirer la clé ${idx + 1}"
                setOnClickListener {
                    app.secretStore.removeApiKeyAt(provider, idx)
                    refreshKeyPoolList(provider)
                    refreshHeaderBadge()
                }
            }
            row.addView(labelTv)
            row.addView(delBtn)
            binding.containerKeyPoolList.addView(row)
        }
    }

    private fun setupHistoryTab() {
        historyAdapter = HistoryAdapter(
            onCopyCorrected = { text ->
                UiHelpers.copyToClipboard(this, "Tuxthographe", text)
                UiHelpers.showToast(this, "Texte corrigé copié !")
            },
            onCopyOriginal = { text ->
                UiHelpers.copyToClipboard(this, "Tuxthographe (original)", text)
                UiHelpers.showToast(this, "Texte original copié !")
            },
        )
        binding.rvHistory.layoutManager = LinearLayoutManager(this)
        binding.rvHistory.adapter = historyAdapter

        binding.etHistorySearch.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
            override fun afterTextChanged(s: Editable?) {
                historySearchQuery = s?.toString().orEmpty().trim().lowercase()
                refreshHistory()
            }
        })

        binding.chipGroupHistoryFilter.setOnCheckedStateChangeListener { _, checkedIds ->
            historyFilter = when (checkedIds.firstOrNull()) {
                R.id.chipHistFast -> "fast"
                R.id.chipHistReform -> "reformulate"
                else -> "all"
            }
            refreshHistory()
        }

        binding.btnClearHistory.setOnClickListener {
            val count = app.configRepo.loadHistory().size
            if (count == 0) {
                UiHelpers.showToast(this, "L'historique est déjà vide.")
                return@setOnClickListener
            }
            MaterialAlertDialogBuilder(this)
                .setTitle("Effacer l'historique")
                .setMessage("Supprimer définitivement les $count entrée(s) enregistrées ?")
                .setPositiveButton("Effacer") { _, _ ->
                    app.configRepo.clearHistory()
                    refreshHistory()
                    UiHelpers.showToast(this, "Historique effacé.")
                }
                .setNegativeButton("Annuler", null)
                .show()
        }
    }

    private fun setupSettingsTab() {
        binding.chipGroupTheme.setOnCheckedStateChangeListener { _, checkedIds ->
            if (suppressingCallbacks) return@setOnCheckedStateChangeListener
            val nextTheme = when (checkedIds.firstOrNull()) {
                R.id.chipThemeLight -> AppConfig.THEME_LIGHT
                R.id.chipThemeDark -> AppConfig.THEME_DARK
                R.id.chipThemeHighContrast -> AppConfig.THEME_HIGH_CONTRAST
                else -> AppConfig.THEME_SYSTEM
            }
            val cfg = app.configRepo.loadConfig()
            if (cfg.themeMode != nextTheme) {
                app.configRepo.saveConfig(cfg.copy(themeMode = nextTheme))
                recreate()
            }
        }

        binding.switchHapticFeedback.setOnCheckedChangeListener { _, checked ->
            if (suppressingCallbacks) return@setOnCheckedChangeListener
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(hapticFeedbackEnabled = checked))
        }
        binding.switchNaturalStyle.setOnCheckedChangeListener { _, checked ->
            if (suppressingCallbacks) return@setOnCheckedChangeListener
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(naturalStyleEnabled = checked))
        }

        binding.chipGroupUsageMode.setOnCheckedStateChangeListener { _, checkedIds ->
            if (suppressingCallbacks) return@setOnCheckedStateChangeListener
            val mode = when (checkedIds.firstOrNull()) {
                R.id.chipUsageFullFuture -> AppConfig.USAGE_MODE_FULL_KEYBOARD
                R.id.chipUsageMinimalist -> AppConfig.USAGE_MODE_MINIMALIST
                else -> AppConfig.USAGE_MODE_COMPANION_IME
            }
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(androidUsageMode = mode))
            refreshCompanionCardCopy(mode)
            refreshDefaultImeBanner()
        }

        binding.btnAddDictWord.setOnClickListener {
            val word = binding.etDictWord.text?.toString()?.trim().orEmpty()
            if (word.isEmpty()) return@setOnClickListener
            val cfg = app.configRepo.loadConfig()
            if (cfg.personalDictionary.none { it.equals(word, ignoreCase = true) }) {
                app.configRepo.saveConfig(cfg.copy(personalDictionary = cfg.personalDictionary + word))
                binding.etDictWord.setText("")
                refreshDictionaryChips()
            }
        }

        binding.btnApplySuggestedBlacklist.setOnClickListener {
            val cfg = app.configRepo.loadConfig()
            val mergedPkgs = (cfg.privacyBlacklistPackages + PrivacyBlacklist.SUGGESTED_ANDROID_BLACKLIST_PACKAGES).distinct()
            val mergedKws = (cfg.privacyBlacklistKeywords + PrivacyBlacklist.SUGGESTED_BLACKLIST_KEYWORDS).distinct()
            app.configRepo.saveConfig(
                cfg.copy(
                    privacyBlacklistEnabled = true,
                    privacyBlacklistPackages = mergedPkgs,
                    privacyBlacklistKeywords = mergedKws,
                )
            )
            refreshBlacklistSummary()
            UiHelpers.showToast(this, "Applications bancaires et mots de passe protégés ✓")
        }
        binding.btnClearBlacklist.setOnClickListener {
            val cfg = app.configRepo.loadConfig()
            app.configRepo.saveConfig(cfg.copy(privacyBlacklistPackages = emptyList(), privacyBlacklistKeywords = emptyList()))
            refreshBlacklistSummary()
            UiHelpers.showToast(this, "Liste vidée.")
        }

        binding.btnCheckGithubUpdate.setOnClickListener {
            val cfg = app.configRepo.loadConfig()
            val repo = binding.etGithubRepo.text?.toString()?.trim().orEmpty()
                .ifBlank { cfg.githubRepo }
                .ifBlank { AppConfig.DEFAULT_GITHUB_REPO }
            app.configRepo.saveConfig(cfg.copy(githubRepo = repo))
            checkUpdate {
                updater.checkGitHubReleases(
                    repo = repo,
                    includePrereleases = cfg.includePrereleaseUpdates,
                    ignoredVersion = "",
                )
            }
        }
        binding.btnCheckLanUpdate.setOnClickListener {
            val url = binding.etLanManifestUrl.text?.toString()?.trim().orEmpty()
            val cfg = app.configRepo.loadConfig()
            app.configRepo.saveConfig(cfg.copy(lanUpdateManifestUrl = url))
            checkUpdate { updater.checkLanManifest(url) }
        }
        binding.btnInstallFoundUpdate.setOnClickListener {
            val info = pendingReleaseInfo ?: return@setOnClickListener
            confirmAndDownloadUpdate(info)
        }

        // Q4.2 : 1 seul bouton ouvrant le sélecteur Android pour partager vers toutes les IA installées
        binding.btnHelpAi.setOnClickListener {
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
                currentScreen = currentTabName,
                lastErrorCode = lastErrorCode,
                extraSecrets = app.secretStore.getAllSecrets(),
            )
            QrImportHelper.launchAiHelpShareSheet(this, prompt)
        }

        // Q4.1 : Rapport de bug 100 % anonyme
        binding.btnReportBug.setOnClickListener { showBugReportDialog(fromPendingCrash = false) }
        binding.btnAboutCredits.setOnClickListener { showCreditsDialog() }

        binding.switchAdvancedMode.setOnCheckedChangeListener { _, checked ->
            if (suppressingCallbacks) return@setOnCheckedChangeListener
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(advancedMode = checked))
            applyAdvancedModeVisibility(checked)
        }
        binding.switchIncludePrereleases.setOnCheckedChangeListener { _, checked ->
            if (suppressingCallbacks) return@setOnCheckedChangeListener
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(includePrereleaseUpdates = checked))
        }

        binding.btnImportJson.setOnClickListener {
            importJsonLauncher.launch(arrayOf("application/json", "text/plain", "*/*"))
        }
        binding.btnExportJson.setOnClickListener {
            exportJsonLauncher.launch("tuxthographe-config.json")
        }
        binding.btnAddProfile.setOnClickListener { showAddProfileDialog() }
        binding.btnSaveProfiles.setOnClickListener { saveProfilesFromEditors() }

        binding.btnExportDebugReport.setOnClickListener {
            val cfg = app.configRepo.loadConfig()
            val report = TelemetrySanitizer.buildSanitizedMarkdownReport(
                appVersionName = BuildConfig.VERSION_NAME,
                appVersionCode = BuildConfig.VERSION_CODE,
                androidRelease = Build.VERSION.RELEASE ?: "?",
                deviceModel = "${Build.MANUFACTURER} ${Build.MODEL}",
                config = cfg,
                configuredProviders = app.secretStore.getAllConfiguredFlags(),
                accessibilityEnabled = UiHelpers.isAccessibilityServiceEnabled(this),
                imeEnabled = UiHelpers.isCompanionImeEnabled(this),
                history = app.configRepo.loadHistory(),
                extraSecrets = app.secretStore.getAllSecrets(),
            )
            UiHelpers.copyToClipboard(this, "Rapport debug Tuxthographe", report)
            UiHelpers.showToast(this, "Rapport debug sanitisé copié.")
        }
    }

    private fun applyAdvancedModeVisibility(adv: Boolean) {
        binding.layoutHomeAdvancedMethods.visibility =
            if (SimpleModePolicy.showBubbleMethodCard(adv)) View.VISIBLE else View.GONE
        binding.layoutApiAdvanced.visibility =
            if (SimpleModePolicy.showAdvancedApiSettings(adv)) View.VISIBLE else View.GONE
        binding.chipPolicyLocalFirst.visibility = if (adv) View.VISIBLE else View.GONE
        binding.btnClearHistory.visibility =
            if (SimpleModePolicy.showClearHistoryButton(adv)) View.VISIBLE else View.GONE
        binding.layoutSettingsAdvanced.visibility =
            if (SimpleModePolicy.showProfilesAndJsonSection(adv)) View.VISIBLE else View.GONE
        refreshLocalAiCard()
    }

    private fun setupLocalAiCard() {
        localCatalog = LocalModelCatalog.loadFromAssets(this)

        binding.btnLocalDeleteAll.setOnClickListener {
            val cfg = app.configRepo.loadConfig()
            val dir = ModelStorageManager.resolveActiveModelsDir(this, cfg.localModelsDir)
            lifecycleScope.launch {
                val used = withContext(Dispatchers.IO) { ModelStorageManager.computeInstalledBytes(dir) }
                if (isFinishing || isDestroyed) return@launch
                if (used <= 0L) {
                    UiHelpers.showToast(this@MainActivity, "Aucun modèle local à supprimer.")
                    return@launch
                }
                MaterialAlertDialogBuilder(this@MainActivity)
                    .setTitle("Supprimer les modèles locaux")
                    .setMessage("Libérer ${ModelStorageManager.formatBytes(used)} sur cet appareil ? Tu pourras les re-télécharger plus tard.")
                    .setPositiveButton("Supprimer") { _, _ ->
                        lifecycleScope.launch {
                            withContext(Dispatchers.IO) {
                                app.localLlmClient.unload()
                                app.grammalecteEngine.unload()
                                ModelStorageManager.deleteAllModels(dir)
                                app.configRepo.saveConfig(cfg.copy(selectedLocalModelId = ""))
                            }
                            if (isFinishing || isDestroyed) return@launch
                            refreshLocalAiCard()
                            refreshHeaderBadge()
                            UiHelpers.showToast(this@MainActivity, "Modèles locaux supprimés ✓")
                        }
                    }
                    .setNegativeButton("Annuler", null)
                    .show()
            }
        }

        binding.btnLocalMoveModels.setOnClickListener {
            val target = pendingMoveTargetVolume ?: return@setOnClickListener
            val cfg = app.configRepo.loadConfig()
            val src = ModelStorageManager.resolveActiveModelsDir(this, cfg.localModelsDir)
            val dst = File(target.path)
            binding.btnLocalMoveModels.isEnabled = false
            lifecycleScope.launch {
                val res = withContext(Dispatchers.IO) {
                    app.localLlmClient.unload()
                    app.grammalecteEngine.unload()
                    ModelStorageManager.moveModelsDirectory(src, dst)
                }
                binding.btnLocalMoveModels.isEnabled = true
                res.onSuccess { count ->
                    app.configRepo.saveConfig(cfg.copy(localModelsDir = dst.absolutePath))
                    pendingMoveTargetVolume = null
                    refreshLocalAiCard()
                    UiHelpers.showToast(this@MainActivity, "$count fichier(s) déplacé(s) vers ${target.label} ✓")
                }.onFailure { exc ->
                    UiHelpers.showToast(this@MainActivity, "Déplacement impossible : ${exc.message}", longDuration = true)
                }
            }
        }

        binding.btnGrammalecteAction.setOnClickListener {
            val gram = LocalModelCatalog.grammalecteEntry(localCatalog)
            val cfg = app.configRepo.loadConfig()
            val dir = ModelStorageManager.resolveActiveModelsDir(this, cfg.localModelsDir)
            if (ModelStorageManager.isModelInstalled(dir, gram)) {
                MaterialAlertDialogBuilder(this)
                    .setTitle("Supprimer Grammalecte")
                    .setMessage("Retirer la correction classique sans IA (~15 Mo) ?")
                    .setPositiveButton("Supprimer") { _, _ ->
                        lifecycleScope.launch {
                            withContext(Dispatchers.IO) {
                                app.grammalecteEngine.unload()
                                ModelStorageManager.deleteModel(dir, gram)
                            }
                            if (isFinishing || isDestroyed) return@launch
                            refreshLocalAiCard()
                            refreshHeaderBadge()
                        }
                    }
                    .setNegativeButton("Annuler", null)
                    .show()
            } else {
                promptMeteredAndEnqueue(gram, dir)
            }
        }
        binding.btnGrammalecteCancel.setOnClickListener {
            val gram = LocalModelCatalog.grammalecteEntry(localCatalog)
            val dir = ModelStorageManager.resolveActiveModelsDir(this, app.configRepo.loadConfig().localModelsDir)
            ModelDownloadScheduler.cancel(this, gram, dir)
            binding.pbGrammalecte.visibility = View.GONE
            binding.btnGrammalecteCancel.visibility = View.GONE
            refreshLocalAiCard()
        }

        binding.btnLocalLlmAction.setOnClickListener {
            val cfg = app.configRepo.loadConfig()
            val hw = app.probeHardware()
            val entry = resolvePrimaryLlmEntry(cfg, hw) ?: return@setOnClickListener
            val dir = ModelStorageManager.resolveActiveModelsDir(this, cfg.localModelsDir)
            if (ModelStorageManager.isModelInstalled(dir, entry)) {
                MaterialAlertDialogBuilder(this)
                    .setTitle("Supprimer ${entry.name}")
                    .setMessage("Libérer ${ModelStorageManager.formatBytes(entry.sizeBytes)} ?")
                    .setPositiveButton("Supprimer") { _, _ ->
                        lifecycleScope.launch {
                            withContext(Dispatchers.IO) {
                                app.localLlmClient.unload()
                                ModelStorageManager.deleteModel(dir, entry)
                                if (cfg.selectedLocalModelId == entry.id) {
                                    app.configRepo.saveConfig(cfg.copy(selectedLocalModelId = ""))
                                }
                            }
                            if (isFinishing || isDestroyed) return@launch
                            refreshLocalAiCard()
                            refreshHeaderBadge()
                        }
                    }
                    .setNegativeButton("Annuler", null)
                    .show()
            } else {
                app.configRepo.saveConfig(cfg.copy(selectedLocalModelId = entry.id))
                promptMeteredAndEnqueue(entry, dir)
            }
        }
        binding.btnLocalLlmPause.setOnClickListener {
            val entry = resolvePrimaryLlmEntry(app.configRepo.loadConfig(), app.probeHardware()) ?: return@setOnClickListener
            ModelDownloadScheduler.pause(this, entry.id)
            UiHelpers.showToast(this, "Téléchargement mis en pause (reprise possible).")
        }
        binding.btnLocalLlmCancel.setOnClickListener {
            val cfg = app.configRepo.loadConfig()
            val entry = resolvePrimaryLlmEntry(cfg, app.probeHardware()) ?: return@setOnClickListener
            val dir = ModelStorageManager.resolveActiveModelsDir(this, cfg.localModelsDir)
            ModelDownloadScheduler.cancel(this, entry, dir)
            binding.pbLocalLlm.visibility = View.GONE
            binding.btnLocalLlmPause.visibility = View.GONE
            binding.btnLocalLlmCancel.visibility = View.GONE
            refreshLocalAiCard()
        }
        binding.btnLocalLlmUnload.setOnClickListener {
            app.localLlmClient.unload()
            UiHelpers.showToast(this, "Modèle local déchargé de la mémoire.")
        }

        // Options avancées IA locale, batterie & Relais PC
        binding.chipGroupTierOverride.setOnCheckedStateChangeListener { _, checkedIds ->
            if (suppressingCallbacks) return@setOnCheckedStateChangeListener
            val tier = when (checkedIds.firstOrNull()) {
                R.id.chipTierClassique -> HardwareProbe.TIER_CLASSIQUE
                R.id.chipTierEquilibre -> HardwareProbe.TIER_EQUILIBRE
                R.id.chipTierPuissant -> HardwareProbe.TIER_PUISSANT
                else -> ""
            }
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(localTierOverride = tier))
            refreshLocalAiCard()
        }
        binding.switchBatterySaverLocal.setOnCheckedChangeListener { _, checked ->
            if (suppressingCallbacks) return@setOnCheckedChangeListener
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(batterySaverEnabled = checked))
        }
        binding.chipGroupBatteryFallback.setOnCheckedStateChangeListener { _, checkedIds ->
            if (suppressingCallbacks) return@setOnCheckedStateChangeListener
            val fb = if (checkedIds.firstOrNull() == R.id.chipBatteryFallbackGrammalecte) "grammalecte" else "cloud"
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(batterySaverFallback = fb))
        }
        binding.btnSavePcRelay.setOnClickListener {
            val url = binding.etPcRelayUrl.text?.toString()?.trim().orEmpty()
            app.configRepo.saveConfig(app.configRepo.loadConfig().copy(pcRelayUrl = url))
            UiHelpers.showToast(this, if (url.isBlank()) "Relais PC désactivé." else "Relais PC enregistré ✓")
            refreshHeaderBadge()
        }
    }

    private fun resolvePrimaryLlmEntry(cfg: AppConfig, hw: fr.tuxthographe.android.local.HardwareProfile): LocalModelEntry? {
        if (localCatalog.isEmpty()) localCatalog = LocalModelCatalog.loadFromAssets(this)
        val selected = cfg.selectedLocalModelId.takeIf { it.isNotBlank() }?.let { id ->
            localCatalog.firstOrNull { it.id == id && it.isLocalLlm }
        }
        return selected ?: LocalModelCatalog.recommendedLlmForTier(localCatalog, hw.effectiveTier)
    }

    private fun promptMeteredAndEnqueue(entry: LocalModelEntry, targetDir: File) {
        val net = app.probeNetwork()
        val sizeTxt = ModelStorageManager.formatBytes(entry.sizeBytes)
        if (!net.isOnline) {
            UiHelpers.showToast(this, "Pas de connexion internet pour télécharger ${entry.name}.", longDuration = true)
            return
        }
        if (NetworkProbe.shouldWarnOnDownload(net)) {
            MaterialAlertDialogBuilder(this)
                .setTitle("Connexion mobile détectée (4G / limitée)")
                .setMessage(
                    "${entry.name} pèse $sizeTxt.\n\n" +
                        "Recommandé : attendre un Wi-Fi illimité pour ne pas consommer ton forfait."
                )
                .setPositiveButton("Attendre le Wi-Fi") { _, _ ->
                    ModelDownloadScheduler.enqueue(this, entry, targetDir, allowMetered = false)
                    observeModelDownload(entry)
                    UiHelpers.showToast(this, "En attente d'un Wi-Fi illimité ✓")
                }
                .setNeutralButton("Télécharger en 4G") { _, _ ->
                    ModelDownloadScheduler.enqueue(this, entry, targetDir, allowMetered = true)
                    observeModelDownload(entry)
                }
                .setNegativeButton("Annuler", null)
                .show()
        } else {
            ModelDownloadScheduler.enqueue(this, entry, targetDir, allowMetered = false)
            observeModelDownload(entry)
            UiHelpers.showToast(this, "Téléchargement de ${entry.name} démarré…")
        }
    }

    private fun observeModelDownload(entry: LocalModelEntry) {
        val isGram = entry.format == LocalModelCatalog.FORMAT_GRAMMALECTE_XPI
        if (isGram) {
            if (gramObserveJob?.isActive == true) return
            gramObserveJob?.cancel()
            gramObserveJob = lifecycleScope.launch {
                ModelDownloadScheduler.observeDownload(this@MainActivity, entry.id).collect { infos ->
                    val info = infos.firstOrNull() ?: return@collect
                    applyWorkInfoToUi(info, isGram = true, entry = entry)
                }
            }
        } else {
            if (observedLlmModelId == entry.id && llmObserveJob?.isActive == true) return
            observedLlmModelId = entry.id
            llmObserveJob?.cancel()
            llmObserveJob = lifecycleScope.launch {
                ModelDownloadScheduler.observeDownload(this@MainActivity, entry.id).collect { infos ->
                    val info = infos.firstOrNull() ?: return@collect
                    applyWorkInfoToUi(info, isGram = false, entry = entry)
                }
            }
        }
    }

    private fun applyWorkInfoToUi(info: WorkInfo, isGram: Boolean, entry: LocalModelEntry) {
        val prevState = lastWorkStateByModelId.put(entry.id, info.state)
        val pb = if (isGram) binding.pbGrammalecte else binding.pbLocalLlm
        val tv = if (isGram) binding.tvGrammalecteStatus else binding.tvLocalLlmStatus
        val btnCancel = if (isGram) binding.btnGrammalecteCancel else binding.btnLocalLlmCancel
        when (info.state) {
            WorkInfo.State.ENQUEUED -> {
                pb.visibility = View.VISIBLE
                pb.isIndeterminate = true
                btnCancel.visibility = View.VISIBLE
                if (!isGram) binding.btnLocalLlmPause.visibility = View.VISIBLE
                tv.setTextColor(UiHelpers.resolveThemeColor(this, R.attr.tuxStatusInfo, R.color.tux_sky_400))
                tv.text = "En attente de connexion Wi-Fi illimitée…"
            }
            WorkInfo.State.RUNNING -> {
                val pct = info.progress.getInt(ModelDownloadWorker.KEY_PERCENT, 0)
                val speed = info.progress.getLong(ModelDownloadWorker.KEY_SPEED, 0L)
                val status = info.progress.getString(ModelDownloadWorker.KEY_STATUS).orEmpty()
                pb.visibility = View.VISIBLE
                pb.isIndeterminate = pct <= 0
                pb.progress = pct
                btnCancel.visibility = View.VISIBLE
                if (!isGram) binding.btnLocalLlmPause.visibility = View.VISIBLE
                tv.setTextColor(UiHelpers.resolveThemeColor(this, R.attr.tuxStatusInfo, R.color.tux_sky_400))
                tv.text = when (status) {
                    DownloadProgress.STATUS_VERIFYING -> "Vérification d'intégrité…"
                    DownloadProgress.STATUS_EXTRACTING -> "Installation…"
                    else -> {
                        val sp = if (speed > 0L) " · ${ModelStorageManager.formatBytes(speed)}/s" else ""
                        "Téléchargement : $pct %$sp"
                    }
                }
            }
            WorkInfo.State.SUCCEEDED -> {
                pb.visibility = View.GONE
                btnCancel.visibility = View.GONE
                if (!isGram) binding.btnLocalLlmPause.visibility = View.GONE
                if (prevState != null && prevState != WorkInfo.State.SUCCEEDED) {
                    refreshLocalAiCard()
                    refreshHeaderBadge()
                }
            }
            WorkInfo.State.FAILED, WorkInfo.State.CANCELLED -> {
                pb.visibility = View.GONE
                btnCancel.visibility = View.GONE
                if (!isGram) binding.btnLocalLlmPause.visibility = View.GONE
                val err = info.outputData.getString(ModelDownloadWorker.KEY_ERROR).orEmpty()
                if (err.isNotBlank()) {
                    tv.setTextColor(UiHelpers.resolveThemeColor(this, R.attr.tuxStatusError, R.color.tux_rose_400))
                    tv.text = err
                }
                if (prevState != null && prevState != info.state) {
                    refreshHeaderBadge()
                }
            }
            else -> Unit
        }
    }

    private fun refreshLocalAiCard() {
        if (!::binding.isInitialized) return
        if (localCatalog.isEmpty()) localCatalog = LocalModelCatalog.loadFromAssets(this)
        val cfg = app.configRepo.loadConfig()
        val hw = app.probeHardware()
        val net = app.probeNetwork()
        val activeDir = ModelStorageManager.resolveActiveModelsDir(this, cfg.localModelsDir)

        binding.tvLocalHardwareSummary.text = hw.summaryFr
        binding.tvLocalNetworkState.text = NetworkProbe.describeForUser(net)

        // Stockage Interne / Carte SD
        storageVolumes = ModelStorageManager.discoverVolumes(this)
        binding.chipGroupStorageVolumes.removeAllViews()
        var hasSd = false
        storageVolumes.forEach { vol ->
            if (vol.isRemovableSd) hasSd = true
            val isCurrent = vol.path == activeDir.absolutePath ||
                (cfg.localModelsDir.isBlank() && !vol.isRemovableSd)
            val chip = Chip(this).apply {
                id = View.generateViewId()
                text = vol.displayLabel
                isCheckable = true
                isChecked = isCurrent
                setOnClickListener {
                    if (vol.path == activeDir.absolutePath) {
                        pendingMoveTargetVolume = null
                        binding.btnLocalMoveModels.visibility = View.GONE
                        return@setOnClickListener
                    }
                    val installedBytes = ModelStorageManager.computeInstalledBytes(activeDir)
                    if (installedBytes > 0L) {
                        pendingMoveTargetVolume = vol
                        binding.btnLocalMoveModels.visibility = View.VISIBLE
                        binding.btnLocalMoveModels.text = "Déplacer vers ${vol.label}"
                    } else {
                        app.configRepo.saveConfig(app.configRepo.loadConfig().copy(localModelsDir = vol.path))
                        binding.btnLocalMoveModels.visibility = View.GONE
                        refreshLocalAiCard()
                    }
                }
            }
            binding.chipGroupStorageVolumes.addView(chip)
        }
        binding.tvSdCardHonestNote.visibility = if (hasSd) View.VISIBLE else View.GONE

        // Grammalecte (Palier 0 sans IA)
        val gram = LocalModelCatalog.grammalecteEntry(localCatalog)
        val gramInstalled = ModelStorageManager.isModelInstalled(activeDir, gram)
        binding.tvGrammalecteStatus.text = if (gramInstalled) "✓ Installé — prêt hors-ligne (sans IA)" else "Non installé (~7 Mo à télécharger)"
        binding.tvGrammalecteStatus.setTextColor(
            if (gramInstalled) UiHelpers.resolveThemeColor(this, R.attr.tuxStatusOk, R.color.tux_emerald_400)
            else UiHelpers.resolveThemeColor(this, R.attr.tuxStatusWarning, R.color.tux_amber_400)
        )
        binding.btnGrammalecteAction.text = if (gramInstalled) "Supprimer" else "Installer (~7 Mo)"

        // IA locale SLM (masquée en Mode Simple sur téléphones 4 Go RAM)
        val showLlm = SimpleModePolicy.showHeavyLocalAiInSimpleMode(hw.canRunHeavyLocalAi, cfg.advancedMode)
        binding.layoutLocalLlmSection.visibility = if (showLlm) View.VISIBLE else View.GONE
        if (showLlm) {
            val llmEntry = resolvePrimaryLlmEntry(cfg, hw)
            if (llmEntry != null) {
                val installed = ModelStorageManager.isModelInstalled(activeDir, llmEntry)
                binding.tvLocalLlmTitle.text = "IA locale : ${llmEntry.name}"
                binding.tvLocalLlmDesc.text = llmEntry.description
                binding.tvLocalLlmStatus.text = if (installed) {
                    "✓ Installé (${ModelStorageManager.formatBytes(llmEntry.sizeBytes)})"
                } else {
                    "Non installé (${ModelStorageManager.formatBytes(llmEntry.sizeBytes)})"
                }
                binding.tvLocalLlmStatus.setTextColor(
                    if (installed) UiHelpers.resolveThemeColor(this, R.attr.tuxStatusOk, R.color.tux_emerald_400)
                    else UiHelpers.resolveThemeColor(this, com.google.android.material.R.attr.colorOnSurfaceVariant, R.color.tux_text_secondary)
                )
                binding.btnLocalLlmAction.text = if (installed) "Supprimer" else "Installer"
                binding.btnLocalLlmUnload.visibility = if (installed) View.VISIBLE else View.GONE
                observeModelDownload(llmEntry)
            }
        }

        val usedBytes = ModelStorageManager.computeInstalledBytes(activeDir)
        binding.tvLocalStorageUsed.text = "Espace utilisé : ${ModelStorageManager.formatBytes(usedBytes)}"

        // Options avancées IA locale
        suppressingCallbacks = true
        binding.chipGroupTierOverride.check(
            when (cfg.localTierOverride) {
                HardwareProbe.TIER_CLASSIQUE -> R.id.chipTierClassique
                HardwareProbe.TIER_EQUILIBRE -> R.id.chipTierEquilibre
                HardwareProbe.TIER_PUISSANT -> R.id.chipTierPuissant
                else -> R.id.chipTierAuto
            }
        )
        binding.switchBatterySaverLocal.isChecked = cfg.batterySaverEnabled
        binding.chipGroupBatteryFallback.check(
            if (cfg.batterySaverFallback == "grammalecte") R.id.chipBatteryFallbackGrammalecte
            else R.id.chipBatteryFallbackCloud
        )
        binding.etPcRelayUrl.setText(cfg.pcRelayUrl)
        suppressingCallbacks = false

        // Liste modèles avancés
        binding.containerAdvancedLocalModels.removeAllViews()
        localCatalog.filter { it.isLocalLlm }.forEach { model ->
            val installed = ModelStorageManager.isModelInstalled(activeDir, model)
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = android.view.Gravity.CENTER_VERTICAL
                setPadding(0, 4, 0, 4)
            }
            val labelTv = TextView(this).apply {
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                val mark = if (installed) "✓ " else ""
                val sel = if (cfg.selectedLocalModelId == model.id) " (actif)" else ""
                text = "$mark${model.name} · ${ModelStorageManager.formatBytes(model.sizeBytes)}$sel"
                textSize = 12f
            }
            val btn = MaterialButton(this, null, com.google.android.material.R.attr.borderlessButtonStyle).apply {
                text = if (installed) "Choisir" else "Installer"
                minHeight = dpToPx(48)
                contentDescription = if (installed) "Choisir ${model.name}" else "Installer ${model.name}"
                setOnClickListener {
                    app.configRepo.saveConfig(app.configRepo.loadConfig().copy(selectedLocalModelId = model.id))
                    if (!installed) {
                        promptMeteredAndEnqueue(model, activeDir)
                    } else {
                        UiHelpers.showToast(this@MainActivity, "${model.name} sélectionné ✓")
                    }
                    refreshLocalAiCard()
                }
            }
            row.addView(labelTv)
            row.addView(btn)
            binding.containerAdvancedLocalModels.addView(row)
        }
        observeModelDownload(gram)
    }

    private fun showBugReportDialog(fromPendingCrash: Boolean) {
        val cfg = app.configRepo.loadConfig()
        val pendingCrash = if (fromPendingCrash) app.crashGuard.readPendingCrash() else null
        val payload = if (pendingCrash != null) {
            pendingCrash
        } else {
            val hw = app.probeHardware()
            val offlineTier = when {
                app.findInstalledLocalLlm(cfg) != null -> if (hw.effectiveTier == HardwareProbe.TIER_PUISSANT) 2 else 1
                app.grammalecteEngine.isInstalled() -> 0
                else -> -1
            }
            BugReporter.buildV2Payload(
                appVersion = BuildConfig.VERSION_NAME,
                platformSlug = if (BuildConfig.HAS_BUBBLE) "android-bulle" else "android",
                osDetail = "Android ${Build.VERSION.RELEASE ?: "?"} · ${Build.MANUFACTURER} ${Build.MODEL}",
                reportType = "bug",
                severity = "genant",
                area = if (currentTabName == "Moteur & Clés") "llm-routing" else "ui",
                errorCode = lastErrorCode,
                summary = "Rapport envoyé depuis $currentTabName",
                breadcrumbs = app.breadcrumbs.snapshot(),
                config = cfg,
                keysConfiguredCounts = app.secretStore.getKeyCounts(),
                keysInCooldown = app.keyPoolManager.countKeysInCooldown(),
                online = app.isNetworkOnline(),
                meteredOr4g = app.isNetworkMetered(),
                transport = app.networkTransportLabel(),
                androidImeEnabled = UiHelpers.isCompanionImeEnabled(this),
                androidImeIsDefault = DefaultImeDetector.isTuxDefaultNow(this),
                androidHasAccessibility = BuildConfig.HAS_BUBBLE && UiHelpers.isAccessibilityServiceEnabled(this),
                offlineTier = offlineTier,
                ramTotalMb = hw.ramTotalMb.toInt(),
                ramAvailableMb = hw.ramAvailableMb.toInt(),
                extraSecrets = app.secretStore.getAllSecrets(),
            )
        }
        val preview = BugReporter.formatReadablePreview(payload)
        MaterialAlertDialogBuilder(this)
            .setTitle("Signaler un bug (100 % anonyme)")
            .setMessage(preview)
            .setPositiveButton("Envoyer") { _, _ ->
                lifecycleScope.launch {
                    val res = withContext(Dispatchers.IO) {
                        app.bugReportClient.sendReport(
                            workerUrl = BugReporter.resolveWorkerUrl(cfg.bugReportWorkerUrl),
                            payload = payload,
                            extraSecrets = app.secretStore.getAllSecrets(),
                        )
                    }
                    if (res.ok) {
                        if (fromPendingCrash) {
                            app.crashGuard.dismissPendingCrash()
                            binding.cardCrashBanner.visibility = View.GONE
                        }
                        UiHelpers.showToast(this@MainActivity, res.message, longDuration = true)
                    } else {
                        UiHelpers.copyToClipboard(this@MainActivity, "Rapport Tuxthographe", res.fallbackMarkdown)
                        UiHelpers.showToast(
                            this@MainActivity,
                            "${res.message}\nLe rapport a été copié en secours.",
                            longDuration = true,
                        )
                    }
                }
            }
            .setNeutralButton("Copier") { _, _ ->
                UiHelpers.copyToClipboard(this, "Rapport Tuxthographe", BugReporter.formatOfflineMarkdown(payload))
                UiHelpers.showToast(this, "Rapport copié (sans clé API ni texte privé).")
            }
            .setNegativeButton("Fermer", null)
            .show()
    }

    private fun scheduleSilentUpdateCheck() {
        val cfg = app.configRepo.loadConfig()
        lifecycleScope.launch {
            delay(2500)
            if (!app.isNetworkOnline()) return@launch
            val found = updater.checkGitHubReleasesSilent(
                repo = cfg.githubRepo,
                includePrereleases = cfg.includePrereleaseUpdates,
                ignoredVersion = cfg.ignoredUpdateVersion,
            ) ?: return@launch
            pendingReleaseInfo = found
            binding.tvUpdateBannerTitle.text = "↑ Mise à jour disponible : ${found.versionName}"
            binding.cardUpdateBanner.visibility = View.VISIBLE
        }
    }

    private fun confirmAndDownloadUpdate(info: ReleaseInfo) {
        if (app.isNetworkMetered()) {
            MaterialAlertDialogBuilder(this)
                .setTitle("Connexion mobile détectée")
                .setMessage("Tu sembles être sur une connexion limitée (4G/5G). Télécharger quand même la mise à jour ${info.versionName} ?")
                .setPositiveButton("Télécharger") { _, _ -> downloadAndInstallUpdate(info) }
                .setNegativeButton("Plus tard", null)
                .show()
        } else {
            downloadAndInstallUpdate(info)
        }
    }

    private fun powerCodeFromLabel(label: String): String =
        LlmCommon.POWER_LEVELS.firstOrNull { it.second == label }?.first ?: "minimal"

    private fun powerLabelFromCode(code: String): String =
        LlmCommon.POWER_LEVELS.firstOrNull { it.first == code }?.second ?: LlmCommon.POWER_LEVELS[1].second

    private fun resolveCurrentProviderKeyUrl(): String {
        return when (editingProvider) {
            LlmCommon.PROVIDER_CLAUDE -> "https://console.anthropic.com/settings/keys"
            LlmCommon.PROVIDER_OPENAI_COMPAT -> LlmCommon.OPENAI_COMPAT_PRESETS[editingCompatPreset]?.keyUrl
                ?: LlmCommon.OPENAI_COMPAT_PRESETS.getValue("mistral").keyUrl
            else -> "https://aistudio.google.com/apikey"
        }
    }

    private fun checkClipboardForApiKeyInMain() {
        val clip = UiHelpers.readClipboardText(this).trim()
        if (clip.length < 12 || clip.contains('\n') || clip.contains(' ')) {
            binding.cardApiClipboardDetected.visibility = View.GONE
            return
        }
        if (clip.hashCode() == dismissedApiClipboardHash) return
        val detected = LlmCommon.detectProviderFromApiKey(clip) ?: run {
            binding.cardApiClipboardDetected.visibility = View.GONE
            return
        }
        if (app.secretStore.getApiKeys(detected).contains(clip)) {
            binding.cardApiClipboardDetected.visibility = View.GONE
            return
        }
        val preset = LlmCommon.detectCompatPresetFromApiKey(clip).orEmpty()
        pendingClipboardApiKey = clip
        pendingClipboardApiPreset = preset
        val name = when {
            preset == "groq" -> "Groq"
            detected == LlmCommon.PROVIDER_GEMINI -> "Gemini"
            detected == LlmCommon.PROVIDER_CLAUDE -> "Claude"
            else -> "OpenAI / compatible"
        }
        val masked = "${clip.take(4)}••••${clip.takeLast(3)}"
        binding.tvApiClipboardHint.text = "Clé $name détectée ($masked) dans ton presse-papier"
        binding.cardApiClipboardDetected.visibility = View.VISIBLE
    }

    private fun showCreditsDialog() {
        val creditsText = try {
            assets.open("CREDITS.md").bufferedReader(Charsets.UTF_8).use { it.readText() }
        } catch (_: Exception) {
            "Tuxthographe — crédits indisponibles dans cette compilation."
        }
        val tv = TextView(this).apply {
            text = creditsText
            setTextIsSelectable(true)
            setPadding(dpToPx(20), dpToPx(12), dpToPx(20), dpToPx(12))
            textSize = 13f
        }
        val scroll = android.widget.ScrollView(this).apply { addView(tv) }
        MaterialAlertDialogBuilder(this)
            .setTitle("À propos & Crédits")
            .setView(scroll)
            .setPositiveButton("Fermer", null)
            .show()
    }

    private fun loadApiTabFields(cfg: AppConfig) {
        editingProvider = LlmCommon.normalizeProviderId(cfg.activeProvider)
        if (editingProvider == LlmCommon.PROVIDER_OPENAI_COMPAT) {
            val baseLow = cfg.openaiBaseUrl.lowercase()
            editingCompatPreset = when {
                baseLow.contains("mistral.ai") -> "mistral"
                baseLow.contains("groq.com") -> "groq"
                else -> "openai"
            }
        }
        suppressingCallbacks = true
        val chipId = when {
            editingProvider == LlmCommon.PROVIDER_CLAUDE -> R.id.chipProviderClaude
            editingProvider == LlmCommon.PROVIDER_OPENAI_COMPAT && editingCompatPreset == "mistral" -> R.id.chipProviderMistral
            editingProvider == LlmCommon.PROVIDER_OPENAI_COMPAT && editingCompatPreset == "groq" -> R.id.chipProviderGroq
            editingProvider == LlmCommon.PROVIDER_OPENAI_COMPAT -> R.id.chipProviderOpenAi
            else -> R.id.chipProviderGemini
        }
        binding.chipGroupProviders.check(chipId)
        val policyChipId = when (cfg.routingPolicy) {
            AppConfig.POLICY_CLOUD_FIRST -> R.id.chipPolicyCloud
            AppConfig.POLICY_PRIVATE_STRICT -> R.id.chipPolicyOffline
            AppConfig.POLICY_LOCAL_FIRST -> R.id.chipPolicyLocalFirst
            else -> R.id.chipPolicyAuto
        }
        binding.chipGroupRoutingPolicy.check(policyChipId)
        binding.switchAutoProviderFallback.isChecked = cfg.autoProviderFallback
        suppressingCallbacks = false

        val spec = LlmCommon.getProviderSpec(editingProvider)
        if (editingProvider == LlmCommon.PROVIDER_OPENAI_COMPAT) {
            val preset = LlmCommon.OPENAI_COMPAT_PRESETS[editingCompatPreset]
            binding.tvProviderHelp.text = when (editingCompatPreset) {
                "mistral" -> "Français (RGPD). Pense à couper le partage anonyme dans Admin → Privacy.\n1. Ouvre le site et crée une clé.\n2. Reviens ici et touche « Coller »."
                "groq" -> "Gratuit sans carte. Aucun entraînement sur tes textes.\n1. Ouvre Groq et crée une clé (gsk_…).\n2. Reviens ici et touche « Coller »."
                else -> spec.keyHelp
            }
            binding.btnOpenProviderKeySite.text = if (preset != null) "Obtenir une clé ${preset.shortLabel} ↗" else "Obtenir une clé ↗"
        } else {
            binding.tvProviderHelp.text = spec.keyHelp
            binding.btnOpenProviderKeySite.text = "Obtenir une clé ${spec.shortLabel} ↗"
        }
        binding.tilOpenAiBaseUrl.visibility =
            if (editingProvider == LlmCommon.PROVIDER_OPENAI_COMPAT) View.VISIBLE else View.GONE
        binding.etOpenAiBaseUrl.setText(cfg.openaiBaseUrl)
        refreshKeyPoolList(editingProvider)

        val modelAdapter = ArrayAdapter(
            this,
            android.R.layout.simple_dropdown_item_1line,
            LlmCommon.presetModelsForProvider(editingProvider),
        )
        binding.actFastModel.setAdapter(modelAdapter)
        binding.actReformModel.setAdapter(modelAdapter)
        binding.actFastModel.setText(cfg.fastMode.model, false)
        binding.actReformModel.setText(cfg.reformulateMode.model, false)
        binding.actFastPower.setText(powerLabelFromCode(cfg.fastMode.powerLevel), false)
        binding.actReformPower.setText(powerLabelFromCode(cfg.reformulateMode.powerLevel), false)
        binding.etFastTemp.setText(cfg.fastMode.temperature.toString())
        binding.etReformTemp.setText(cfg.reformulateMode.temperature.toString())
        binding.etFastPrompt.setText(cfg.fastMode.systemPrompt)
        binding.etReformPrompt.setText(cfg.reformulateMode.systemPrompt)
    }

    private fun saveApiAndModes() {
        val current = app.configRepo.loadConfig()
        val fastTemp = binding.etFastTemp.text?.toString()?.toDoubleOrNull()?.coerceIn(0.0, 2.0) ?: current.fastMode.temperature
        val refTemp = binding.etReformTemp.text?.toString()?.toDoubleOrNull()?.coerceIn(0.0, 2.0) ?: current.reformulateMode.temperature
        val updated = current.copy(
            activeProvider = editingProvider,
            openaiBaseUrl = binding.etOpenAiBaseUrl.text?.toString()?.trim().orEmpty().ifBlank { AppConfig.DEFAULT_OPENAI_BASE_URL },
            fastMode = current.fastMode.copy(
                model = binding.actFastModel.text?.toString()?.trim().orEmpty().ifBlank { current.fastMode.model },
                powerLevel = powerCodeFromLabel(binding.actFastPower.text?.toString().orEmpty()),
                temperature = fastTemp,
                systemPrompt = binding.etFastPrompt.text?.toString().orEmpty().ifBlank { AppDefaults.DEFAULT_FAST_PROMPT },
            ),
            reformulateMode = current.reformulateMode.copy(
                model = binding.actReformModel.text?.toString()?.trim().orEmpty().ifBlank { current.reformulateMode.model },
                powerLevel = powerCodeFromLabel(binding.actReformPower.text?.toString().orEmpty()),
                temperature = refTemp,
                systemPrompt = binding.etReformPrompt.text?.toString().orEmpty().ifBlank { AppDefaults.DEFAULT_REFORMULATE_PROMPT },
            ),
        )
        app.configRepo.saveConfig(updated)
        refreshHeaderBadge()
        UiHelpers.showToast(this, "Enregistré ✓")
    }

    private fun showBubbleEditionInfoDialog() {
        MaterialAlertDialogBuilder(this)
            .setTitle("Bulle flottante : édition USB")
            .setMessage(
                "Cette édition Standard n'inclut pas le service d'accessibilité afin d'être installée facilement sans blocage. " +
                    "Pour la bulle flottante, installe l'édition Bulle via USB depuis le PC."
            )
            .setPositiveButton("OK", null)
            .show()
    }

    private fun showBubbleSetupDialog() {
        MaterialAlertDialogBuilder(this)
            .setTitle("Activer la bulle flottante")
            .setMessage(
                "1. Touche « Infos appli » → menu ⋮ → « Autoriser les paramètres restreints ».\n" +
                    "2. Reviens ici, touche « Accessibilité », puis active « Bulle Tuxthographe »."
            )
            .setPositiveButton("Accessibilité") { _, _ ->
                startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }
            .setNeutralButton("Infos appli") { _, _ ->
                startActivity(
                    Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                        data = Uri.parse("package:$packageName")
                    }
                )
            }
            .setNegativeButton("Fermer", null)
            .show()
    }

    private fun showAddProfileDialog() {
        val input = TextInputEditText(this).apply { hint = "Nom du profil (ex. Cours, Famille)" }
        MaterialAlertDialogBuilder(this)
            .setTitle("Nouveau profil de contexte")
            .setView(input)
            .setPositiveButton("Ajouter") { _, _ ->
                val label = input.text?.toString()?.trim().orEmpty()
                if (label.isNotEmpty()) {
                    val slug = label.lowercase().replace(Regex("[^a-z0-9]+"), "_").trim('_').ifEmpty { "custom" }
                    val cfg = app.configRepo.loadConfig()
                    val newProf = ContextProfile(
                        id = "${slug}_${System.currentTimeMillis() % 1000}",
                        label = label,
                        keywords = emptyList(),
                        instruction = "Contexte : $label.",
                    )
                    val list = cfg.profiles.toMutableList()
                    val defaultIdx = list.indexOfFirst { it.id == "default" }.takeIf { it >= 0 } ?: list.size
                    list.add(defaultIdx, newProf)
                    app.configRepo.saveConfig(cfg.copy(profiles = list))
                    refreshProfilesUi()
                    refreshSandboxProfileChips()
                }
            }
            .setNegativeButton("Annuler", null)
            .show()
    }

    private fun saveProfilesFromEditors() {
        val cfg = app.configRepo.loadConfig()
        val updated = profileViews.map { ref ->
            val kws = ref.etKeywords.text?.toString().orEmpty()
                .split(',')
                .map { it.trim().lowercase() }
                .filter { it.isNotEmpty() }
            ContextProfile(
                id = ref.id,
                label = ref.label,
                keywords = kws,
                instruction = ref.etInstruction.text?.toString().orEmpty().trim(),
            )
        }
        app.configRepo.saveConfig(cfg.copy(profiles = updated))
        refreshSandboxProfileChips()
        UiHelpers.showToast(this, "Profils enregistrés.")
    }

    private fun handleImportConfig(uri: Uri) {
        lifecycleScope.launch {
            try {
                val imported = withContext(Dispatchers.IO) {
                    val raw = contentResolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }
                        ?: return@withContext null
                    val parsed = AppConfig.importFromJson(raw)
                    app.configRepo.saveConfig(parsed.config)
                    if (parsed.plainApiKeyPools.isNotEmpty()) {
                        app.secretStore.mergeImportedKeys(parsed.plainApiKeyPools, merge = true)
                    } else {
                        parsed.plainApiKeys.forEach { (pid, key) -> app.secretStore.addApiKey(pid, key) }
                    }
                    parsed
                } ?: return@launch
                if (isFinishing || isDestroyed) return@launch
                refreshAllUi()
                val dpapiNote = if (imported.ignoredDpapiKeysCount > 0) {
                    " (${imported.ignoredDpapiKeysCount} clé(s) PC ignorée(s) — utilise le QR code)"
                } else ""
                UiHelpers.showToast(this@MainActivity, "Configuration importée$dpapiNote", longDuration = true)
            } catch (exc: Exception) {
                if (!isFinishing && !isDestroyed) {
                    UiHelpers.showToast(this@MainActivity, "Import impossible : ${exc.message}", longDuration = true)
                }
            }
        }
    }

    private fun handleExportConfig(uri: Uri) {
        lifecycleScope.launch {
            try {
                withContext(Dispatchers.IO) {
                    val cfg = app.configRepo.loadConfig()
                    val json = cfg.toJson().toString(2)
                    contentResolver.openOutputStream(uri)?.use { it.write(json.toByteArray(Charsets.UTF_8)) }
                }
                if (!isFinishing && !isDestroyed) {
                    UiHelpers.showToast(this@MainActivity, "Configuration exportée (sans clés API).")
                }
            } catch (exc: Exception) {
                if (!isFinishing && !isDestroyed) {
                    UiHelpers.showToast(this@MainActivity, "Export impossible : ${exc.message}", longDuration = true)
                }
            }
        }
    }

    private fun checkUpdate(block: suspend () -> Result<ReleaseInfo>) {
        binding.tvUpdateStatus.visibility = View.VISIBLE
        binding.tvUpdateStatus.text = "Vérification en cours…"
        binding.btnInstallFoundUpdate.visibility = View.GONE
        pendingReleaseInfo = null
        lifecycleScope.launch {
            block().onSuccess { info ->
                pendingReleaseInfo = info
                val header = if (info.isUpdateAvailable) {
                    "Mise à jour disponible : ${info.versionName}"
                } else {
                    "Tu as la dernière version (${info.versionName})."
                }
                binding.tvUpdateStatus.text = header
                binding.btnInstallFoundUpdate.visibility = if (info.isUpdateAvailable) View.VISIBLE else View.GONE
                binding.btnInstallFoundUpdate.text = "Télécharger et installer (${info.versionName})"
            }.onFailure { exc ->
                binding.tvUpdateStatus.text = "Vérification impossible : ${exc.message}"
            }
        }
    }

    private fun downloadAndInstallUpdate(info: ReleaseInfo) {
        binding.pbUpdateDownload.visibility = View.VISIBLE
        binding.pbUpdateDownload.progress = 0
        binding.btnInstallFoundUpdate.isEnabled = false
        binding.tvUpdateStatus.visibility = View.VISIBLE
        binding.tvUpdateStatus.text = "Téléchargement de ${info.versionName}…"
        lifecycleScope.launch {
            val res = updater.downloadApk(
                apkUrl = info.apkUrl,
                expectedSha256 = info.sha256Expected,
                sha256SumsUrl = info.sha256SumsUrl,
                apkAssetName = info.apkAssetName,
            ) { pct ->
                runOnUiThread {
                    if (!isFinishing && !isDestroyed) {
                        binding.pbUpdateDownload.progress = pct
                    }
                }
            }
            binding.pbUpdateDownload.visibility = View.GONE
            binding.btnInstallFoundUpdate.isEnabled = true
            res.onSuccess { file ->
                val opened = updater.triggerInstall(file)
                binding.tvUpdateStatus.text = if (opened) {
                    "Installateur Android ouvert — tes clés et réglages sont conservés."
                } else {
                    "Autorise « Installer des applis inconnues » pour Tuxthographe puis réessaye."
                }
            }.onFailure { exc ->
                binding.tvUpdateStatus.text = "Téléchargement échoué : ${exc.message}"
            }
        }
    }

    private fun refreshAllUi() {
        val cfg = app.configRepo.loadConfig()
        suppressingCallbacks = true
        binding.switchHapticFeedback.isChecked = cfg.hapticFeedbackEnabled
        binding.switchNaturalStyle.isChecked = cfg.naturalStyleEnabled
        binding.switchBubbleDirectFast.isChecked = cfg.bubbleDirectTapFast
        binding.switchImeAutoReturn.isChecked = cfg.imeAutoReturnToPrevious
        binding.switchAdvancedMode.isChecked = cfg.advancedMode
        binding.switchIncludePrereleases.isChecked = cfg.includePrereleaseUpdates
        binding.etLanManifestUrl.setText(cfg.lanUpdateManifestUrl)
        binding.etGithubRepo.setText(cfg.githubRepo)
        val themeChipId = when (cfg.themeMode) {
            AppConfig.THEME_LIGHT -> R.id.chipThemeLight
            AppConfig.THEME_DARK -> R.id.chipThemeDark
            AppConfig.THEME_HIGH_CONTRAST -> R.id.chipThemeHighContrast
            else -> R.id.chipThemeSystem
        }
        binding.chipGroupTheme.check(themeChipId)
        val usageChipId = when {
            cfg.isFullKeyboardMode() -> R.id.chipUsageFullFuture
            cfg.androidUsageMode == AppConfig.USAGE_MODE_MINIMALIST -> R.id.chipUsageMinimalist
            else -> R.id.chipUsageCompanion
        }
        binding.chipGroupUsageMode.check(usageChipId)
        binding.chipGroupKeyboardLayout.check(
            if (cfg.keyboardLayout == AppConfig.LAYOUT_QWERTY) R.id.chipLayoutQwerty else R.id.chipLayoutAzerty
        )
        val styleLabel = fr.tuxthographe.android.ime.TuxKeyboardStyles.ALL_CHOICES
            .firstOrNull { it.first == cfg.keyboardStyle }?.second ?: "Google Pixel (Gboard)"
        binding.btnKeyboardStyle.text = "Style du clavier : $styleLabel"
        suppressingCallbacks = false

        applyAdvancedModeVisibility(cfg.advancedMode)
        refreshCompanionCardCopy(cfg.androidUsageMode)
        refreshDefaultImeBanner()
        refreshCrashBanner()
        refreshHeaderBadge()
        refreshIntegrationStatuses()
        refreshSandboxProfileChips()
        loadApiTabFields(cfg)
        refreshDictionaryChips()
        refreshBlacklistSummary()
        refreshProfilesUi()
        refreshHistory()
    }

    private fun refreshCompanionCardCopy(usageMode: String) {
        when (usageMode) {
            AppConfig.USAGE_MODE_FULL_KEYBOARD, AppConfig.USAGE_MODE_FULL_KEYBOARD_FUTURE -> {
                binding.tvCompanionCardTitle.text = "Clavier complet Tuxthographe"
                binding.tvCompanionCardDesc.text =
                    "Clavier AZERTY / QWERTY intégré avec Corriger, Reformuler et ↩ Annuler directement au-dessus des lettres. Appui long sur une voyelle pour les accents français."
                binding.switchImeAutoReturn.visibility = View.GONE
                binding.btnHomeSetDefaultKeyboard.visibility = View.VISIBLE
                binding.chipGroupKeyboardLayout.visibility = View.VISIBLE
            }
            AppConfig.USAGE_MODE_MINIMALIST -> {
                binding.tvCompanionCardTitle.text = "Version minimaliste"
                binding.tvCompanionCardDesc.text =
                    "Utilise la zone d'essai ci-dessus ou Partager → Tuxthographe sans activer de clavier supplémentaire."
                binding.switchImeAutoReturn.visibility = View.GONE
                binding.btnHomeSetDefaultKeyboard.visibility = View.GONE
                binding.chipGroupKeyboardLayout.visibility = View.GONE
            }
            else -> {
                binding.tvCompanionCardTitle.text = "Clavier compagnon Tuxthographe"
                binding.tvCompanionCardDesc.text =
                    "Active simplement la barre d'aide sans remplacer ton clavier habituel (Gboard, Samsung…). Retour automatique immédiat après correction ; touche ⌨ pour revenir annuler."
                binding.switchImeAutoReturn.visibility = View.VISIBLE
                binding.btnHomeSetDefaultKeyboard.visibility = View.GONE
                binding.chipGroupKeyboardLayout.visibility = View.GONE
                binding.tvSamsungKeyboardTip.visibility =
                    if (ImeSafetyGuard.isSamsungDevice(Build.MANUFACTURER)) View.VISIBLE else View.GONE
            }
        }
        if (usageMode == AppConfig.USAGE_MODE_FULL_KEYBOARD || usageMode == AppConfig.USAGE_MODE_FULL_KEYBOARD_FUTURE || usageMode == AppConfig.USAGE_MODE_MINIMALIST) {
            binding.tvSamsungKeyboardTip.visibility = View.GONE
        }
    }

    private fun refreshDefaultImeBanner() {
        val cfg = app.configRepo.loadConfig()
        binding.cardDefaultImeWarning.visibility =
            if (ImeSafetyGuard.shouldShowDefaultImeDangerBanner(DefaultImeDetector.isTuxDefaultNow(this), cfg.isFullKeyboardMode())) {
                View.VISIBLE
            } else {
                View.GONE
            }
    }

    private fun refreshCrashBanner() {
        binding.cardCrashBanner.visibility =
            if (app.crashGuard.hasPendingCrash()) View.VISIBLE else View.GONE
    }

    private fun dpToPx(dp: Int): Int =
        (dp * resources.displayMetrics.density).toInt()

    private fun refreshHeaderBadge() {
        val cfg = app.configRepo.loadConfig()
        val hasKey = app.secretStore.hasApiKey(cfg.activeProvider)
        val isLocal = cfg.activeProvider == LlmCommon.PROVIDER_OPENAI_COMPAT &&
            PrivacyBlacklist.isLocalOpenAiUrl(cfg.openaiBaseUrl)
        val badge = ImeSafetyGuard.formatEngineBadge(
            provider = cfg.activeProvider,
            hasKey = hasKey,
            isLocalUrl = isLocal,
            isOnline = app.isNetworkOnline(),
            routingPolicy = cfg.routingPolicy,
            hasLocalLlmInstalled = app.findInstalledLocalLlm(cfg) != null,
            hasGrammalecteInstalled = app.grammalecteEngine.isInstalled(),
        )
        binding.tvHeaderStatusBadge.text = badge.displayText
        binding.tvHeaderStatusBadge.contentDescription = "Moteur actif : ${badge.displayText}"
        val badgeColor = when (badge.severity) {
            ImeSafetyGuard.BadgeSeverity.OK -> UiHelpers.resolveThemeColor(this, R.attr.tuxStatusOk, R.color.tux_emerald_400)
            ImeSafetyGuard.BadgeSeverity.WARNING -> UiHelpers.resolveThemeColor(this, R.attr.tuxStatusWarning, R.color.tux_amber_400)
            ImeSafetyGuard.BadgeSeverity.ERROR -> UiHelpers.resolveThemeColor(this, R.attr.tuxStatusError, R.color.tux_rose_400)
        }
        binding.tvHeaderStatusBadge.setTextColor(badgeColor)
    }

    private fun refreshIntegrationStatuses() {
        val accOn = BuildConfig.HAS_BUBBLE && UiHelpers.isAccessibilityServiceEnabled(this)
        binding.tvBubbleStatus.text = when {
            !BuildConfig.HAS_BUBBLE -> "○ Édition USB"
            accOn -> "✓ Activée"
            else -> "○ Désactivée"
        }
        binding.tvBubbleStatus.setTextColor(
            if (accOn) UiHelpers.resolveThemeColor(this, R.attr.tuxStatusOk, R.color.tux_emerald_400)
            else UiHelpers.resolveThemeColor(this, R.attr.tuxStatusWarning, R.color.tux_amber_400)
        )

        val imeOn = UiHelpers.isCompanionImeEnabled(this)
        binding.tvImeStatus.text = if (imeOn) "✓ Activée" else "○ Désactivée"
        binding.tvImeStatus.setTextColor(
            if (imeOn) UiHelpers.resolveThemeColor(this, R.attr.tuxStatusOk, R.color.tux_emerald_400)
            else UiHelpers.resolveThemeColor(this, com.google.android.material.R.attr.colorOnSurfaceVariant, R.color.tux_text_secondary)
        )
    }

    private fun refreshSandboxProfileChips() {
        val cfg = app.configRepo.loadConfig()
        binding.chipGroupSandboxProfiles.removeAllViews()
        if (cfg.profiles.none { it.id == sandboxProfileId }) {
            sandboxProfileId = cfg.profiles.firstOrNull()?.id ?: "default"
        }
        cfg.profiles.forEach { profile ->
            val chip = Chip(this).apply {
                id = View.generateViewId()
                text = profile.label
                isCheckable = true
                isChecked = profile.id == sandboxProfileId
                setOnClickListener { sandboxProfileId = profile.id }
            }
            binding.chipGroupSandboxProfiles.addView(chip)
        }
    }

    private fun refreshDictionaryChips() {
        val cfg = app.configRepo.loadConfig()
        binding.chipGroupDict.removeAllViews()
        cfg.personalDictionary.forEach { word ->
            val chip = Chip(this).apply {
                text = word
                isCloseIconVisible = true
                setOnCloseIconClickListener {
                    val current = app.configRepo.loadConfig()
                    app.configRepo.saveConfig(current.copy(personalDictionary = current.personalDictionary.filterNot { it == word }))
                    refreshDictionaryChips()
                }
            }
            binding.chipGroupDict.addView(chip)
        }
    }

    private fun refreshBlacklistSummary() {
        val cfg = app.configRepo.loadConfig()
        val count = cfg.privacyBlacklistPackages.size + cfg.privacyBlacklistKeywords.size
        binding.tvBlacklistCount.text = if (count == 0) {
            "Aucune application bloquée pour l'instant."
        } else {
            "$count règle(s) de confidentialité active(s)."
        }
    }

    private fun refreshProfilesUi() {
        val cfg = app.configRepo.loadConfig()
        binding.containerProfiles.removeAllViews()
        profileViews.clear()
        val inflater = LayoutInflater.from(this)
        cfg.profiles.forEach { profile ->
            val card = inflater.inflate(R.layout.item_profile_card, binding.containerProfiles, false)
            val tvTitle = card.findViewById<TextView>(R.id.tvProfileTitle)
            val btnDel = card.findViewById<View>(R.id.btnProfileDelete)
            val etKw = card.findViewById<TextInputEditText>(R.id.etProfileKeywords)
            val etInst = card.findViewById<TextInputEditText>(R.id.etProfileInstruction)

            tvTitle.text = "${profile.label} (${profile.id})"
            etKw.setText(profile.keywords.joinToString(", "))
            etInst.setText(profile.instruction)

            if (profile.id == "default") {
                btnDel.visibility = View.GONE
            } else {
                btnDel.setOnClickListener {
                    MaterialAlertDialogBuilder(this)
                        .setTitle("Supprimer le profil")
                        .setMessage("Supprimer le profil « ${profile.label} » ?")
                        .setPositiveButton("Supprimer") { _, _ ->
                            val current = app.configRepo.loadConfig()
                            app.configRepo.saveConfig(current.copy(profiles = current.profiles.filterNot { it.id == profile.id }))
                            refreshProfilesUi()
                            refreshSandboxProfileChips()
                        }
                        .setNegativeButton("Annuler", null)
                        .show()
                }
            }
            profileViews.add(ProfileEditorRef(profile.id, profile.label, etKw, etInst))
            binding.containerProfiles.addView(card)
        }
    }

    private fun refreshHistory() {
        val all = app.configRepo.loadHistory()
        val filtered = all.filter { entry ->
            val matchType = when (historyFilter) {
                "fast" -> entry.modeName == "fast"
                "reformulate" -> entry.modeName == "reformulate"
                else -> true
            }
            val matchQuery = historySearchQuery.isEmpty() ||
                entry.originalText.lowercase().contains(historySearchQuery) ||
                entry.correctedText.lowercase().contains(historySearchQuery) ||
                entry.appSource.lowercase().contains(historySearchQuery)
            matchType && matchQuery
        }
        historyAdapter.submitList(filtered)
        binding.tvHistoryEmpty.visibility = if (filtered.isEmpty()) View.VISIBLE else View.GONE
    }

    companion object {
        const val EXTRA_SKIP_WIZARD_REDIRECT = "extra_skip_wizard_redirect"
    }
}
