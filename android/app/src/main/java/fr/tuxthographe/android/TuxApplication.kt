package fr.tuxthographe.android

import android.app.Application
import fr.tuxthographe.android.data.ConfigRepository
import fr.tuxthographe.android.data.SecretStore
import fr.tuxthographe.android.llm.LlmRouter

class TuxApplication : Application() {
    lateinit var configRepo: ConfigRepository
        private set
    lateinit var secretStore: SecretStore
        private set
    lateinit var llmRouter: LlmRouter
        private set

    override fun onCreate() {
        super.onCreate()
        configRepo = ConfigRepository(this)
        secretStore = SecretStore(this)
        llmRouter = LlmRouter(configRepo, secretStore)
    }
}
