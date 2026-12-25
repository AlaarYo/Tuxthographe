package fr.tuxthographe.android.core

data class AppContext(
    val packageName: String = "",
    val appLabel: String = "",
    val profileId: String = "default",
    val profileLabel: String = "Général",
    val profileInstruction: String = "",
    val matchedKeyword: String = "",
) {
    val displaySource: String
        get() = when {
            appLabel.isNotBlank() -> appLabel.trim()
            packageName.isNotBlank() -> packageName.substringAfterLast('.').replaceFirstChar { it.uppercase() }
            else -> profileLabel
        }
}

object ContextResolver {
    fun resolveProfileWithMatch(
        packageName: String?,
        appLabel: String?,
        extraHint: String?,
        profiles: List<ContextProfile>,
    ): Pair<ContextProfile, String> {
        if (profiles.isEmpty()) {
            return AppDefaults.defaultProfiles().last() to ""
        }
        val haystack = "${packageName.orEmpty()} ${appLabel.orEmpty()} ${extraHint.orEmpty()}".lowercase()
        var defaultProfile: ContextProfile? = null
        for (profile in profiles) {
            if (profile.id == "default") {
                defaultProfile = profile
                continue
            }
            for (kw in profile.keywords) {
                val token = kw.trim().lowercase()
                if (token.isNotEmpty() && haystack.contains(token)) {
                    return profile to token
                }
            }
        }
        return (defaultProfile ?: profiles.last()) to ""
    }

    fun buildContext(
        packageName: String?,
        appLabel: String?,
        profiles: List<ContextProfile>,
        extraHint: String? = null,
    ): AppContext {
        val (profile, matched) = resolveProfileWithMatch(packageName, appLabel, extraHint, profiles)
        return AppContext(
            packageName = packageName.orEmpty(),
            appLabel = appLabel.orEmpty(),
            profileId = profile.id,
            profileLabel = profile.label,
            profileInstruction = profile.instruction,
            matchedKeyword = matched,
        )
    }
}
