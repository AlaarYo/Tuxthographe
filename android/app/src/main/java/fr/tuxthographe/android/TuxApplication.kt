package fr.tuxthographe.android

import android.app.ActivityManager
import android.app.Application
import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.os.Process
import android.os.UserManager
import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.BreadcrumbRecorder
import fr.tuxthographe.android.core.BugReportClient
import fr.tuxthographe.android.core.CrashGuard
import fr.tuxthographe.android.core.KeyPoolManager
import fr.tuxthographe.android.data.ConfigRepository
import fr.tuxthographe.android.data.SecretStore
import fr.tuxthographe.android.llm.InstalledLocalModel
import fr.tuxthographe.android.llm.LlmRouter
import fr.tuxthographe.android.local.AndroidLocalLlmIpcClient
import fr.tuxthographe.android.local.GrammalecteEngine
import fr.tuxthographe.android.local.HardwareProbe
import fr.tuxthographe.android.local.HardwareProfile
import fr.tuxthographe.android.local.LocalModelCatalog
import fr.tuxthographe.android.local.ModelStorageManager
import fr.tuxthographe.android.local.NetworkProbe
import fr.tuxthographe.android.local.NetworkState
import java.io.File

/**
 * Initialisation 100 % paresseuse (`by lazy`) pour éviter tout crash ou blocage au redémarrage
 * (Direct Boot / IME lancé tôt par le système) — démarrage `onCreate()` < 20 ms.
 */
class TuxApplication : Application() {
    val breadcrumbs: BreadcrumbRecorder by lazy { BreadcrumbRecorder() }

    val configRepo: ConfigRepository by lazy { ConfigRepository(this) }

    val secretStore: SecretStore by lazy { SecretStore(this) }

    val keyPoolManager: KeyPoolManager by lazy { KeyPoolManager() }

    val grammalecteEngine: GrammalecteEngine by lazy {
        GrammalecteEngine(
            modelsDirProvider = {
                ModelStorageManager.resolveActiveModelsDir(this, configRepo.loadConfig().localModelsDir)
            }
        )
    }

    val localLlmClient: AndroidLocalLlmIpcClient by lazy {
        AndroidLocalLlmIpcClient(applicationContext)
    }

    val llmRouter: LlmRouter by lazy {
        LlmRouter(
            configRepo = configRepo,
            secretStore = secretStore,
            keyPool = keyPoolManager,
            networkChecker = { isNetworkOnline() },
            hardwareProbe = { probeHardware() },
            grammalecteEngine = grammalecteEngine,
            localLlmClient = localLlmClient,
            installedLocalModelProvider = { cfg -> findInstalledLocalLlm(cfg) },
        )
    }

    val bugReportClient: BugReportClient by lazy {
        BugReportClient(appVersion = BuildConfig.VERSION_NAME)
    }

    val crashGuard: CrashGuard by lazy {
        val platSlug = if (BuildConfig.HAS_BUBBLE) "android-bulle" else "android"
        val osDetail = "Android ${Build.VERSION.RELEASE ?: "?"} (SDK ${Build.VERSION.SDK_INT}) · ${Build.MANUFACTURER} ${Build.MODEL}"
        val dir = try {
            if (isUserUnlocked(this)) {
                filesDir
            } else {
                createDeviceProtectedStorageContext().filesDir
            }
        } catch (_: Exception) {
            cacheDir
        }
        CrashGuard(
            storageDir = dir,
            appVersion = BuildConfig.VERSION_NAME,
            platformSlug = platSlug,
            osDetail = osDetail,
            breadcrumbs = breadcrumbs,
            secretsProvider = {
                if (isUserUnlocked(this)) secretStore.getAllSecrets() else emptyList()
            },
        )
    }

    override fun onCreate() {
        super.onCreate()
        if (isLlmProcess()) {
            // Le processus isolé :llm ne charge jamais SharedPreferences / Keystore / CrashGuard principal.
            return
        }
        // Aucun accès SharedPreferences / Android Keystore ici (Direct Boot safe).
        try {
            crashGuard.install()
            breadcrumbs.record("app_start v${BuildConfig.VERSION_NAME}")
        } catch (_: Throwable) {
        }
    }

    fun isLlmProcess(): Boolean {
        return try {
            val name = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                getProcessName()
            } else {
                val am = getSystemService(Context.ACTIVITY_SERVICE) as? ActivityManager
                val pid = Process.myPid()
                am?.runningAppProcesses?.firstOrNull { it.pid == pid }?.processName.orEmpty()
            }
            name.endsWith(":llm")
        } catch (_: Exception) {
            false
        }
    }

    fun probeHardware(): HardwareProfile {
        val overrideTier = try {
            if (isUserUnlocked(this)) configRepo.loadConfig().localTierOverride else ""
        } catch (_: Exception) {
            ""
        }
        return HardwareProbe.probe(this, overrideTier = overrideTier)
    }

    fun probeNetwork(): NetworkState = NetworkProbe.probe(this)

    @Volatile
    private var cachedLocalCatalog: List<fr.tuxthographe.android.local.LocalModelEntry>? = null

    fun findInstalledLocalLlm(cfg: AppConfig = configRepo.loadConfig()): InstalledLocalModel? {
        val modelsDir = ModelStorageManager.resolveActiveModelsDir(this, cfg.localModelsDir)
        val allEntries = cachedLocalCatalog ?: LocalModelCatalog.loadFromAssets(this).also {
            cachedLocalCatalog = it
        }
        val entries = allEntries.filter { it.isLocalLlm }
        val preferred = cfg.selectedLocalModelId.takeIf { it.isNotBlank() }?.let { id ->
            entries.firstOrNull { it.id == id }
        }
        val candidates = buildList {
            if (preferred != null) add(preferred)
            entries.filter { it.id != preferred?.id }.forEach { add(it) }
        }
        for (entry in candidates) {
            val file = File(modelsDir, entry.filename)
            if (file.exists() && file.isFile && file.length() > 0L) {
                return InstalledLocalModel(entry, file)
            }
        }
        return null
    }

    fun isNetworkOnline(): Boolean {
        return try {
            val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return true
            val net = cm.activeNetwork ?: return false
            val caps = cm.getNetworkCapabilities(net) ?: return false
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
                caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
        } catch (_: Exception) {
            true
        }
    }

    fun isNetworkMetered(): Boolean = NetworkProbe.probe(this).isMetered

    fun networkTransportLabel(): String = NetworkProbe.probe(this).transport

    companion object {
        fun isUserUnlocked(context: Context): Boolean {
            return try {
                val um = context.getSystemService(Context.USER_SERVICE) as? UserManager
                um?.isUserUnlocked != false
            } catch (_: Exception) {
                true
            }
        }
    }
}
