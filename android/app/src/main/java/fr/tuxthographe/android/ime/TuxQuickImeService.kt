package fr.tuxthographe.android.ime

import android.inputmethodservice.InputMethodService
import android.os.Build
import android.view.ContextThemeWrapper
import android.view.LayoutInflater
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.ExtractedTextRequest
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.ProgressBar
import android.widget.TextView
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import fr.tuxthographe.android.R
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.core.ContextResolver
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
 * Mode principal #1 : Mini-barre clavier compagnon (sans lettres).
 * Fonctionne dans 100 % des applications (WhatsApp, Discord, Google Keep, Gmail…)
 * et revient automatiquement à Gboard via `switchToPreviousInputMethod()`.
 */
class TuxQuickImeService : InputMethodService() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var activeJob: Job? = null
    private var tvStatus: TextView? = null
    private var pbBusy: ProgressBar? = null
    private var tvProfileBadge: TextView? = null
    private var btnFast: Button? = null
    private var btnReform: Button? = null
    private var btnUndo: Button? = null
    private var currentPackage = ""
    private var currentAppLabel = ""
    private var selectedProfileId = "default"
    private var isBusy = false

    override fun onEvaluateFullscreenMode(): Boolean = false

    override fun onEvaluateInputViewShown(): Boolean {
        super.onEvaluateInputViewShown()
        return true
    }

    override fun onCreateInputView(): View {
        val themedContext = ContextThemeWrapper(this, R.style.Theme_Tuxthographe)
        val view = LayoutInflater.from(themedContext).inflate(R.layout.view_tux_ime_bar, null)
        val baseBottom = view.paddingBottom
        ViewCompat.setOnApplyWindowInsetsListener(view) { v, insets ->
            val nav = insets.getInsets(WindowInsetsCompat.Type.navigationBars())
            v.setPadding(v.paddingLeft, v.paddingTop, v.paddingRight, baseBottom + nav.bottom)
            insets
        }
        tvStatus = view.findViewById(R.id.tvImeStatus)
        pbBusy = view.findViewById(R.id.pbImeBusy)
        tvProfileBadge = view.findViewById(R.id.tvImeProfileBadge)
        btnFast = view.findViewById(R.id.btnImeFast)
        btnReform = view.findViewById(R.id.btnImeReformulate)
        btnUndo = view.findViewById(R.id.btnImeUndo)
        val btnBack = view.findViewById<Button>(R.id.btnImeBackKeyboard)

        tvProfileBadge?.setOnClickListener { cycleProfile() }
        btnFast?.setOnClickListener { runImeCorrection("fast") }
        btnReform?.setOnClickListener { runImeCorrection("reformulate") }
        btnUndo?.setOnClickListener { applyImeUndo() }
        btnBack.setOnClickListener { returnToPreviousKeyboard() }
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

    override fun onStartInputView(info: EditorInfo?, restarting: Boolean) {
        super.onStartInputView(info, restarting)
        currentPackage = info?.packageName.orEmpty()
        currentAppLabel = UiHelpers.resolveAppLabel(this, currentPackage)
        val app = application as TuxApplication
        val cfg = app.configRepo.loadConfig()
        val ctx = ContextResolver.buildContext(currentPackage, currentAppLabel, cfg.profiles)
        selectedProfileId = ctx.profileId
        tvProfileBadge?.text = ctx.profileLabel
        val (text, isSelection) = readTextAndSelection()
        tvStatus?.setTextColor(getColor(R.color.tux_text_primary))
        tvStatus?.text = when {
            text.isBlank() -> "Champ vide"
            isSelection -> "Sélection (${text.length} car.)"
            else -> "Champ complet (${text.length} car.)"
        }
        btnUndo?.isEnabled = UndoStore.peekForPackage(currentPackage) != null
    }

    override fun onFinishInputView(finishingInput: Boolean) {
        cancelActiveRequest()
        super.onFinishInputView(finishingInput)
    }

    private fun cancelActiveRequest() {
        activeJob?.cancel()
        activeJob = null
        if (isBusy) {
            isBusy = false
            pbBusy?.visibility = View.GONE
            btnFast?.isEnabled = true
            btnReform?.isEnabled = true
        }
    }

    private fun readTextAndSelection(): Pair<String, Boolean> {
        val ic = currentInputConnection ?: return "" to false
        val selected = ic.getSelectedText(0)?.toString().orEmpty()
        if (selected.isNotEmpty()) {
            return selected to true
        }
        val extracted = ic.getExtractedText(ExtractedTextRequest(), 0)?.text?.toString()
        if (!extracted.isNullOrEmpty()) {
            return extracted to false
        }
        val before = ic.getTextBeforeCursor(4000, 0)?.toString().orEmpty()
        val after = ic.getTextAfterCursor(4000, 0)?.toString().orEmpty()
        return (before + after) to false
    }

    private fun replaceText(newText: String, selectionOnly: Boolean) {
        val ic = currentInputConnection ?: return
        ic.beginBatchEdit()
        try {
            ic.finishComposingText()
            if (selectionOnly) {
                ic.commitText(newText, 1)
            } else {
                val extracted = ic.getExtractedText(ExtractedTextRequest(), 0)?.text?.toString()
                if (extracted != null) {
                    ic.setSelection(0, extracted.length)
                    ic.commitText(newText, 1)
                } else {
                    val beforeLen = ic.getTextBeforeCursor(4000, 0)?.length ?: 0
                    val afterLen = ic.getTextAfterCursor(4000, 0)?.length ?: 0
                    ic.deleteSurroundingText(beforeLen, afterLen)
                    ic.commitText(newText, 1)
                }
            }
        } finally {
            ic.endBatchEdit()
        }
    }

    private fun runImeCorrection(modeName: String) {
        if (isBusy) return
        val (text, isSelection) = readTextAndSelection()
        if (text.isBlank()) {
            tvStatus?.text = "Champ vide"
            return
        }
        val requestPkg = currentPackage
        val requestLabel = currentAppLabel
        isBusy = true
        pbBusy?.visibility = View.VISIBLE
        btnFast?.isEnabled = false
        btnReform?.isEnabled = false
        tvStatus?.setTextColor(getColor(R.color.tux_amber_400))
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
            btnFast?.isEnabled = true
            btnReform?.isEnabled = true
            if (currentPackage != requestPkg) {
                return@launch
            }
            when (outcome) {
                is RouteOutcome.Success -> {
                    replaceText(outcome.result.text, isSelection)
                    if (requestPkg.isNotBlank() && outcome.result.text != text) {
                        UndoStore.save(requestPkg, text, outcome.result.text, selectionOnly = isSelection)
                    }
                    UiHelpers.performSuccessFeedback(this@TuxQuickImeService)
                    tvStatus?.setTextColor(getColor(R.color.tux_emerald_400))
                    tvStatus?.text = "Corrigé · ${outcome.result.latencyMs} ms"
                    btnUndo?.isEnabled = true
                    if (cfg.imeAutoReturnToPrevious) {
                        delay(150)
                        if (currentPackage == requestPkg) {
                            returnToPreviousKeyboard()
                        }
                    }
                }
                is RouteOutcome.Skipped -> {
                    tvStatus?.setTextColor(getColor(R.color.tux_text_secondary))
                    tvStatus?.text = outcome.reason
                }
                is RouteOutcome.Failure -> {
                    UiHelpers.performErrorFeedback(this@TuxQuickImeService)
                    tvStatus?.setTextColor(getColor(R.color.tux_rose_400))
                    tvStatus?.text = outcome.userMessage.take(48)
                    UiHelpers.showToast(this@TuxQuickImeService, outcome.userMessage, longDuration = true)
                }
            }
        }
    }

    private fun applyImeUndo() {
        val snap = UndoStore.consumeForPackage(currentPackage) ?: return
        val ic = currentInputConnection ?: return
        if (snap.selectionOnly) {
            ic.beginBatchEdit()
            try {
                ic.finishComposingText()
                val before = ic.getTextBeforeCursor(snap.correctedText.length, 0)?.toString().orEmpty()
                if (before == snap.correctedText) {
                    ic.deleteSurroundingText(snap.correctedText.length, 0)
                    ic.commitText(snap.originalText, 1)
                } else {
                    UiHelpers.copyToClipboard(this, "Tuxthographe", snap.originalText)
                    UiHelpers.showToast(this, "Original copié (texte modifié depuis)")
                }
            } finally {
                ic.endBatchEdit()
            }
        } else {
            replaceText(snap.originalText, selectionOnly = false)
        }
        UiHelpers.performSuccessFeedback(this)
        tvStatus?.setTextColor(getColor(R.color.tux_text_primary))
        tvStatus?.text = "↩ Annulé"
        btnUndo?.isEnabled = false
    }

    private fun returnToPreviousKeyboard() {
        val switched = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            switchToPreviousInputMethod() || switchToNextInputMethod(false)
        } else {
            false
        }
        if (!switched) {
            val imm = getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager
            imm.showInputMethodPicker()
        }
    }

    override fun onDestroy() {
        cancelActiveRequest()
        scope.cancel()
        super.onDestroy()
    }
}
