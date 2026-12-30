"""Gestionnaire IA locale 1-clic : manifeste, installation `llama-server`, sous-processus isolé & idle unload."""

from __future__ import annotations

import atexit
import ctypes
import json
import os
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import threading
import time
import weakref
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional

import httpx

from tuxthographe.core.error_catalog import TuxCatalogError
from tuxthographe.core.hardware_probe import HardwareProfile, probe_hardware
from tuxthographe.core.http_transport import HTTPTransport
from tuxthographe.core.model_downloader import (
    DownloadHandle,
    DownloadProgress,
    ModelDownloader,
    delete_local_models,
    get_storage_usage,
    move_models_directory,
)
from tuxthographe.core.network_probe import NetworkProbe
from tuxthographe.engines.grammalecte_engine import (
    GrammalecteEngine,
    install_grammalecte,
    is_grammalecte_installed,
)
from tuxthographe.engines.openai_compat import OpenAICompatibleEngine
from tuxthographe.llm_common import CorrectionResult, preserve_surrounding_whitespace

_WIN_CREATE_NO_WINDOW = 0x08000000
_WIN_CREATE_NEW_PROCESS_GROUP = 0x00000200
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

from tuxthographe.config import resolve_resource_path

_DEFAULT_MANIFEST_PATH = resolve_resource_path("models_manifest.json")
_NGRAM_UNSUPPORTED_MARKERS = ("unknown argument", "invalid argument", "unrecognized", "spec-type", "ngram-mod")
_OOM_MARKERS = ("out of memory", "failed to allocate", "bad_alloc", "cuda oom", "cannot allocate memory")


# ─── Win32 Job Object (anti-zombie noyau) ────────────────────────────────────

