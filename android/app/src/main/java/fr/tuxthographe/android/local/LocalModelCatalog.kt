package fr.tuxthographe.android.local

import android.content.Context
import org.json.JSONObject

/**
 * Catalogue des modèles hors-ligne Android (Grammalecte JS + modèles LiteRT-LM `.litertlm`).
 * Aligné sur `models_manifest.json` (clé `android_models`) et `assets/android_models_manifest.json`.
 */
data class LocalModelEntry(
    val id: String,
    val tier: String,
    val name: String,
    val description: String,
    val engineKind: String,
    val format: String,
    val url: String,
    val filename: String,
    val sizeBytes: Long,
    val sha256: String,
    val minRamMb: Int,
    val requiresArm64: Boolean,
    val supportsNoThink: Boolean = false,
    val license: String = "",
    val recommended: Boolean = false,
    val advancedOnly: Boolean = false,
) {
    val isClassicNoAi: Boolean get() = engineKind == LocalModelCatalog.ENGINE_CLASSIC_NO_AI
    val isLocalLlm: Boolean get() = engineKind == LocalModelCatalog.ENGINE_LOCAL_LLM
}

object LocalModelCatalog {
    const val ASSET_FILENAME = "android_models_manifest.json"
    const val ENGINE_CLASSIC_NO_AI = "classic_no_ai"
    const val ENGINE_LOCAL_LLM = "local_llm"
    const val FORMAT_GRAMMALECTE_XPI = "grammalecte_xpi"
    const val FORMAT_LITERTLM = "litertlm"

    fun parseManifestJson(rawJson: String): List<LocalModelEntry> {
        val root = JSONObject(rawJson)
        val arr = root.optJSONArray("android_models") ?: return emptyList()
        return buildList {
            for (i in 0 until arr.length()) {
                val obj = arr.optJSONObject(i) ?: continue
                val id = obj.optString("id", "").trim()
                val url = obj.optString("url", "").trim()
                val filename = obj.optString("filename", "").trim()
                if (id.isEmpty() || url.isEmpty() || filename.isEmpty()) continue
                add(
                    LocalModelEntry(
                        id = id,
                        tier = obj.optString("tier", HardwareProbe.TIER_CLASSIQUE).trim().lowercase(),
                        name = obj.optString("name", id).trim(),
                        description = obj.optString("description", "").trim(),
                        engineKind = obj.optString("engine_kind", ENGINE_LOCAL_LLM).trim(),
                        format = obj.optString("format", FORMAT_LITERTLM).trim(),
                        url = url,
                        filename = filename,
                        sizeBytes = obj.optLong("size_bytes", 0L).coerceAtLeast(0L),
                        sha256 = obj.optString("sha256", "").trim().lowercase(),
                        minRamMb = obj.optInt("min_ram_mb", 512).coerceAtLeast(0),
                        requiresArm64 = obj.optBoolean("requires_arm64", false),
                        supportsNoThink = obj.optBoolean("supports_no_think", false),
                        license = obj.optString("license", "").trim(),
                        recommended = obj.optBoolean("recommended", false),
                        advancedOnly = obj.optBoolean("advanced_only", false),
                    )
                )
            }
        }
    }

    fun loadFromAssets(context: Context): List<LocalModelEntry> {
        return try {
            val raw = context.assets.open(ASSET_FILENAME).bufferedReader(Charsets.UTF_8).use { it.readText() }
            parseManifestJson(raw).ifEmpty { defaultEntries() }
        } catch (_: Exception) {
            defaultEntries()
        }
    }

