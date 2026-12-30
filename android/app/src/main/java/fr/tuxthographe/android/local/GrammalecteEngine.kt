package fr.tuxthographe.android.local

import com.dokar.quickjs.QuickJs
import com.dokar.quickjs.binding.FunctionBinding
import fr.tuxthographe.android.core.CorrectionResult
import fr.tuxthographe.android.core.LlmCommon
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.runBlocking
import java.io.Closeable
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.Executors
import java.util.zip.ZipInputStream

/**
 * Interface testable pour le moteur classique hors-ligne sans IA (Grammalecte FR).
 */
interface GrammalecteRunner : Closeable {
    fun isInstalled(): Boolean
    fun correct(
        text: String,
        modeName: String = "fast",
        personalDictionary: List<String> = emptyList(),
    ): CorrectionResult
    fun unload() {}
    fun getMemoryUsageBytes(): Long = 0L
}

/**
 * Palier 0 hors-ligne sans IA : Grammalecte FR 2.3.0 exécuté dans QuickJS (0 permission réseau).
 * Marquage explicite `engineKind = "classic_no_ai"` pour afficher clairement qu'il n'y a pas d'IA
 * et aucune reformulation possible.
 */
class GrammalecteEngine(
    private val modelsDirProvider: () -> File,
) : GrammalecteRunner {

    private val lock = Any()
    private val executor = Executors.newSingleThreadExecutor { r ->
        Thread(r, "TuxGrammalecteJs").apply { isDaemon = true }
    }
    private val dispatcher = executor.asCoroutineDispatcher()
    private var quickJs: QuickJs? = null
    private var loadedFromDir: String = ""

    override fun isInstalled(): Boolean = isInstalledIn(modelsDirProvider())

    override fun getMemoryUsageBytes(): Long {
        synchronized(lock) {
            val qjs = quickJs ?: return 0L
            return try {
                qjs.memoryUsage.memoryUsedSize
            } catch (_: Throwable) {
                0L
            }
        }
    }

    override fun correct(
        text: String,
        modeName: String,
        personalDictionary: List<String>,
    ): CorrectionResult {
        val startMs = System.currentTimeMillis()
        val modelsDir = modelsDirProvider()
        val baseDir = File(modelsDir, GRAMMALECTE_SUBDIR)
        if (!isInstalledIn(modelsDir)) {
            throw IllegalStateException("Grammalecte n'est pas encore installé.")
        }

        val corrected = runBlocking(dispatcher) {
            val qjs = ensureLoadedOnDispatcher(baseDir)
            correctWithQuickJs(qjs, text, personalDictionary)
        }
        val finalNote = if (modeName == "reformulate") NOTE_REFORMULATE else NOTE_FAST
        return CorrectionResult(
            text = LlmCommon.preserveSurroundingWhitespace(text, corrected),
            model = MODEL_ID,
            latencyMs = (System.currentTimeMillis() - startMs).coerceAtLeast(1L),
            inputTokens = 0,
            outputTokens = 0,
            fallbackNote = finalNote,
            provider = LlmCommon.PROVIDER_LOCAL_GRAMMALECTE,
            rawOutput = corrected,
            engineKind = LocalModelCatalog.ENGINE_CLASSIC_NO_AI,
        )
    }

    private suspend fun ensureLoadedOnDispatcher(grammalecteDir: File): QuickJs {
        val canonical = grammalecteDir.canonicalPath
        val existing = quickJs
        if (existing != null && !existing.isClosed && loadedFromDir == canonical) {
            return existing
        }
        closeUnlocked()
        val instance = QuickJs.create(dispatcher)
        instance.memoryLimit = MEMORY_LIMIT_BYTES
        instance.maxStackSize = MAX_STACK_BYTES

        instance.defineBinding(
            "__tuxReadFile",
            FunctionBinding<String> { args ->
                val rawPath = args.firstOrNull()?.toString().orEmpty()
                readSafeAsset(grammalecteDir, rawPath)
            },
        )

        // Shims minimaux pour environnement sans navigateur/worker
        instance.evaluate<Any?>(BOOTSTRAP_SHIM, "tux_shim.js")

        for (scriptRel in REQUIRED_SCRIPTS) {
            val f = File(grammalecteDir, scriptRel)
            if (!f.exists()) {
                throw IllegalStateException("Fichier Grammalecte manquant : $scriptRel")
            }
            val src = f.readText(Charsets.UTF_8)
            instance.evaluate<Any?>(src, scriptRel)
        }

        // Initialise les dictionnaires & règles (même séquence que gce_worker.js)
        instance.evaluate<Any?>(INIT_AND_HELPER_JS, "tux_init.js")
        quickJs = instance
        loadedFromDir = canonical
        return instance
    }

    private fun readSafeAsset(rootDir: File, requestedPath: String): String {
        val clean = requestedPath
            .replace('\\', '/')
            .trimStart('/')
            .removePrefix("./")
        val target = File(rootDir, clean).canonicalFile
        val rootCanonical = rootDir.canonicalFile
        if (!target.path.startsWith(rootCanonical.path + File.separator) && target != rootCanonical) {
            throw SecurityException("Accès fichier Grammalecte refusé : $requestedPath")
        }
        return if (target.exists() && target.isFile) target.readText(Charsets.UTF_8) else ""
    }

    private suspend fun correctWithQuickJs(
        qjs: QuickJs,
        originalText: String,
        personalDictionary: List<String>,
    ): String {
        val protected = mutableListOf<String>()
        val safeDictWords = personalDictionary
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .sortedByDescending { it.length }

        var working = originalText
        // 1. Protège code, URLs, mentions, hashtags
        working = PROTECTED_SPAN_RE.replace(working) { match ->
            val token = "__TUXP${protected.size}__"
            protected.add(match.value)
            token
        }
        // 2. Protège le dictionnaire personnel (y compris multi-mots)
        for (word in safeDictWords) {
            val pat = Regex("(?<![\\p{L}\\p{N}_])${Regex.escape(word)}(?![\\p{L}\\p{N}_])", RegexOption.IGNORE_CASE)
            working = pat.replace(working) { match ->
                val token = "__TUXP${protected.size}__"
                protected.add(match.value)
                token
            }
        }

        // 3. Corrige ligne par ligne en conservant les fins de ligne exactes
        val parts = LINE_SPLIT_RE.split(working)
        val linesOut = StringBuilder()
        var cursor = 0
        for (part in parts) {
            val start = cursor
            cursor += part.length
            // Si part est un séparateur ou vide, ne pas toucher
            if (part.isEmpty() || part.all { it == '\n' || it == '\r' }) {
                linesOut.append(part)
                continue
            }
            @Suppress("UNUSED_VARIABLE")
            val _s = start
            val dictJson = safeDictWords.joinToString(",") { jsonEscape(it.lowercase()) }
            val abbrJson = SAFE_ABBREVIATIONS.joinToString(",") { jsonEscape(it) }
            val jsCall = "__tuxCorrectLine(${jsonEscape(part)}, [$dictJson], [$abbrJson])"
            val fixed = try {
                qjs.evaluate<String>(jsCall, "tux_check.js")
            } catch (ce: kotlinx.coroutines.CancellationException) {
                throw ce
            } catch (_: Exception) {
                part
            }
            linesOut.append(fixed)
        }

        // 4. Restaure les spans protégés
        var restored = linesOut.toString()
        for (i in protected.indices.reversed()) {
            restored = restored.replace("__TUXP${i}__", protected[i])
        }
        return restored
    }

    override fun unload() {
        try {
            runBlocking(dispatcher) {
                closeUnlocked()
            }
        } catch (_: Throwable) {
        }
    }

    override fun close() {
        try {
            runBlocking(dispatcher) {
                closeUnlocked()
            }
        } catch (_: Throwable) {
        }
        try {
            dispatcher.close()
        } catch (_: Throwable) {
        }
        try {
            executor.shutdownNow()
        } catch (_: Throwable) {
        }
    }

    private fun closeUnlocked() {
        try {
            quickJs?.close()
        } catch (_: Throwable) {
        }
        quickJs = null
        loadedFromDir = ""
    }

    companion object {
        const val MODEL_ID = "grammalecte-fr-2.3"
        const val GRAMMALECTE_SUBDIR = "grammalecte_js"
        private const val READY_MARKER = ".ready"
        private const val MEMORY_LIMIT_BYTES = 192L * 1024L * 1024L
        private const val MAX_STACK_BYTES = 4L * 1024L * 1024L

        const val NOTE_FAST =
            "Correction classique sans IA (Grammalecte — orthographe et grammaire uniquement)"
        const val NOTE_REFORMULATE =
            "Correction classique sans IA (Grammalecte — moins avancé, pas de reformulation possible)"

        val REQUIRED_SCRIPTS: List<String> = listOf(
            "grammalecte/graphspell/helpers.js",
            "grammalecte/graphspell/str_transform.js",
            "grammalecte/graphspell/char_player.js",
            "grammalecte/graphspell/lexgraph_fr.js",
            "grammalecte/graphspell/ibdawg.js",
            "grammalecte/graphspell/spellchecker.js",
            "grammalecte/text.js",
            "grammalecte/graphspell/tokenizer.js",
            "grammalecte/fr/conj.js",
            "grammalecte/fr/mfsp.js",
            "grammalecte/fr/phonet.js",
            "grammalecte/fr/cregex.js",
            "grammalecte/fr/gc_options.js",
            "grammalecte/fr/gc_functions.js",
            "grammalecte/fr/gc_rules.js",
            "grammalecte/fr/gc_rules_graph.js",
            "grammalecte/fr/gc_engine.js",
        )

        val REQUIRED_DATA_FILES: List<String> = listOf(
            "grammalecte/fr/conj_data.json",
            "grammalecte/fr/phonet_data.json",
            "grammalecte/fr/mfsp_data.json",
            "grammalecte/graphspell/_dictionaries/fr-allvars.json",
        )

        private val REQUIRED_ENTRIES: Set<String> = (REQUIRED_SCRIPTS + REQUIRED_DATA_FILES).toSet()

        private val PROTECTED_SPAN_RE = Regex(
            "```[\\s\\S]*?```|`[^`\\r\\n]+`|https?://\\S+|www\\.\\S+|@[A-Za-z0-9_.\\-]+|#[A-Za-z0-9_àâäéèêëïîôöùûüçÀÂÄÉÈÊËÏÎÔÖÙÛÜÇ\\-]+",
            RegexOption.IGNORE_CASE,
        )
        private val LINE_SPLIT_RE = Regex("(?<=\\r\\n|\\n|\\r)|(?=\\r\\n|\\n|\\r)")
        private val SAFE_ABBREVIATIONS = setOf(
            "svp", "stp", "tkt", "mdr", "jsp", "bcp", "rdv", "msg",
            "bjr", "bsr", "dsl", "btw", "asap", "fyi", "pc", "ok",
            "url", "api", "pdf", "jpg", "png", "gif", "zip",
        )

        fun isInstalledIn(modelsDir: File): Boolean {
            val dir = File(modelsDir, GRAMMALECTE_SUBDIR)
            if (!dir.exists() || !File(dir, READY_MARKER).exists()) return false
            return File(dir, "grammalecte/fr/gc_engine.js").exists() &&
                File(dir, "grammalecte/graphspell/_dictionaries/fr-allvars.json").exists()
        }

        /**
         * Extrait uniquement les 17 scripts JS + 4 JSON nécessaires depuis `grammalecte_fr-2.3.0.xpi`.
         * Protection stricte anti Zip Slip (`canonicalPath`).
         */
        fun extractGrammalecteArchive(xpiFile: File, targetModelsDir: File): File {
            val destRoot = File(targetModelsDir, GRAMMALECTE_SUBDIR)
            if (destRoot.exists()) destRoot.deleteRecursively()
            destRoot.mkdirs()
            val canonicalRoot = destRoot.canonicalFile

            val extracted = mutableSetOf<String>()
            ZipInputStream(xpiFile.inputStream().buffered()).use { zis ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val entry = zis.nextEntry ?: break
                    val rawName = entry.name.replace('\\', '/').trimStart('/')
                    if (rawName.contains("..")) {
                        throw SecurityException("Entrée XPI dangereuse refusée : ${entry.name}")
                    }
                    if (!entry.isDirectory && rawName in REQUIRED_ENTRIES) {
                        val destFile = File(destRoot, rawName).canonicalFile
                        if (!destFile.path.startsWith(canonicalRoot.path + File.separator)) {
                            throw SecurityException("Extraction XPI hors dossier cible refusée : ${entry.name}")
                        }
                        destFile.parentFile?.mkdirs()
                        FileOutputStream(destFile).use { out ->
                            while (true) {
                                val read = zis.read(buf)
                                if (read <= 0) break
                                out.write(buf, 0, read)
                            }
                        }
                        extracted.add(rawName)
                    }
                    zis.closeEntry()
                }
            }

            val missing = REQUIRED_ENTRIES - extracted
            if (missing.isNotEmpty()) {
                destRoot.deleteRecursively()
                throw IllegalStateException("Archive Grammalecte incomplète (${missing.size} fichier(s) manquant(s)).")
            }
            File(destRoot, READY_MARKER).writeText(MODEL_ID, Charsets.UTF_8)
            return destRoot
        }

        private fun jsonEscape(value: String): String = buildString(value.length + 2) {
            append('"')
            for (ch in value) {
                when (ch) {
                    '\\' -> append("\\\\")
                    '"' -> append("\\\"")
                    '\n' -> append("\\n")
                    '\r' -> append("\\r")
                    '\t' -> append("\\t")
                    else -> if (ch.code < 0x20) append("\\u%04x".format(ch.code)) else append(ch)
                }
            }
            append('"')
        }

        private const val BOOTSTRAP_SHIM = """
var globalThis = this;
if (typeof console === "undefined") {
    var console = {
        log: function() {},
        warn: function() {},
        error: function() {},
        info: function() {},
        time: function() {},
        timeEnd: function() {}
    };
}
if (typeof self === "undefined") {
    var self = globalThis;
}
"""

        private const val INIT_AND_HELPER_JS = """
helpers.loadFile = function(spf) {
    return __tuxReadFile(String(spf));
};
conj.init(helpers.loadFile("grammalecte/fr/conj_data.json"));
phonet.init(helpers.loadFile("grammalecte/fr/phonet_data.json"));
mfsp.init(helpers.loadFile("grammalecte/fr/mfsp_data.json"));
gc_engine.load("JavaScript", "aHSL", "grammalecte/graphspell/_dictionaries");
var __tuxSpell = gc_engine.getSpellChecker();

function __tuxFlatten(iterableOrArr) {
    var out = [];
    if (!iterableOrArr) return out;
    var arr = Array.isArray(iterableOrArr) ? iterableOrArr : Array.from(iterableOrArr);
    for (var i = 0; i < arr.length; i++) {
        var item = arr[i];
        if (Array.isArray(item)) {
            var sub = __tuxFlatten(item);
            for (var j = 0; j < sub.length; j++) out.push(sub[j]);
        } else if (typeof item === "string" && item.length > 0) {
            out.push(item);
        } else if (item && typeof item[Symbol.iterator] === "function" && typeof item !== "string") {
            var subIt = __tuxFlatten(item);
            for (var k = 0; k < subIt.length; k++) out.push(subIt[k]);
        }
    }
    return out;
}

function __tuxIsSentenceStart(text, idx) {
    var i = idx - 1;
    while (i >= 0 && (text[i] === " " || text[i] === "\t")) i--;
    if (i < 0) return true;
    var ch = text[i];
    return ch === "." || ch === "!" || ch === "?" || ch === "\n" || ch === "\r" || ch === ":" || ch === "«";
}

function __tuxHasVowel(s) {
    return /[aeiouyàâäéèêëïîôöùûü]/i.test(s);
}

function __tuxPickSuggestion(origWord, rawSuggs, atSentenceStart) {
    var flat = __tuxFlatten(rawSuggs);
    if (flat.length === 0) return null;
    var origLower = origWord.toLowerCase();
    var origIsCap = origWord.length > 0 && origWord[0] === origWord[0].toUpperCase() && origWord[0] !== origWord[0].toLowerCase();
    if (!origIsCap && !atSentenceStart) {
        // Préfère une suggestion minuscule (évite "reunion" -> "Réunion")
        for (var i = 0; i < flat.length; i++) {
            var cand = flat[i];
            if (cand.length > 0 && cand[0] === cand[0].toLowerCase()) {
                return cand;
            }
        }
    }
    var best = flat[0];
    if (origIsCap && best.length > 0 && best[0] === best[0].toLowerCase()) {
        best = best[0].toUpperCase() + best.slice(1);
    }
    return best;
}

function __tuxApplyEdits(text, edits) {
    if (!edits || edits.length === 0) return text;
    edits.sort(function(a, b) { return b.start - a.start; });
    var result = text;
    var lastStart = result.length + 1;
    for (var i = 0; i < edits.length; i++) {
        var e = edits[i];
        if (e.start < 0 || e.end > result.length || e.end < e.start) continue;
        if (e.end > lastStart) continue;
        result = result.slice(0, e.start) + e.repl + result.slice(e.end);
        lastStart = e.start;
    }
    return result;
}

function __tuxCorrectLine(line, dictWords, safeAbbrs) {
    if (!line || line.trim().length < 2) return line;
    var s = line.replace(/\u00ad/g, "");
    var dictSet = {};
    for (var d = 0; d < dictWords.length; d++) dictSet[dictWords[d]] = true;
    var abbrSet = {};
    for (var a = 0; a < safeAbbrs.length; a++) abbrSet[safeAbbrs[a]] = true;

    // Passe 1 : fautes grammaticales
    try {
        var rawGErrs = gc_engine.parse(s, "FR", false, null, false) || [];
        var gErrs = Array.isArray(rawGErrs) ? rawGErrs : Array.from(rawGErrs);
        var gEdits = [];
        for (var i = 0; i < gErrs.length; i++) {
            var err = gErrs[i];
            var rawS = err.aSuggestions || [];
            var suggs = Array.isArray(rawS) ? rawS : Array.from(rawS);
            if (suggs.length === 0) continue;
            var nStart = err.nStart;
            var nEnd = err.nEnd;
            if (typeof nStart !== "number" || typeof nEnd !== "number" || nStart < 0 || nEnd > s.length || nEnd < nStart) continue;
            var span = s.slice(nStart, nEnd);
            if (span.indexOf("__TUXP") !== -1) continue;
            if (dictSet[span.toLowerCase()]) continue;
            gEdits.push({ start: nStart, end: nEnd, repl: String(suggs[0]) });
        }
        s = __tuxApplyEdits(s, gEdits);
    } catch (e) {}

    // Passe 2 : fautes d'orthographe restantes
    try {
        var rawSpErrs = __tuxSpell.parseParagraph(s) || [];
        var spErrs = Array.isArray(rawSpErrs) ? rawSpErrs : Array.from(rawSpErrs);
        var sEdits = [];
        for (var j = 0; j < spErrs.length; j++) {
            var sp = spErrs[j];
            var word = String(sp.sValue || "");
            if (word.length < 2) continue;
            if (word.indexOf("__TUXP") !== -1 || word.indexOf("TUXP") !== -1) continue;
            var wLow = word.toLowerCase();
            if (dictSet[wLow] || abbrSet[wLow]) continue;
            if (word.length <= 4 && !__tuxHasVowel(word)) continue;
            if (typeof sp.nStart !== "number" || typeof sp.nEnd !== "number" || sp.nStart < 0 || sp.nEnd > s.length || sp.nEnd < sp.nStart) continue;
            var rawSuggs = __tuxSpell.suggest(word);
            var pick = __tuxPickSuggestion(word, rawSuggs, __tuxIsSentenceStart(s, sp.nStart));
            if (pick && pick !== word) {
                sEdits.push({ start: sp.nStart, end: sp.nEnd, repl: pick });
            }
        }
        s = __tuxApplyEdits(s, sEdits);
    } catch (e) {}

    return s;
}
"""
    }
}
