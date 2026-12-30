"""Sonde réseau multi-OS (hors-ligne, 4G / connexion limitée / forfait payant)."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Optional

# Constantes officielles Windows NLM_CONNECTION_COST
NLM_CONNECTION_COST_UNKNOWN = 0x0
NLM_CONNECTION_COST_UNRESTRICTED = 0x1
NLM_CONNECTION_COST_FIXED = 0x2
NLM_CONNECTION_COST_VARIABLE = 0x4
NLM_CONNECTION_COST_OVERDATALIMIT = 0x10000
NLM_CONNECTION_COST_CONGESTED = 0x20000
NLM_CONNECTION_COST_ROAMING = 0x40000
NLM_CONNECTION_COST_APPROACHINGDATALIMIT = 0x80000

_NLM_METERED_MASK = (
    NLM_CONNECTION_COST_FIXED
    | NLM_CONNECTION_COST_VARIABLE
    | NLM_CONNECTION_COST_OVERDATALIMIT
    | NLM_CONNECTION_COST_ROAMING
    | NLM_CONNECTION_COST_APPROACHINGDATALIMIT
)

# Constantes officielles NetworkManager (D-Bus org.freedesktop.NetworkManager)
NM_METERED_UNKNOWN = 0
NM_METERED_YES = 1
NM_METERED_NO = 2
NM_METERED_GUESS_YES = 3
NM_METERED_GUESS_NO = 4

NM_STATE_CONNECTED_LOCAL = 50
NM_STATE_CONNECTED_GLOBAL = 70

_RPC_E_CHANGED_MODE = -2147417850  # 0x80010106
_S_OK = 0
_S_FALSE = 1


@dataclass
class NetworkStatus:
    """État réseau courant avec détection explicite des connexions limitées/4G."""

    online: bool = True
    metered: bool = False
    cost_type: str = "unknown"  # "unrestricted" | "fixed" | "variable" | "offline" | "unknown"
    over_data_limit: bool = False
    approaching_data_limit: bool = False
    roaming: bool = False
    connection_kind: str = "unknown"  # "unrestricted" | "metered" | "offline" | "unknown"
    source: str = "unknown"
    summary_fr: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _build_network_summary_fr(status: NetworkStatus) -> str:
    if not status.online:
        return "Hors-ligne (aucune connexion internet)."
    if status.roaming:
        return "Connexion limitée en itinérance (roaming)."
    if status.over_data_limit:
        return "Connexion limitée — plafond de données dépassé."
    if status.approaching_data_limit:
        return "Connexion limitée — proche du plafond de données."
    if status.metered:
        if status.cost_type == "variable":
            return "Connexion payante à la consommation détectée (4G / point d'accès)."
        return "Connexion limitée détectée (forfait mobile / point d'accès)."
    if status.cost_type == "unrestricted":
        return "Connexion illimitée (Wi-Fi / câble)."
    return "Connecté (type de forfait inconnu)."


# ─── Parsers purs (100 % testables multi-OS) ─────────────────────────────────

def parse_windows_connection_cost(
    cost_flags: int,
    is_connected_internet: bool,
    *,
    source: str = "win_com",
) -> NetworkStatus:
    """Convertit les drapeaux `NLM_CONNECTION_COST_*` Windows en `NetworkStatus`."""
    if not is_connected_internet:
        st = NetworkStatus(
            online=False,
            metered=False,
            cost_type="offline",
            connection_kind="offline",
            source=source,
        )
        st.summary_fr = _build_network_summary_fr(st)
        return st

    flags = int(cost_flags or 0)
    over_limit = bool(flags & NLM_CONNECTION_COST_OVERDATALIMIT)
    approaching = bool(flags & NLM_CONNECTION_COST_APPROACHINGDATALIMIT)
    roaming = bool(flags & NLM_CONNECTION_COST_ROAMING)
    metered = bool(flags & _NLM_METERED_MASK)

    if flags & NLM_CONNECTION_COST_VARIABLE:
        cost_type = "variable"
    elif flags & NLM_CONNECTION_COST_FIXED:
        cost_type = "fixed"
    elif flags & NLM_CONNECTION_COST_UNRESTRICTED:
        cost_type = "unrestricted"
    else:
        cost_type = "unknown"

    st = NetworkStatus(
        online=True,
        metered=metered,
        cost_type=cost_type,
        over_data_limit=over_limit,
        approaching_data_limit=approaching,
        roaming=roaming,
        connection_kind="metered" if metered else ("unrestricted" if cost_type == "unrestricted" else "unknown"),
        source=source,
    )
    st.summary_fr = _build_network_summary_fr(st)
    return st


def parse_nm_metered(
    metered_code: int,
    state_code: int = NM_STATE_CONNECTED_GLOBAL,
    *,
    source: str = "linux_dbus",
) -> NetworkStatus:
    """Convertit l'enum officiel `NMMetered` + `NMState` en `NetworkStatus`.

    Enum freedesktop.org officiel :
    0 = UNKNOWN, 1 = YES (metered), 2 = NO, 3 = GUESS_YES (metered), 4 = GUESS_NO (non-metered).
    """
    if int(state_code) < NM_STATE_CONNECTED_LOCAL:
        st = NetworkStatus(
            online=False,
            metered=False,
            cost_type="offline",
            connection_kind="offline",
            source=source,
        )
        st.summary_fr = _build_network_summary_fr(st)
        return st

    code = int(metered_code)
    if code == NM_METERED_YES:
        metered, cost_type, kind = True, "fixed", "metered"
    elif code == NM_METERED_GUESS_YES:
        metered, cost_type, kind = True, "variable", "metered"
    elif code in (NM_METERED_NO, NM_METERED_GUESS_NO):
        metered, cost_type, kind = False, "unrestricted", "unrestricted"
    else:
        metered, cost_type, kind = False, "unknown", "unknown"

    st = NetworkStatus(
        online=True,
        metered=metered,
        cost_type=cost_type,
        connection_kind=kind,
        source=source,
    )
    st.summary_fr = _build_network_summary_fr(st)
    return st


def parse_nmcli_output(
    devices_stdout: str,
    connectivity_stdout: str = "",
) -> NetworkStatus:
    """Parse la sortie de `nmcli -t -f GENERAL.METERED,GENERAL.STATE device show`."""
    conn_low = (connectivity_stdout or "").strip().lower()
    if conn_low in ("none", "portal", "aucun", "portail"):
        st = NetworkStatus(
            online=False,
            metered=False,
            cost_type="offline",
            connection_kind="offline",
            source="nmcli",
        )
        st.summary_fr = _build_network_summary_fr(st)
        return st

    blocks: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    for raw_line in (devices_stdout or "").splitlines():
        line = raw_line.strip()
        if not line:
            if cur:
                blocks.append(cur)
                cur = {}
            continue
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        cur[k.strip().upper()] = v.strip().lower()
    if cur:
        blocks.append(cur)

    active_blocks = [
        b
        for b in blocks
        if (
            "100" in b.get("GENERAL.STATE", "")
            or "connected" in b.get("GENERAL.STATE", "")
            or "connecté" in b.get("GENERAL.STATE", "")
        )
    ]
    active_blocks = [
        b
        for b in active_blocks
        if (
            "disconnected" not in b.get("GENERAL.STATE", "")
            and "déconnecté" not in b.get("GENERAL.STATE", "")
        )
    ]

    if not active_blocks:
        if conn_low in ("full", "complet"):
            st = NetworkStatus(online=True, metered=False, cost_type="unknown", connection_kind="unknown", source="nmcli")
        else:
            st = NetworkStatus(online=False, metered=False, cost_type="offline", connection_kind="offline", source="nmcli")
        st.summary_fr = _build_network_summary_fr(st)
        return st

    any_metered = False
    any_guessed = False
    any_no = False
    for b in active_blocks:
        m = b.get("GENERAL.METERED", "")
        if "yes" in m or "oui" in m:
            any_metered = True
            if "guessed" in m or "supposé" in m:
                any_guessed = True
        elif "no" in m or "non" in m:
            any_no = True

    if any_metered:
        cost_type = "variable" if any_guessed else "fixed"
        st = NetworkStatus(online=True, metered=True, cost_type=cost_type, connection_kind="metered", source="nmcli")
    elif any_no:
        st = NetworkStatus(online=True, metered=False, cost_type="unrestricted", connection_kind="unrestricted", source="nmcli")
    else:
        st = NetworkStatus(online=True, metered=False, cost_type="unknown", connection_kind="unknown", source="nmcli")
    st.summary_fr = _build_network_summary_fr(st)
    return st


# ─── Sondes OS natives ───────────────────────────────────────────────────────

def _probe_windows_network() -> NetworkStatus:
    co_init_needed = False
    try:
        ole32 = ctypes.windll.ole32
        hr = ole32.CoInitialize(None)
        if hr in (_S_OK, _S_FALSE):
            co_init_needed = True
        elif hr != _RPC_E_CHANGED_MODE:
            pass

        import ctypes.wintypes as wt

        import comtypes.client
        from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

        class _INetworkCostManager(IUnknown):
            _iid_ = GUID("{DCB00008-570F-4A9B-8D69-199FDBA5723B}")
            _methods_ = [
                COMMETHOD(
                    [],
                    HRESULT,
                    "GetCost",
                    (["out"], ctypes.POINTER(wt.DWORD), "pCost"),
                    (["in"], ctypes.c_void_p, "pDestIPAddr"),
                ),
                COMMETHOD(
                    [],
                    HRESULT,
                    "GetDataPlanStatus",
                    (["out"], ctypes.c_void_p, "pDataPlanStatus"),
                    (["in"], ctypes.c_void_p, "pDestIPAddr"),
                ),
                COMMETHOD(
                    [],
                    HRESULT,
                    "SetDestinationAddresses",
                    (["in"], wt.DWORD, "length"),
                    (["in"], ctypes.c_void_p, "pDestIPAddrList"),
                    (["in"], wt.BOOL, "bAppend"),
                ),
            ]

        nlm = comtypes.client.CreateObject("{DCB00C01-570F-4A9B-8D69-199FDBA5723B}")
        is_connected = bool(nlm.IsConnectedToInternet)
        cost = NLM_CONNECTION_COST_UNKNOWN
        if is_connected:
            ncm = nlm.QueryInterface(_INetworkCostManager)
            cost = int(ncm.GetCost(None))
        return parse_windows_connection_cost(cost, is_connected, source="win_com")
    except Exception:
        pass
    finally:
        if co_init_needed:
            try:
                ctypes.windll.ole32.CoUninitialize()
            except Exception:
                pass

    # Repli léger via wininet
    try:
        wininet = ctypes.WinDLL("wininet")
        flags = ctypes.c_ulong(0)
        connected = bool(wininet.InternetGetConnectedState(ctypes.byref(flags), 0))
        st = NetworkStatus(
            online=connected,
            metered=False,
            cost_type="unknown" if connected else "offline",
            connection_kind="unknown" if connected else "offline",
            source="wininet",
        )
        st.summary_fr = _build_network_summary_fr(st)
        return st
    except Exception:
        st = NetworkStatus(online=True, metered=False, cost_type="unknown", connection_kind="unknown", source="fallback")
        st.summary_fr = _build_network_summary_fr(st)
        return st


def _probe_linux_dbus_gio() -> Optional[NetworkStatus]:
    try:
        from gi.repository import Gio, GLib  # type: ignore[import-not-found]

        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        res = bus.call_sync(
            "org.freedesktop.NetworkManager",
            "/org/freedesktop/NetworkManager",
            "org.freedesktop.DBus.Properties",
            "GetAll",
            GLib.Variant("(s)", ("org.freedesktop.NetworkManager",)),
            GLib.VariantType("(a{sv})"),
            Gio.DBusCallFlags.NONE,
            1500,
            None,
        )
        props = res.unpack()[0]
        metered_code = int(props.get("Metered", NM_METERED_UNKNOWN))
        state_code = int(props.get("State", NM_STATE_CONNECTED_GLOBAL))
        return parse_nm_metered(metered_code, state_code, source="linux_dbus")
    except Exception:
        return None


def _probe_linux_nmcli() -> Optional[NetworkStatus]:
    try:
        nm_env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
        dev_res = subprocess.run(
            ["nmcli", "-t", "-f", "GENERAL.METERED,GENERAL.STATE", "device", "show"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1.5,
            env=nm_env,
        )
        if dev_res.returncode != 0:
            return None
        conn_out = ""
        try:
            conn_res = subprocess.run(
                ["nmcli", "-t", "-f", "CONNECTIVITY", "general"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=1.5,
                env=nm_env,
            )
            if conn_res.returncode == 0:
                conn_out = conn_res.stdout
        except Exception:
            pass
        return parse_nmcli_output(dev_res.stdout, conn_out)
    except Exception:
        return None


def _probe_linux_sysfs() -> NetworkStatus:
    net_dir = Path("/sys/class/net")
    online = False
    try:
        if net_dir.exists():
            for iface in net_dir.iterdir():
                if iface.name == "lo":
                    continue
                try:
                    state = (iface / "operstate").read_text(encoding="utf-8").strip().lower()
                    if state == "up":
                        online = True
                        break
                except OSError:
                    continue
    except OSError:
        online = True
    st = NetworkStatus(
        online=online,
        metered=False,
        cost_type="unknown" if online else "offline",
        connection_kind="unknown" if online else "offline",
        source="sysfs",
    )
    st.summary_fr = _build_network_summary_fr(st)
    return st


def _probe_linux_network() -> NetworkStatus:
    dbus_st = _probe_linux_dbus_gio()
    if dbus_st is not None:
        return dbus_st
    nmcli_st = _probe_linux_nmcli()
    if nmcli_st is not None:
        return nmcli_st
    return _probe_linux_sysfs()


def probe_network() -> NetworkStatus:
    """Interroge directement l'état réseau courant (sans requête internet)."""
    if sys.platform == "win32":
        return _probe_windows_network()
    if sys.platform.startswith("linux"):
        return _probe_linux_network()
    st = NetworkStatus(online=True, metered=False, cost_type="unknown", connection_kind="unknown", source=sys.platform)
    st.summary_fr = _build_network_summary_fr(st)
    return st


class NetworkProbe:
    """Sonde réseau avec cache TTL court pour éviter de solliciter COM/D-Bus à chaque frappe."""

    def __init__(
        self,
        *,
        cache_ttl_s: float = 3.0,
        probe_fn: Optional[Callable[[], NetworkStatus]] = None,
    ) -> None:
        self._cache_ttl_s = max(0.0, float(cache_ttl_s))
        self._probe_fn = probe_fn or probe_network
        self._lock = threading.Lock()
        self._cached: Optional[NetworkStatus] = None
        self._cached_at = 0.0

    def get_status(self, force_refresh: bool = False) -> NetworkStatus:
        now = time.monotonic()
        with self._lock:
            if (
                not force_refresh
                and self._cached is not None
                and (now - self._cached_at) < self._cache_ttl_s
            ):
                return self._cached
        status = self._probe_fn()
        with self._lock:
            self._cached = status
            self._cached_at = time.monotonic()
        return status

    def is_online(self, force_refresh: bool = False) -> bool:
        return bool(self.get_status(force_refresh=force_refresh).online)

    def is_metered(self, force_refresh: bool = False) -> bool:
        return bool(self.get_status(force_refresh=force_refresh).metered)
