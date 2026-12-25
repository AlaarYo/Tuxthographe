package fr.tuxthographe.android.ui

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.LayoutInflater
import android.view.View
import android.view.inputmethod.InputMethodManager
import android.widget.ArrayAdapter
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import com.google.android.material.chip.Chip
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.textfield.TextInputEditText
import fr.tuxthographe.android.BuildConfig
import fr.tuxthographe.android.R
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.AppDefaults
import fr.tuxthographe.android.core.ContextProfile
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.core.TelemetrySanitizer
import fr.tuxthographe.android.databinding.ActivityMainBinding
import fr.tuxthographe.android.llm.RouteOutcome
import fr.tuxthographe.android.updater.AppUpdater
import fr.tuxthographe.android.updater.ReleaseInfo
import kotlinx.coroutines.launch

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var app: TuxApplication
    private lateinit var updater: AppUpdater
    private lateinit var historyAdapter: HistoryAdapter

    private var sandboxProfileId: String = "chat"
    private var editingProvider: String = LlmCommon.PROVIDER_GEMINI
    private var pendingReleaseInfo: ReleaseInfo? = null
    private var suppressingProviderChipCallback = false

    private val profileViews = mutableListOf<ProfileEditorRef>()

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

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        app = application as TuxApplication
        updater = AppUpdater(this)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        applyEdgeToEdgeInsets()

        binding.tvHeaderVersion.text = "v${BuildConfig.VERSION_NAME} (#${BuildConfig.VERSION_CODE}) · Gboard"

        setupBottomNav()
        setupHomeTab()
        setupApiTab()
        setupContextsTab()
        setupUpdatesTab()

        refreshAllUi()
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
        refreshIntegrationStatuses()
        refreshHeaderBadge()
        refreshHistory()
    }

    private fun setupBottomNav() {
        binding.bottomNav.setOnItemSelectedListener { item ->
            binding.tabHome.visibility = if (item.itemId == R.id.nav_home) View.VISIBLE else View.GONE
            binding.tabApi.visibility = if (item.itemId == R.id.nav_api) View.VISIBLE else View.GONE
            binding.tabContexts.visibility = if (item.itemId == R.id.nav_contexts) View.VISIBLE else View.GONE
            binding.tabUpdates.visibility = if (item.itemId == R.id.nav_updates) View.VISIBLE else View.GONE
            if (item.itemId == R.id.nav_updates) refreshHistory()
            true
        }
    }

    private fun setupHomeTab() {
        binding.btnSandboxFast.setOnClickListener { runSandbox("fast") }
        binding.btnSandboxReform.setOnClickListener { runSandbox("reformulate") }
        binding.btnSandboxCopy.setOnClickListener {
            val out = binding.tvSandboxOutput.text?.toString().orEmpty()
            if (out.isNotBlank()) {
                UiHelpers.copyToClipboard(this, "Tuxthographe", out)
                UiHelpers.showToast(this, "Résultat copié !")
            }
        }
        binding.switchHapticFeedback.setOnCheckedChangeListener { _, checked ->
            val cfg = app.configRepo.loadConfig()
            app.configRepo.saveConfig(cfg.copy(hapticFeedbackEnabled = checked))
        }
        binding.switchBubbleDirectFast.setOnCheckedChangeListener { _, checked ->
            val cfg = app.configRepo.loadConfig()
            app.configRepo.saveConfig(cfg.copy(bubbleDirectTapFast = checked))
        }
        binding.btnConfigureBubble.setOnClickListener {
            if (BuildConfig.HAS_BUBBLE) showBubbleSetupDialog() else showBubbleEditionInfoDialog()
        }
        if (!BuildConfig.HAS_BUBBLE) {
            binding.switchBubbleDirectFast.visibility = View.GONE
            binding.tvBubbleDescription.text =
                "Édition Wi-Fi (Standard) : sans bulle pour passer Play Protect. Branche en USB et lance Installer_Android_USB.bat pour activer l'édition Bulle."
            binding.btnConfigureBubble.text = "Comment l'obtenir ?"
        }
        binding.switchImeAutoReturn.setOnCheckedChangeListener { _, checked ->
            val cfg = app.configRepo.loadConfig()
            app.configRepo.saveConfig(cfg.copy(imeAutoReturnToPrevious = checked))
        }
        binding.btnOpenImeSettings.setOnClickListener {
            startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))
        }
        binding.btnPickIme.setOnClickListener {
            val imm = getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager
            imm.showInputMethodPicker()
        }
    }

    private fun showBubbleEditionInfoDialog() {
        MaterialAlertDialogBuilder(this)
            .setTitle("Bulle flottante : édition USB")
            .setMessage(
                "Google Play Protect bloque toute appli téléchargée depuis un navigateur qui contient un service d'accessibilité. " +
                    "Cette édition Standard n'en contient donc pas (menu « Tux : Corriger » pleinement fonctionnel).\n\n" +
                    "Pour avoir la bulle : branche le téléphone en USB (débogage USB activé) et lance " +
                    "Installer_Android_USB.bat sur le PC. Tes réglages et clés sont conservés."
            )
            .setPositiveButton("OK", null)
            .show()
    }

    private fun showBubbleSetupDialog() {
        MaterialAlertDialogBuilder(this)
            .setTitle("Activer la bulle Tux au-dessus de Gboard")
            .setMessage(
                "Cette bulle est 100 % optionnelle (le menu de sélection « Tux : Corriger » marche déjà sans rien activer).\n\n" +
                    "Sur Android 13–16 (appli installée hors Play Store) :\n" +
                    "1. Touche « Infos appli » → menu ⋮ en haut à droite → « Autoriser les paramètres restreints ».\n" +
                    "2. Reviens ici, touche « Accessibilité », puis active « Bulle Tuxthographe (Gboard) ».\n\n" +
                    "Tu gardes Gboard et aucune donnée n'est envoyée sans clic explicite."
            )
            .setPositiveButton("Accessibilité") { _, _ ->
                startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }
            .setNeutralButton("Infos appli (⋮)") { _, _ ->
                val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                    data = Uri.parse("package:$packageName")
                }
                startActivity(intent)
            }
            .setNegativeButton("Fermer", null)
            .show()
    }

    private fun runSandbox(modeName: String) {
        val input = binding.etSandboxInput.text?.toString().orEmpty()
        if (input.isBlank()) {
            UiHelpers.showToast(this, "Saisis un texte à tester.")
            return
        }
        binding.pbSandbox.visibility = View.VISIBLE
        binding.btnSandboxFast.isEnabled = false
        binding.btnSandboxReform.isEnabled = false
        lifecycleScope.launch {
            val outcome = app.llmRouter.process(
                text = input,
                modeName = modeName,
                sourcePackage = packageName,
                sourceAppLabel = "Bac à sable",
                overrideProfileId = sandboxProfileId,
            )
            binding.pbSandbox.visibility = View.GONE
            binding.btnSandboxFast.isEnabled = true
            binding.btnSandboxReform.isEnabled = true
            when (outcome) {
                is RouteOutcome.Success -> {
                    UiHelpers.performSuccessFeedback(this@MainActivity)
                    binding.tvSandboxMeta.visibility = View.VISIBLE
                    binding.tvSandboxMeta.setTextColor(getColor(R.color.tux_sky_400))
                    binding.tvSandboxOutput.visibility = View.VISIBLE
                    binding.btnSandboxCopy.visibility = View.VISIBLE
                    val extra = if (outcome.result.fallbackNote.isNotBlank()) " · ${outcome.result.fallbackNote}" else ""
                    binding.tvSandboxMeta.text =
                        "${outcome.result.model} · ${outcome.result.latencyMs} ms · " +
                            "${outcome.result.inputTokens}/${outcome.result.outputTokens} jetons$extra"
                    binding.tvSandboxOutput.text = outcome.result.text
                    refreshHistory()
                }
                is RouteOutcome.Skipped -> {
                    binding.tvSandboxMeta.visibility = View.VISIBLE
                    binding.tvSandboxMeta.setTextColor(getColor(R.color.tux_sky_400))
                    binding.tvSandboxMeta.text = outcome.reason
                }
                is RouteOutcome.Failure -> {
                    UiHelpers.performErrorFeedback(this@MainActivity)
                    binding.tvSandboxMeta.visibility = View.VISIBLE
                    binding.tvSandboxMeta.setTextColor(getColor(R.color.tux_rose_400))
                    binding.tvSandboxMeta.text = "Erreur : ${outcome.userMessage}"
                }
            }
        }
    }

    private fun setupApiTab() {
        val powerLabels = LlmCommon.POWER_LEVELS.map { it.second }
        val powerAdapter = ArrayAdapter(this, android.R.layout.simple_dropdown_item_1line, powerLabels)
        binding.actFastPower.setAdapter(powerAdapter)
        binding.actReformPower.setAdapter(powerAdapter)

        binding.chipGroupProviders.setOnCheckedStateChangeListener { _, checkedIds ->
            if (suppressingProviderChipCallback) return@setOnCheckedStateChangeListener
            val checkedId = checkedIds.firstOrNull() ?: return@setOnCheckedStateChangeListener
            val newProvider = when (checkedId) {
                R.id.chipProviderClaude -> LlmCommon.PROVIDER_CLAUDE
                R.id.chipProviderOpenAi -> LlmCommon.PROVIDER_OPENAI_COMPAT
                else -> LlmCommon.PROVIDER_GEMINI
            }
            if (newProvider != editingProvider) {
                // Sauvegarde la clé actuellement saisie avant de basculer
                val typedKey = binding.etApiKey.text?.toString().orEmpty()
                app.secretStore.setApiKey(editingProvider, typedKey)
                val updated = app.configRepo.loadConfig().applyProviderDefaults(newProvider)
                app.configRepo.saveConfig(updated)
                editingProvider = newProvider
                loadApiTabFields(updated)
                refreshHeaderBadge()
            }
        }

        binding.btnTestConnection.setOnClickListener {
            val typedKey = binding.etApiKey.text?.toString().orEmpty().trim()
            val typedBase = binding.etOpenAiBaseUrl.text?.toString().orEmpty().trim()
            val model = binding.actFastModel.text?.toString().orEmpty().trim()
            binding.tvApiTestResult.visibility = View.VISIBLE
            binding.tvApiTestResult.text = "Test de connexion en cours…"
            lifecycleScope.launch {
                val (ok, msg) = app.llmRouter.testConnection(
                    provider = editingProvider,
                    model = model,
                    tempKey = typedKey.ifEmpty { null },
                    tempBaseUrl = typedBase.ifEmpty { null },
                )
                binding.tvApiTestResult.text = if (ok) "OK — $msg" else "Erreur — $msg"
            }
        }

        binding.btnLoadModels.setOnClickListener {
            val typedKey = binding.etApiKey.text?.toString().orEmpty().trim()
            val typedBase = binding.etOpenAiBaseUrl.text?.toString().orEmpty().trim()
            binding.tvApiTestResult.visibility = View.VISIBLE
            binding.tvApiTestResult.text = "Chargement des modèles…"
            lifecycleScope.launch {
                val res = app.llmRouter.listModels(
                    provider = editingProvider,
                    tempKey = typedKey.ifEmpty { null },
                    tempBaseUrl = typedBase.ifEmpty { null },
                )
                res.onSuccess { models ->
                    val merged = (models + LlmCommon.presetModelsForProvider(editingProvider)).distinct()
                    val adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_dropdown_item_1line, merged)
                    binding.actFastModel.setAdapter(adapter)
                    binding.actReformModel.setAdapter(adapter)
                    binding.tvApiTestResult.text = "${models.size} modèles chargés dans les menus."
                }.onFailure { exc ->
                    binding.tvApiTestResult.text = "Erreur — ${app.llmRouter.formatProviderError(editingProvider, exc as Exception)}"
                }
            }
        }

        binding.btnResetPrompts.setOnClickListener {
            binding.etFastPrompt.setText(AppDefaults.DEFAULT_FAST_PROMPT)
            binding.etReformPrompt.setText(AppDefaults.DEFAULT_REFORMULATE_PROMPT)
            UiHelpers.showToast(this, "Prompts par défaut restaurés (clique Enregistrer).")
        }

        binding.btnSaveApiModes.setOnClickListener { saveApiAndModes() }
    }

    private fun powerCodeFromLabel(label: String): String =
        LlmCommon.POWER_LEVELS.firstOrNull { it.second == label }?.first ?: "minimal"

    private fun powerLabelFromCode(code: String): String =
        LlmCommon.POWER_LEVELS.firstOrNull { it.first == code }?.second ?: LlmCommon.POWER_LEVELS[1].second

    private fun loadApiTabFields(cfg: AppConfig) {
        editingProvider = LlmCommon.normalizeProviderId(cfg.activeProvider)
        suppressingProviderChipCallback = true
        val chipId = when (editingProvider) {
            LlmCommon.PROVIDER_CLAUDE -> R.id.chipProviderClaude
            LlmCommon.PROVIDER_OPENAI_COMPAT -> R.id.chipProviderOpenAi
            else -> R.id.chipProviderGemini
        }
        binding.chipGroupProviders.check(chipId)
        suppressingProviderChipCallback = false

        val spec = LlmCommon.getProviderSpec(editingProvider)
        binding.tvProviderHelp.text = spec.keyHelp
        binding.etApiKey.setText(app.secretStore.getApiKey(editingProvider))
        binding.tilOpenAiBaseUrl.visibility =
            if (editingProvider == LlmCommon.PROVIDER_OPENAI_COMPAT) View.VISIBLE else View.GONE
        binding.etOpenAiBaseUrl.setText(cfg.openaiBaseUrl)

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
        app.secretStore.setApiKey(editingProvider, binding.etApiKey.text?.toString().orEmpty())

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
        UiHelpers.showToast(this, "Configuration enregistrée (clé chiffrée).")
    }

    private fun setupContextsTab() {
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
        binding.btnAddProfile.setOnClickListener { showAddProfileDialog() }
        binding.btnSaveProfiles.setOnClickListener { saveProfilesFromEditors() }
        binding.btnImportJson.setOnClickListener {
            importJsonLauncher.launch(arrayOf("application/json", "text/plain", "*/*"))
        }
        binding.btnExportJson.setOnClickListener {
            exportJsonLauncher.launch("tuxthographe-config.json")
        }
    }

    private fun showAddProfileDialog() {
        val input = TextInputEditText(this).apply {
            hint = "Nom du profil (ex. Cours, Famille)"
        }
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
        try {
            val raw = contentResolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }
                ?: return
            val imported = AppConfig.importFromJson(raw)
            app.configRepo.saveConfig(imported.config)
            imported.plainApiKeys.forEach { (pid, key) -> app.secretStore.setApiKey(pid, key) }
            refreshAllUi()
            val dpapiNote = if (imported.ignoredDpapiKeysCount > 0) {
                " (${imported.ignoredDpapiKeysCount} clé(s) Windows DPAPI ignorée(s) — saisis-les dans API & Modes)"
            } else {
                ""
            }
            UiHelpers.showToast(this, "Configuration importée$dpapiNote", longDuration = true)
        } catch (exc: Exception) {
            UiHelpers.showToast(this, "Import impossible : ${exc.message}", longDuration = true)
        }
    }

    private fun handleExportConfig(uri: Uri) {
        try {
            val cfg = app.configRepo.loadConfig()
            val json = cfg.toJson().toString(2)
            contentResolver.openOutputStream(uri)?.use { it.write(json.toByteArray(Charsets.UTF_8)) }
            UiHelpers.showToast(this, "Configuration exportée (sans clés API).")
        } catch (exc: Exception) {
            UiHelpers.showToast(this, "Export impossible : ${exc.message}", longDuration = true)
        }
    }

    private fun setupUpdatesTab() {
        historyAdapter = HistoryAdapter { text ->
            UiHelpers.copyToClipboard(this, "Tuxthographe", text)
            UiHelpers.showToast(this, "Texte copié !")
        }
        binding.rvHistory.layoutManager = LinearLayoutManager(this)
        binding.rvHistory.adapter = historyAdapter

        binding.btnCheckLanUpdate.setOnClickListener {
            val url = binding.etLanManifestUrl.text?.toString()?.trim().orEmpty()
            val cfg = app.configRepo.loadConfig()
            app.configRepo.saveConfig(cfg.copy(lanUpdateManifestUrl = url))
            checkUpdate { updater.checkLanManifest(url) }
        }

        binding.btnCheckGithubUpdate.setOnClickListener {
            val repo = binding.etGithubRepo.text?.toString()?.trim().orEmpty().ifBlank { AppConfig.DEFAULT_GITHUB_REPO }
            val cfg = app.configRepo.loadConfig()
            app.configRepo.saveConfig(cfg.copy(githubRepo = repo))
            checkUpdate { updater.checkGitHubReleases(repo) }
        }

        binding.btnInstallFoundUpdate.setOnClickListener {
            val info = pendingReleaseInfo ?: return@setOnClickListener
            downloadAndInstallUpdate(info)
        }

        binding.btnClearHistory.setOnClickListener {
            val count = app.configRepo.loadHistory().size
            if (count == 0) {
                UiHelpers.showToast(this, "L'historique est déjà vide.")
                return@setOnClickListener
            }
            MaterialAlertDialogBuilder(this)
                .setTitle("Vider l'historique")
                .setMessage("Supprimer définitivement les $count entrée(s) enregistrées ?")
                .setPositiveButton("Vider") { _, _ ->
                    app.configRepo.clearHistory()
                    refreshHistory()
                    UiHelpers.showToast(this, "Historique vidé.")
                }
                .setNegativeButton("Annuler", null)
                .show()
        }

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

    private fun checkUpdate(block: suspend () -> Result<ReleaseInfo>) {
        binding.tvUpdateStatus.visibility = View.VISIBLE
        binding.tvUpdateStatus.text = "Vérification en cours…"
        binding.btnInstallFoundUpdate.visibility = View.GONE
        pendingReleaseInfo = null
        lifecycleScope.launch {
            block().onSuccess { info ->
                pendingReleaseInfo = info
                val header = if (info.isUpdateAvailable) {
                    "Mise à jour disponible (${info.source}) : ${info.versionName} (#${info.versionCode})"
                } else {
                    "À jour (${info.source}) : ${info.versionName} (#${info.versionCode})"
                }
                val note = if (info.changelog.isNotBlank()) "\n${info.changelog.take(240)}" else ""
                binding.tvUpdateStatus.text = "$header$note"
                binding.btnInstallFoundUpdate.visibility = View.VISIBLE
                binding.btnInstallFoundUpdate.text = if (info.isUpdateAvailable) {
                    "Télécharger et installer (${info.versionName})"
                } else {
                    "Réinstaller cette version (${info.versionName})"
                }
            }.onFailure { exc ->
                binding.tvUpdateStatus.text = "Erreur : ${exc.message}"
            }
        }
    }

    private fun downloadAndInstallUpdate(info: ReleaseInfo) {
        binding.pbUpdateDownload.visibility = View.VISIBLE
        binding.pbUpdateDownload.progress = 0
        binding.btnInstallFoundUpdate.isEnabled = false
        binding.tvUpdateStatus.text = "Téléchargement de ${info.versionName}…"
        lifecycleScope.launch {
            val res = updater.downloadApk(info.apkUrl) { pct ->
                runOnUiThread { binding.pbUpdateDownload.progress = pct }
            }
            binding.pbUpdateDownload.visibility = View.GONE
            binding.btnInstallFoundUpdate.isEnabled = true
            res.onSuccess { file ->
                val opened = updater.triggerInstall(file)
                binding.tvUpdateStatus.text = if (opened) {
                    "Installateur Android ouvert — valide la mise à jour (tes clés et réglages sont conservés)."
                } else {
                    "Autorise « Installer des applis inconnues » pour Tuxthographe puis clique à nouveau sur Installer."
                }
            }.onFailure { exc ->
                binding.tvUpdateStatus.text = "Téléchargement échoué : ${exc.message}"
            }
        }
    }

    private fun refreshAllUi() {
        val cfg = app.configRepo.loadConfig()
        binding.switchHapticFeedback.isChecked = cfg.hapticFeedbackEnabled
        binding.switchBubbleDirectFast.isChecked = cfg.bubbleDirectTapFast
        binding.switchImeAutoReturn.isChecked = cfg.imeAutoReturnToPrevious
        binding.etLanManifestUrl.setText(cfg.lanUpdateManifestUrl)
        binding.etGithubRepo.setText(cfg.githubRepo)
        refreshHeaderBadge()
        refreshIntegrationStatuses()
        refreshSandboxProfileChips()
        loadApiTabFields(cfg)
        refreshDictionaryChips()
        refreshProfilesUi()
        refreshHistory()
    }

    private fun refreshHeaderBadge() {
        val cfg = app.configRepo.loadConfig()
        val hasKey = app.secretStore.hasApiKey(cfg.activeProvider)
        val isLocal = cfg.activeProvider == LlmCommon.PROVIDER_OPENAI_COMPAT &&
            (cfg.openaiBaseUrl.contains("127.0.0.1") ||
                cfg.openaiBaseUrl.contains("localhost") ||
                cfg.openaiBaseUrl.contains("192.168."))
        if (hasKey || isLocal) {
            val label = LlmCommon.getProviderLabel(cfg.activeProvider, short = true)
            binding.tvHeaderStatusBadge.text = "Prêt · $label"
            binding.tvHeaderStatusBadge.setTextColor(getColor(R.color.tux_emerald_400))
        } else {
            binding.tvHeaderStatusBadge.text = "Clé API requise"
            binding.tvHeaderStatusBadge.setTextColor(getColor(R.color.tux_amber_400))
        }
    }

    private fun refreshIntegrationStatuses() {
        val accOn = BuildConfig.HAS_BUBBLE && UiHelpers.isAccessibilityServiceEnabled(this)
        binding.tvBubbleStatus.text = when {
            !BuildConfig.HAS_BUBBLE -> "Édition USB"
            accOn -> "Activée"
            else -> "Désactivée"
        }
        binding.tvBubbleStatus.setTextColor(getColor(if (accOn) R.color.tux_emerald_400 else R.color.tux_amber_400))

        val imeOn = UiHelpers.isCompanionImeEnabled(this)
        binding.tvImeStatus.text = if (imeOn) "Activée" else "Désactivée"
        binding.tvImeStatus.setTextColor(getColor(if (imeOn) R.color.tux_emerald_400 else R.color.tux_text_secondary))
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
        val items = app.configRepo.loadHistory()
        historyAdapter.submitList(items)
        binding.tvHistoryEmpty.visibility = if (items.isEmpty()) View.VISIBLE else View.GONE
    }
}