    fun defaultEntries(): List<LocalModelEntry> = listOf(
        LocalModelEntry(
            id = "grammalecte-js-2.3",
            tier = HardwareProbe.TIER_CLASSIQUE,
            name = "Grammalecte FR 2.3 (sans IA)",
            description = "Correcteur orthographique et grammatical français classique, 100 % hors-ligne et très léger (~7 Mo). Sans IA : moins avancé et ne reformule pas.",
            engineKind = ENGINE_CLASSIC_NO_AI,
            format = FORMAT_GRAMMALECTE_XPI,
            url = "https://addons.mozilla.org/firefox/downloads/file/4643560/grammalecte_fr-2.3.0.xpi",
            filename = "grammalecte_fr-2.3.0.xpi",
            sizeBytes = 7_231_947L,
            sha256 = "443030004dbf62ecd5fc42f7b96872b96c9e3765f1cba4704a2a4170bb945256",
            minRamMb = 512,
            requiresArm64 = false,
            supportsNoThink = false,
            license = "GPL-3.0",
            recommended = true,
            advancedOnly = false,
        ),
        LocalModelEntry(
            id = "qwen3-1.7b-litertlm",
            tier = HardwareProbe.TIER_EQUILIBRE,
            name = "Qwen3 1.7B (Équilibré)",
            description = "Modèle IA léger, rapide et hors-ligne (~930 Mo). Recommandé à partir de 8 Go RAM.",
            engineKind = ENGINE_LOCAL_LLM,
            format = FORMAT_LITERTLM,
            url = "https://huggingface.co/litert-community/Qwen3-1.7B/resolve/main/Qwen3-1.7B_dynamic_wi4b32_afp32.litertlm",
            filename = "Qwen3-1.7B_dynamic_wi4b32_afp32.litertlm",
            sizeBytes = 977_184_032L,
            sha256 = "2a72330b504a6596d53a2c00923c57173b10f1b83e6a541213ffec08d1fc5de8",
            minRamMb = 6_500,
            requiresArm64 = true,
            supportsNoThink = true,
            license = "Apache-2.0",
            recommended = true,
            advancedOnly = false,
        ),
        LocalModelEntry(
            id = "qwen3-4b-litertlm",
            tier = HardwareProbe.TIER_PUISSANT,
            name = "Qwen3 4B (Puissant)",
            description = "Très bonne qualité française en correction et reformulation (~2,1 Go). Recommandé à partir de 10–12 Go RAM.",
            engineKind = ENGINE_LOCAL_LLM,
            format = FORMAT_LITERTLM,
            url = "https://huggingface.co/litert-community/Qwen3-4B/resolve/main/qwen3_4b_mixed_int4.litertlm",
            filename = "qwen3_4b_mixed_int4.litertlm",
            sizeBytes = 2_272_935_936L,
            sha256 = "4877b236f09c0b519958612afeb3c6fc6575c7ce56080d0d3a5406150e0ff9ce",
            minRamMb = 10_000,
            requiresArm64 = true,
            supportsNoThink = true,
            license = "Apache-2.0",
            recommended = true,
            advancedOnly = false,
        ),
    )

    fun findById(entries: List<LocalModelEntry>, id: String): LocalModelEntry? =
        entries.firstOrNull { it.id == id }

    fun grammalecteEntry(entries: List<LocalModelEntry>): LocalModelEntry =
        entries.firstOrNull { it.format == FORMAT_GRAMMALECTE_XPI } ?: defaultEntries().first()

    fun recommendedForTier(entries: List<LocalModelEntry>, tier: String): LocalModelEntry {
        val norm = tier.trim().lowercase()
        return entries.firstOrNull { it.tier == norm && it.recommended }
            ?: entries.firstOrNull { it.tier == norm }
            ?: entries.firstOrNull { it.tier == HardwareProbe.TIER_EQUILIBRE && it.recommended }
            ?: grammalecteEntry(entries)
    }

    fun recommendedLlmForTier(entries: List<LocalModelEntry>, tier: String): LocalModelEntry? {
        val norm = tier.trim().lowercase()
        if (norm == HardwareProbe.TIER_CLASSIQUE) {
            return entries.firstOrNull { it.isLocalLlm && it.tier == HardwareProbe.TIER_EQUILIBRE && it.recommended }
                ?: entries.firstOrNull { it.isLocalLlm }
        }
        return entries.firstOrNull { it.isLocalLlm && it.tier == norm && it.recommended }
            ?: entries.firstOrNull { it.isLocalLlm && it.tier == norm }
            ?: entries.firstOrNull { it.isLocalLlm && it.recommended }
    }

    fun visibleEntries(
        entries: List<LocalModelEntry>,
        advancedMode: Boolean,
        canRunHeavyLocalAi: Boolean,
    ): List<LocalModelEntry> {
        return entries.filter { entry ->
            val allowedByMode = advancedMode || !entry.advancedOnly
            val allowedByHw = advancedMode || !entry.isLocalLlm || canRunHeavyLocalAi
            allowedByMode && allowedByHw
        }
    }
}
