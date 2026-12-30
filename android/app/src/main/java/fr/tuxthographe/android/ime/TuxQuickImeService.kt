package fr.tuxthographe.android.ime

import android.annotation.SuppressLint
import android.graphics.drawable.GradientDrawable
import android.inputmethodservice.InputMethodService
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.TypedValue
import android.view.ContextThemeWrapper
import android.view.Gravity
import android.view.KeyEvent
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.ExtractedTextRequest
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.PopupWindow
import android.widget.ProgressBar
import android.widget.TextView
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import fr.tuxthographe.android.R
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.ContextResolver
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.core.PrivacyBlacklist
import fr.tuxthographe.android.data.UndoStore
import fr.tuxthographe.android.llm.RouteOutcome
import fr.tuxthographe.android.ui.UiHelpers
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Service IME unique `TuxQuickImeService` adaptatif (`Q6.5b`) :
 * - Mode `companion_ime` (barre d'aide sans lettres) :
 *   init 100 % paresseuse, garde Direct Boot / boot, retour auto **immédiat** après correction,
 *   et affichage dynamique de `↩ Annuler` uniquement au retour sur Tux (`Q6.1`).
 * - Mode `full_keyboard` (clavier complet AZERTY / QWERTY léger intégré, zéro GPL) :
 *   barre Tux (`Corriger` / `Reformuler` / `↩ Annuler` / badge moteur haut droite) **au-dessus** des lettres,
 *   accents français en appui long, chiffres/symboles (`?123`, `=\<`), pavé numérique auto,
 *   `Shift`/`CapsLock`, répétition `⌫`, sans bannière rouge d'erreur ni bascule forcée.
 */
class TuxQuickImeService : InputMethodService() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val mainHandler = Handler(Looper.getMainLooper())
    private var activeJob: Job? = null
    private var autoReturnJob: Job? = null
    private var themedContext: ContextThemeWrapper? = null
    private var appliedThemeResId: Int = 0

    private var tvStatus: TextView? = null
    private var tvEngineBadge: TextView? = null
    private var tvDefaultWarning: TextView? = null
    private var pbBusy: ProgressBar? = null
    private var tvProfileBadge: TextView? = null
    private var btnFast: Button? = null
    private var btnReform: Button? = null
    private var btnUndo: Button? = null
    private var btnBack: Button? = null
    private var keyboardContainer: LinearLayout? = null
    private var suggestionsRow: LinearLayout? = null
    private var accentPopup: PopupWindow? = null

    private var currentPackage = ""
    private var currentAppLabel = ""
    private var selectedProfileId = "default"
    private var isBusy = false
    private var isProtectedField = false
    private var isFullKeyboardMode = false
    private var currentEditorInfo: EditorInfo? = null
    private var currentPage = TuxKeyboardLayout.KeyboardPage.LETTERS
    private var currentShift = TuxKeyboardLayout.ShiftState.OFF
    private var currentLayout = AppConfig.LAYOUT_AZERTY
    private var currentKeyboardStyle = TuxKeyboardStyles.STYLE_GBOARD
    private var isEmojiPanelOpen = false
    private var lastShiftTapMs = 0L
    private var justCompletedCorrection = false

    private val backspaceRepeatRunnable = object : Runnable {
        override fun run() {
            performBackspace()
            mainHandler.postDelayed(this, BACKSPACE_REPEAT_MS)
        }
    }

    override fun onEvaluateFullscreenMode(): Boolean = false

    override fun onEvaluateInputViewShown(): Boolean {
        super.onEvaluateInputViewShown()
        return true
    }

    private fun resolveCurrentThemeResId(): Int {
        if (!TuxApplication.isUserUnlocked(this)) {
            return UiHelpers.resolveThemeResId(AppConfig.THEME_SYSTEM, UiHelpers.isSystemDarkMode(this))
        }
        val cfg = try {
            (application as TuxApplication).configRepo.loadConfig()
        } catch (_: Exception) {
            AppConfig()
        }
        return UiHelpers.resolveThemeResId(cfg.themeMode, UiHelpers.isSystemDarkMode(this))
    }

    override fun onCreateInputView(): View {
        val themeRes = resolveCurrentThemeResId()
        appliedThemeResId = themeRes
        val ctx = ContextThemeWrapper(this, themeRes)
        themedContext = ctx
        val view = LayoutInflater.from(ctx).inflate(R.layout.view_tux_ime_bar, null)
        val baseBottom = view.paddingBottom
        ViewCompat.setOnApplyWindowInsetsListener(view) { v, insets ->
            val nav = insets.getInsets(WindowInsetsCompat.Type.navigationBars())
            v.setPadding(v.paddingLeft, v.paddingTop, v.paddingRight, baseBottom + nav.bottom)
            insets
        }
        tvStatus = view.findViewById(R.id.tvImeStatus)
        tvEngineBadge = view.findViewById(R.id.tvImeEngineBadge)
        tvDefaultWarning = view.findViewById(R.id.tvImeDefaultWarning)
        pbBusy = view.findViewById(R.id.pbImeBusy)
        tvProfileBadge = view.findViewById(R.id.tvImeProfileBadge)
        btnFast = view.findViewById(R.id.btnImeFast)
        btnReform = view.findViewById(R.id.btnImeReformulate)
        btnUndo = view.findViewById(R.id.btnImeUndo)
        btnBack = view.findViewById(R.id.btnImeBackKeyboard)
        keyboardContainer = view.findViewById(R.id.imeFullKeyboardContainer)

        tvProfileBadge?.setOnClickListener {
            cancelAutoReturn()
            cycleProfile()
        }
        btnFast?.setOnClickListener {
            cancelAutoReturn()
            runImeCorrection("fast")
        }
        btnReform?.setOnClickListener {
            cancelAutoReturn()
            runImeCorrection("reformulate")
        }
        btnUndo?.setOnClickListener {
            cancelAutoReturn()
            applyImeUndo()
        }
        btnBack?.setOnClickListener {
            cancelAutoReturn()
            mainHandler.postDelayed({ returnToPreviousKeyboard() }, 60L)
        }
        if (TuxApplication.isUserUnlocked(this)) {
            currentKeyboardStyle = try {
                (application as TuxApplication).configRepo.loadConfig().keyboardStyle
            } catch (_: Exception) {
                TuxKeyboardStyles.STYLE_GBOARD
            }
        }
        applyStyleToImeChrome()
        return view
    }

    private fun cycleProfile() {
        val app = application as TuxApplication
        val profiles = app.configRepo.loadConfig().profiles
        if (profiles.isEmpty()) return
        val idx = profiles.indexOfFirst { it.id == selectedProfileId }
        val next = profiles[(idx + 1) % profiles.size]
        selectedProfileId = next.id
        tvProfileBadge?.text = next.label
    }

    private fun updateEngineBadge() {
        val app = application as TuxApplication
        val cfg = app.configRepo.loadConfig()
        val provider = cfg.activeProvider
        val hasKey = app.secretStore.hasApiKey(provider)
        val isLocalUrl = provider == LlmCommon.PROVIDER_OPENAI_COMPAT && PrivacyBlacklist.isLocalOpenAiUrl(cfg.openaiBaseUrl)
        val badge = ImeSafetyGuard.formatEngineBadge(
            provider = provider,
            hasKey = hasKey,
            isLocalUrl = isLocalUrl,
            isOnline = app.isNetworkOnline(),
            routingPolicy = cfg.routingPolicy,
            hasLocalLlmInstalled = app.findInstalledLocalLlm(cfg) != null,
            hasGrammalecteInstalled = app.grammalecteEngine.isInstalled(),
        )
        tvEngineBadge?.text = badge.displayText
        tvEngineBadge?.contentDescription = "Moteur actif : ${badge.displayText}"
        val badgeColor = when (badge.severity) {
            ImeSafetyGuard.BadgeSeverity.OK -> resolveThemeColor(R.attr.tuxStatusOk, R.color.tux_emerald_400)
            ImeSafetyGuard.BadgeSeverity.WARNING -> resolveThemeColor(R.attr.tuxStatusWarning, R.color.tux_amber_400)
            ImeSafetyGuard.BadgeSeverity.ERROR -> resolveThemeColor(R.attr.tuxStatusError, R.color.tux_rose_400)
        }
        tvEngineBadge?.setTextColor(badgeColor)
    }

    private fun updateUndoVisibility() {
        val hasUndo = !isProtectedField && UndoStore.peekForPackage(currentPackage) != null
        val show = ImeSafetyGuard.shouldShowUndoButton(
            hasUndoSnapshot = hasUndo,
            isFullKeyboardMode = isFullKeyboardMode,
            justCompletedCorrectionInThisSession = justCompletedCorrection,
        )
        btnUndo?.visibility = if (show) View.VISIBLE else View.GONE
        btnUndo?.isEnabled = show
    }

    override fun onStartInputView(info: EditorInfo?, restarting: Boolean) {
        super.onStartInputView(info, restarting)
        val prevFieldId = currentEditorInfo?.fieldId
        val sameRestartedField = restarting &&
            info?.packageName == currentPackage &&
            info?.fieldId == prevFieldId
        // Sur Samsung One UI / messageries, replaceText() peut déclencher un restartInput doux :
        // on conserve le retour auto programmé juste après la correction au lieu de l'annuler.
        if (!(justCompletedCorrection && sameRestartedField)) {
            cancelAutoReturn()
            justCompletedCorrection = false
        }
        dismissAccentPopup()
        stopBackspaceRepeat()
        if (!restarting || info?.fieldId != prevFieldId) {
            activeJob?.cancel()
            activeJob = null
            isBusy = false
            pbBusy?.visibility = View.GONE
        }
        currentEditorInfo = info

        val desiredTheme = resolveCurrentThemeResId()
        if (desiredTheme != appliedThemeResId) {
            setInputView(onCreateInputView())
        }

        val unlocked = TuxApplication.isUserUnlocked(this)
        val app = application as TuxApplication
        val cfg = if (unlocked) app.configRepo.loadConfig() else AppConfig()
        isFullKeyboardMode = cfg.isFullKeyboardMode()
        currentLayout = cfg.keyboardLayout
        currentKeyboardStyle = cfg.keyboardStyle
        isEmojiPanelOpen = false
        applyStyleToImeChrome()
        val isDefault = DefaultImeDetector.isTuxDefaultNow(this)
        isProtectedField = ImeSafetyGuard.isProtectedInputType(info?.inputType ?: 0)

        val action = ImeSafetyGuard.evaluateStartAction(
            isUserUnlocked = unlocked,
            uptimeMs = SystemClock.elapsedRealtime(),
            isTuxDefaultIme = isDefault,
            isProtectedField = isProtectedField,
            restarting = restarting,
            isFullKeyboardMode = isFullKeyboardMode,
        )
        if (action == ImeSafetyGuard.StartAction.AUTO_SWITCH_AWAY) {
            returnToPreviousKeyboard()
            return
        }

        currentPackage = info?.packageName.orEmpty()
        currentAppLabel = if (unlocked) UiHelpers.resolveAppLabel(this, currentPackage) else ""
        tvDefaultWarning?.visibility =
            if (ImeSafetyGuard.shouldShowDefaultImeDangerBanner(isDefault, isFullKeyboardMode)) {
                View.VISIBLE
            } else {
                View.GONE
            }
        btnBack?.visibility = if (isFullKeyboardMode) View.GONE else View.VISIBLE
        keyboardContainer?.visibility = if (isFullKeyboardMode) View.VISIBLE else View.GONE

        if (unlocked) {
            app.breadcrumbs.record("ime_open full=$isFullKeyboardMode pkg=${currentPackage.take(40)} protected=$isProtectedField")
            val ctx = ContextResolver.buildContext(currentPackage, currentAppLabel, cfg.profiles)
            selectedProfileId = ctx.profileId
            tvProfileBadge?.text = ctx.profileLabel
            updateEngineBadge()
        } else {
            tvProfileBadge?.text = "Général"
        }

        if (isFullKeyboardMode) {
            currentPage = if (ImeSafetyGuard.isNumericOrPhoneInputType(info?.inputType ?: 0)) {
                TuxKeyboardLayout.KeyboardPage.NUMERIC
            } else {
                TuxKeyboardLayout.KeyboardPage.LETTERS
            }
            refreshAutoCapitalize()
            renderKeyboard()
        }

        if (action == ImeSafetyGuard.StartAction.BLOCK_PROTECTED_FIELD) {
            btnFast?.isEnabled = false
            btnReform?.isEnabled = false
            btnUndo?.visibility = View.GONE
            tvStatus?.setTextColor(resolveThemeColor(R.attr.tuxStatusWarning, R.color.tux_amber_400))
            tvStatus?.text = if (isFullKeyboardMode) {
                "🔒 Champ protégé — saisie privée active"
            } else {
                "🔒 Champ protégé — saisie privée"
            }
            return
        }

        btnFast?.isEnabled = true
        btnReform?.isEnabled = true
        val (text, isSelection) = readTextAndSelection()
        tvStatus?.setTextColor(resolveThemeColor(com.google.android.material.R.attr.colorOnSurface, R.color.tux_text_primary))
        tvStatus?.text = when {
            isFullKeyboardMode && text.isBlank() -> "Prêt à écrire"
            text.isBlank() -> "Champ vide"
            isSelection -> "Sélection (${text.length} car.)"
            isFullKeyboardMode -> "${text.length} car."
            else -> "Champ complet (${text.length} car.)"
        }
        updateUndoVisibility()
    }

    override fun onFinishInputView(finishingInput: Boolean) {
        dismissAccentPopup()
        stopBackspaceRepeat()
        cancelAutoReturn()
        cancelActiveRequest()
        super.onFinishInputView(finishingInput)
    }

    private fun resolveThemeColor(attr: Int, fallbackColorRes: Int): Int {
        val ctx = themedContext ?: return getColor(fallbackColorRes)
        val tv = TypedValue()
        return if (ctx.theme.resolveAttribute(attr, tv, true)) {
            if (tv.resourceId != 0) ctx.getColor(tv.resourceId) else tv.data
        } else {
            getColor(fallbackColorRes)
        }
    }

    private fun dp(value: Float): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, resources.displayMetrics).toInt()

    private fun refreshAutoCapitalize() {
        val info = currentEditorInfo
        val inputType = info?.inputType ?: 0
        val cls = inputType and EditorInfo.TYPE_MASK_CLASS
        val variation = inputType and EditorInfo.TYPE_MASK_VARIATION
        val isNoCap = isProtectedField ||
            (inputType and EditorInfo.TYPE_TEXT_FLAG_NO_SUGGESTIONS) != 0 ||
            (cls == EditorInfo.TYPE_CLASS_TEXT && variation in setOf(
                EditorInfo.TYPE_TEXT_VARIATION_EMAIL_ADDRESS,
                EditorInfo.TYPE_TEXT_VARIATION_WEB_EMAIL_ADDRESS,
                EditorInfo.TYPE_TEXT_VARIATION_URI,
            ))
        val ic = currentInputConnection
        val before = try {
            ic?.getTextBeforeCursor(8, 0)?.toString().orEmpty()
        } catch (_: Exception) {
            ""
        }
        val shouldCap = TuxKeyboardLayout.shouldAutoCapitalize(before, isNoCap)
        if (currentShift != TuxKeyboardLayout.ShiftState.CAPS_LOCK) {
            currentShift = if (shouldCap) TuxKeyboardLayout.ShiftState.ONCE else TuxKeyboardLayout.ShiftState.OFF
        }
    }

    private fun resolveKeyboardTokens(): KeyboardThemeTokens {
        val isHighContrast = appliedThemeResId == R.style.Theme_Tuxthographe_HighContrast
        val isLight = appliedThemeResId == R.style.Theme_Tuxthographe_Light
        return TuxKeyboardStyles.resolve(currentKeyboardStyle, isLight, isHighContrast)
    }

    private fun applyStyleToImeChrome() {
        val tokens = resolveKeyboardTokens()
        val root = keyboardContainer?.parent as? View ?: return
        root.setBackgroundColor(tokens.shellBg)
        val barRadius = dp(tokens.pillRadiusDp).toFloat()
        val typeface = if (tokens.useMonospace) android.graphics.Typeface.MONOSPACE else android.graphics.Typeface.DEFAULT
        listOf(btnFast to true, btnReform to false, btnUndo to false, btnBack to false).forEach { (btn, isPrimary) ->
            val mb = btn as? com.google.android.material.button.MaterialButton ?: return@forEach
            mb.backgroundTintList = android.content.res.ColorStateList.valueOf(
                if (isPrimary) tokens.accentBg else tokens.keyBg
            )
            mb.cornerRadius = dp(tokens.pillRadiusDp)
            mb.strokeWidth = if (tokens.hasBorder) dp(1f) else 0
            mb.strokeColor = android.content.res.ColorStateList.valueOf(tokens.keyBorder)
            mb.setTextColor(if (isPrimary) tokens.accentFg else tokens.textPrimary)
            mb.typeface = typeface
        }
        tvStatus?.apply {
            setTextColor(tokens.textPrimary)
            this.typeface = typeface
        }
        listOf(tvEngineBadge, tvProfileBadge).forEach { badge ->
            badge ?: return@forEach
            val badgeBg = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = barRadius
                setColor(tokens.barBg)
                if (tokens.hasBorder) setStroke(dp(1f), tokens.keyBorder)
            }
            badge.background = badgeBg
            badge.typeface = typeface
        }
    }

    private fun currentWordPrefix(): String {
        val before = try {
            currentInputConnection?.getTextBeforeCursor(28, 0)?.toString().orEmpty()
        } catch (_: Exception) {
            ""
        }
        val m = Regex("([\\p{L}'-]+)$").find(before)
        return m?.value.orEmpty()
    }

    private fun applyWordSuggestion(replacement: String) {
        val ic = currentInputConnection ?: return
        val prefix = currentWordPrefix()
        val finalWord = if (prefix.firstOrNull()?.isUpperCase() == true) {
            replacement.replaceFirstChar { it.uppercase() }
        } else {
            replacement
        }
        if (prefix.isNotEmpty()) {
            ic.deleteSurroundingText(prefix.length, 0)
        }
        ic.commitText("$finalWord ", 1)
        UiHelpers.performKeyTapFeedback(this)
        val prevShift = currentShift
        refreshAutoCapitalize()
        if (currentShift != prevShift) {
            renderKeyboard()
        } else {
            refreshSuggestionsRow()
        }
    }

    private fun refreshSuggestionsRow() {
        val sugRow = suggestionsRow ?: return
        val ctx = themedContext ?: ContextThemeWrapper(this, resolveCurrentThemeResId())
        sugRow.removeAllViews()
        if (currentPage != TuxKeyboardLayout.KeyboardPage.LETTERS || isProtectedField || isEmojiPanelOpen) {
            return
        }
        val tokens = resolveKeyboardTokens()
        val typeface = if (tokens.useMonospace) android.graphics.Typeface.MONOSPACE else android.graphics.Typeface.DEFAULT
        val prefix = currentWordPrefix()
        val suggestions = if (prefix.isNotEmpty()) {
            TuxWordSuggester.suggest(prefix, 3)
        } else {
            listOf("bonjour", "merci", "d'accord")
        }
        suggestions.forEachIndexed { idx, word ->
            val displayWord = if (prefix.firstOrNull()?.isUpperCase() == true) {
                word.replaceFirstChar { it.uppercase() }
            } else {
                word
            }
            val pillBg = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = dp(tokens.pillRadiusDp).toFloat()
                setColor(if (idx == 0) tokens.keyBg else tokens.barBg)
                if (tokens.hasBorder) {
                    setStroke(dp(1f), if (idx == 0) tokens.accentBg else tokens.keyBorder)
                }
            }
            val tv = TextView(ctx).apply {
                text = displayWord
                gravity = Gravity.CENTER
                maxLines = 1
                isSingleLine = true
                background = pillBg
                setTextColor(if (idx == 0) tokens.accentBg else tokens.textMuted)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
                setTypeface(typeface, if (idx == 0) android.graphics.Typeface.BOLD else android.graphics.Typeface.NORMAL)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1f).apply {
                    leftMargin = dp(2f)
                    rightMargin = dp(2f)
                }
                setOnClickListener { applyWordSuggestion(displayWord) }
            }
            sugRow.addView(tv)
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun renderKeyboard() {
        val container = keyboardContainer ?: return
        val ctx = themedContext ?: ContextThemeWrapper(this, resolveCurrentThemeResId())
        container.removeAllViews()
        suggestionsRow = null

        val tokens = resolveKeyboardTokens()
        val typeface = if (tokens.useMonospace) android.graphics.Typeface.MONOSPACE else android.graphics.Typeface.DEFAULT

        if (currentPage == TuxKeyboardLayout.KeyboardPage.LETTERS && !isProtectedField && !isEmojiPanelOpen) {
            val sugRow = LinearLayout(ctx).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    dp(32f),
                ).apply { bottomMargin = dp(4f) }
            }
            suggestionsRow = sugRow
            container.addView(sugRow)
            refreshSuggestionsRow()
        }

        if (isEmojiPanelOpen) {
            val emojis = TuxWordSuggester.QUICK_EMOJIS
            val cols = 6
            emojis.chunked(cols).forEach { chunk ->
                val row = LinearLayout(ctx).apply {
                    orientation = LinearLayout.HORIZONTAL
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(44f)).apply {
                        topMargin = dp(3f)
                    }
                }
                chunk.forEach { em ->
                    val tv = TextView(ctx).apply {
                        text = em
                        gravity = Gravity.CENTER
                        setTextSize(TypedValue.COMPLEX_UNIT_SP, 20f)
                        layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1f)
                        setOnClickListener {
                            UiHelpers.performKeyTapFeedback(this@TuxQuickImeService)
                            currentInputConnection?.commitText(em, 1)
                        }
                    }
                    row.addView(tv)
                }
                container.addView(row)
            }
            val backRow = LinearLayout(ctx).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(42f)).apply {
                    topMargin = dp(6f)
                }
            }
            val backBg = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = dp(tokens.pillRadiusDp).toFloat()
                setColor(tokens.accentBg)
            }
            val backBtn = TextView(ctx).apply {
                text = "ABC · Retour au clavier"
                gravity = Gravity.CENTER
                background = backBg
                setTextColor(tokens.accentFg)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
                setTypeface(typeface, android.graphics.Typeface.BOLD)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
                setOnClickListener {
                    isEmojiPanelOpen = false
                    renderKeyboard()
                }
            }
            backRow.addView(backBtn)
            container.addView(backRow)
            return
        }

        val enterLabel = if (tokens.explicitLabels) "Entrée" else TuxKeyboardLayout.enterActionLabel(currentEditorInfo?.imeOptions ?: 0)
        val rows = TuxKeyboardLayout.buildRows(
            layout = currentLayout,
            page = currentPage,
            shift = currentShift,
            enterLabel = enterLabel,
        )

        val keyGap = dp(tokens.keyGapDp)
        val rowHeight = dp(if (currentPage == TuxKeyboardLayout.KeyboardPage.NUMERIC) tokens.rowHeightDp + 4f else tokens.rowHeightDp)

        rows.forEachIndexed { rowIdx, rowKeys ->
            val rowLayout = LinearLayout(ctx).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    rowHeight,
                ).apply {
                    topMargin = if (rowIdx == 0) 0 else dp(5f)
                }
            }
            rowKeys.forEach { spec ->
                val isPrimaryKey = spec.action == TuxKeyboardLayout.KeyAction.ENTER ||
                    (spec.action == TuxKeyboardLayout.KeyAction.SHIFT && currentShift != TuxKeyboardLayout.ShiftState.OFF)
                val isSpecialKey = spec.action != TuxKeyboardLayout.KeyAction.CHAR &&
                    spec.action != TuxKeyboardLayout.KeyAction.SPACE

                val radiusDp = when (spec.action) {
                    TuxKeyboardLayout.KeyAction.ENTER -> tokens.enterRadiusDp
                    TuxKeyboardLayout.KeyAction.SPACE,
                    TuxKeyboardLayout.KeyAction.SWITCH_SYMBOLS_1,
                    TuxKeyboardLayout.KeyAction.TOGGLE_EMOJI -> tokens.pillRadiusDp
                    else -> tokens.keyRadiusDp
                }
                val bg = GradientDrawable().apply {
                    shape = GradientDrawable.RECTANGLE
                    cornerRadius = dp(radiusDp).toFloat()
                    setColor(
                        when {
                            isPrimaryKey -> tokens.accentBg
                            isSpecialKey -> tokens.keySpecialBg
                            else -> tokens.keyBg
                        }
                    )
                    if (tokens.hasBorder) {
                        setStroke(dp(1f), tokens.keyBorder)
                    }
                }
                val displayLabel = when {
                    tokens.explicitLabels && spec.action == TuxKeyboardLayout.KeyAction.BACKSPACE -> "Effacer"
                    tokens.explicitLabels && spec.action == TuxKeyboardLayout.KeyAction.SPACE -> "Espace"
                    else -> spec.label
                }
                val tv = TextView(ctx).apply {
                    text = displayLabel
                    gravity = Gravity.CENTER
                    maxLines = 1
                    isSingleLine = true
                    contentDescription = spec.contentDescription
                    background = bg
                    setTextColor(if (isPrimaryKey) tokens.accentFg else tokens.textPrimary)
                    setTypeface(typeface, if (isPrimaryKey) android.graphics.Typeface.BOLD else android.graphics.Typeface.NORMAL)
                    setTextSize(
                        TypedValue.COMPLEX_UNIT_SP,
                        when (spec.action) {
                            TuxKeyboardLayout.KeyAction.SPACE -> 12f
                            TuxKeyboardLayout.KeyAction.SWITCH_SYMBOLS_1,
                            TuxKeyboardLayout.KeyAction.SWITCH_SYMBOLS_2,
                            TuxKeyboardLayout.KeyAction.SWITCH_LETTERS -> 12.5f
                            TuxKeyboardLayout.KeyAction.BACKSPACE -> if (tokens.explicitLabels) 12f else 18f
                            TuxKeyboardLayout.KeyAction.ENTER -> if (tokens.explicitLabels) 12f else 18f
                            else -> if (tokens.explicitLabels) 19f else 17.5f
                        },
                    )
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, spec.weight).apply {
                        leftMargin = keyGap
                        rightMargin = keyGap
                    }
                }

                when (spec.action) {
                    TuxKeyboardLayout.KeyAction.SPACE -> {
                        var startX = 0f
                        var swiped = false
                        tv.setOnTouchListener { v, ev ->
                            when (ev.action) {
                                MotionEvent.ACTION_DOWN -> {
                                    v.isPressed = true
                                    startX = ev.x
                                    swiped = false
                                    true
                                }
                                MotionEvent.ACTION_MOVE -> {
                                    val dx = ev.x - startX
                                    val step = dp(14f).toFloat()
                                    if (kotlin.math.abs(dx) >= step) {
                                        swiped = true
                                        startX = ev.x
                                        sendDownUpKeyEvents(if (dx > 0) KeyEvent.KEYCODE_DPAD_RIGHT else KeyEvent.KEYCODE_DPAD_LEFT)
                                    }
                                    true
                                }
                                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                                    v.isPressed = false
                                    if (!swiped && ev.action == MotionEvent.ACTION_UP) {
                                        handleKeyClick(spec)
                                    }
                                    true
                                }
                                else -> false
                            }
                        }
                    }
                    TuxKeyboardLayout.KeyAction.BACKSPACE -> {
                        tv.setOnTouchListener { v, ev ->
                            when (ev.action) {
                                MotionEvent.ACTION_DOWN -> {
                                    v.isPressed = true
                                    performBackspace()
                                    mainHandler.removeCallbacks(backspaceRepeatRunnable)
                                    mainHandler.postDelayed(backspaceRepeatRunnable, BACKSPACE_INITIAL_DELAY_MS)
                                    true
                                }
                                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                                    v.isPressed = false
                                    stopBackspaceRepeat()
                                    true
                                }
                                else -> false
                            }
                        }
                    }
                    TuxKeyboardLayout.KeyAction.SHIFT -> {
                        tv.setOnClickListener {
                            val now = SystemClock.elapsedRealtime()
                            val isDoubleTap = (now - lastShiftTapMs) < DOUBLE_TAP_MS
                            lastShiftTapMs = now
                            currentShift = TuxKeyboardLayout.nextShiftAfterTap(currentShift, isDoubleTap)
                            UiHelpers.performKeyTapFeedback(this@TuxQuickImeService)
                            renderKeyboard()
                        }
                    }
                    TuxKeyboardLayout.KeyAction.SWITCH_IME_OR_LAYOUT -> {
                        tv.setOnClickListener {
                            UiHelpers.performKeyTapFeedback(this@TuxQuickImeService)
                            currentLayout = if (currentLayout == AppConfig.LAYOUT_AZERTY) {
                                AppConfig.LAYOUT_QWERTY
                            } else {
                                AppConfig.LAYOUT_AZERTY
                            }
                            if (TuxApplication.isUserUnlocked(this@TuxQuickImeService)) {
                                val app = application as TuxApplication
                                app.configRepo.saveConfig(app.configRepo.loadConfig().copy(keyboardLayout = currentLayout))
                            }
                            renderKeyboard()
                        }
                        tv.setOnLongClickListener {
                            showImePicker()
                            true
                        }
                    }
                    else -> {
                        tv.setOnClickListener { handleKeyClick(spec) }
                        if (spec.popups.isNotEmpty()) {
                            tv.setOnLongClickListener {
                                showAccentPopup(tv, spec.popups)
                                true
                            }
                        }
                    }
                }
                rowLayout.addView(tv)
            }
            container.addView(rowLayout)
        }
    }

    private fun handleKeyClick(spec: TuxKeyboardLayout.KeySpec) {
        UiHelpers.performKeyTapFeedback(this)
        when (spec.action) {
            TuxKeyboardLayout.KeyAction.CHAR -> {
                currentInputConnection?.commitText(spec.output, 1)
                val nextShift = TuxKeyboardLayout.nextShiftAfterChar(currentShift)
                if (nextShift != currentShift) {
                    currentShift = nextShift
                    renderKeyboard()
                } else {
                    refreshSuggestionsRow()
                }
            }
            TuxKeyboardLayout.KeyAction.TOGGLE_EMOJI -> {
                isEmojiPanelOpen = !isEmojiPanelOpen
                renderKeyboard()
            }
            TuxKeyboardLayout.KeyAction.SPACE -> {
                currentInputConnection?.commitText(" ", 1)
                if (currentPage == TuxKeyboardLayout.KeyboardPage.LETTERS) {
                    val prevShift = currentShift
                    refreshAutoCapitalize()
                    if (currentShift != prevShift) renderKeyboard()
                }
            }
            TuxKeyboardLayout.KeyAction.ENTER -> handleEnterKey()
            TuxKeyboardLayout.KeyAction.SWITCH_SYMBOLS_1 -> {
                currentPage = TuxKeyboardLayout.KeyboardPage.SYMBOLS_1
                renderKeyboard()
            }
            TuxKeyboardLayout.KeyAction.SWITCH_SYMBOLS_2 -> {
                currentPage = TuxKeyboardLayout.KeyboardPage.SYMBOLS_2
                renderKeyboard()
            }
            TuxKeyboardLayout.KeyAction.SWITCH_LETTERS -> {
                currentPage = TuxKeyboardLayout.KeyboardPage.LETTERS
                renderKeyboard()
            }
            else -> Unit
        }
    }

    private fun handleEnterKey() {
        val ic = currentInputConnection ?: return
        val info = currentEditorInfo
        val actionId = (info?.imeOptions ?: 0) and EditorInfo.IME_MASK_ACTION
        val noEnterAction = ((info?.imeOptions ?: 0) and EditorInfo.IME_FLAG_NO_ENTER_ACTION) != 0
        val isMultiLine = ((info?.inputType ?: 0) and EditorInfo.TYPE_TEXT_FLAG_MULTI_LINE) != 0
        if (!noEnterAction && !isMultiLine && actionId in setOf(
                EditorInfo.IME_ACTION_GO,
                EditorInfo.IME_ACTION_SEARCH,
                EditorInfo.IME_ACTION_SEND,
                EditorInfo.IME_ACTION_NEXT,
                EditorInfo.IME_ACTION_DONE,
                EditorInfo.IME_ACTION_PREVIOUS,
            )
        ) {
            ic.performEditorAction(actionId)
        } else {
            ic.commitText("\n", 1)
            if (currentPage == TuxKeyboardLayout.KeyboardPage.LETTERS) {
                refreshAutoCapitalize()
                renderKeyboard()
            }
        }
    }

    private fun performBackspace() {
        val ic = currentInputConnection ?: return
        val selected = ic.getSelectedText(0)
        if (!selected.isNullOrEmpty()) {
            ic.commitText("", 1)
        } else {
            val deleted = ic.deleteSurroundingText(1, 0)
            if (!deleted) {
                ic.sendKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DEL))
                ic.sendKeyEvent(KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_DEL))
            }
        }
        UiHelpers.performKeyTapFeedback(this)
        if (isFullKeyboardMode && !isEmojiPanelOpen) {
            refreshSuggestionsRow()
        }
    }

    private fun stopBackspaceRepeat() {
        mainHandler.removeCallbacks(backspaceRepeatRunnable)
    }

    private fun showAccentPopup(anchor: View, popups: List<String>) {
        dismissAccentPopup()
        val ctx = themedContext ?: return
        val tokens = resolveKeyboardTokens()
        val bg = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dp(tokens.keyRadiusDp).toFloat()
            setColor(tokens.barBg)
            setStroke(dp(1f), tokens.accentBg)
        }
        val row = LinearLayout(ctx).apply {
            orientation = LinearLayout.HORIZONTAL
            background = bg
            setPadding(dp(4f), dp(4f), dp(4f), dp(4f))
        }
        val textColor = tokens.textPrimary
        popups.forEach { ch ->
            val tv = TextView(ctx).apply {
                text = ch
                contentDescription = "Lettre accentuée $ch"
                gravity = Gravity.CENTER
                minWidth = dp(48f)
                minHeight = dp(48f)
                setTextColor(textColor)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 19f)
                setOnClickListener {
                    currentInputConnection?.commitText(ch, 1)
                    UiHelpers.performKeyTapFeedback(this@TuxQuickImeService)
                    val nextShift = TuxKeyboardLayout.nextShiftAfterChar(currentShift)
                    if (nextShift != currentShift) {
                        currentShift = nextShift
                        renderKeyboard()
                    } else {
                        refreshSuggestionsRow()
                    }
                    dismissAccentPopup()
                }
            }
            row.addView(tv)
        }
        val popup = PopupWindow(row, ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, true).apply {
            isOutsideTouchable = true
            elevation = dp(8f).toFloat()
        }
        row.measure(View.MeasureSpec.UNSPECIFIED, View.MeasureSpec.UNSPECIFIED)
        val xOff = (anchor.width - row.measuredWidth) / 2
        val yOff = -(anchor.height + row.measuredHeight + dp(6f))
        popup.showAsDropDown(anchor, xOff, yOff)
        accentPopup = popup
    }

    private fun dismissAccentPopup() {
        try {
            accentPopup?.dismiss()
        } catch (_: Exception) {
        }
        accentPopup = null
    }

    private fun cancelAutoReturn() {
        autoReturnJob?.cancel()
        autoReturnJob = null
    }

    private fun cancelActiveRequest() {
        activeJob?.cancel()
        activeJob = null
        if (isBusy) {
            isBusy = false
            pbBusy?.visibility = View.GONE
            if (!isProtectedField) {
                btnFast?.isEnabled = true
                btnReform?.isEnabled = true
            }
        }
    }

    private fun readTextAndSelection(): Pair<String, Boolean> {
        val ic = currentInputConnection ?: return "" to false
        val selected = ic.getSelectedText(0)?.toString().orEmpty()
        if (selected.isNotEmpty()) return selected to true
        val extracted = ic.getExtractedText(ExtractedTextRequest(), 0)?.text?.toString()
        if (!extracted.isNullOrEmpty()) return extracted to false
        val before = ic.getTextBeforeCursor(4000, 0)?.toString().orEmpty()
        val after = ic.getTextAfterCursor(4000, 0)?.toString().orEmpty()
        return (before + after) to false
    }

    private fun replaceText(newText: String, selectionOnly: Boolean): Boolean {
        val ic = currentInputConnection ?: return false
        var ok = false
        ic.beginBatchEdit()
        try {
            ic.finishComposingText()
            if (selectionOnly) {
                ok = ic.commitText(newText, 1)
            } else {
                val extracted = ic.getExtractedText(ExtractedTextRequest(), 0)?.text?.toString()
                if (extracted != null && ic.setSelection(0, extracted.length)) {
                    ok = ic.commitText(newText, 1)
                } else {
                    val beforeLen = ic.getTextBeforeCursor(4000, 0)?.length ?: 0
                    val afterLen = ic.getTextAfterCursor(4000, 0)?.length ?: 0
                    if (beforeLen + afterLen > 0) {
                        ic.deleteSurroundingText(beforeLen, afterLen)
                        ok = ic.commitText(newText, 1)
                    } else {
                        ok = false
                    }
                }
            }
        } catch (_: Exception) {
            ok = false
        } finally {
            ic.endBatchEdit()
        }
        return ok
    }

    private fun runImeCorrection(modeName: String) {
        if (isBusy || isProtectedField) return
        val (text, isSelection) = readTextAndSelection()
        if (text.isBlank()) {
            tvStatus?.text = "Champ vide"
            return
        }
        val requestPkg = currentPackage
        val requestFieldId = currentEditorInfo?.fieldId
        val requestLabel = currentAppLabel
        isBusy = true
        pbBusy?.visibility = View.VISIBLE
        btnFast?.isEnabled = false
        btnReform?.isEnabled = false
        tvStatus?.setTextColor(resolveThemeColor(R.attr.tuxStatusWarning, R.color.tux_amber_400))
        tvStatus?.text = if (modeName == "reformulate") "Reformulation…" else "Correction…"

        val app = application as TuxApplication
        val cfg = app.configRepo.loadConfig()
        activeJob = scope.launch {
            val outcome = app.llmRouter.process(
                text = text,
                modeName = modeName,
                sourcePackage = requestPkg,
                sourceAppLabel = requestLabel,
                overrideProfileId = selectedProfileId,
            )
            isBusy = false
            pbBusy?.visibility = View.GONE
            if (!isProtectedField) {
                btnFast?.isEnabled = true
                btnReform?.isEnabled = true
            }
            if (currentPackage != requestPkg || currentEditorInfo?.fieldId != requestFieldId) return@launch
            when (outcome) {
                is RouteOutcome.Success -> {
                    val applied = replaceText(outcome.result.text, isSelection)
                    if (!applied) {
                        UiHelpers.copyToClipboard(this@TuxQuickImeService, "Tuxthographe", outcome.result.text)
                        tvStatus?.setTextColor(resolveThemeColor(R.attr.tuxStatusWarning, R.color.tux_amber_400))
                        tvStatus?.text = "Copié (remplacement bloqué par l'app)"
                        return@launch
                    }
                    if (requestPkg.isNotBlank() && outcome.result.text != text) {
                        UndoStore.save(requestPkg, text, outcome.result.text, selectionOnly = isSelection)
                    }
                    UiHelpers.performSuccessFeedback(this@TuxQuickImeService)
                    val isClassicNoAi = outcome.result.engineKind == "classic_no_ai"
                    tvStatus?.setTextColor(
                        if (isClassicNoAi) resolveThemeColor(R.attr.tuxStatusWarning, R.color.tux_amber_400)
                        else resolveThemeColor(R.attr.tuxStatusOk, R.color.tux_emerald_400)
                    )
                    tvStatus?.text = if (isClassicNoAi) {
                        "■ Grammalecte · sans IA (${outcome.result.latencyMs} ms)"
                    } else {
                        "✓ Corrigé · ${outcome.result.latencyMs} ms"
                    }
                    justCompletedCorrection = !isFullKeyboardMode
                    updateUndoVisibility()
                    updateEngineBadge()
                    // Q6.1 : en mode compagnon sans clavier -> retour automatique vers le clavier habituel
                    // après un court délai de stabilisation (>= 100 ms) pour éviter la perte de focus sur Samsung One UI.
                    // Au retour sur Tux, onStartInputView affichera `↩ Annuler`.
                    // En mode clavier complet -> rester sur Tux avec `↩ Annuler` visible au-dessus des lettres.
                    if (!isFullKeyboardMode && cfg.imeAutoReturnToPrevious) {
                        val effectiveDelayMs = cfg.imeAutoReturnDelayMs.coerceIn(0L, 15_000L).coerceAtLeast(100L)
                        autoReturnJob?.cancel()
                        autoReturnJob = scope.launch {
                            delay(effectiveDelayMs)
                            if (currentPackage == requestPkg && !isBusy) {
                                returnToPreviousKeyboard()
                            }
                        }
                    }
                }
                is RouteOutcome.Skipped -> {
                    tvStatus?.setTextColor(getColor(R.color.tux_text_secondary))
                    tvStatus?.text = outcome.reason
                }
                is RouteOutcome.Failure -> {
                    UiHelpers.performErrorFeedback(this@TuxQuickImeService)
                    tvStatus?.setTextColor(resolveThemeColor(R.attr.tuxStatusError, R.color.tux_rose_400))
                    tvStatus?.text = "[${outcome.errorCode}] ${outcome.userMessage.take(64)}"
                    updateEngineBadge()
                    UiHelpers.showToast(this@TuxQuickImeService, outcome.userMessage, longDuration = true)
                }
            }
        }
    }

    private fun applyImeUndo() {
        val snap = UndoStore.consumeForPackage(currentPackage) ?: return
        val ic = currentInputConnection
        if (ic == null) {
            UiHelpers.copyToClipboard(this, "Tuxthographe", snap.originalText)
            UiHelpers.showToast(this, "Original copié dans le presse-papier.")
            updateUndoVisibility()
            return
        }
        val restored = if (snap.selectionOnly) {
            var ok = false
            ic.beginBatchEdit()
            try {
                ic.finishComposingText()
                val before = ic.getTextBeforeCursor(snap.correctedText.length, 0)?.toString().orEmpty()
                if (before == snap.correctedText) {
                    ic.deleteSurroundingText(snap.correctedText.length, 0)
                    ok = ic.commitText(snap.originalText, 1)
                }
            } finally {
                ic.endBatchEdit()
            }
            ok
        } else {
            replaceText(snap.originalText, selectionOnly = false)
        }
        if (restored) {
            UiHelpers.performSuccessFeedback(this)
            tvStatus?.setTextColor(resolveThemeColor(com.google.android.material.R.attr.colorOnSurface, R.color.tux_text_primary))
            tvStatus?.text = "↩ Texte d'origine restauré"
        } else {
            UiHelpers.copyToClipboard(this, "Tuxthographe", snap.originalText)
            tvStatus?.setTextColor(resolveThemeColor(R.attr.tuxStatusWarning, R.color.tux_amber_400))
            tvStatus?.text = "Original copié (champ modifié)"
            UiHelpers.showToast(this, "Original copié (texte modifié depuis).")
        }
        justCompletedCorrection = false
        updateUndoVisibility()
    }

    private fun showImePicker() {
        try {
            val imm = getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager
            imm.showInputMethodPicker()
        } catch (_: Exception) {
        }
    }

    private fun returnToPreviousKeyboard() {
        try {
            currentInputConnection?.finishComposingText()
        } catch (_: Exception) {
        }
        val switched = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            try {
                // Ne pas utiliser switchToNextInputMethod(false) en secours : sur Samsung One UI
                // cela bascule souvent vers la dictée vocale Google au lieu du clavier habituel.
                switchToPreviousInputMethod()
            } catch (_: Exception) {
                false
            }
        } else {
            false
        }
        if (!switched) {
            showImePicker()
        }
    }

    override fun onDestroy() {
        dismissAccentPopup()
        stopBackspaceRepeat()
        cancelAutoReturn()
        cancelActiveRequest()
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        private const val BACKSPACE_INITIAL_DELAY_MS = 400L
        private const val BACKSPACE_REPEAT_MS = 65L
        private const val DOUBLE_TAP_MS = 320L
    }
}
