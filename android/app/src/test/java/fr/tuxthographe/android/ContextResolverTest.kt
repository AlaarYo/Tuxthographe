package fr.tuxthographe.android

import fr.tuxthographe.android.core.AppDefaults
import fr.tuxthographe.android.core.ContextResolver
import org.junit.Assert.assertEquals
import org.junit.Test

class ContextResolverTest {
    private val profiles = AppDefaults.defaultProfiles()

    @Test
    fun resolvesAndroidPackagesCorrectly() {
        assertEquals("chat", ContextResolver.resolveProfileWithMatch("com.whatsapp", "WhatsApp", "", profiles).first.id)
        assertEquals("chat", ContextResolver.resolveProfileWithMatch("com.discord", "Discord", "", profiles).first.id)
        assertEquals("chat", ContextResolver.resolveProfileWithMatch("com.google.android.apps.messaging", "Messages", "", profiles).first.id)
        assertEquals("mail_pro", ContextResolver.resolveProfileWithMatch("com.google.android.gm", "Gmail", "", profiles).first.id)
        assertEquals("mail_pro", ContextResolver.resolveProfileWithMatch("com.microsoft.teams", "Teams", "", profiles).first.id)
        assertEquals("ai_prompt", ContextResolver.resolveProfileWithMatch("com.openai.chatgpt", "ChatGPT", "", profiles).first.id)
        assertEquals("ai_prompt", ContextResolver.resolveProfileWithMatch("com.anthropic.claude", "Claude", "", profiles).first.id)
        assertEquals("forum", ContextResolver.resolveProfileWithMatch("com.reddit.frontpage", "Reddit", "", profiles).first.id)
        assertEquals("default", ContextResolver.resolveProfileWithMatch("com.example.notes", "Notes", "", profiles).first.id)
    }

    @Test
    fun chatAndMailPriorityBeforeDefault() {
        val (prof, kw) = ContextResolver.resolveProfileWithMatch("com.google.android.gm", "Message de Claude", "", profiles)
        assertEquals("mail_pro", prof.id)
        assertEquals("com.google.android.gm", kw)
    }
}
