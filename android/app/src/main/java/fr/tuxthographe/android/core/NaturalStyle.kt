package fr.tuxthographe.android.core

import org.json.JSONArray
import org.json.JSONObject

/**
 * Style naturel anti-tics IA & post-nettoyage typographique déterministe.
 * Miroir fidèle de `tuxthographe/core/natural_style.py` (décision Q2.6 : apostrophes `’` conservées).
 */
object NaturalStyle {
    private const val WORD_LEFT = "(?<![A-Za-zÀ-ÖØ-öø-ÿ])"
    private const val WORD_RIGHT = "(?![A-Za-zÀ-ÖØ-öø-ÿ])"

    private fun frPhraseRegex(phrase: String): Regex =
        Regex("$WORD_LEFT$phrase$WORD_RIGHT", RegexOption.IGNORE_CASE)

    val FRENCH_AI_CLICHES: List<Pair<String, Regex>> = listOf(
        "il convient de" to frPhraseRegex("il\\s+convient\\s+de|il\\s+convient\\s+d['’]"),
        "il est essentiel de" to frPhraseRegex("il\\s+est\\s+essentiel\\s+(?:de|d['’]|que)"),
        "il est crucial de" to frPhraseRegex("il\\s+est\\s+crucial\\s+(?:de|d['’]|que)"),
        "il est important de noter" to frPhraseRegex("il\\s+est\\s+important\\s+de\\s+noter"),
        "il va sans dire" to frPhraseRegex("il\\s+va\\s+sans\\s+dire"),
        "en somme" to frPhraseRegex("en\\s+somme"),
        "en outre" to frPhraseRegex("en\\s+outre"),
        "de surcroît" to frPhraseRegex("de\\s+surcro[îi]t"),
        "par conséquent" to frPhraseRegex("par\\s+cons[ée]quent"),
        "force est de constater" to frPhraseRegex("force\\s+est\\s+de\\s+constater"),
        "dans le paysage de" to frPhraseRegex("dans\\s+le\\s+paysage\\s+(?:de|du|des|d['’])"),
        "dans un monde où" to frPhraseRegex("dans\\s+un\\s+monde\\s+o[ùu]"),
        "rôle crucial" to frPhraseRegex("r[ôo]le\\s+crucial"),
        "incontournable" to frPhraseRegex("incontournables?"),
        "primordial" to frPhraseRegex("primordia(?:l|le|ls|les|ux)"),
        "à l'ère de" to frPhraseRegex("[àa]\\s+l['’][èe]re\\s+(?:de|du|des|d['’])"),
        "plonger dans" to frPhraseRegex("plonger\\s+dans"),
        "explorer les nuances" to frPhraseRegex("explorer\\s+les\\s+nuances"),
        "véritablement" to frPhraseRegex("v[ée]ritablement"),
        "remarquablement" to frPhraseRegex("remarquablement"),
        "s'avère être" to frPhraseRegex("s['’]av[èe]re\\s+[êe]tre"),
        "mettre en lumière" to frPhraseRegex("met(?:tre|tant|tent)?\\s+en\\s+lumi[èe]re"),
        "tapisserie" to frPhraseRegex("tapisserie"),
        "en guise de conclusion" to frPhraseRegex("en\\s+guise\\s+de\\s+conclusion"),
        "n'hésitez pas à me faire savoir" to frPhraseRegex("n['’]h[ée]sitez\\s+pas\\s+[àa]\\s+me\\s+faire\\s+savoir"),
        "je reste à votre entière disposition" to frPhraseRegex("je\\s+reste\\s+[àa]\\s+votre\\s+enti[èe]re\\s+disposition"),
    )

    val UI_COPY: Map<String, String> = mapOf(
        "natural_style_title" to "Style naturel (éviter les tournures IA)",
        "natural_style_summary" to
            "Privilégie des phrases simples, directes et humaines, et retire les tics typographiques ajoutés automatiquement quand ils n'étaient pas dans ton texte.",
        "blacklist_title" to "Applications toujours hors-ligne",
        "blacklist_summary" to
            "Dans ces applications (banque, mots de passe, santé…), rien n'est jamais envoyé sur internet.",
        "companion_ime_summary" to
            "Une petite barre d'actions qui apparaît depuis le sélecteur de clavier (sans remplacer ton clavier habituel : Gboard, Samsung…).",
    )

