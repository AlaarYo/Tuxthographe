package fr.tuxthographe.android.local

import com.google.ai.edge.litertlm.Backend
import com.google.ai.edge.litertlm.Contents
import com.google.ai.edge.litertlm.ConversationConfig
import com.google.ai.edge.litertlm.Engine
import com.google.ai.edge.litertlm.EngineConfig
import com.google.ai.edge.litertlm.SamplerConfig
import com.google.ai.edge.litertlm.ThinkingConfig
import fr.tuxthographe.android.core.LlmCommon
import java.io.File

/**
 * Interface d'inférence locale (permet le mocking propre dans les tests JUnit).
 */
interface OnDeviceLlmBackend {
    fun infer(request: LocalLlmRequest): LocalLlmResponse
    fun unload()
}

/**
 * Backend réel LiteRT-LM (`com.google.ai.edge.litertlm:litertlm-android:0.16.1`).
 * - Garde l'Engine chargé tant que le même modèle est utilisé (déchargé sur idle unload ou `onTrimMemory`)
 * - Repli automatique `Backend.GPU()` → `Backend.CPU()` si l'init GPU échoue
 * - Nettoyage des blocs `<think>…</think>` résiduels
 */
class LiteRtLmAndroidBackend(
    private val cacheDirProvider: () -> String,
) : OnDeviceLlmBackend {

    private var engine: Engine? = null
    private var loadedModelPath: String = ""
    private var loadedBackendName: String = ""

    @Synchronized
    override fun infer(request: LocalLlmRequest): LocalLlmResponse {
        val startMs = System.currentTimeMillis()
        val modelFile = File(request.modelPath)
        if (!modelFile.exists() || modelFile.length() <= 0L) {
            return LocalLlmResponse(
                requestId = request.requestId,
                ok = false,
                modelId = request.modelId,
                errorCode = "TUX-LOC-UNAVAIL",
                errorMessage = "Le fichier du modèle local est introuvable.",
            )
        }

        return try {
            val (activeEngine, usedBackend, fallbackNote) = ensureEngine(modelFile.absolutePath, request.preferGpu)
            val convConfig = ConversationConfig(
                systemInstruction = if (request.systemPrompt.isNotBlank()) {
                    Contents.of(request.systemPrompt)
                } else {
                    null
                },
                samplerConfig = SamplerConfig(
                    topK = 40,
                    topP = 0.9,
                    temperature = request.temperature.coerceIn(0.0, 1.5),
                    seed = 0,
                ),
                thinkingConfig = ThinkingConfig(
                    enableThinking = !request.disableThinking,
                    thinkingTokenBudget = if (request.disableThinking) 0 else 256,
                ),
            )
            val outputText = activeEngine.createConversation(convConfig).use { conv ->
                val message = conv.sendMessage(LlmCommon.wrapUserText(request.userText))
                LocalLlmProtocol.stripThinkTags(message.toString())
            }
            if (outputText.isBlank()) {
                LocalLlmResponse(
                    requestId = request.requestId,
                    ok = false,
                    modelId = request.modelId,
                    backendUsed = usedBackend,
                    latencyMs = (System.currentTimeMillis() - startMs).coerceAtLeast(1L),
                    errorCode = "TUX-API-EMPTY",
                    errorMessage = "Le modèle local a renvoyé une réponse vide.",
                )
            } else {
                LocalLlmResponse(
                    requestId = request.requestId,
                    ok = true,
                    text = outputText,
                    modelId = request.modelId,
                    backendUsed = usedBackend,
                    latencyMs = (System.currentTimeMillis() - startMs).coerceAtLeast(1L),
                    fallbackNote = fallbackNote,
                )
            }
        } catch (oom: OutOfMemoryError) {
            unload()
            LocalLlmResponse(
                requestId = request.requestId,
                ok = false,
                modelId = request.modelId,
                latencyMs = (System.currentTimeMillis() - startMs).coerceAtLeast(1L),
                errorCode = "TUX-LOC-OOM",
                errorMessage = "Mémoire insuffisante pour l'IA locale (${oom.message ?: "OOM"}).",
            )
        } catch (exc: Throwable) {
            val msg = exc.message.orEmpty()
            val isOom = msg.contains("out of memory", ignoreCase = true) ||
                msg.contains("oom", ignoreCase = true) ||
                msg.contains("alloc", ignoreCase = true)
            if (isOom) unload()
            LocalLlmResponse(
                requestId = request.requestId,
                ok = false,
                modelId = request.modelId,
                latencyMs = (System.currentTimeMillis() - startMs).coerceAtLeast(1L),
                errorCode = if (isOom) "TUX-LOC-OOM" else "TUX-LOC-UNAVAIL",
                errorMessage = msg.ifBlank { "Échec de l'inférence locale." },
            )
        }
    }

    private fun ensureEngine(modelPath: String, preferGpu: Boolean): Triple<Engine, String, String> {
        val current = engine
        if (current != null && current.isInitialized() && loadedModelPath == modelPath) {
            return Triple(current, loadedBackendName, "")
        }
        unload()
        val cacheDir = cacheDirProvider().ifBlank { null }
        if (preferGpu) {
            var gpuEngine: Engine? = null
            try {
                gpuEngine = Engine(
                    EngineConfig(
                        modelPath = modelPath,
                        backend = Backend.GPU(),
                        maxNumTokens = 2048,
                        cacheDir = cacheDir,
                    )
                )
                gpuEngine.initialize()
                engine = gpuEngine
                loadedModelPath = modelPath
                loadedBackendName = "gpu"
                return Triple(gpuEngine, "gpu", "")
            } catch (_: Throwable) {
                try {
                    gpuEngine?.close()
                } catch (_: Throwable) {
                }
                // Repli automatique CPU si GPU OpenCL/Vulkan indisponible
            }
        }
        val cpuEngine = Engine(
            EngineConfig(
                modelPath = modelPath,
                backend = Backend.CPU(),
                maxNumTokens = 2048,
                cacheDir = cacheDir,
            )
        )
        cpuEngine.initialize()
        engine = cpuEngine
        loadedModelPath = modelPath
        loadedBackendName = "cpu"
        val note = if (preferGpu) "Repli automatique vers CPU" else ""
        return Triple(cpuEngine, "cpu", note)
    }

    @Synchronized
    override fun unload() {
        try {
            engine?.close()
        } catch (_: Throwable) {
        }
        engine = null
        loadedModelPath = ""
        loadedBackendName = ""
    }
}
