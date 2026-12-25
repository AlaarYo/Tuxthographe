package fr.tuxthographe.android.service

import android.accessibilityservice.AccessibilityService
import android.annotation.SuppressLint
import android.graphics.PixelFormat
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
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
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import java.lang.ref.WeakReference
import kotlin.math.abs

/**
 * Mode principal #2 (édition Bulle / USB) : Bulle flottante utilisant `TYPE_ACCESSIBILITY_OVERLAY`.
 * Optimisations & sécurité :
 * - debounce 120 ms sur les événements clavier ;
 * - ignore les placeholders (`isShowingHintText`) ;
 * - scan multi-fenêtres (`windows`) en repli de `rootInActiveWindow` ;
 * - détection de domaine navigateur (barre d'URL) pour le profil contextuel ;
 * - garde anti-remplacement d'une autre app (`expectedPkg`) si l'utilisateur change de fenêtre ;
 * - nettoyage propre des runnables et coroutines (`hideBubble` / `onDestroy`) ;
 * - 1 tap = correction rapide, appui long = choix Corriger / Reformuler / Annuler.
 */
class TuxAccessibilityService : AccessibilityService() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val mainHandler = Handler(Looper.getMainLooper())
    private var activeJob: Job? = null
    private var windowManager: WindowManager? = null
    private var bubbleView: View? = null
    private var bubbleParams: WindowManager.LayoutParams? = null
    private var isExpanded = false
    private var isBusy = false
    private var lastFocusedPackage = ""
    private var pendingFallbackPkg = ""
    private var lastFieldHasText = false

    private var ivTux: ImageView? = null
    private var pbBusy: ProgressBar? = null
    private var layoutActions: LinearLayout? = null
    private var btnUndo: TextView? = null

    private var activeLongPressRunnable: Runnable? = null

    private val resetBubbleBgRunnable = Runnable {
        bubbleView?.setBackgroundResource(R.drawable.bg_bubble_pill)
    }

    private val pendingRefreshRunnable = Runnable {
        refreshBubbleVisibility(pendingFallbackPkg)
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        windowManager = getSystemService(WINDOW_SERVICE) as WindowManager
        activeInstance = WeakReference(this)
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
            pendingFallbackPkg = pkg
            mainHandler.removeCallbacks(pendingRefreshRunnable)
            val delayMs = if (type == AccessibilityEvent.TYPE_VIEW_TEXT_CHANGED) REFRESH_DEBOUNCE_MS else 0L
            if (delayMs > 0L) {
                mainHandler.postDelayed(pendingRefreshRunnable, delayMs)
            } else {
                refreshBubbleVisibility(pkg)
            }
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

    private fun forceShowFromTile(): Boolean {
        val focused = findFocusedEditableNode() ?: return false
        lastFocusedPackage = focused.packageName?.toString().orEmpty().ifBlank { lastFocusedPackage }
        lastFieldHasText = extractNodeText(focused).count { it.isLetter() } >= 1
        showBubble()
        isExpanded = true
        layoutActions?.visibility = View.VISIBLE
        updateUndoVisibility()
        UiHelpers.performSuccessFeedback(this)
        return true
    }

    private fun findFocusedEditableNode(): AccessibilityNodeInfo? {
        val rootNode = rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
        if (isUsableEditableNode(rootNode)) {
            return rootNode
        }
        val appWindows = try {
            windows
        } catch (_: Exception) {
            null
        } ?: return null
        for (win in appWindows) {
            if (win.type != AccessibilityWindowInfo.TYPE_APPLICATION) continue
            val root = try {
                win.root
            } catch (_: Exception) {
                null
            } ?: continue
            val candidate = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
            if (isUsableEditableNode(candidate)) {
                return candidate
            }
        }
        return null
    }

    private fun isUsableEditableNode(node: AccessibilityNodeInfo?): Boolean {
        node ?: return false
        if (!node.isEditable || node.isPassword) return false
        val pkg = node.packageName?.toString().orEmpty()
        return pkg != packageName
    }

    private fun extractNodeText(node: AccessibilityNodeInfo): String {
        if (node.isShowingHintText) return ""
        return node.text?.toString().orEmpty()
    }

    private fun extractBrowserUrlDomain(pkg: String): String {
        val viewIds = BROWSER_URL_BAR_IDS[pkg] ?: return ""
        val root = rootInActiveWindow ?: return ""
        for (resId in viewIds) {
            val nodes = try {
                root.findAccessibilityNodeInfosByViewId(resId)
            } catch (_: Exception) {
                null
            } ?: continue
            for (n in nodes) {
                val raw = n.text?.toString()?.trim().orEmpty()
                if (raw.isNotEmpty() && raw.contains('.')) {
                    return raw.substringAfter("://").substringBefore('/').substringBefore('?').lowercase()
                }
            }
        }
        return ""
    }

    private fun cancelLongPress() {
        activeLongPressRunnable?.let { mainHandler.removeCallbacks(it) }
        activeLongPressRunnable = null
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
            if (isBusy) {
                activeJob?.cancel()
                activeJob = null
                isBusy = false
                pbBusy?.visibility = View.GONE
            }
            isExpanded = false
            layoutActions?.visibility = View.GONE
            if (!lastFieldHasText) hideBubble()
        }

        var initialX = 0
        var initialY = 0
        var touchX = 0f
        var touchY = 0f
        var moved = false
        var longPressTriggered = false
        val longPressTimeoutMs = ViewConfiguration.getLongPressTimeout().toLong().coerceIn(380L, 600L)
        val longPressRunnable = Runnable {
            if (!moved && !isBusy && bubbleView != null) {
                longPressTriggered = true
                isExpanded = true
                layoutActions?.visibility = View.VISIBLE
                updateUndoVisibility()
                UiHelpers.performSuccessFeedback(this@TuxAccessibilityService)
            }
        }
        activeLongPressRunnable = longPressRunnable

        ivTux?.setOnTouchListener { _, ev ->
            when (ev.action) {
                MotionEvent.ACTION_DOWN -> {
                    initialX = params.x
                    initialY = params.y
                    touchX = ev.rawX
                    touchY = ev.rawY
                    moved = false
                    longPressTriggered = false
                    mainHandler.removeCallbacks(longPressRunnable)
                    mainHandler.postDelayed(longPressRunnable, longPressTimeoutMs)
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = ev.rawX - touchX
                    val dy = ev.rawY - touchY
                    if (abs(dx) > 10 || abs(dy) > 10) {
                        moved = true
                        mainHandler.removeCallbacks(longPressRunnable)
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
                    mainHandler.removeCallbacks(longPressRunnable)
                    if (!moved && !longPressTriggered && !isBusy) {
                        onBubbleTapped()
                    }
                    true
                }
                MotionEvent.ACTION_CANCEL -> {
                    mainHandler.removeCallbacks(longPressRunnable)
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
            cancelLongPress()
        }
    }

    private fun hideBubble() {
        cancelLongPress()
        mainHandler.removeCallbacks(resetBubbleBgRunnable)
        val view = bubbleView ?: return
        try {
            windowManager?.removeView(view)
        } catch (_: Exception) {
        }
        bubbleView = null
        bubbleParams = null
        ivTux = null
        pbBusy = null
        layoutActions = null
        btnUndo = null
        isExpanded = false
    }

    private fun pulseSuccessVisual() {
        val view = bubbleView ?: return
        mainHandler.removeCallbacks(resetBubbleBgRunnable)
        view.setBackgroundResource(R.drawable.bg_bubble_pill_success)
        view.animate()
            .scaleX(1.08f)
            .scaleY(1.08f)
            .setDuration(120L)
            .withEndAction {
                view.animate().scaleX(1f).scaleY(1f).setDuration(140L).start()
            }
            .start()
        mainHandler.postDelayed(resetBubbleBgRunnable, 900L)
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
            UiHelpers.performErrorFeedback(this)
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

        val browserDomain = extractBrowserUrlDomain(pkg)
        isBusy = true
        isExpanded = false
        layoutActions?.visibility = View.GONE
        pbBusy?.visibility = View.VISIBLE

        val app = application as TuxApplication
        val appLabel = UiHelpers.resolveAppLabel(this, pkg)
        activeJob = scope.launch {
            val outcome = app.llmRouter.process(
                text = original,
                modeName = modeName,
                sourcePackage = pkg,
                sourceAppLabel = appLabel,
                extraContextHint = browserDomain,
            )
            isBusy = false
            pbBusy?.visibility = View.GONE
            when (outcome) {
                is RouteOutcome.Success -> {
                    val corrected = outcome.result.text
                    val applied = replaceFocusedNodeText(corrected, expectedPkg = pkg)
                    UiHelpers.performSuccessFeedback(this@TuxAccessibilityService)
                    pulseSuccessVisual()
                    if (applied) {
                        val suffix = if (browserDomain.isNotEmpty()) " · ${outcome.context.profileLabel}" else ""
                        UiHelpers.showToast(
                            this@TuxAccessibilityService,
                            "✓ ${if (modeName == "reformulate") "Reformulé" else "Corrigé"} · ${outcome.result.latencyMs} ms$suffix",
                        )
                    } else {
                        UiHelpers.copyToClipboard(this@TuxAccessibilityService, "Tuxthographe", corrected)
                        UiHelpers.showToast(
                            this@TuxAccessibilityService,
                            "App changée ou champ protégé — texte corrigé copié.",
                            longDuration = true,
                        )
                    }
                    updateUndoVisibility()
                }
                is RouteOutcome.Skipped -> {
                    UiHelpers.showToast(this@TuxAccessibilityService, outcome.reason)
                }
                is RouteOutcome.Failure -> {
                    UiHelpers.performErrorFeedback(this@TuxAccessibilityService)
                    UiHelpers.showToast(this@TuxAccessibilityService, outcome.userMessage, longDuration = true)
                }
            }
        }
    }

    private fun applyUndo() {
        val targetPkg = lastFocusedPackage
        val snap = UndoStore.consumeForPackage(targetPkg) ?: return
        val ok = replaceFocusedNodeText(snap.originalText, expectedPkg = targetPkg)
        UiHelpers.performSuccessFeedback(this)
        if (ok) {
            UiHelpers.showToast(this, "↩ Texte d'origine restauré")
        } else {
            UiHelpers.copyToClipboard(this, "Tuxthographe", snap.originalText)
            UiHelpers.showToast(this, "Texte d'origine copié dans le presse-papier")
        }
        updateUndoVisibility()
    }

    private fun replaceFocusedNodeText(newText: String, expectedPkg: String): Boolean {
        val freshNode = findFocusedEditableNode() ?: return false
        val currentPkg = freshNode.packageName?.toString().orEmpty()
        if (expectedPkg.isNotBlank() && currentPkg.isNotBlank() && currentPkg != expectedPkg) {
            return false
        }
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
        mainHandler.removeCallbacks(pendingRefreshRunnable)
        cancelLongPress()
        activeJob?.cancel()
        activeJob = null
        if (activeInstance?.get() === this) {
            activeInstance = null
        }
        hideBubble()
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        private const val REFRESH_DEBOUNCE_MS = 120L

        @Volatile
        private var activeInstance: WeakReference<TuxAccessibilityService>? = null

        private val BROWSER_URL_BAR_IDS: Map<String, List<String>> = mapOf(
            "com.android.chrome" to listOf("com.android.chrome:id/url_bar"),
            "com.chrome.beta" to listOf("com.chrome.beta:id/url_bar"),
            "com.brave.browser" to listOf("com.brave.browser:id/url_bar"),
            "com.microsoft.emmx" to listOf("com.microsoft.emmx:id/url_bar"),
            "com.vivaldi.browser" to listOf("com.vivaldi.browser:id/url_bar"),
            "com.opera.browser" to listOf("com.opera.browser:id/url_field"),
            "org.mozilla.firefox" to listOf("org.mozilla.firefox:id/mozac_browser_toolbar_url_view"),
            "org.mozilla.fenix" to listOf("org.mozilla.fenix:id/mozac_browser_toolbar_url_view"),
        )

        /**
         * Déclenchement « secours » depuis la tuile des paramètres rapides (façon Bitwarden).
         */
        fun requestForceShowFromTile(): Boolean {
            val service = activeInstance?.get() ?: return false
            return service.forceShowFromTile()
        }
    }
}