    private val FENCED_CODE_RE = Regex("```[\\s\\S]*?```")
    private val INLINE_CODE_RE = Regex("`[^`\\n]+`")
    private val URL_RE = Regex("https?://[^\\s<>)\\]]+")
    private val MD_HEADING_LINE_RE = Regex("^[ \\t]*#{1,6}[ \\t]+", RegexOption.MULTILINE)
    private val MD_BOLD_STAR_RE = Regex("\\*\\*([^*\\n]+?)\\*\\*")
    private val MD_BOLD_UNDER_RE = Regex("__([^\\n_]+?)__")
    private val LIST_LINE_RE = Regex("^[ \\t]*(?:[-*•]|\\d+[.)])[ \\t]+")
    private val BULLET_LINE_RE = Regex("^[ \\t]*[-*•][ \\t]+")
    private val EN_DASH_SPACED_RE = Regex("[ \\t]+–[ \\t]+")
    private val EM_DASH_PAIR_RE = Regex("[ \\t]*—[ \\t]*([^—\\n]{2,140}?)[ \\t]*—[ \\t]*")
    private val EM_DASH_LINE_START_RE = Regex("^([ \\t]*)—[ \\t]+", RegexOption.MULTILINE)
    private val EM_DASH_BEFORE_PUNCT_RE = Regex("[ \\t]*—[ \\t]*(?=[.,;:!?)\\]])")
    private val EM_DASH_AFTER_PUNCT_RE = Regex("(?<=[,;:( \\[])[ \\t]*—[ \\t]*")
    private val EM_DASH_SPACED_RE = Regex("[ \\t]+—[ \\t]+")
    private val EM_DASH_WORD_JOIN_RE = Regex("(?<=\\w)—(?=\\w)")
    private val MULTI_SPACES_RE = Regex("(?<=\\S)[ \\t]{2,}(?=\\S)")
    private val SPACE_BEFORE_COMMA_RE = Regex("[ \\t]+,")
    private val DOUBLE_COMMA_RE = Regex(",[ \\t]*,+")
    private val COMMA_BEFORE_END_PUNCT_RE = Regex(",[ \\t]*([.!?;:])")

    fun detectAiCliches(text: String?): List<String> {
        if (text.isNullOrEmpty()) return emptyList()
        return FRENCH_AI_CLICHES.mapNotNull { (label, pat) ->
            if (pat.containsMatchIn(text)) label else null
        }
    }

    private fun looksLikeValidJson(text: String): Boolean {
        val s = text.trim()
        if (s.isEmpty() || (s[0] != '{' && s[0] != '[')) return false
        return try {
            if (s[0] == '{') JSONObject(s) else JSONArray(s)
            true
        } catch (_: Exception) {
            false
        }
    }

    private fun protectSpans(text: String): Pair<String, List<Pair<String, String>>> {
        val placeholders = mutableListOf<Pair<String, String>>()
        fun stash(match: MatchResult): String {
            val token = "\u0000TUXPROT${placeholders.size}\u0000"
            placeholders.add(token to match.value)
            return token
        }
        var protected = FENCED_CODE_RE.replace(text, ::stash)
        protected = INLINE_CODE_RE.replace(protected, ::stash)
        protected = URL_RE.replace(protected, ::stash)
        return protected to placeholders
    }

    private fun restoreSpans(text: String, placeholders: List<Pair<String, String>>): String {
        var out = text
        for ((token, originalChunk) in placeholders.asReversed()) {
            out = out.replace(token, originalChunk)
        }
        return out
    }

    private fun stripWrappingQuotesIfAdded(origText: String, candidate: String): String {
        val origS = origText.trim()
        val candS = candidate.trim()
        if (candS.length < 2) return candidate
        val origStarts = origS.isNotEmpty() && origS[0] in charArrayOf('"', '«', '“')
        val origEnds = origS.isNotEmpty() && origS.last() in charArrayOf('"', '»', '”')
        if (origStarts || origEnds) return candidate

        val pairs = listOf('"' to '"', '«' to '»', '“' to '”')
        for ((left, right) in pairs) {
            if (candS.startsWith(left) && candS.endsWith(right)) {
                val inner = candS.substring(1, candS.length - 1)
                if (left == right) {
                    if (!inner.contains(left)) return inner.trim()
                } else {
                    if (!inner.contains(left) && !inner.contains(right)) return inner.trim()
                }
            }
        }
        return candidate
    }

    private fun flattenUnrequestedBullets(origText: String, candidate: String, origNoProt: String): String {
        if (origNoProt.lines().any { LIST_LINE_RE.containsMatchIn(it) }) {
            return candidate
        }
        val lines = candidate.lines()
        val bulletIndices = lines.mapIndexedNotNull { idx, ln ->
            if (BULLET_LINE_RE.containsMatchIn(ln)) idx else null
        }
        if (bulletIndices.size < 2) return candidate

        val cleanedLines = lines.map { ln ->
            if (BULLET_LINE_RE.containsMatchIn(ln)) {
                BULLET_LINE_RE.replaceFirst(ln, "").trim()
            } else {
                ln
            }
        }
        val origSingleLine = !origText.trim().contains('\n')
        if (!origSingleLine) {
            return cleanedLines.joinToString("\n")
        }
        val intro = mutableListOf<String>()
        val bullets = mutableListOf<String>()
        val outro = mutableListOf<String>()
        val firstB = bulletIndices.first()
        val lastB = bulletIndices.last()
        cleanedLines.forEachIndexed { idx, raw ->
            val s = raw.trim()
            if (s.isEmpty()) return@forEachIndexed
            when {
                idx < firstB -> intro.add(s)
                idx > lastB -> outro.add(s)
                else -> {
                    val item = s.trimEnd('.', ';', ',').trim()
                    if (item.isNotEmpty()) bullets.add(item)
                }
            }
        }
        val joined = bullets.joinToString(", ") { p ->
            if (p.length > 1 && p[0].isUpperCase() && !p.substring(0, 2).all { it.isUpperCase() }) {
                p[0].lowercase() + p.substring(1)
            } else {
                p
            }
        }
        val pieces = mutableListOf<String>()
        if (intro.isNotEmpty()) pieces.add(intro.joinToString(" ").trimEnd())
        if (joined.isNotEmpty()) {
            when {
                pieces.isNotEmpty() && pieces.last().endsWith(":") -> {
                    pieces[pieces.lastIndex] = "${pieces.last()} $joined."
                }
                pieces.isNotEmpty() -> pieces.add("$joined.")
                else -> pieces.add("${joined.replaceFirstChar { it.uppercase() }}.")
            }
        }
        if (outro.isNotEmpty()) pieces.add(outro.joinToString(" "))
        return pieces.joinToString(" ")
    }

