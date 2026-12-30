package fr.tuxthographe.android.local

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities

/**
 * Sonde réseau Android (en ligne / hors-ligne, Wi-Fi vs 4G / connexion limitée).
 */
data class NetworkState(
    val isOnline: Boolean,
    val isMetered: Boolean,
    val transport: String,
)

object NetworkProbe {
    const val TRANSPORT_WIFI = "wifi"
    const val TRANSPORT_WIFI_METERED = "wifi_metered"
    const val TRANSPORT_CELLULAR = "cellular"
    const val TRANSPORT_ETHERNET = "ethernet"
    const val TRANSPORT_OFFLINE = "offline"
    const val TRANSPORT_UNKNOWN = "unknown"

    fun shouldWarnOnDownload(state: NetworkState): Boolean {
        return state.isMetered || state.transport == TRANSPORT_CELLULAR || state.transport == TRANSPORT_WIFI_METERED
    }

    fun describeForUser(state: NetworkState): String {
        return when {
            !state.isOnline -> "Hors-ligne — aucune connexion internet détectée."
            state.transport == TRANSPORT_CELLULAR -> "Connexion mobile (4G/5G) — téléchargement limité recommandé en Wi-Fi."
            state.transport == TRANSPORT_WIFI_METERED -> "Wi-Fi marqué comme limité (partage de connexion)."
            state.transport == TRANSPORT_WIFI -> "Wi-Fi illimité."
            state.transport == TRANSPORT_ETHERNET -> "Connexion filaire."
            else -> if (state.isMetered) "Connexion limitée." else "En ligne."
        }
    }

    fun probe(context: Context): NetworkState {
        return try {
            val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
                ?: return NetworkState(isOnline = true, isMetered = false, transport = TRANSPORT_UNKNOWN)
            val net = cm.activeNetwork
                ?: return NetworkState(isOnline = false, isMetered = false, transport = TRANSPORT_OFFLINE)
            val caps = cm.getNetworkCapabilities(net)
                ?: return NetworkState(isOnline = false, isMetered = false, transport = TRANSPORT_OFFLINE)
            val online = caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
                caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
            val metered = cm.isActiveNetworkMetered ||
                caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)
            val transport = when {
                !online -> TRANSPORT_OFFLINE
                caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) ->
                    if (cm.isActiveNetworkMetered) TRANSPORT_WIFI_METERED else TRANSPORT_WIFI
                caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> TRANSPORT_CELLULAR
                caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) -> TRANSPORT_ETHERNET
                else -> TRANSPORT_UNKNOWN
            }
            NetworkState(isOnline = online, isMetered = metered, transport = transport)
        } catch (_: Exception) {
            NetworkState(isOnline = true, isMetered = false, transport = TRANSPORT_UNKNOWN)
        }
    }
}
