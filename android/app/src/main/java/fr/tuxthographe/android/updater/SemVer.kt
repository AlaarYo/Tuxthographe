package fr.tuxthographe.android.updater

/**
 * Parseur et comparateur SemVer 2.0.0 strict (miroir de `tuxthographe/updater.py`).
 * Accepte les préfixes optionnels `v`, `V`, `android-v`, `desktop-v`.
 */
data class SemVer(
    val major: Int,
    val minor: Int,
    val patch: Int,
    val prerelease: List<String> = emptyList(),
    val build: String = "",
) : Comparable<SemVer> {

    override fun compareTo(other: SemVer): Int {
        if (major != other.major) return major.compareTo(other.major)
        if (minor != other.minor) return minor.compareTo(other.minor)
        if (patch != other.patch) return patch.compareTo(other.patch)
        if (prerelease == other.prerelease) return 0
        if (prerelease.isEmpty()) return 1 // stable > prerelease
        if (other.prerelease.isEmpty()) return -1
        val minLen = minOf(prerelease.size, other.prerelease.size)
        for (i in 0 until minLen) {
            val a = prerelease[i]
            val b = other.prerelease[i]
            if (a == b) continue
            val aNum = a.all { it.isDigit() }
            val bNum = b.all { it.isDigit() }
            return when {
                aNum && bNum -> a.toBigInteger().compareTo(b.toBigInteger())
                aNum != bNum -> if (aNum) -1 else 1 // numeric < alphanumeric
                else -> a.compareTo(b)
            }
        }
        return prerelease.size.compareTo(other.prerelease.size)
    }

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is SemVer) return false
        return compareTo(other) == 0
    }

    override fun hashCode(): Int {
        var result = major
        result = 31 * result + minor
        result = 31 * result + patch
        result = 31 * result + prerelease.hashCode()
        return result
    }

    override fun toString(): String = buildString {
        append("$major.$minor.$patch")
        if (prerelease.isNotEmpty()) append("-").append(prerelease.joinToString("."))
        if (build.isNotEmpty()) append("+").append(build)
    }

    companion object {
        private val SEMVER_RE = Regex(
            "^(?:android-|desktop-)?[vV]?(0|[1-9]\\d*)\\.(0|[1-9]\\d*)\\.(0|[1-9]\\d*)" +
                "(?:-([0-9A-Za-z-]+(?:\\.[0-9A-Za-z-]+)*))?" +
                "(?:\\+([0-9A-Za-z-]+(?:\\.[0-9A-Za-z-]+)*))?$"
        )

        fun parse(raw: String?): SemVer? {
            val text = raw.orEmpty().trim()
            if (text.isEmpty()) return null
            val match = SEMVER_RE.matchEntire(text) ?: return null
            val preRaw = match.groupValues[4]
            val preParts = if (preRaw.isNotEmpty()) preRaw.split('.') else emptyList()
            for (part in preParts) {
                if (part.all { it.isDigit() } && part.length > 1 && part.startsWith('0')) {
                    return null
                }
            }
            return SemVer(
                major = match.groupValues[1].toIntOrNull() ?: return null,
                minor = match.groupValues[2].toIntOrNull() ?: return null,
                patch = match.groupValues[3].toIntOrNull() ?: return null,
                prerelease = preParts,
                build = match.groupValues[5],
            )
        }

        fun compare(a: String?, b: String?): Int? {
            val va = parse(a) ?: return null
            val vb = parse(b) ?: return null
            return va.compareTo(vb)
        }

        fun isNewerVersion(candidate: String?, current: String?): Boolean {
            val cmp = compare(candidate, current) ?: return false
            return cmp > 0
        }
    }
}