class _Win32JobObject:
    """Attache un sous-processus à un Job Object Windows détruit automatiquement à la fermeture du parent."""

    def __init__(self) -> None:
        self._handle: int = 0
        if sys.platform != "win32":
            return
        try:
            import ctypes.wintypes as wt

            class _IO_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("ReadOperationCount", ctypes.c_ulonglong),
                    ("WriteOperationCount", ctypes.c_ulonglong),
                    ("OtherOperationCount", ctypes.c_ulonglong),
                    ("ReadTransferCount", ctypes.c_ulonglong),
                    ("WriteTransferCount", ctypes.c_ulonglong),
                    ("OtherTransferCount", ctypes.c_ulonglong),
                ]

            class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wt.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wt.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wt.DWORD),
                    ("SchedulingClass", wt.DWORD),
                ]

            class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
                    ("IoInfo", _IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wt.LPCWSTR]
            k32.CreateJobObjectW.restype = wt.HANDLE
            k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
            k32.SetInformationJobObject.restype = wt.BOOL
            k32.CloseHandle.argtypes = [wt.HANDLE]
            k32.CloseHandle.restype = wt.BOOL

            handle = k32.CreateJobObjectW(None, None)
            if not handle:
                return
            info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            ok = k32.SetInformationJobObject(
                handle,
                _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
            if not ok:
                k32.CloseHandle(handle)
                return
            self._handle = int(handle)
            self._k32 = k32
        except Exception:
            self._handle = 0

    def assign(self, proc: subprocess.Popen[Any]) -> bool:
        if sys.platform != "win32" or not self._handle:
            return False
        try:
            import ctypes.wintypes as wt

            self._k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
            self._k32.AssignProcessToJobObject.restype = wt.BOOL
            proc_handle = getattr(proc, "_handle", None)
            if not proc_handle:
                return False
            return bool(self._k32.AssignProcessToJobObject(wt.HANDLE(self._handle), wt.HANDLE(int(proc_handle))))
        except Exception:
            return False

    def close(self) -> None:
        if sys.platform != "win32" or not self._handle:
            return
        try:
            import ctypes.wintypes as wt

            self._k32.CloseHandle(wt.HANDLE(self._handle))
        except Exception:
            pass
        finally:
            self._handle = 0


# ─── Chargement manifeste & sélection runtime ────────────────────────────────

def load_models_manifest(manifest_path: Optional[Path] = None) -> dict[str, Any]:
    """Charge `models_manifest.json` depuis le chemin fourni ou la racine du projet/bundle."""
    path = Path(manifest_path) if manifest_path is not None else resolve_resource_path("models_manifest.json")
    if not path.exists():
        return {"manifest_version": 1, "tiers": {}, "models": [], "runtimes": {"assets": {}}}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {"manifest_version": 1, "tiers": {}, "models": [], "runtimes": {"assets": {}}}
    return raw


def get_manifest_models(
    tier: Optional[str] = None,
    *,
    include_advanced: bool = True,
    manifest: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    data = manifest if manifest is not None else load_models_manifest()
    models = list(data.get("models") or [])
    out: list[dict[str, Any]] = []
    target_tier = (tier or "").strip().lower()
    for m in models:
        if not isinstance(m, dict):
            continue
        if target_tier and str(m.get("tier", "")).lower() != target_tier:
            continue
        if not include_advanced and bool(m.get("advanced_only", False)):
            continue
        out.append(dict(m))
    return out


def get_manifest_model_by_id(model_id: str, manifest: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
    target = (model_id or "").strip().lower()
    if not target:
        return None
    for m in get_manifest_models(manifest=manifest):
        if str(m.get("id", "")).strip().lower() == target:
            return m
    return None


def get_recommended_model_for_tier(
    tier: str,
    manifest: Optional[dict[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    models = get_manifest_models(tier=tier, include_advanced=True, manifest=manifest)
    for m in models:
        if bool(m.get("recommended", False)):
            return m
    return models[0] if models else None


def select_runtime_asset(
    hw_profile: Optional[HardwareProfile] = None,
    manifest: Optional[dict[str, Any]] = None,
) -> tuple[str, Optional[dict[str, Any]]]:
    """Sélectionne la clé et l'entrée runtime `llama-server` adaptée à l'OS/Matériel."""
    data = manifest if manifest is not None else load_models_manifest()
    assets = ((data.get("runtimes") or {}).get("assets") or {})
    hw = hw_profile or probe_hardware()

    os_prefix = "windows" if hw.os_name == "win32" else ("macos" if hw.os_name == "darwin" else "linux")
    arch = hw.arch if hw.arch in ("x64", "arm64") else "x64"
    backend = hw.recommended_backend if hw.recommended_backend in ("vulkan", "metal", "cpu") else "cpu"

    candidates = [
        f"{os_prefix}-{arch}-{backend}",
        f"{os_prefix}-{arch}-cpu",
    ]
    for key in candidates:
        if key in assets and isinstance(assets[key], dict):
            return (key, dict(assets[key]))
    return (candidates[0], None)


# ─── Extraction sécurisée d'archives runtime ─────────────────────────────────

def _extract_runtime_archive(archive_path: Path, target_dir: Path, binary_name: str) -> Path:
    dest_root = Path(target_dir).expanduser().resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    name_low = archive_path.name.lower()

    if name_low.endswith(".zip"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            for info in zf.infolist():
                member = Path(info.filename)
                if member.is_absolute() or ".." in member.parts:
                    raise RuntimeError(f"Entrée ZIP dangereuse refusée : {info.filename}")
                out_path = (dest_root / member).resolve()
                try:
                    out_path.relative_to(dest_root)
                except ValueError as exc:
                    raise RuntimeError(f"Extraction ZIP hors cible refusée : {info.filename}") from exc
                if info.is_dir():
                    out_path.mkdir(parents=True, exist_ok=True)
                else:
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src, out_path.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
    elif name_low.endswith((".tar.gz", ".tgz")):
        pending_links: list[tuple[str, Path, Path, str]] = []
        with tarfile.open(archive_path, "r:gz") as tf:
            for member in tf.getmembers():
                mpath = Path(member.name)
                if mpath.is_absolute() or ".." in mpath.parts:
                    raise RuntimeError(f"Entrée TAR dangereuse refusée : {member.name}")
                out_path = (dest_root / mpath).resolve()
                try:
                    out_path.relative_to(dest_root)
                except ValueError as exc:
                    raise RuntimeError(f"Extraction TAR hors cible refusée : {member.name}") from exc
                if member.issym() or member.islnk():
                    link_raw = str(member.linkname or "")
                    link_path = Path(link_raw)
                    if not link_raw or link_path.is_absolute():
                        raise RuntimeError(f"Entrée TAR dangereuse refusée : {member.name}")
                    resolved_target = (
                        (out_path.parent / link_path).resolve()
                        if member.issym()
                        else (dest_root / link_path).resolve()
                    )
                    try:
                        resolved_target.relative_to(dest_root)
                    except ValueError as exc:
                        raise RuntimeError(f"Entrée TAR dangereuse refusée : {member.name}") from exc
                    pending_links.append(
                        ("sym" if member.issym() else "hard", out_path, resolved_target, link_raw)
                    )
                elif member.isdir():
                    out_path.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    src = tf.extractfile(member)
                    if src is not None:
                        with src, out_path.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
        for kind, out_path, resolved_target, link_raw in pending_links:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            if out_path.exists() or out_path.is_symlink():
                out_path.unlink()
            if kind == "sym":
                os.symlink(link_raw, out_path)
            else:
                os.link(resolved_target, out_path)
    else:
        raise RuntimeError(f"Format d'archive runtime non supporté : {archive_path.name}")

    # Localise le binaire `llama-server` (parfois encapsulé dans un sous-dossier `build/bin/`)
    found: Optional[Path] = None
    for candidate in dest_root.rglob(binary_name):
        if candidate.is_file():
            found = candidate
            break
    if found is None:
        raise RuntimeError(f"Binaire '{binary_name}' introuvable après extraction.")

    if sys.platform != "win32":
        try:
            mode = found.stat().st_mode
            found.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError:
            pass
    return found


def find_llama_server_binary(models_dir: Path) -> Optional[Path]:
    """Localise un binaire `llama-server` déjà installé dans `<models_dir>/runtime/`."""
    runtime_dir = Path(models_dir).expanduser() / "runtime"
    bin_name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    if not runtime_dir.exists():
        return None
    for cand in runtime_dir.rglob(bin_name):
        if cand.is_file():
            return cand
    return None


def _validate_manifest_filename(raw_name: Any) -> str:
    name = str(raw_name or "").strip()
    if (
        not name
        or name in (".", "..")
        or "/" in name
        or "\\" in name
        or Path(name).name != name
    ):
        raise ValueError(f"Nom de fichier manifeste invalide : {raw_name!r}")
    return name


def install_llama_runtime(
    models_dir: Path,
    *,
    hw_profile: Optional[HardwareProfile] = None,
    manifest: Optional[dict[str, Any]] = None,
    downloader: Optional[ModelDownloader] = None,
    allow_metered: bool = False,
    handle: Optional[DownloadHandle] = None,
    on_progress: Optional[Callable[[DownloadProgress], None]] = None,
) -> Path:
    """Télécharge et extrait le binaire officiel `llama-server` adapté au PC."""
    key, asset = select_runtime_asset(hw_profile=hw_profile, manifest=manifest)
    if asset is None:
        raise RuntimeError(f"Aucun runtime llama-server disponible pour '{key}'.")
    base = Path(models_dir).expanduser()
    dl = downloader or ModelDownloader()
    safe_filename = _validate_manifest_filename(asset.get("filename"))
    archive_dest = base / "_cache" / safe_filename
    archive_path = dl.download(
        str(asset["url"]),
        archive_dest,
        item_id=f"runtime:{key}",
        expected_size_bytes=int(asset.get("size_bytes", 0)),
        expected_sha256=str(asset.get("sha256", "")),
        allow_metered=allow_metered,
        handle=handle,
        on_progress=on_progress,
    )
    binary = _extract_runtime_archive(archive_path, base / "runtime", str(asset.get("binary_name", "llama-server")))
    try:
        archive_path.unlink(missing_ok=True)
        cache_dir = archive_dest.parent
        if cache_dir.exists() and not any(cache_dir.iterdir()):
            cache_dir.rmdir()
    except OSError:
        pass
    return binary


def install_local_model(
    model_entry: dict[str, Any],
    models_dir: Path,
    *,
    downloader: Optional[ModelDownloader] = None,
    allow_metered: bool = False,
    handle: Optional[DownloadHandle] = None,
    on_progress: Optional[Callable[[DownloadProgress], None]] = None,
) -> Path:
    """Télécharge un fichier `.gguf` vérifié SHA-256 dans `<models_dir>/gguf/`."""
    base = Path(models_dir).expanduser()
    safe_filename = _validate_manifest_filename(model_entry.get("filename"))
    dest = base / "gguf" / safe_filename
    dl = downloader or ModelDownloader()
    return dl.download(
        str(model_entry["url"]),
        dest,
        item_id=str(model_entry.get("id", dest.name)),
        expected_size_bytes=int(model_entry.get("size_bytes", 0)),
        expected_sha256=str(model_entry.get("sha256", "")),
        allow_metered=allow_metered,
        handle=handle,
        on_progress=on_progress,
    )


def _pick_free_localhost_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _atexit_stop_runtime(ref: "weakref.ReferenceType[LocalLlamaRuntime]") -> None:
    rt = ref()
    if rt is not None:
        try:
            rt.stop()
        except Exception:
            pass


# ─── Sous-processus isolé `llama-server` ─────────────────────────────────────

class LocalLlamaRuntime:
    """Pilote `llama-server` sur `127.0.0.1:<port>` avec Bearer token, ngram-mod et idle unload."""

    def __init__(
        self,
        *,
        idle_unload_s: float = 300.0,
        startup_timeout_s: float = 45.0,
        on_status_toast: Optional[Callable[[str, str], None]] = None,
        command_builder: Optional[Callable[[Path, Path, int, str, int, int, bool], list[str]]] = None,
    ) -> None:
        self._lock = threading.Lock()
        self._start_lock = threading.Lock()
        self.idle_unload_s = max(0.0, float(idle_unload_s))
        self.startup_timeout_s = max(1.0, float(startup_timeout_s))
        self._on_status_toast = on_status_toast
        self._command_builder = command_builder

        self._proc: Optional[subprocess.Popen[Any]] = None
        self._job: Optional[_Win32JobObject] = None
        self._port: int = 0
        self._token: str = ""
        self._model_path: Optional[Path] = None
        self._server_binary: Optional[Path] = None
        self._last_used_at: float = 0.0
        self._in_flight: int = 0
        self._idle_timer: Optional[threading.Timer] = None
        self._stderr_tail: list[str] = []
        self._stderr_thread: Optional[threading.Thread] = None
        self._used_cpu_fallback: bool = False

        atexit.register(_atexit_stop_runtime, weakref.ref(self))

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    @property
    def port(self) -> int:
        with self._lock:
            return self._port

    @property
    def token(self) -> str:
        with self._lock:
            return self._token

    @property
    def base_url(self) -> str:
        with self._lock:
            return f"http://127.0.0.1:{self._port}/v1" if self._port else ""

    @property
    def pid(self) -> Optional[int]:
        with self._lock:
            return self._proc.pid if (self._proc is not None and self._proc.poll() is None) else None

    def set_idle_unload_s(self, seconds: float) -> None:
        with self._lock:
            self.idle_unload_s = max(0.0, float(seconds))
            if self._proc is not None and self._proc.poll() is None:
                self._schedule_idle_check_locked()

    def get_stderr_tail(self) -> str:
        with self._lock:
            return "\n".join(self._stderr_tail[-20:])

    def _build_cmd(
        self,
        server_binary: Path,
        model_path: Path,
        port: int,
        token: str,
        threads: int,
        gpu_layers: int,
        use_ngram_mod: bool,
    ) -> list[str]:
        if self._command_builder is not None:
            return self._command_builder(server_binary, model_path, port, token, threads, gpu_layers, use_ngram_mod)
        cmd = [
            str(server_binary),
            "-m", str(model_path),
            "--host", "127.0.0.1",
            "--port", str(port),
            "--api-key", token,
            "-c", "2048",
            "-t", str(max(1, int(threads))),
            "-ngl", str(max(0, int(gpu_layers))),
            "--cache-reuse", "256",
            "--no-webui",
        ]
        if use_ngram_mod:
            cmd.extend(["--spec-type", "ngram-mod"])
        return cmd

    def _read_stderr_loop(self, stream: Any) -> None:
        try:
            for raw in iter(stream.readline, b""):
                line = raw.decode("utf-8", errors="replace").strip()
                if line:
                    with self._lock:
                        self._stderr_tail.append(line)
                        if len(self._stderr_tail) > 60:
                            self._stderr_tail = self._stderr_tail[-40:]
        except Exception:
            pass
        finally:
            try:
                stream.close()
            except Exception:
                pass

    def _wait_healthy(self, proc: subprocess.Popen[Any], port: int, token: str) -> tuple[bool, str]:
        deadline = time.monotonic() + self.startup_timeout_s
        health_url = f"http://127.0.0.1:{port}/health"
        headers = {"Authorization": f"Bearer {token}"}
        with httpx.Client(timeout=2.0, trust_env=False) as client:
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    return (False, self.get_stderr_tail() or f"Processus arrêté (code {proc.returncode}).")
                try:
                    resp = client.get(health_url, headers=headers)
                    if resp.status_code == 200:
                        return (True, "")
                except Exception:
                    pass
                time.sleep(0.1)
        return (False, "Délai de démarrage du moteur local dépassé.")

    def _schedule_idle_check_locked(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None
        if self.idle_unload_s <= 0 or self._proc is None or self._proc.poll() is not None:
            return
        delay = max(0.05, self.idle_unload_s - (time.monotonic() - self._last_used_at))
        timer = threading.Timer(delay, self._check_idle_unload)
        timer.daemon = True
        self._idle_timer = timer
        timer.start()

    def _check_idle_unload(self) -> None:
        should_stop = False
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                return
            if self.idle_unload_s <= 0:
                return
            if self._in_flight > 0:
                self._schedule_idle_check_locked()
                return
            idle_for = time.monotonic() - self._last_used_at
            if idle_for >= self.idle_unload_s:
                should_stop = True
            else:
                self._schedule_idle_check_locked()
        if should_stop:
            self.stop()

    def mark_request_start(self) -> None:
        with self._lock:
            self._in_flight += 1
            self._last_used_at = time.monotonic()

    def mark_request_end(self) -> None:
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)
            self._last_used_at = time.monotonic()
            self._schedule_idle_check_locked()

    def _spawn_once(
        self,
        server_binary: Path,
        model_path: Path,
        threads: int,
        gpu_layers: int,
        use_ngram_mod: bool,
    ) -> tuple[bool, str]:
        port = _pick_free_localhost_port()
        token = secrets.token_urlsafe(32)
        cmd = self._build_cmd(server_binary, model_path, port, token, threads, gpu_layers, use_ngram_mod)

        kwargs: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.PIPE,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = _WIN_CREATE_NO_WINDOW | _WIN_CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True

        with self._lock:
            self._stderr_tail = []

        proc = subprocess.Popen(cmd, **kwargs)
        job: Optional[_Win32JobObject] = None
        t: Optional[threading.Thread] = None
        try:
            job = _Win32JobObject() if sys.platform == "win32" else None
            if job is not None:
                job.assign(proc)

            if proc.stderr is not None:
                t = threading.Thread(target=self._read_stderr_loop, args=(proc.stderr,), name="TuxLlamaStderr", daemon=True)
                t.start()

            ok, err_text = self._wait_healthy(proc, port, token)
        except BaseException:
            self._terminate_proc(proc, job)
            if t is not None:
                t.join(timeout=1.0)
            raise
        if not ok:
            self._terminate_proc(proc, job)
            if t is not None:
                t.join(timeout=1.0)
            final_stderr = self.get_stderr_tail()
            return (False, final_stderr or err_text)

        with self._lock:
            self._proc = proc
            self._job = job
            self._port = port
            self._token = token
            self._model_path = model_path
            self._server_binary = server_binary
            self._stderr_thread = t
            self._last_used_at = time.monotonic()
            self._schedule_idle_check_locked()
        return (True, "")

    def ensure_started(
        self,
        server_binary: Path,
        model_path: Path,
        *,
        threads: int = 4,
        gpu_layers: int = 0,
        mark_in_flight: bool = False,
    ) -> tuple[str, str]:
        """Démarre (ou réutilise) `llama-server` et retourne `(base_url, bearer_token)`."""
        with self._start_lock:
            with self._lock:
                if (
                    self._proc is not None
                    and self._proc.poll() is None
                    and self._model_path == model_path
                    and self._server_binary == server_binary
                ):
                    self._last_used_at = time.monotonic()
                    if mark_in_flight:
                        self._in_flight += 1
                    return (f"http://127.0.0.1:{self._port}/v1", self._token)

            # Modèle différent ou serveur arrêté
            self.stop()

            if self._on_status_toast is not None:
                try:
                    self._on_status_toast("Démarrage du moteur local… (3–5 s)", "working")
                except Exception:
                    pass

            self._used_cpu_fallback = False
            ok, err_text = self._spawn_once(server_binary, model_path, threads, gpu_layers, use_ngram_mod=True)
            if not ok:
                low = (err_text or "").lower()
                if any(m in low for m in _NGRAM_UNSUPPORTED_MARKERS):
                    ok, err_text = self._spawn_once(server_binary, model_path, threads, gpu_layers, use_ngram_mod=False)

            # Q3.6 : Repli automatique Vulkan -> CPU (-ngl 0) si le démarrage GPU échoue
            if not ok and gpu_layers > 0:
                ok, cpu_err = self._spawn_once(server_binary, model_path, threads, 0, use_ngram_mod=True)
                if not ok:
                    low_cpu = (cpu_err or "").lower()
                    if any(m in low_cpu for m in _NGRAM_UNSUPPORTED_MARKERS):
                        ok, cpu_err = self._spawn_once(server_binary, model_path, threads, 0, use_ngram_mod=False)
                if ok:
                    self._used_cpu_fallback = True
                else:
                    err_text = cpu_err or err_text

            if not ok:
                low = (err_text or "").lower()
                if any(m in low for m in _OOM_MARKERS):
                    raise TuxCatalogError("TUX-LOC-OOM", err_text[:260], provider="local_llm")
                raise TuxCatalogError("TUX-LOC-UNAVAIL", err_text[:260], provider="local_llm")

            with self._lock:
                if mark_in_flight:
                    self._in_flight += 1
                    self._last_used_at = time.monotonic()
                return (f"http://127.0.0.1:{self._port}/v1" if self._port else "", self._token)

    @staticmethod
    def _terminate_proc(proc: Optional[subprocess.Popen[Any]], job: Optional[_Win32JobObject]) -> None:
        if proc is not None and proc.poll() is None:
            try:
                if sys.platform == "win32":
                    proc.terminate()
                else:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                try:
                    if sys.platform == "win32":
                        proc.kill()
                    else:
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                try:
                    proc.wait(timeout=2.0)
                except Exception:
                    pass
        if proc is not None and proc.stderr is not None and not proc.stderr.closed:
            try:
                proc.stderr.close()
            except Exception:
                pass
        if job is not None:
            job.close()

    def stop(self) -> None:
        """Arrête proprement `llama-server` et libère le Job Object / timers."""
        with self._lock:
            timer = self._idle_timer
            self._idle_timer = None
            proc = self._proc
            job = self._job
            t = self._stderr_thread
            self._proc = None
            self._job = None
            self._port = 0
            self._token = ""
            self._model_path = None
            self._stderr_thread = None
        if timer is not None:
            timer.cancel()
        self._terminate_proc(proc, job)
        if t is not None and t.is_alive():
            t.join(timeout=1.0)


# ─── Moteur compatible HybridRouter pour IA locale GGUF ──────────────────────

class LocalLLMEngine:
    """Moteur local GGUF pilotant `LocalLlamaRuntime` + client OpenAI-compat SSE."""

    provider_id = "local_llm"
    engine_kind = "local_llm"

    def __init__(
        self,
        *,
        runtime: Optional[LocalLlamaRuntime] = None,
        server_binary: Optional[Path] = None,
        model_path: Optional[Path] = None,
        model_id: str = "",
        threads: int = 4,
        gpu_layers: int = 0,
        supports_no_think: bool = True,
        enabled: bool = True,
    ) -> None:
        self.runtime = runtime or LocalLlamaRuntime()
        self.server_binary = server_binary
        self.model_path = model_path
        self.model_id = model_id
        self.threads = max(1, int(threads))
        self.gpu_layers = max(0, int(gpu_layers))
        self.supports_no_think = bool(supports_no_think)
        self.enabled = bool(enabled)
        self._loopback_lock = threading.Lock()
        self._loopback_transport: Optional[HTTPTransport] = None

    def _get_loopback_transport(self) -> HTTPTransport:
        with self._loopback_lock:
            if self._loopback_transport is None:
                self._loopback_transport = HTTPTransport(http2=False, trust_env=False)
            return self._loopback_transport

    def configure(
        self,
        *,
        server_binary: Optional[Path],
        model_path: Optional[Path],
        model_id: str = "",
        threads: int = 4,
        gpu_layers: int = 0,
        supports_no_think: bool = True,
        idle_unload_s: Optional[float] = None,
    ) -> None:
        self.server_binary = server_binary
        self.model_path = model_path
        self.model_id = model_id
        self.threads = max(1, int(threads))
        self.gpu_layers = max(0, int(gpu_layers))
        self.supports_no_think = bool(supports_no_think)
        if idle_unload_s is not None:
            self.runtime.set_idle_unload_s(idle_unload_s)

    def is_available(self) -> bool:
        return bool(
            self.enabled
            and self.server_binary is not None
            and self.server_binary.exists()
            and self.model_path is not None
            and self.model_path.exists()
        )

    def process_text(
        self,
        text: str,
        mode_cfg: Any,
        system_prompt: str,
        timeout_s: Optional[float] = None,
        *,
        natural_style_cleanup: bool = True,
    ) -> CorrectionResult:
        if not self.is_available() or self.server_binary is None or self.model_path is None:
            raise TuxCatalogError(
                "TUX-LOC-UNAVAIL",
                "Aucun modèle IA local ou binaire llama-server installé.",
                provider="local_llm",
            )

        # Normalise CRLF -> LF (meilleure efficacité pour `--spec-type ngram-mod`)
        normalized_input = text.replace("\r\n", "\n").replace("\r", "\n")
        base_url, token = self.runtime.ensure_started(
            self.server_binary,
            self.model_path,
            threads=self.threads,
            gpu_layers=self.gpu_layers,
            mark_in_flight=True,
        )
        try:
            client = OpenAICompatibleEngine(
                api_key=token,
                base_url=base_url,
                transport=self._get_loopback_transport(),
            )
            extra_body: Optional[dict[str, Any]] = None
            if self.supports_no_think:
                extra_body = {"chat_template_kwargs": {"enable_thinking": False}}

            res, _metric = client.process_single_attempt(
                normalized_input,
                mode_cfg,
                system_prompt,
                api_key=token,
                key_index=0,
                timeout_s=max(float(timeout_s or 60.0), 60.0),
                ttft_timeout_s=20.0,
                natural_style_cleanup=natural_style_cleanup,
                extra_body=extra_body,
                is_local_runtime=True,
            )
            res.provider = "local_llm"
            res.engine_kind = "local_llm"
            if self.model_id:
                res.model = self.model_id
            if getattr(self.runtime, "_used_cpu_fallback", False):
                cpu_note = "Repli CPU (accélération GPU indisponible)"
                res.fallback_note = f"{cpu_note} — {res.fallback_note}" if res.fallback_note else cpu_note
            # Préserve les fins de ligne d'origine si l'utilisateur était en CRLF
            if "\r\n" in text and "\r\n" not in res.text:
                res.text = res.text.replace("\n", "\r\n")
            res.text = preserve_surrounding_whitespace(text, res.text)
            return res
        except Exception as exc:
            low = str(exc or "").lower()
            if any(m in low for m in _OOM_MARKERS):
                raise TuxCatalogError("TUX-LOC-OOM", str(exc)[:260], provider="local_llm") from exc
            raise
        finally:
            self.runtime.mark_request_end()

    def stop(self) -> None:
        with self._loopback_lock:
            tr = self._loopback_transport
            self._loopback_transport = None
        if tr is not None:
            try:
                tr.close()
            except Exception:
                pass
        self.runtime.stop()


def get_local_ai_status_snapshot(
    models_dir: Path,
    *,
    selected_model_id: str = "",
    manifest: Optional[dict[str, Any]] = None,
    is_running: bool = False,
) -> dict[str, Any]:
    """Calcule un instantané léger du statut IA locale sans lancer de runtime ni probe_hardware."""
    target_dir = Path(models_dir).expanduser()
    data = manifest if manifest is not None else load_models_manifest()
    usage = get_storage_usage(target_dir)
    gguf_dir = target_dir / "gguf"
    gram_installed = is_grammalecte_installed(target_dir)
    installed_ids: list[str] = []
    installed_llms: list[str] = []
    for m in get_manifest_models(manifest=data):
        if m.get("engine_kind") == "classic_no_ai":
            if gram_installed:
                installed_ids.append(str(m.get("id", "")))
            continue
        fpath = gguf_dir / str(m.get("filename", ""))
        if fpath.exists() and fpath.is_file():
            mid = str(m.get("id", ""))
            installed_ids.append(mid)
            installed_llms.append(mid)

    server_bin = find_llama_server_binary(target_dir)
    active_local = ""
    if server_bin is not None and installed_llms:
        sel = (selected_model_id or "").strip().lower()
        match = next((mid for mid in installed_llms if mid.lower() == sel), "") if sel else ""
        active_local = match or installed_llms[0]

    active_tier = ""
    if active_local:
        active_entry = get_manifest_model_by_id(active_local, manifest=data)
        if active_entry:
            active_tier = str(active_entry.get("tier") or "")
    elif gram_installed:
        active_tier = "classique"

    return {
        "models_dir": str(target_dir),
        "storage_used_bytes": usage["total_bytes"],
        "storage_used_label": usage["total_label"],
        "grammalecte_installed": gram_installed,
        "llama_runtime_installed": server_bin is not None,
        "llama_server_running": bool(is_running),
        "installed_models": installed_ids,
        "active_local_model": active_local,
        "active_tier": active_tier,
    }


# ─── Façade haut niveau `LocalAIManager` ─────────────────────────────────────

class LocalAIManager:
    """Coordonne sondes matériel/réseau, manifeste, téléchargeur, Grammalecte et IA locale GGUF."""

    def __init__(
        self,
        config: Any = None,
        *,
        models_dir: Optional[Path] = None,
        manifest_path: Optional[Path] = None,
        network_probe: Optional[NetworkProbe] = None,
        on_status_toast: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.config = config
        self.models_dir = (
            Path(models_dir).expanduser()
            if models_dir is not None
            else (config.get_models_dir() if (config is not None and hasattr(config, "get_models_dir")) else Path.home() / ".local" / "share" / "tuxthographe" / "models")
        )
        self.manifest = load_models_manifest(manifest_path)
        self.network_probe = network_probe or NetworkProbe()
        self.downloader = ModelDownloader(network_probe=self.network_probe)
        self.runtime = LocalLlamaRuntime(
            idle_unload_s=float(getattr(config, "local_idle_unload_s", 300) if config is not None else 300),
            on_status_toast=on_status_toast,
        )
        self.grammalecte = GrammalecteEngine(
            models_dir=self.models_dir,
            enabled=bool(getattr(config, "local_grammalecte_enabled", True) if config is not None else True),
        )
        self.local_llm = LocalLLMEngine(runtime=self.runtime)
        self.refresh_installed_engines()

    def sync_from_config(self, config: Any) -> None:
        self.config = config
        if hasattr(config, "get_models_dir"):
            self.models_dir = config.get_models_dir()
        self.grammalecte.set_models_dir(self.models_dir)
        self.grammalecte.set_enabled(bool(getattr(config, "local_grammalecte_enabled", True)))
        self.runtime.set_idle_unload_s(float(getattr(config, "local_idle_unload_s", 300)))
        self.refresh_installed_engines()

    def get_installed_models(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        gguf_dir = self.models_dir / "gguf"
        for m in get_manifest_models(manifest=self.manifest):
            if m.get("engine_kind") == "classic_no_ai":
                if is_grammalecte_installed(self.models_dir):
                    item = dict(m)
                    item["installed"] = True
                    out.append(item)
                continue
            fpath = gguf_dir / str(m.get("filename", ""))
            if fpath.exists() and fpath.is_file():
                item = dict(m)
                item["installed"] = True
                item["path"] = str(fpath)
                out.append(item)
        return out

    def refresh_installed_engines(self) -> None:
        server_bin = find_llama_server_binary(self.models_dir)
        selected_id = str(getattr(self.config, "local_selected_model_id", "") if self.config is not None else "")
        gguf_dir = self.models_dir / "gguf"
        chosen_entry: Optional[dict[str, Any]] = None
        chosen_path: Optional[Path] = None

        if selected_id:
            entry = get_manifest_model_by_id(selected_id, manifest=self.manifest)
            if entry and entry.get("engine_kind") == "local_llm":
                p = gguf_dir / str(entry["filename"])
                if p.exists():
                    chosen_entry, chosen_path = entry, p

        if chosen_path is None:
            for entry in get_manifest_models(manifest=self.manifest):
                if entry.get("engine_kind") != "local_llm":
                    continue
                p = gguf_dir / str(entry["filename"])
                if p.exists():
                    chosen_entry, chosen_path = entry, p
                    break

        hw = probe_hardware(models_dir=self.models_dir)
        gpu_layers = 99 if hw.recommended_backend in ("vulkan", "metal") else 0
        self.local_llm.configure(
            server_binary=server_bin,
            model_path=chosen_path,
            model_id=str(chosen_entry.get("id", "")) if chosen_entry else "",
            threads=hw.cpu_physical_cores,
            gpu_layers=gpu_layers,
            supports_no_think=bool(chosen_entry.get("supports_no_think", True)) if chosen_entry else True,
            idle_unload_s=float(getattr(self.config, "local_idle_unload_s", 300) if self.config is not None else 300),
        )

    def get_local_engines_dict(self) -> dict[str, Any]:
        return {
            "local_llm": self.local_llm,
            "grammalecte": self.grammalecte,
        }

    def install_tier(
        self,
        tier_or_model_id: str,
        *,
        allow_metered: Optional[bool] = None,
        handle: Optional[DownloadHandle] = None,
        on_progress: Optional[Callable[[DownloadProgress], None]] = None,
    ) -> dict[str, Any]:
        eff_metered = (
            bool(allow_metered)
            if allow_metered is not None
            else bool(getattr(self.config, "allow_metered_downloads", False) if self.config is not None else False)
        )
        entry = get_manifest_model_by_id(tier_or_model_id, manifest=self.manifest)
        if entry is None:
            entry = get_recommended_model_for_tier(tier_or_model_id, manifest=self.manifest)
        if entry is None:
            raise ValueError(f"Palier ou modèle inconnu : {tier_or_model_id}")

        if entry.get("engine_kind") == "classic_no_ai":
            pkg_dir = install_grammalecte(
                self.models_dir,
                downloader=self.downloader,
                allow_metered=eff_metered,
                handle=handle,
                on_progress=on_progress,
                manifest_entry=entry,
            )
            self.refresh_installed_engines()
            return {"kind": "classic_no_ai", "model_id": entry["id"], "path": str(pkg_dir)}

        hw = probe_hardware(models_dir=self.models_dir)
        server_bin = find_llama_server_binary(self.models_dir)
        if server_bin is None:
            server_bin = install_llama_runtime(
                self.models_dir,
                hw_profile=hw,
                manifest=self.manifest,
                downloader=self.downloader,
                allow_metered=eff_metered,
                handle=handle,
                on_progress=on_progress,
            )
        model_path = install_local_model(
            entry,
            self.models_dir,
            downloader=self.downloader,
            allow_metered=eff_metered,
            handle=handle,
            on_progress=on_progress,
        )
        self.refresh_installed_engines()
        return {"kind": "local_llm", "model_id": entry["id"], "path": str(model_path), "runtime": str(server_bin)}

    def move_storage(self, new_models_dir: Path, on_progress: Optional[Callable[[int, int], None]] = None) -> dict[str, Any]:
        self.stop()
        res = move_models_directory(self.models_dir, new_models_dir, on_progress=on_progress)
        self.models_dir = Path(new_models_dir).expanduser()
        self.grammalecte.set_models_dir(self.models_dir)
        self.refresh_installed_engines()
        return res

    def delete_storage(self, target_relpath: Optional[str] = None) -> int:
        self.stop()
        freed = delete_local_models(self.models_dir, target_relpath=target_relpath)
        self.refresh_installed_engines()
        return freed

    def get_status_snapshot(self) -> dict[str, Any]:
        snap = get_local_ai_status_snapshot(
            self.models_dir,
            selected_model_id=str(getattr(self.config, "local_selected_model_id", "") if self.config is not None else ""),
            manifest=self.manifest,
            is_running=self.runtime.is_running,
        )
        snap["active_local_model"] = self.local_llm.model_id if self.local_llm.is_available() else ""
        return snap

    def stop(self) -> None:
        self.local_llm.stop()