    private fun normalizeEmDash(text: String): String {
        var out = EM_DASH_LINE_START_RE.replace(text, "$1- ")
        val snapshot = out
        out = EM_DASH_PAIR_RE.replace(snapshot) { match ->
            val inner = match.groupValues[1].trim()
            val start = match.range.first
            val end = match.range.last + 1
            val prevCh = if (start > 0) snapshot[start - 1] else '\u0000'
            val nextCh = if (end < snapshot.length) snapshot[end] else '\u0000'
            val prefix = when {
                prevCh == '\u0000' || prevCh in "\r\n,;:([" -> ""
                prevCh == ' ' || prevCh == '\t' -> ", "
                else -> ", "
            }
            val suffix = if (nextCh == '\u0000' || nextCh in "\r\n.,;:!?)]") "" else ", "
            "$prefix$inner$suffix"
        }
        out = EM_DASH_BEFORE_PUNCT_RE.replace(out, "")
        out = EM_DASH_AFTER_PUNCT_RE.replace(out, " ")
        out = EM_DASH_SPACED_RE.replace(out, ", ")
        out = EM_DASH_WORD_JOIN_RE.replace(out, " - ")
        out = out.replace("—", "-")
        return out
    }

    fun cleanLlmTypography(
        originalText: String,
        candidateText: String,
        enabled: Boolean = true,
        normalizeApostrophes: Boolean = false,
    ): String {
        if (!enabled || candidateText.isEmpty()) return candidateText
        if (looksLikeValidJson(candidateText)) return candidateText

        val (origNoProt, _) = protectSpans(originalText)
        var out = stripWrappingQuotesIfAdded(originalText, candidateText)
        val (protected, placeholders) = protectSpans(out)
        out = protected

        if (!MD_HEADING_LINE_RE.containsMatchIn(origNoProt)) {
            out = MD_HEADING_LINE_RE.replace(out, "")
        }
        if (!origNoProt.contains("**") && out.contains("**")) {
            out = MD_BOLD_STAR_RE.replace(out, "$1")
        }
        if (!origNoProt.contains("__") && out.contains("__")) {
            out = MD_BOLD_UNDER_RE.replace(out) { m ->
                val inner = m.groupValues[1]
                if (inner.contains(' ')) inner else m.value
            }
        }
        out = flattenUnrequestedBullets(originalText, out, origNoProt)
        if (!origNoProt.contains("—") && out.contains("—")) {
            out = normalizeEmDash(out)
        }
        if (!origNoProt.contains("–") && out.contains("–")) {
            out = EN_DASH_SPACED_RE.replace(out, ", ")
        }
        if (normalizeApostrophes && origNoProt.contains('\'') && !origNoProt.contains('’') && out.contains('’')) {
            out = out.replace('’', '\'')
        }
        out = SPACE_BEFORE_COMMA_RE.replace(out, ",")
        out = DOUBLE_COMMA_RE.replace(out, ",")
        out = COMMA_BEFORE_END_PUNCT_RE.replace(out, "$1")
        out = MULTI_SPACES_RE.replace(out, " ")

        return restoreSpans(out, placeholders)
    }

    fun detectAddedTypographicTics(originalText: String, outputText: String): List<String> {
        if (outputText.isEmpty()) return emptyList()
        val (origNoProt, _) = protectSpans(originalText)
        val (outNoProt, _) = protectSpans(outputText)
        val tics = mutableListOf<String>()
        if (!origNoProt.contains("—") && outNoProt.contains("—")) tics.add("em_dash")
        if (!origNoProt.contains("–") && EN_DASH_SPACED_RE.containsMatchIn(outNoProt)) tics.add("en_dash_spaced")
        if (!origNoProt.contains("**") && MD_BOLD_STAR_RE.containsMatchIn(outNoProt)) tics.add("markdown_bold")
        if (!MD_HEADING_LINE_RE.containsMatchIn(origNoProt) && MD_HEADING_LINE_RE.containsMatchIn(outNoProt)) {
            tics.add("markdown_heading")
        }
        val origHasList = origNoProt.lines().any { LIST_LINE_RE.containsMatchIn(it) }
        if (!origHasList && outNoProt.lines().count { BULLET_LINE_RE.containsMatchIn(it) } >= 2) {
            tics.add("unrequested_bullets")
        }
        return tics
    }
}
