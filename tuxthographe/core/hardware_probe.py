"""Sonde matériel multi-OS (RAM, CPU, AVX2, GPU/VRAM, batterie, disque) & recommandation 3 paliers."""

from __future__ import annotations

import ctypes
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

LOCAL_TIERS: tuple[str, ...] = ("classique", "equilibre", "puissant")

LOCAL_TIER_LABELS: dict[str, str] = {
    "classique": "Correction classique (sans IA)",
    "equilibre": "IA locale équilibrée",
    "puissant": "IA locale puissante",
}

_WIN_PF_AVX2_INSTRUCTIONS_AVAILABLE = 40
_WIN_BATTERY_FLAG_NO_SYSTEM_BATTERY = 128
_WIN_CREATE_NO_WINDOW = 0x08000000
_DXGI_ADAPTER_FLAG_SOFTWARE = 2

_VENDOR_ID_MAP: dict[int, str] = {
    0x10DE: "nvidia",
    0x1002: "amd",
    0x1022: "amd",
    0x8086: "intel",
    0x106B: "apple",
}


@dataclass
class GpuInfo:
    """Informations d'un adaptateur graphique."""

    name: str = ""
    vendor: str = "unknown"  # "nvidia" | "amd" | "intel" | "apple" | "unknown"
    vram_mb: int = 0
    backend: str = "cpu"  # "vulkan" | "cuda" | "metal" | "cpu"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BatteryInfo:
    """État batterie et mode économie d'énergie OS."""

    present: bool = False
    percent: Optional[int] = None
    plugged: Optional[bool] = None
    power_saver: bool = False
    source: str = "none"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class HardwareProfile:
    """Instantané matériel complet et recommandation de palier hors-ligne."""

    os_name: str = ""
    arch: str = "x64"
    ram_total_mb: int = 0
    ram_available_mb: int = 0
    cpu_logical_cores: int = 1
    cpu_physical_cores: int = 1
    has_avx2: bool = False
    gpus: list[GpuInfo] = field(default_factory=list)
    primary_gpu: Optional[GpuInfo] = None
    battery: BatteryInfo = field(default_factory=BatteryInfo)
    disk_free_mb: int = 0
    models_dir: str = ""
    recommended_tier: str = "classique"
    recommended_backend: str = "cpu"
    effective_tier: str = "classique"
    summary_fr: str = ""
    warnings_fr: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        return data


def _normalize_arch() -> str:
    machine = (platform.machine() or "").strip().lower()
    if machine in ("arm64", "aarch64"):
        return "arm64"
    if machine in ("x86_64", "amd64", "x64"):
        return "x64"
    return machine or "unknown"


def _existing_ancestor(path: Path) -> Path:
    cur = path
    try:
        cur = path.expanduser().resolve()
    except OSError:
        cur = path.expanduser()
    while not cur.exists():
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    return cur


def _format_gb(mb: int) -> str:
    gb = mb / 1024.0
    if gb >= 10:
        return f"{round(gb)} Go"
    return f"{gb:.1f} Go".replace(".", ",")


