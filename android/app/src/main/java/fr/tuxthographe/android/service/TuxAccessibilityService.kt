package fr.tuxthographe.android.service

import android.accessibilityservice.AccessibilityService
import android.annotation.SuppressLint
import android.graphics.PixelFormat
import android.os.Bundle
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import fr.tuxthographe.android.R
import fr.tuxthographe.android.TuxApplication
import fr.tuxthographe.android.data.UndoStore
import fr.tuxthographe.android.llm.RouteOutcome
import fr.tuxthographe.android.ui.UiHelpers
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlin.math.abs

/**
 * Bulle flottante Tuxthographe (opt-in) utilisant `TYPE_ACCESSIBILITY_OVERLAY`.
 * Permet de garder Gboard intact et de corriger tout le champ texte en 1 tap sans sélection manuelle.
 */
class TuxAccessibilityService : AccessibilityService() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var windowManager: WindowManager? = null
    private var bubbleView: View? = null
    private var bubbleParams: WindowManager.LayoutParams? = null
    private var isExpanded = false
    private var isBusy = false
    private var lastFocusedPackage = ""
    private var lastFieldHasText = false

    private var ivTux: ImageView? = null
    private var pbBusy: ProgressBar? = null
    private var layoutActions: LinearLayout? = null
    private var btnUndo: TextView? = null

    override fun onServiceConnected() {
        super.onServiceConnected()
        windowManager = getSystemService(WINDOW_SERVICE) as WindowManager
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        event ?: return
        val pkg = event.packageName?.toString().orEmpty()
        if (pkg == packageName || pkg.contains("inputmethod") || pkg.contains("honeyboard")) {
            return
        }
        val type = event.eventType
        if (type == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED ||
            type == AccessibilityEvent.TYPE_VIEW_FOCUSED ||
            type == AccessibilityEvent.TYPE_VIEW_TEXT_CHANGED
        ) {
            refreshBubbleVisibility(pkg)
        }
    }

    private fun refreshBubbleVisibility(fallbackPkg: String) {
        val focused = findFocusedEditableNode()
        if (focused == null) {
            lastFieldHasText = false
            if (!isBusy) hideBubble()
            return
        }
        val text = extractNodeText(focused)
        val pkg = focused.packageName?.toString().orEmpty().ifBlank { fallbackPkg }
        lastFocusedPackage = pkg
        val alphaCount = text.count { it.isLetter() }
        lastFieldHasText = alphaCount >= 2
        if (lastFieldHasText || isBusy) {
            showBubble()
            updateUndoVisibility()
        } else if (!isExpanded) {
            hideBubble()
        }
    }

    private fun findFocusedEditableNode(): AccessibilityNodeInfo? {
        val root = rootInActiveWindow ?: return null
        val node = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: return null
        if (!node.isEditable || node.isPassword) return null
        val pkg = node.packageName?.toString().orEmpty()
        if (pkg == packageName) return null
        return node
    }

    private fun extractNodeText(node: AccessibilityNodeInfo): String {
        val raw = node.text?.toString().orEmpty()
        return raw
    }

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun showBubble() {
        if (bubbleView != null) return
        val wm = windowManager ?: return
        val view = LayoutInflater.from(this).inflate(R.layout.overlay_tux_bubble, null)
        val metrics = resources.displayMetrics
        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.END
            x = (12 * metrics.density).toInt()
            y = (metrics.heightPixels * 0.42f).toInt()
        }

        ivTux = view.findViewById(R.id.ivBubbleTux)
        pbBusy = view.findViewById(R.id.pbBubbleBusy)
        layoutActions = view.findViewById(R.id.layoutBubbleActions)
        btnUndo = view.findViewById(R.id.btnBubbleUndo)

        val btnFast = view.findViewById<TextView>(R.id.btnBubbleFast)
        val btnReform = view.findViewById<TextView>(R.id.btnBubbleReformulate)
        val btnClose = view.findViewById<TextView>(R.id.btnBubbleClose)

        btnFast.setOnClickListener { runCorrection("fast") }
        btnReform.setOnClickListener { runCorrection("reformulate") }
        btnUndo?.setOnClickListener { applyUndo() }
        btnClose.setOnClickListener {
            isExpanded = false
            layoutActions?.visibility = View.GONE
            if (!lastFieldHasText) hideBubble()
        }

        var initialX = 0
        var initialY = 0
        var touchX = 0f
        var touchY = 0f
        var moved = false
        ivTux?.setOnTouchListener { _, ev ->
            when (ev.action) {
                MotionEvent.ACTION_DOWN -> {
                    initialX = params.x
                    initialY = params.y
                    touchX = ev.rawX
                    touchY = ev.rawY
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = ev.rawX - touchX
                    val dy = ev.rawY - touchY
                    if (abs(dx) > 10 || abs(dy) > 10) {
                        moved = true
                        params.x = (initialX - dx.toInt()).coerceAtLeast(0)
                        params.y = (initialY + dy.toInt()).coerceIn(60, metrics.heightPixels - 180)
                        try {
                            wm.updateViewLayout(view, params)
                        } catch (_: Exception) {
                        }
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved && !isBusy) {
                        onBubbleTapped()
                    }
                    true
                }
                else -> false
            }
        }

        try {
            wm.addView(view, params)
            bubbleView = view
            bubbleParams = params
        } catch (_: Exception) {
        }
    }

    private fun hideBubble() {
        val view = bubbleView ?: return
        try {
            windowManager?.removeView(view)
        } catch (_: Exception) {
        }
        bubbleView = null
        bubbleParams = null
        isExpanded = false
    }

    private fun onBubbleTapped() {
        val app = application as TuxApplication
        val cfg = app.configRepo.loadConfig()
        if (cfg.bubbleDirectTapFast && !isExpanded) {
            runCorrection("fast")
            return
        }
        isExpanded = !isExpanded
        layoutActions?.visibility = if (isExpanded) View.VISIBLE else View.GONE
        updateUndoVisibility()
    }

    private fun updateUndoVisibility() {
        val hasUndo = UndoStore.peekForPackage(lastFocusedPackage) != null
        btnUndo?.visibility = if (hasUndo) View.VISIBLE else View.GONE
    }

    private fun runCorrection(modeName: String) {
        if (isBusy) return
        val node = findFocusedEditableNode()
        if (node == null) {
            UiHelpers.showToast(this, "Clique d'abord dans un champ de texte.")
            return
        }
        val original = extractNodeText(node)
        val pkg = node.packageName?.toString().orEmpty().ifBlank { lastFocusedPackage }
        lastFocusedPackage = pkg
        if (original.isBlank()) {
            UiHelpers.showToast(this, "Le champ de texte est vide.")
            return
        }

        isBusy = true
        isExpanded = false
        layoutActions?.visibility = View.GONE
        pbBusy?.visibility = View.VISIBLE

        val app = application as TuxApplication
        val appLabel = UiHelpers.resolveAppLabel(this, pkg)
        scope.launch {
            val outcome = app.llmRouter.process(
                text = original,
                modeName = modeName,
                sourcePackage = pkg,
                sourceAppLabel = appLabel,
            )
            isBusy = false
            pbBusy?.visibility = View.GONE
            when (outcome) {
                is RouteOutcome.Success -> {
                    val corrected = outcome.result.text
                    val applied = replaceFocusedNodeText(corrected)
                    if (applied) {
                        UiHelpers.showToast(
                            this@TuxAccessibilityService,
                            "✓ ${if (modeName == "reformulate") "Reformulé" else "Corrigé"} · ${outcome.result.latencyMs} ms",
                        )
                    } else {
                        UiHelpers.copyToClipboard(this@TuxAccessibilityService, "Tuxthographe", corrected)
                        UiHelpers.showToast(
                            this@TuxAccessibilityService,
                            "Champ protégé — texte corrigé copié (Coller).",
                            longDuration = true,
                        )
                    }
                    updateUndoVisibility()
                }
                is RouteOutcome.Skipped -> {
                    UiHelpers.showToast(this@TuxAccessibilityService, outcome.reason)
                }
                is RouteOutcome.Failure -> {
                    UiHelpers.showToast(this@TuxAccessibilityService, outcome.userMessage, longDuration = true)
                }
            }
        }
    }

    private fun applyUndo() {
        val snap = UndoStore.consumeForPackage(lastFocusedPackage) ?: return
        val ok = replaceFocusedNodeText(snap.originalText)
        if (ok) {
            UiHelpers.showToast(this, "↩ Texte d'origine restauré")
        } else {
            UiHelpers.copyToClipboard(this, "Tuxthographe", snap.originalText)
            UiHelpers.showToast(this, "Texte d'origine copié dans le presse-papier")
        }
        updateUndoVisibility()
    }

    private fun replaceFocusedNodeText(newText: String): Boolean {
        val freshNode = findFocusedEditableNode() ?: return false
        val args = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, newText)
        }
        val ok = freshNode.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
        if (ok) {
            val selArgs = Bundle().apply {
                putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, newText.length)
                putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, newText.length)
            }
            freshNode.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, selArgs)
        }
        return ok
    }

    override fun onInterrupt() {
        hideBubble()
    }

    override fun onDestroy() {
        hideBubble()
        scope.cancel()
        super.onDestroy()
    }
}
