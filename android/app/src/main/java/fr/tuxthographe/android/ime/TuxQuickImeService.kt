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
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Bonus optionnel (désactivé par défaut) : mini-clavier compagnon sans lettres.
 * Permet de corriger/reformuler puis de revenir automatiquement à Gboard via `switchToPreviousInputMethod()`.
 */
class TuxQuickImeService : InputMethodService() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var tvStatus: TextView? = null
    private var tvProfileBadge: TextView? = null
    private var btnFast: Button? = null
    private var btnReform: Button? = null
    private var btnUndo: Button? = null
    private var currentPackage = ""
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
        val app = application as TuxApplication
        val cfg = app.configRepo.loadConfig()
        val ctx = ContextResolver.buildContext(currentPackage, "", cfg.profiles)
        selectedProfileId = ctx.profileId
        tvProfileBadge?.text = ctx.profileLabel
        val (text, isSelection) = readTextAndSelection()
        tvStatus?.text = when {
            text.isBlank() -> "Champ vide"
            isSelection -> "Sélection (${text.length} car.)"
            else -> "Champ complet (${text.length} car.)"
        }
        btnUndo?.isEnabled = UndoStore.peekForPackage(currentPackage) != null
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
        isBusy = true
        btnFast?.isEnabled = false
        btnReform?.isEnabled = false
        tvStatus?.text = if (modeName == "reformulate") "Reformulation…" else "Correction…"

        val app = application as TuxApplication
        val cfg = app.configRepo.loadConfig()
        scope.launch {
            val outcome = app.llmRouter.process(
                text = text,
                modeName = modeName,
                sourcePackage = currentPackage,
                overrideProfileId = selectedProfileId,
            )
            isBusy = false
            btnFast?.isEnabled = true
            btnReform?.isEnabled = true
            when (outcome) {
                is RouteOutcome.Success -> {
                    replaceText(outcome.result.text, isSelection)
                    tvStatus?.text = "✓ ${outcome.result.latencyMs} ms"
                    btnUndo?.isEnabled = true
                    if (cfg.imeAutoReturnToPrevious) {
                        delay(150)
                        returnToPreviousKeyboard()
                    }
                }
                is RouteOutcome.Skipped -> {
                    tvStatus?.text = outcome.reason
                }
                is RouteOutcome.Failure -> {
                    tvStatus?.text = outcome.userMessage.take(48)
                    UiHelpers.showToast(this@TuxQuickImeService, outcome.userMessage, longDuration = true)
                }
            }
        }
    }

    private fun applyImeUndo() {
        val snap = UndoStore.consumeForPackage(currentPackage) ?: return
        replaceText(snap.originalText, selectionOnly = false)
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
        scope.cancel()
        super.onDestroy()
    }
}