def _get_disk_free_mb(target_dir: Optional[Path]) -> int:
    try:
        base = _existing_ancestor(target_dir) if target_dir is not None else Path.home()
        usage = shutil.disk_usage(base)
        return int(usage.free // (1024 * 1024))
    except OSError:
        return 0


def _run_quiet_cmd(args: list[str], timeout_s: float = 2.5) -> str:
    kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.DEVNULL,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": timeout_s,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = _WIN_CREATE_NO_WINDOW
    try:
        res = subprocess.run(args, **kwargs)
        return res.stdout if res.returncode == 0 else ""
    except Exception:
        return ""


def _parse_nvidia_smi() -> list[GpuInfo]:
    out = _run_quiet_cmd(
        ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
        timeout_s=2.5,
    )
    gpus: list[GpuInfo] = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        name = parts[0]
        try:
            vram_mb = int(float(parts[1]))
        except ValueError:
            vram_mb = 0
        if name:
            gpus.append(GpuInfo(name=name, vendor="nvidia", vram_mb=vram_mb, backend="vulkan"))
    return gpus


# ─── Détection Windows ───────────────────────────────────────────────────────

def _win32_probe_ram() -> tuple[int, int]:
    class _MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    ms = _MEMORYSTATUSEX()
    ms.dwLength = ctypes.sizeof(ms)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
        return (int(ms.ullTotalPhys // (1024 * 1024)), int(ms.ullAvailPhys // (1024 * 1024)))
    return (0, 0)


def _win32_probe_physical_cores(logical: int) -> int:
    try:
        kernel32 = ctypes.windll.kernel32
        length = ctypes.c_ulong(0)
        # RelationProcessorCore = 0
        kernel32.GetLogicalProcessorInformationEx(0, None, ctypes.byref(length))
        if length.value == 0:
            return max(1, logical // 2)
        buf = (ctypes.c_byte * length.value)()
        if not kernel32.GetLogicalProcessorInformationEx(0, buf, ctypes.byref(length)):
            return max(1, logical // 2)
        offset = 0
        cores = 0
        raw = bytes(buf)
        while offset + 8 <= length.value:
            relationship = int.from_bytes(raw[offset : offset + 4], "little")
            size = int.from_bytes(raw[offset + 4 : offset + 8], "little")
            if size <= 0:
                break
            if relationship == 0:
                cores += 1
            offset += size
        if cores > 0:
            return cores
    except Exception:
        pass
    return max(1, logical // 2)


def _win32_probe_avx2() -> bool:
    try:
        return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(_WIN_PF_AVX2_INSTRUCTIONS_AVAILABLE))
    except Exception:
        return False


def _win32_probe_battery() -> BatteryInfo:
    class _SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", ctypes.c_byte),
            ("BatteryFlag", ctypes.c_byte),
            ("BatteryLifePercent", ctypes.c_byte),
            ("SystemStatusFlag", ctypes.c_byte),
            ("BatteryLifeTime", ctypes.c_ulong),
            ("BatteryFullLifeTime", ctypes.c_ulong),
        ]

    try:
        ps = _SYSTEM_POWER_STATUS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(ps)):
            return BatteryInfo(present=False, source="win32")
        flag = int(ps.BatteryFlag) & 0xFF
        no_bat = bool(flag == _WIN_BATTERY_FLAG_NO_SYSTEM_BATTERY or flag == 0xFF)
        ac_raw = int(ps.ACLineStatus) & 0xFF
        plugged: Optional[bool] = True if ac_raw == 1 else (False if ac_raw == 0 else None)
        pct_raw = int(ps.BatteryLifePercent) & 0xFF
        percent: Optional[int] = pct_raw if (not no_bat and 0 <= pct_raw <= 100) else None
        power_saver = bool(int(ps.SystemStatusFlag) & 1)
        return BatteryInfo(
            present=not no_bat,
            percent=percent,
            plugged=plugged,
            power_saver=power_saver,
            source="win32",
        )
    except Exception:
        return BatteryInfo(present=False, source="win32")


def _win32_probe_gpus() -> list[GpuInfo]:
    gpus: list[GpuInfo] = []
    seen: set[tuple[str, int]] = set()
    try:
        import ctypes.wintypes as wt

        import comtypes
        from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

        class _DXGI_ADAPTER_DESC1(ctypes.Structure):
            _fields_ = [
                ("Description", wt.WCHAR * 128),
                ("VendorId", wt.UINT),
                ("DeviceId", wt.UINT),
                ("SubSysId", wt.UINT),
                ("Revision", wt.UINT),
                ("DedicatedVideoMemory", ctypes.c_size_t),
                ("DedicatedSystemMemory", ctypes.c_size_t),
                ("SharedSystemMemory", ctypes.c_size_t),
                ("AdapterLuid_Low", wt.DWORD),
                ("AdapterLuid_High", wt.LONG),
                ("Flags", wt.UINT),
            ]

        class _IDXGIObject(IUnknown):
            _iid_ = GUID("{aec22fb8-76f3-4639-9be0-28eb43a67a2e}")
            _methods_ = [
                COMMETHOD([], HRESULT, "SetPrivateData"),
                COMMETHOD([], HRESULT, "SetPrivateDataInterface"),
                COMMETHOD([], HRESULT, "GetPrivateData"),
                COMMETHOD([], HRESULT, "GetParent"),
            ]

        class _IDXGIAdapter(_IDXGIObject):
            _iid_ = GUID("{2411e7e1-12ac-4ccf-bd14-9798e8534dc0}")
            _methods_ = [
                COMMETHOD([], HRESULT, "EnumOutputs"),
                COMMETHOD([], HRESULT, "GetDesc"),
                COMMETHOD([], HRESULT, "CheckInterfaceSupport"),
            ]

        class _IDXGIAdapter1(_IDXGIAdapter):
            _iid_ = GUID("{29038f61-3839-4626-91fd-086879011a05}")
            _methods_ = [
                COMMETHOD([], HRESULT, "GetDesc1", (["out"], ctypes.POINTER(_DXGI_ADAPTER_DESC1), "pDesc")),
            ]

        class _IDXGIFactory(_IDXGIObject):
            _iid_ = GUID("{7b7166ec-21c7-44ae-b21a-c9ae321ae369}")
            _methods_ = [
                COMMETHOD([], HRESULT, "EnumAdapters"),
                COMMETHOD([], HRESULT, "MakeWindowAssociation"),
                COMMETHOD([], HRESULT, "GetWindowAssociation"),
                COMMETHOD([], HRESULT, "CreateSwapChain"),
                COMMETHOD([], HRESULT, "CreateSoftwareAdapter"),
            ]

        class _IDXGIFactory1(_IDXGIFactory):
            _iid_ = GUID("{770aae78-f26f-4dba-a829-253c83d1b387}")
            _methods_ = [
                COMMETHOD(
                    [],
                    HRESULT,
                    "EnumAdapters1",
                    (["in"], wt.UINT, "Adapter"),
                    (["out"], ctypes.POINTER(ctypes.POINTER(_IDXGIAdapter1)), "ppAdapter"),
                ),
                COMMETHOD([], wt.BOOL, "IsCurrent"),
            ]

        dxgi = ctypes.WinDLL("dxgi")
        factory = ctypes.POINTER(_IDXGIFactory1)()
        iid = _IDXGIFactory1._iid_
        hr = dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory))
        if hr == 0 and factory:
            idx = 0
            while idx < 16:
                try:
                    adapter = factory.EnumAdapters1(idx)
                    desc = adapter.GetDesc1()
                    idx += 1
                    if int(desc.Flags) & _DXGI_ADAPTER_FLAG_SOFTWARE:
                        continue
                    name = str(desc.Description or "").strip()
                    vram_mb = int(desc.DedicatedVideoMemory // (1024 * 1024))
                    vendor = _VENDOR_ID_MAP.get(int(desc.VendorId), "unknown")
                    key = (name.lower(), vram_mb)
                    if name and key not in seen:
                        seen.add(key)
                        backend = "vulkan" if vram_mb >= 2048 else "cpu"
                        gpus.append(GpuInfo(name=name, vendor=vendor, vram_mb=vram_mb, backend=backend))
                except comtypes.COMError:
                    break
    except Exception:
        pass

    if not any(g.vendor == "nvidia" and g.vram_mb > 0 for g in gpus):
        for nv in _parse_nvidia_smi():
            if not any(g.name.lower() == nv.name.lower() for g in gpus):
                gpus.append(nv)
    return gpus


# ─── Détection Linux ─────────────────────────────────────────────────────────

def _linux_probe_ram() -> tuple[int, int]:
    total_kb = 0
    avail_kb = 0
    free_kb = 0
    buffers_kb = 0
    cached_kb = 0
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if ":" not in line:
                continue
            key, rest = line.split(":", 1)
            m = re.search(r"(\d+)", rest)
            if not m:
                continue
            val = int(m.group(1))
            if key == "MemTotal":
                total_kb = val
            elif key == "MemAvailable":
                avail_kb = val
            elif key == "MemFree":
                free_kb = val
            elif key == "Buffers":
                buffers_kb = val
            elif key == "Cached":
                cached_kb = val
    except OSError:
        return (0, 0)
    if avail_kb == 0:
        avail_kb = free_kb + buffers_kb + cached_kb
    return (total_kb // 1024, avail_kb // 1024)


def _linux_probe_cpu() -> tuple[int, bool]:
    logical = os.cpu_count() or 1
    has_avx2 = False
    core_pairs: set[tuple[str, str]] = set()
    try:
        raw = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace")
        phys_id = "0"
        core_id = ""
        for line in raw.splitlines():
            if not line.strip():
                if core_id:
                    core_pairs.add((phys_id, core_id))
                phys_id = "0"
                core_id = ""
                continue
            if ":" not in line:
                continue
            k, v = [p.strip() for p in line.split(":", 1)]
            if k == "flags" and "avx2" in v.split():
                has_avx2 = True
            elif k == "physical id":
                phys_id = v
            elif k == "core id":
                core_id = v
        if core_id:
            core_pairs.add((phys_id, core_id))
    except OSError:
        pass
    physical = len(core_pairs) if core_pairs else max(1, logical // 2)
    return (max(1, physical), has_avx2)


def _linux_probe_battery() -> BatteryInfo:
    ps_dir = Path("/sys/class/power_supply")
    if not ps_dir.exists():
        return BatteryInfo(present=False, source="sysfs")
    try:
        entries = list(ps_dir.iterdir())
    except OSError:
        return BatteryInfo(present=False, source="sysfs")

    present = False
    percent: Optional[int] = None
    plugged: Optional[bool] = None
    power_saver = False

    for entry in entries:
        name = entry.name.upper()
        try:
            ptype = (entry / "type").read_text(encoding="utf-8").strip().lower()
        except OSError:
            ptype = ""
        if ptype == "battery" or name.startswith("BAT"):
            present = True
            try:
                cap = int((entry / "capacity").read_text(encoding="utf-8").strip())
                percent = max(0, min(100, cap))
            except (OSError, ValueError):
                pass
            if plugged is None:
                try:
                    st = (entry / "status").read_text(encoding="utf-8").strip().lower()
                    if st in ("charging", "full"):
                        plugged = True
                    elif st == "discharging":
                        plugged = False
                except OSError:
                    pass
        elif ptype == "mains" or name.startswith(("AC", "ADP")):
            try:
                online = (entry / "online").read_text(encoding="utf-8").strip()
                if online == "1":
                    plugged = True
                elif online == "0" and plugged is None:
                    plugged = False
            except OSError:
                pass

    try:
        prof = Path("/sys/firmware/acpi/platform_profile").read_text(encoding="utf-8").strip().lower()
        if prof == "low-power":
            power_saver = True
    except OSError:
        pass

    if not power_saver and shutil.which("powerprofilesctl") is not None:
        out = _run_quiet_cmd(["powerprofilesctl", "get"], timeout_s=1.5).strip().lower()
        if out == "power-saver":
            power_saver = True

    return BatteryInfo(
        present=present,
        percent=percent,
        plugged=plugged,
        power_saver=power_saver,
        source="sysfs",
    )


def _linux_probe_gpus() -> list[GpuInfo]:
    gpus = _parse_nvidia_smi()
    drm_dir = Path("/sys/class/drm")
    if drm_dir.exists():
        try:
            for card in sorted(drm_dir.glob("card[0-9]*")):
                if not re.fullmatch(r"card\d+", card.name):
                    continue
                dev = card / "device"
                vendor_file = dev / "vendor"
                if not vendor_file.exists():
                    continue
                try:
                    vendor_int = int(vendor_file.read_text(encoding="utf-8").strip(), 16)
                except (OSError, ValueError):
                    continue
                vendor = _VENDOR_ID_MAP.get(vendor_int, "unknown")
                if vendor == "nvidia" and any(g.vendor == "nvidia" for g in gpus):
                    continue
                vram_mb = 0
                vram_file = dev / "mem_info_vram_total"
                if vram_file.exists():
                    try:
                        vram_mb = int(vram_file.read_text(encoding="utf-8").strip()) // (1024 * 1024)
                    except (OSError, ValueError):
                        pass
                name = f"GPU {vendor.upper()}" if vendor != "unknown" else card.name
                backend = "vulkan" if vram_mb >= 2048 else "cpu"
                gpus.append(GpuInfo(name=name, vendor=vendor, vram_mb=vram_mb, backend=backend))
        except OSError:
            pass
    return gpus


# ─── Détection macOS ─────────────────────────────────────────────────────────

def _darwin_probe_ram() -> tuple[int, int]:
    total_mb = 0
    raw_total = _run_quiet_cmd(["sysctl", "-n", "hw.memsize"]).strip()
    if raw_total.isdigit():
        total_mb = int(raw_total) // (1024 * 1024)
    avail_mb = total_mb // 2
    vm_out = _run_quiet_cmd(["vm_stat"])
    if vm_out:
        m_page = re.search(r"page size of (\d+) bytes", vm_out)
        page_size = int(m_page.group(1)) if m_page else 4096
        free_pages = 0
        for label in ("Pages free", "Pages inactive", "Pages speculative"):
            m = re.search(rf"{label}:\s+(\d+)", vm_out)
            if m:
                free_pages += int(m.group(1))
        if free_pages > 0:
            avail_mb = (free_pages * page_size) // (1024 * 1024)
    return (total_mb, avail_mb)


def _darwin_probe_cpu() -> tuple[int, bool]:
    raw_phys = _run_quiet_cmd(["sysctl", "-n", "hw.physicalcpu"]).strip()
    phys = int(raw_phys) if raw_phys.isdigit() else max(1, (os.cpu_count() or 2) // 2)
    avx2_raw = _run_quiet_cmd(["sysctl", "-n", "hw.optional.avx2_0"]).strip()
    return (max(1, phys), avx2_raw == "1")


def _darwin_probe_battery() -> BatteryInfo:
    out = _run_quiet_cmd(["pmset", "-g", "batt"])
    if not out or "InternalBattery" not in out:
        return BatteryInfo(present=False, source="pmset")
    m_pct = re.search(r"(\d+)%", out)
    pct = int(m_pct.group(1)) if m_pct else None
    plugged = "AC Power" in out
    return BatteryInfo(present=True, percent=pct, plugged=plugged, power_saver=False, source="pmset")


# ─── Recommandation pure & résumé français ───────────────────────────────────

def select_primary_gpu(gpus: list[GpuInfo]) -> Optional[GpuInfo]:
    if not gpus:
        return None
    ranked = sorted(
        gpus,
        key=lambda g: (g.vram_mb, 1 if g.vendor in ("nvidia", "amd", "apple") else 0),
        reverse=True,
    )
    return ranked[0]


def recommend_local_tier(
    *,
    ram_total_mb: int,
    ram_available_mb: int,
    cpu_physical_cores: int,
    has_avx2: bool,
    arch: str = "x64",
    os_name: str = "",
    gpu_vram_mb: int = 0,
) -> tuple[str, str, list[str]]:
    """Calcule `(recommended_tier, recommended_backend, warnings_fr)` de manière pure et testable."""
    warnings: list[str] = []
    os_low = (os_name or "").lower()
    is_mac_arm = os_low == "darwin" and arch == "arm64"

    if arch == "x64" and not has_avx2:
        warnings.append(
            "Votre processeur ne prend pas en charge AVX2 : la correction classique (sans IA) est recommandée."
        )
        return ("classique", "cpu", warnings)

    if is_mac_arm:
        backend = "metal"
    elif gpu_vram_mb >= 3000:
        backend = "vulkan"
    else:
        backend = "cpu"

    if ram_total_mb < 6500 or ram_available_mb < 2200:
        if ram_total_mb < 6500:
            warnings.append("Moins de 6,5 Go de mémoire vive détectés : la correction classique est la plus fluide.")
        else:
            warnings.append("Mémoire vive libre faible actuellement : fermez des applications pour l'IA locale.")
        return ("classique", "cpu", warnings)

    if (
        (gpu_vram_mb >= 4000 and ram_total_mb >= 12000)
        or (is_mac_arm and ram_total_mb >= 15000)
        or (ram_total_mb >= 15000 and ram_available_mb >= 6000 and cpu_physical_cores >= 6)
    ):
        return ("puissant", backend, warnings)

    return ("equilibre", backend, warnings)


def build_hardware_summary_fr(profile: HardwareProfile) -> str:
    """Construit une phrase lisible et sans jargon pour l'utilisateur."""
    parts: list[str] = []
    if profile.ram_total_mb > 0:
        if profile.ram_available_mb > 0:
            parts.append(f"{_format_gb(profile.ram_total_mb)} RAM ({_format_gb(profile.ram_available_mb)} libre)")
        else:
            parts.append(f"{_format_gb(profile.ram_total_mb)} RAM")
    if profile.cpu_physical_cores > 0:
        word = "cœur" if profile.cpu_physical_cores == 1 else "cœurs"
        parts.append(f"{profile.cpu_physical_cores} {word}")
    if profile.primary_gpu and profile.primary_gpu.vram_mb >= 2000:
        v_label = profile.primary_gpu.vendor.upper() if profile.primary_gpu.vendor != "unknown" else "GPU"
        parts.append(f"GPU {v_label} {_format_gb(profile.primary_gpu.vram_mb)}")

    specs = ", ".join(parts) if parts else "configuration standard"
    rec_label = LOCAL_TIER_LABELS.get(profile.recommended_tier, profile.recommended_tier)
    return f"PC détecté : {specs} → {rec_label} recommandée."


def probe_battery() -> dict[str, Any]:
    """Retourne un dictionnaire léger compatible avec `HybridRouter(battery_probe=...)`."""
    if sys.platform == "win32":
        info = _win32_probe_battery()
    elif sys.platform.startswith("linux"):
        info = _linux_probe_battery()
    elif sys.platform == "darwin":
        info = _darwin_probe_battery()
    else:
        info = BatteryInfo(present=False, source="unknown")
    return info.to_dict()


def probe_hardware(
    models_dir: Optional[Path] = None,
    tier_override: str = "auto",
) -> HardwareProfile:
    """Exécute la sonde matériel complète sur Windows, Linux ou macOS."""
    arch = _normalize_arch()
    logical = max(1, os.cpu_count() or 1)
    gpus: list[GpuInfo] = []

    if sys.platform == "win32":
        ram_total_mb, ram_avail_mb = _win32_probe_ram()
        physical = _win32_probe_physical_cores(logical)
        has_avx2 = _win32_probe_avx2()
        gpus = _win32_probe_gpus()
        battery = _win32_probe_battery()
    elif sys.platform.startswith("linux"):
        ram_total_mb, ram_avail_mb = _linux_probe_ram()
        physical, has_avx2 = _linux_probe_cpu()
        gpus = _linux_probe_gpus()
        battery = _linux_probe_battery()
    elif sys.platform == "darwin":
        ram_total_mb, ram_avail_mb = _darwin_probe_ram()
        physical, has_avx2 = _darwin_probe_cpu()
        if arch == "arm64":
            gpus = [GpuInfo(name="Apple Silicon (Unified Memory)", vendor="apple", vram_mb=ram_total_mb // 2, backend="metal")]
        battery = _darwin_probe_battery()
    else:
        ram_total_mb, ram_avail_mb = (0, 0)
        physical, has_avx2 = (max(1, logical // 2), False)
        battery = BatteryInfo(present=False, source="unknown")

    primary_gpu = select_primary_gpu(gpus)
    gpu_vram_mb = primary_gpu.vram_mb if primary_gpu else 0
    rec_tier, rec_backend, warnings = recommend_local_tier(
        ram_total_mb=ram_total_mb,
        ram_available_mb=ram_avail_mb,
        cpu_physical_cores=physical,
        has_avx2=has_avx2,
        arch=arch,
        os_name=sys.platform,
        gpu_vram_mb=gpu_vram_mb,
    )

    override = str(tier_override or "auto").strip().lower()
    effective_tier = override if override in LOCAL_TIERS else rec_tier

    disk_free_mb = _get_disk_free_mb(models_dir)
    if disk_free_mb and disk_free_mb < 1800 and rec_tier != "classique":
        warnings.append(
            f"Espace disque libre faible ({_format_gb(disk_free_mb)}) : choisissez un autre disque ou la correction classique."
        )

    profile = HardwareProfile(
        os_name=sys.platform,
        arch=arch,
        ram_total_mb=ram_total_mb,
        ram_available_mb=ram_avail_mb,
        cpu_logical_cores=logical,
        cpu_physical_cores=physical,
        has_avx2=has_avx2,
        gpus=gpus,
        primary_gpu=primary_gpu,
        battery=battery,
        disk_free_mb=disk_free_mb,
        models_dir=str(models_dir) if models_dir is not None else "",
        recommended_tier=rec_tier,
        recommended_backend=rec_backend,
        effective_tier=effective_tier,
        warnings_fr=warnings,
    )
    profile.summary_fr = build_hardware_summary_fr(profile)
    return profile
