"""Orchestrateur principal Tuxthographe v0.3-test : multi-OS, multi-LLM, télémétrie riche & retour test."""

from __future__ import annotations

import collections
import datetime
import json
import os
import queue
import sys
import threading
import time
import traceback
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from tuxthographe import platform_ops
from tuxthographe.audio import play_feedback_sound
from tuxthographe.config import (
    AppConfig,
    ModeConfig,
    get_history_path,
    render_system_prompt,
    save_config,
)
from tuxthographe.context import (
    WindowContext,
    build_window_context,
    is_browser_exe,
)
from tuxthographe.core.error_catalog import (
    TuxCatalogError,
    classify_exception,
    format_catalog_error,
)
from tuxthographe.core.crash_guard import record_breadcrumb
from tuxthographe.core.hardware_probe import probe_battery
from tuxthographe.core.http_transport import get_shared_transport
from tuxthographe.core.key_pool import KeyPoolManager
from tuxthographe.core.local_runtime import LocalAIManager
from tuxthographe.core.natural_style import analyze_style_metrics
from tuxthographe.core.network_probe import NetworkProbe
from tuxthographe.core.routing import HybridRouter
from tuxthographe.core.uia_rules import should_allow_zero_selection_fallback
from tuxthographe.engines.claude import ANTHROPIC_API_BASE, ClaudeEngine
from tuxthographe.engines.gemini import GEMINI_REST_BASE
from tuxthographe.engines.openai_compat import OpenAICompatibleEngine
from tuxthographe.gemini_client import GeminiEngine
from tuxthographe.llm_common import CorrectionResult, should_skip_text
from tuxthographe.llm_factory import (
    LLMEngineRegistry,
    create_ephemeral_engine,
    format_provider_error,
)
from tuxthographe.logging_setup import get_logger
from tuxthographe.telemetry import OperationTrace, TelemetryManager

log = get_logger("controller")

IDE_EXECUTABLES = frozenset(
    {
        # Windows
        "code.exe",
        "code - insiders.exe",
        "cursor.exe",
        "idea64.exe",
        "pycharm64.exe",
        "webstorm64.exe",
        "clion64.exe",
        "rider64.exe",
        "devenv.exe",
        "sublime_text.exe",
        "notepad++.exe",
        # Linux / NixOS IDEs & terminaux
        "code",
        "code-oss",
        "codium",
        "vscodium",
        "cursor",
        "zed",
        "zed-editor",
        "nvim",
        "neovim",
        "vim",
        "emacs",
        "alacritty",
        "kitty",
        "wezterm",
        "wezterm-gui",
        "foot",
        "ghostty",
        "konsole",
        "gnome-terminal",
        "gnome-terminal-server",
        "xterm",
        "tilix",
        "terminator",
        "sublime_text",
    }
)


@dataclass
class HistoryEntry:
    """Entrée enregistrée dans l'historique des corrections récentes."""

    timestamp: str
    mode_name: str
    mode_label: str
    source: str
    profile_label: str
    model: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    thought_tokens: int
    original_text: str
    corrected_text: str
    used_zero_selection: bool = False
    unchanged: bool = False
    clipboard_fallback: bool = False
    pasted_on_return: bool = False
    trace_id: str = ""
    provider: str = ""
    engine_kind: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> "HistoryEntry":
        return cls(
            timestamp=str(data.get("timestamp", "")),
            mode_name=str(data.get("mode_name", "fast")),
            mode_label=str(data.get("mode_label", "Correction Rapide")),
            source=str(data.get("source", "")),
            profile_label=str(data.get("profile_label", "Général")),
            model=str(data.get("model", "")),
            latency_ms=int(data.get("latency_ms", 0)),
            input_tokens=int(data.get("input_tokens", 0)),
            output_tokens=int(data.get("output_tokens", 0)),
            thought_tokens=int(data.get("thought_tokens", 0)),
            original_text=str(data.get("original_text", "")),
            corrected_text=str(data.get("corrected_text", "")),
            used_zero_selection=bool(data.get("used_zero_selection", False)),
            unchanged=bool(data.get("unchanged", False)),
            clipboard_fallback=bool(data.get("clipboard_fallback", False)),
            pasted_on_return=bool(data.get("pasted_on_return", False)),
            trace_id=str(data.get("trace_id", "")),
            provider=str(data.get("provider", "")),
            engine_kind=str(data.get("engine_kind", "")),
        )


class TuxthographeController:
    """Relie la couche OS, les moteurs LLM, la télémétrie de test, la configuration et l'UI."""

    def __init__(
        self,
        config: AppConfig,
        ui_queue: "queue.Queue[tuple[str, object]]",
        gemini_engine: Optional[GeminiEngine] = None,
        ops_module: object = None,
        max_history: int = 50,
        async_restore: bool = True,
        history_path: Optional[Path] = None,
        telemetry: Optional[TelemetryManager] = None,
        telemetry_dir: Optional[Path] = None,
        router: Optional[HybridRouter] = None,
    ) -> None:
        self.config = config
        self.ui_queue = ui_queue
        self._ops = ops_module if ops_module is not None else platform_ops.get_platform_ops()
        self._is_real_ops = getattr(self._ops, "IS_PLATFORM_MODULE", False) is True
        self._custom_gemini_engine = gemini_engine is not None

        self.llm_registry = LLMEngineRegistry(config=config, gemini_engine=gemini_engine)
        # Alias historique conservé pour rétrocompatibilité (UI / tests existants)
        self.gemini: GeminiEngine = self.llm_registry.gemini
        self.key_pool = KeyPoolManager()
        self.network_probe: Optional[NetworkProbe] = NetworkProbe() if self._is_real_ops else None
        self.local_ai: Optional[LocalAIManager] = (
            LocalAIManager(
                config=config,
                network_probe=self.network_probe,
                on_status_toast=self._emit_toast,
            )
            if self._is_real_ops
            else None
        )
        if router is not None:
            self.router = router
        elif self.local_ai is not None and self.network_probe is not None:
            self.router = HybridRouter(
                registry=self.llm_registry,
                key_pool=self.key_pool,
                local_engines=self.local_ai.get_local_engines_dict(),
                network_probe=self.network_probe.is_online,
                battery_probe=probe_battery,
            )
        else:
            self.router = HybridRouter(registry=self.llm_registry, key_pool=self.key_pool)

        self._max_history = max_history
        self._async_restore = async_restore
        self._history_path = history_path
        self.history: collections.deque[HistoryEntry] = collections.deque(maxlen=max_history)
        self.paused = False

        if telemetry is not None:
            self.telemetry = telemetry
        else:
            should_persist = (telemetry_dir is not None) or self._is_real_ops
            self.telemetry = TelemetryManager(
                storage_dir=telemetry_dir,
                persist=should_persist,
                extra_secrets_provider=self._collect_secret_values,
            )

        self._busy_lock = threading.Lock()
        self._dispatch_lock = threading.Lock()
        self._hotkey_pending = False
        self._history_lock = threading.Lock()
        self._history_write_lock = threading.Lock()
        self._last_win_lock = threading.Lock()
        self._return_watch_lock = threading.Lock()
        self._last_external_window: dict[str, Any] = {}
        self._last_undo: Optional[dict[str, Any]] = None
        self._cancel_event = threading.Event()
        self._return_watch_cancel = threading.Event()
        self._tracker_stop = threading.Event()
        self._tracker_thread: Optional[threading.Thread] = None
        self._return_watch_thread: Optional[threading.Thread] = None

        self._work_queue: "queue.Queue[Optional[str]]" = queue.Queue()
        self._worker_thread: Optional[threading.Thread] = None
        self._hotkey_mgr = None
        self.hotkey_errors: list[str] = []
        self._last_error_code: str = ""

        if self.config.persist_history:
            self._load_history()

    def _collect_secret_values(self) -> list[str]:
        vals: list[str] = []
        for pid in ("gemini", "claude", "openai_compatible"):
            if hasattr(self.config, "get_effective_api_keys"):
                for k in self.config.get_effective_api_keys(pid):
                    if k and k not in vals:
                        vals.append(k)
            else:
                k = self.config.get_effective_api_key(pid)
                if k and k not in vals:
                    vals.append(k)
        return vals

    def _warmup_tls_async(self) -> None:
        """Pré-chauffe silencieusement les connexions TLS/HTTP2 au démarrage."""
        if not self._is_real_ops:
            return
        if getattr(self.config, "routing_policy", "auto") == "private_strict":
            return
        urls: list[str] = []
        if self.config.get_effective_api_keys("gemini"):
            urls.append(GEMINI_REST_BASE)
        if self.config.get_effective_api_keys("claude"):
            urls.append(ANTHROPIC_API_BASE)
        if self.config.get_effective_api_keys("openai_compatible") and self.config.openai_base_url:
            urls.append(self.config.openai_base_url)
        if urls:
            try:
                get_shared_transport().warmup_endpoints_async(urls)
            except Exception:
                pass

    def _get_active_provider_for_mode(self, mode_name: str, cfg: Optional[AppConfig] = None) -> str:
        c = cfg or self.config
        return c.get_mode_provider(mode_name)

    def _get_engine_for_mode(self, mode_name: str, cfg: Optional[AppConfig] = None):
        c = cfg or self.config
        pid = self._get_active_provider_for_mode(mode_name, c)
        is_override = cfg is not None and cfg is not self.config
        if is_override:
            override_key = c.get_effective_api_key(pid).strip()
            active_key = self.config.get_effective_api_key(pid).strip()
            override_base = (c.openai_base_url or "").strip().rstrip("/")
            active_base = (self.config.openai_base_url or "").strip().rstrip("/")
            if override_key != active_key or (pid == "openai_compatible" and override_base != active_base):
                return (
                    pid,
                    create_ephemeral_engine(
                        pid,
                        api_key=override_key,
                        base_url=override_base,
                    ),
                )
        # Compatibilité tests unitaires : si un mock `gemini_engine` a été injecté pour le mode gemini
        if pid == "gemini":
            self.gemini.set_api_key(c.get_effective_api_key("gemini"))
            return (pid, self.gemini)
        return (pid, self.llm_registry.get_engine(pid, config=c))

    def get_last_undo(self) -> Optional[dict[str, Any]]:
        """Retourne le dernier texte d'origine remplacé (pour annulation rapide)."""
        with self._history_lock:
            return dict(self._last_undo) if self._last_undo else None

    def copy_last_original_to_clipboard(self) -> Optional[str]:
        """Copie le dernier texte d'origine dans le presse-papier OS si disponible."""
        snap = self.get_last_undo()
        if not snap:
            return None
        orig = str(snap.get("original_text") or "")
        if not orig:
            return None
        set_fn = getattr(self._ops, "set_clipboard_text", None)
        if callable(set_fn):
            try:
                set_fn(orig)
            except Exception:
                pass
        return orig

    # ─── Suivi léger de la dernière fenêtre externe (pour clic gauche tray) ──

    def _start_window_tracker(self) -> None:
        if not self._is_real_ops or not self.config.test_mode or sys.platform != "win32":
            return
        if self._tracker_thread is not None and self._tracker_thread.is_alive():
            return
        self._tracker_stop.clear()
        self._tracker_thread = threading.Thread(
            target=self._window_tracker_loop,
            name="TuxWindowTracker",
            daemon=True,
        )
        self._tracker_thread.start()

    def _stop_window_tracker(self) -> None:
        self._tracker_stop.set()
        if self._tracker_thread is not None:
            self._tracker_thread.join(timeout=1.2)
            self._tracker_thread = None

    def _window_tracker_loop(self) -> None:
        my_pid = os.getpid()
        while not self._tracker_stop.is_set():
            try:
                details = self._capture_window_details(read_url=False)
                pid = int(details.get("pid") or 0)
                hwnd = int(details.get("hwnd") or 0)
                is_shell = bool(details.get("is_shell_or_taskbar"))
                title = str(details.get("window_title") or "")
                exe_low = str(details.get("exe_name") or "").lower()
                if (
                    hwnd
                    and pid != my_pid
                    and not is_shell
                    and "tuxthographe" not in title.lower()
                    and exe_low not in ("shellexperiencehost.exe", "searchhost.exe", "startmenuexperiencehost.exe")
                ):
                    with self._last_win_lock:
                        self._last_external_window = dict(details)
            except Exception:
                pass
            self._tracker_stop.wait(1.0)

    def _capture_window_details(self, read_url: bool = False) -> dict[str, Any]:
        fn = getattr(self._ops, "get_active_window_details", None)
        if callable(fn):
            try:
                raw = fn(read_url=read_url, profiles=self.config.profiles)
                if isinstance(raw, dict):
                    return dict(raw)
            except TypeError:
                try:
                    raw = fn(read_url=read_url)
                    if isinstance(raw, dict):
                        return dict(raw)
                except Exception:
                    pass
            except Exception:
                pass
        try:
            raw_info = self._ops.get_active_window_info(
                read_url=read_url,
                profiles=self.config.profiles,
            )
        except TypeError:
            raw_info = self._ops.get_active_window_info(
                read_url=read_url
            )
        if isinstance(raw_info, (tuple, list)) and len(raw_info) == 4:
            hwnd, exe_name, window_title, url = raw_info
        else:
            hwnd, exe_name, window_title, url = (0, "", "", "")
        return {
            "hwnd": hwnd,
            "pid": 0,
            "exe_name": exe_name,
            "window_title": window_title,
            "url": url,
            "wm_class": "",
            "url_skipped_by_profile": False,
            "is_shell_or_taskbar": False,
        }

    def _capture_focus_diagnostics(self) -> dict[str, Any]:
        fn = getattr(self._ops, "get_focused_element_diagnostics", None)
        if callable(fn):
            try:
                res = fn()
                if isinstance(res, dict):
                    return dict(res)
            except Exception:
                pass
        return {}

    def _capture_io_backends(self) -> tuple[str, str]:
        fn = getattr(self._ops, "get_last_io_diagnostics", None)
        if callable(fn):
            try:
                diag = fn()
                return (str(diag.get("clipboard_backend", "")), str(diag.get("key_backend", "")))
            except Exception:
                pass
        return ("", "")

    def capture_feedback_context(self, source: str = "manual") -> dict[str, Any]:
        """Capture le contexte de la fenêtre active (ou dernière externe si clic tray/UI)."""
        details = self._capture_window_details(read_url=self.config.read_browser_url)
        my_pid = os.getpid()
        pid = int(details.get("pid") or 0)
        title = str(details.get("window_title") or "")
        is_self = (pid == my_pid) or ("tuxthographe" in title.lower())
        is_shell = bool(details.get("is_shell_or_taskbar"))
        hwnd = int(details.get("hwnd") or 0)

        used_cached = False
        if (not hwnd or is_self or is_shell) and source in ("tray", "ui", "hotkey"):
            with self._last_win_lock:
                if self._last_external_window:
                    details = dict(self._last_external_window)
                    used_cached = True

        exe = str(details.get("exe_name") or "")
        wm_class = str(details.get("wm_class") or "")
        wtitle = str(details.get("window_title") or "")
        url = str(details.get("url") or "")
        win_ctx = build_window_context(
            hwnd=int(details.get("hwnd") or 0),
            exe_name=exe,
            window_title=wtitle,
            url=url,
            profiles=self.config.profiles,
            wm_class=wm_class,
            pid=int(details.get("pid") or 0),
        )
        focus_diag = {} if used_cached else self._capture_focus_diagnostics()
        return {
            "source": source,
            "captured_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "used_last_external_window": used_cached,
            "hwnd": win_ctx.hwnd,
            "pid": win_ctx.pid,
            "exe_name": win_ctx.exe_name,
            "wm_class": win_ctx.wm_class,
            "window_title": win_ctx.window_title,
            "url": win_ctx.url,
            "profile_id": win_ctx.profile_id,
            "profile_label": win_ctx.profile_label,
            "matched_keyword": win_ctx.matched_keyword,
            "focus_details": focus_diag,
        }

    def trigger_feedback(self, source: str = "hotkey") -> dict[str, Any]:
        """Capture le contexte et demande à l'UI d'ouvrir la fenêtre Retour test."""
        snapshot = self.capture_feedback_context(source=source)
        self.ui_queue.put(("open_feedback", snapshot))
        return snapshot

    # ─── Cycle de vie worker STA & raccourcis ────────────────────────────────

    def _start_worker(self) -> None:
        if self._worker_thread is not None and self._worker_thread.is_alive():
            return
        self._worker_thread = threading.Thread(
            target=self._worker_loop,
            name="TuxSTAWorker",
            daemon=True,
        )
        self._worker_thread.start()

    def _worker_loop(self) -> None:
        """Thread worker unique persistant (conserve le cache UIA ~1.6ms et libère COM proprement)."""
        try:
            while True:
                item = self._work_queue.get()
                if item is None:
                    break
                if item == "feedback":
                    self.trigger_feedback(source="hotkey")
                else:
                    try:
                        self.handle_hotkey(item)
                    finally:
                        with self._dispatch_lock:
                            self._hotkey_pending = False
        finally:
            uninit = getattr(self._ops, "uninitialize_uia_thread", None)
            if callable(uninit):
                try:
                    uninit()
                except Exception:
                    pass

    def _enqueue_hotkey(self, mode_name: str) -> None:
        """Callback non-bloquant appelé par GlobalHotkeyManager ou IPC Linux."""
        if mode_name == "feedback":
            self._start_worker()
            self._work_queue.put("feedback")
            return
        if self.paused:
            return
        with self._return_watch_lock:
            self._return_watch_cancel.set()

        with self._dispatch_lock:
            if self._busy_lock.locked() or self._hotkey_pending:
                self._cancel_event.set()
                self._emit_toast("Requête annulée", "warning")
                return
            self._hotkey_pending = True

        self._start_worker()
        self._work_queue.put(mode_name)

    def trigger_external_action(self, action: str) -> None:
        """Déclenché par IPC Wayland (--trigger fast/reformulate, --feedback, --open)."""
        cmd = (action or "").strip().lower()
        if cmd == "feedback":
            self._enqueue_hotkey("feedback")
        elif cmd == "open":
            self.ui_queue.put(("open_window", None))
        elif cmd in ("trigger:fast", "fast"):
            self._enqueue_hotkey("fast")
        elif cmd in ("trigger:reformulate", "reformulate"):
            self._enqueue_hotkey("reformulate")

    def start_hotkeys(self) -> list[str]:
        self._start_worker()
        self._start_window_tracker()
        self._warmup_tls_async()
        fb_hk = self.config.feedback_hotkey if self.config.test_mode else ""
        if self._hotkey_mgr is None:
            try:
                self._hotkey_mgr = self._ops.GlobalHotkeyManager(
                    fast_hotkey=self.config.fast_mode.hotkey,
                    reformulate_hotkey=self.config.reformulate_mode.hotkey,
                    on_trigger=self._enqueue_hotkey,
                    on_status=self._on_hotkey_status,
                    feedback_hotkey=fb_hk,
                )
            except TypeError:
                self._hotkey_mgr = self._ops.GlobalHotkeyManager(
                    fast_hotkey=self.config.fast_mode.hotkey,
                    reformulate_hotkey=self.config.reformulate_mode.hotkey,
                    on_trigger=self._enqueue_hotkey,
                    on_status=self._on_hotkey_status,
                )
            self.hotkey_errors = self._hotkey_mgr.start()
        else:
            try:
                self.hotkey_errors = self._hotkey_mgr.update_hotkeys(
                    self.config.fast_mode.hotkey,
                    self.config.reformulate_mode.hotkey,
                    feedback_hotkey=fb_hk,
                )
            except TypeError:
                self.hotkey_errors = self._hotkey_mgr.update_hotkeys(
                    self.config.fast_mode.hotkey,
                    self.config.reformulate_mode.hotkey,
                )
        return list(self.hotkey_errors)

    def suspend_hotkeys(self) -> None:
        if self._hotkey_mgr is not None and hasattr(self._hotkey_mgr, "suspend"):
            self._hotkey_mgr.suspend()

    def resume_hotkeys(self) -> list[str]:
        if self._hotkey_mgr is not None and hasattr(self._hotkey_mgr, "resume"):
            self.hotkey_errors = self._hotkey_mgr.resume()
            return list(self.hotkey_errors)
        return []

    def stop_hotkeys(self) -> None:
        self._cancel_event.set()
        self._return_watch_cancel.set()
        self._stop_window_tracker()
        if self._hotkey_mgr is not None:
            self._hotkey_mgr.stop()
            self._hotkey_mgr = None
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._work_queue.put(None)
            self._worker_thread.join(timeout=2.0)
            self._worker_thread = None
        if self.local_ai is not None:
            try:
                self.local_ai.stop()
            except Exception:
                pass
        if self._is_real_ops:
            try:
                get_shared_transport().close()
            except Exception:
                pass

    def _on_hotkey_status(self, errors: list[str]) -> None:
        self.hotkey_errors = list(errors)
        self.ui_queue.put(("hotkey_status", list(errors)))

    def apply_config(self, new_config: AppConfig, persist: bool = True) -> list[str]:
        self.config = new_config
        self.llm_registry.sync_from_config(new_config)
        if self.local_ai is not None:
            self.local_ai.sync_from_config(new_config)
        self.key_pool.reset_auth_errors()
        if persist:
            save_config(new_config)
        if not new_config.persist_history:
            self._delete_history_file()
        else:
            self._save_history()

        if new_config.test_mode:
            self._start_window_tracker()
        else:
            self._stop_window_tracker()

        errors: list[str] = []
        if self._hotkey_mgr is not None:
            fb_hk = new_config.feedback_hotkey if new_config.test_mode else ""
            desired_hotkeys = (new_config.fast_mode.hotkey, new_config.reformulate_mode.hotkey, fb_hk)
            if getattr(self, "_last_applied_hotkeys", None) != desired_hotkeys:
                try:
                    errors = self._hotkey_mgr.update_hotkeys(
                        new_config.fast_mode.hotkey,
                        new_config.reformulate_mode.hotkey,
                        feedback_hotkey=fb_hk,
                    )
                except TypeError:
                    errors = self._hotkey_mgr.update_hotkeys(
                        new_config.fast_mode.hotkey,
                        new_config.reformulate_mode.hotkey,
                    )
                self._last_applied_hotkeys = desired_hotkeys
                self.hotkey_errors = list(errors)
        return errors

    @property
    def is_paused(self) -> bool:
        return bool(self.paused)

    def set_paused(self, paused: bool) -> None:
        self.paused = bool(paused)
        if self.paused:
            self._return_watch_cancel.set()
            self._cancel_event.set()
        state = "paused" if self.paused else "ready"
        self.ui_queue.put(("tray_state", state))
        if self.config.show_toast:
            msg = "Tuxthographe en pause" if self.paused else "Tuxthographe réactivé"
            self.ui_queue.put(("toast", (msg, "info")))

    # ─── Historique persistant & rapports de test ────────────────────────────

    def _resolve_history_path(self) -> Path:
        return self._history_path or get_history_path()

    def _load_history(self) -> None:
        path = self._resolve_history_path()
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return
            with self._history_lock:
                self.history.clear()
                for item in raw[: self._max_history]:
                    if isinstance(item, dict):
                        self.history.append(HistoryEntry.from_dict(item))
        except Exception as exc:
            log.warning("Impossible de charger history.json: %s", exc)

    def _save_history(self) -> None:
        if not self.config.persist_history:
            return
        path = self._resolve_history_path()
        try:
            with self._history_write_lock:
                with self._history_lock:
                    payload = [asdict(e) for e in self.history]
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
                tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                tmp.replace(path)
        except Exception as exc:
            log.warning("Impossible de sauvegarder history.json: %s", exc)

    def _delete_history_file(self) -> None:
        path = self._resolve_history_path()
        try:
            if path.exists():
                path.unlink()
        except Exception:
            pass

    def clear_history(self) -> None:
        with self._history_lock:
            self.history.clear()
        self._delete_history_file()
        self.ui_queue.put(("history_updated", None))

    def get_history_snapshot(self) -> list[HistoryEntry]:
        with self._history_lock:
            return list(self.history)

    def get_stats(self) -> dict[str, int]:
        with self._history_lock:
            items = list(self.history)
        if not items:
            return {"count": 0, "avg_latency_ms": 0, "total_tokens": 0}
        count = len(items)
        avg_lat = int(sum(e.latency_ms for e in items) / count)
        total_tok = sum(e.input_tokens + e.output_tokens + e.thought_tokens for e in items)
        return {"count": count, "avg_latency_ms": avg_lat, "total_tokens": total_tok}

    def export_debug_reports(self, target_dir: Optional[Path] = None) -> tuple[Path, Path]:
        """Génère et retourne (chemin_rapport_md, chemin_bundle_json) sanitisés."""
        env = self.telemetry.collect_environment_snapshot(
            config=self.config,
            ops_module=self._ops,
            hotkey_errors=self.hotkey_errors,
            local_ai_manager=self.local_ai,
        )
        return self.telemetry.export_reports(env, target_dir=target_dir)

    def _emit_toast(self, message: str, kind: str = "info") -> None:
        if kind in ("success", "warning", "error"):
            play_feedback_sound(kind, enabled=bool(getattr(self.config, "sound_feedback", False)))
        if self.config.show_toast:
            self.ui_queue.put(("toast", (message, kind)))

    def _emit_tray(self, state: str) -> None:
        self.ui_queue.put(("tray_state", state))

    def _record_history(self, entry: HistoryEntry) -> None:
        with self._history_lock:
            self.history.appendleft(entry)
        self._save_history()
        self.ui_queue.put(("history_updated", None))

    def get_last_error_code(self) -> str:
        """Retourne le dernier code d'erreur `TUX-*` observé (ou chaîne vide)."""
        return self._last_error_code

    def _finalize_trace(self, trace: OperationTrace, t_start: float) -> None:
        trace.timings_ms["total_ms"] = int((time.monotonic() - t_start) * 1000)
        cb_b, key_b = self._capture_io_backends()
        if cb_b and not trace.clipboard_backend:
            trace.clipboard_backend = cb_b
        if key_b and not trace.key_backend:
            trace.key_backend = key_b
        if trace.error_code:
            self._last_error_code = trace.error_code
        elif trace.outcome in ("success", "unchanged", "pasted_on_return"):
            self._last_error_code = ""
        try:
            app_tok = trace.exe_name or trace.wm_class or trace.event_type
            detail = f"app={app_tok} profile={trace.resolved_profile_id or '-'} mode={trace.mode_name or '-'} outcome={trace.outcome}"
            if trace.error_code:
                detail += f" code={trace.error_code}"
            record_breadcrumb("trace", detail)
        except Exception:
            pass
        self.telemetry.record_trace(trace)
        self.ui_queue.put(("trace_recorded", trace.trace_id))

    # ─── Utilitaires presse-papier / collage / retour sur fenêtre ────────────

    def _schedule_clipboard_restore(self, backup, expected_seq: int, delay_s: float = 0.40) -> None:
        ops = self._ops
        if not self._async_restore:
            restore_fn = getattr(ops, "restore_clipboard_if_unchanged", None)
            if callable(restore_fn):
                restore_fn(backup, expected_seq)
            else:
                ops.restore_clipboard(backup)
            return

        def _restore() -> None:
            try:
                restore_fn = getattr(ops, "restore_clipboard_if_unchanged", None)
                if callable(restore_fn):
                    restore_fn(backup, expected_seq)
                else:
                    ops.restore_clipboard(backup)
            except Exception:
                pass

        timer = threading.Timer(delay_s, _restore)
        timer.daemon = True
        timer.start()

    def _get_window_title_safe(self, hwnd: int) -> str:
        fn = getattr(self._ops, "get_window_title", None)
        if callable(fn):
            try:
                return str(fn(hwnd) or "")
            except Exception:
                return ""
        return ""

    def _should_auto_submit_ai_prompt(self, mode_name: str, profile_id: str) -> bool:
        return (
            bool(getattr(self.config, "auto_submit_ai_prompt", True))
            and mode_name == "reformulate"
            and profile_id == "ai_prompt"
        )

    def _send_enter_key(self, ops) -> bool:
        """Envoie la touche Entrée après un bref délai pour laisser l'éditeur web/Electron valider le collage."""
        time.sleep(0.08)
        vk_return = getattr(ops, "VK_RETURN", 0x0D)
        try:
            return bool(ops.send_key(vk_return) is not False)
        except Exception:
            return False

    def _start_return_watcher(
        self,
        hwnd: int,
        orig_title: str,
        corrected_text: str,
        backup,
        expected_clip_seq: int,
        used_zero_selection: bool,
        entry: HistoryEntry,
        trace_id: str = "",
        timeout_s: float = 20.0,
    ) -> None:
        """Surveille passivement le retour sur (hwnd, orig_title) pour coller automatiquement."""
        ops = self._ops
        with self._return_watch_lock:
            self._return_watch_cancel.set()
            cancel_ev = threading.Event()
            self._return_watch_cancel = cancel_ev

        def _watch() -> None:
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                if cancel_ev.is_set() or self.paused:
                    return
                if ops.get_clipboard_sequence() != expected_clip_seq:
                    log.info("Watcher retour annulé : presse-papier modifié par l'utilisateur")
                    return
                cur_hwnd = ops.get_foreground_window()
                cur_title = self._get_window_title_safe(cur_hwnd) if cur_hwnd == hwnd else ""
                same_target = (cur_hwnd == hwnd) and (not orig_title or cur_title == orig_title)
                if same_target:
                    time.sleep(0.16)
                    if cancel_ev.is_set():
                        return
                    if ops.get_foreground_window() != hwnd:
                        continue
                    if orig_title and self._get_window_title_safe(hwnd) != orig_title:
                        continue
                    if used_zero_selection:
                        ops.send_ctrl_key("A")
                        time.sleep(0.03)
                    ops.wait_modifiers_released(0.15)
                    paste_ok = ops.send_ctrl_key("V")
                    if paste_ok is False:
                        self._emit_toast("Impossible de coller (fenêtre Admin)", "warning")
                        if trace_id:
                            self.telemetry.update_trace(trace_id, paste_ok=False, toast_message="Impossible de coller (fenêtre Admin)")
                        return
                    with self._history_lock:
                        entry.pasted_on_return = True
                    self._save_history()
                    if trace_id:
                        self.telemetry.update_trace(
                            trace_id,
                            pasted_on_return=True,
                            paste_ok=True,
                            outcome="pasted_on_return",
                        )
                    self.ui_queue.put(("history_updated", None))
                    self._schedule_clipboard_restore(backup, expected_clip_seq, delay_s=0.40)
                    self._emit_toast("Collé automatiquement au retour", "success")
                    log.info("Auto-collage au retour réussi sur hwnd=%s", hwnd)
                    return
                time.sleep(0.15)

        t = threading.Thread(target=_watch, name="TuxReturnWatcher", daemon=True)
        self._return_watch_thread = t
        t.start()

    # ─── Flux principal ──────────────────────────────────────────────────────

    def handle_hotkey(self, mode_name: str) -> Optional[HistoryEntry]:
        """Exécute le flux complet suite à l'appui d'un raccourci global."""
        if self.paused:
            return None
        if not self._busy_lock.acquire(blocking=False):
            return None

        self._cancel_event.clear()
        self._return_watch_cancel.set()

        t_start = time.monotonic()
        mode_cfg: ModeConfig = self.config.get_mode(mode_name)
        provider_id = self._get_active_provider_for_mode(mode_name)
        trace = OperationTrace(
            event_type="hotkey",
            trigger_source="hotkey",
            mode_name=mode_name,
            mode_label=mode_cfg.label,
            provider=provider_id,
            requested_model=mode_cfg.model,
            power_level=mode_cfg.power_level,
            temperature=mode_cfg.temperature,
            timeout_s=self.config.get_timeout_s(mode_name),
            paste_policy=self.config.on_window_left,
        )

        ops = self._ops
        backup = None
        restored = False
        used_zero_selection = False
        try:
            action_word = "Reformulation" if mode_name == "reformulate" else "Correction"

            # 1. Inspecte la fenêtre active et résout le contexte.
            t_win = time.monotonic()
            details = self._capture_window_details(read_url=self.config.read_browser_url)
            hwnd = int(details.get("hwnd") or 0)
            exe_name = str(details.get("exe_name") or "")
            window_title = str(details.get("window_title") or "")
            url = str(details.get("url") or "")
            wm_class = str(details.get("wm_class") or "")
            pid = int(details.get("pid") or 0)
            trace.timings_ms["window_ms"] = int((time.monotonic() - t_win) * 1000)

            win_ctx: WindowContext = build_window_context(
                hwnd=hwnd,
                exe_name=exe_name,
                window_title=window_title,
                url=url,
                profiles=self.config.profiles,
                wm_class=wm_class,
                pid=pid,
            )
            profile = self.config.get_profile_by_id(win_ctx.profile_id)
            exe_low = (exe_name or "").strip().lower()
            wm_low = (wm_class or "").strip().lower()
            is_ide = (exe_low in IDE_EXECUTABLES) or (wm_low in IDE_EXECUTABLES)

            trace.window_id = hwnd
            trace.exe_name = exe_name
            trace.wm_class = wm_class
            trace.pid = pid
            trace.window_title = window_title
            trace.url = url
            trace.url_skipped_by_profile = bool(details.get("url_skipped_by_profile"))
            trace.is_browser = is_browser_exe(exe_name) or is_browser_exe(wm_class)
            trace.is_ide = is_ide
            trace.resolved_profile_id = win_ctx.profile_id
            trace.resolved_profile_label = win_ctx.profile_label
            trace.matched_keyword = win_ctx.matched_keyword

            # 1b. Liste noire Confidentialité (priorité absolue : 0 requête réseau si bloquée sans moteur local)
            priv = self.router.check_privacy(
                self.config,
                exe_name=exe_name,
                window_title=window_title,
                url=url,
                wm_class=wm_class,
            )
            if priv.blocked and not self.router.has_local_engine(self.config):
                msg = "Protégé — hors-ligne uniquement. Installe la correction hors-ligne (15 Mo)."
                trace.outcome = "aborted"
                trace.error_code = "TUX-PRIV-BLOCK"
                trace.zero_selection_guard = f"privacy_blacklist:{priv.matched_rule}"
                trace.routing_decision = f"privacy_blacklist:{priv.matched_rule}"
                trace.toast_message = msg
                self._emit_toast(msg, "warning")
                return None

            # 1c. Vérifie la disponibilité d'au moins un fournisseur/clé ou moteur local
            if not self.router.has_any_available_provider(mode_name, self.config):
                msg = f"Clé API {provider_id} manquante — ouvre les paramètres"
                trace.outcome = "aborted"
                trace.error_code = "TUX-API-KEY-MISSING"
                trace.toast_message = msg
                self._emit_toast(msg, "warning")
                return None

            # 2. Attend le relâchement de tous les modificateurs.
            ops.wait_modifiers_released(0.45)

            # 3. Sauvegarde le presse-papier et tente de copier la sélection.
            backup = ops.save_clipboard()
            if hasattr(backup, "formats") and isinstance(backup.formats, dict):
                trace.clipboard_backup_formats = list(backup.formats.keys())

            clear_fn = getattr(ops, "clear_clipboard", None)
            if callable(clear_fn):
                clear_fn()

            seq0 = ops.get_clipboard_sequence()
            sent_c = ops.send_ctrl_key("C")
            trace.initial_copy_sent_ok = bool(sent_c is not False)
            if sent_c is False:
                ops.restore_clipboard(backup)
                restored = True
                msg = "Fenêtre en mode Administrateur — impossible d'injecter Ctrl+C"
                trace.outcome = "aborted"
                trace.error_code = "TUX-OS-ADMIN"
                trace.toast_message = msg
                self._emit_toast(msg, "warning")
                return None

            t_copy = time.monotonic()
            copied = ops.wait_for_clipboard_change(seq0, 0.13)
            trace.initial_copy_changed = bool(copied)
            text = ops.get_clipboard_text() if copied else ""
            trace.timings_ms["copy_ms"] = int((time.monotonic() - t_copy) * 1000)

            used_zero_selection = False

            # 4. Mode Zéro Sélection si rien n'était surligné.
            if not text.strip():
                trace.zero_selection_attempted = True
                if is_ide:
                    ops.restore_clipboard(backup)
                    restored = True
                    msg = "IDE / terminal détecté — surligne le texte à corriger"
                    trace.outcome = "aborted"
                    trace.zero_selection_guard = "ide_or_terminal"
                    trace.toast_message = msg
                    self._emit_toast(msg, "info")
                    return None

                zmode = self.config.zero_selection_mode
                if zmode == "off":
                    ops.restore_clipboard(backup)
                    restored = True
                    msg = "Aucun texte sélectionné"
                    trace.outcome = "aborted"
                    trace.zero_selection_guard = "zero_selection_off"
                    trace.toast_message = msg
                    self._emit_toast(msg, "warning")
                    return None

                if zmode == "strict_chat" and win_ctx.profile_id not in ("chat", "mail_pro"):
                    ops.restore_clipboard(backup)
                    restored = True
                    msg = "Surligne un texte (hors Chat/Mail)"
                    trace.outcome = "aborted"
                    trace.zero_selection_guard = "strict_chat_profile"
                    trace.toast_message = msg
                    self._emit_toast(msg, "warning")
                    return None

                t_ed = time.monotonic()
                editable, reason = ops.is_focused_element_editable()
                trace.timings_ms["editable_ms"] = int((time.monotonic() - t_ed) * 1000)
                trace.editable_checked = True
                trace.editable = bool(editable)
                trace.editable_reason = str(reason)
                if self._is_real_ops:
                    trace.focus_details = self._capture_focus_diagnostics()

                if not editable:
                    allow_fb, fb_tag = should_allow_zero_selection_fallback(
                        reason=str(reason),
                        exe_name=exe_name,
                        wm_class=wm_class,
                        profile_id=win_ctx.profile_id,
                        is_ide=is_ide,
                    )
                    if not allow_fb:
                        ops.restore_clipboard(backup)
                        restored = True
                        msg = "Surligne un texte (zone non éditable)"
                        trace.outcome = "aborted"
                        trace.error_code = "TUX-UIA-BLOCK"
                        trace.zero_selection_guard = f"not_editable:{reason}"
                        trace.toast_message = msg
                        self._emit_toast(msg, "warning")
                        return None
                    trace.zero_selection_guard = f"allowed_fallback:{fb_tag}"

                seq1 = ops.get_clipboard_sequence()
                sent_a = ops.send_ctrl_key("A")
                if sent_a is False:
                    ops.restore_clipboard(backup)
                    restored = True
                    msg = "Fenêtre en mode Administrateur — Ctrl+A bloqué"
                    trace.outcome = "aborted"
                    trace.error_code = "TUX-OS-ADMIN"
                    trace.zero_selection_guard = "ctrl_a_blocked"
                    trace.toast_message = msg
                    self._emit_toast(msg, "warning")
                    return None
                time.sleep(0.05)
                ops.send_ctrl_key("C")
                copied_all = ops.wait_for_clipboard_change(seq1, 0.25)
                text = ops.get_clipboard_text() if copied_all else ""

                if not text.strip():
                    ops.restore_clipboard(backup)
                    restored = True
                    msg = "Champ vide — rien à corriger"
                    trace.outcome = "aborted"
                    trace.zero_selection_guard = "empty_field"
                    trace.toast_message = msg
                    self._emit_toast(msg, "info")
                    return None

                if (
                    len(text) > self.config.zero_selection_max_chars
                    or text.count("\n") > self.config.zero_selection_max_lines
                ):
                    ops.send_key(ops.VK_RIGHT)
                    ops.restore_clipboard(backup)
                    restored = True
                    msg = "Trop long pour Zéro Sélection — surligne le passage"
                    trace.outcome = "aborted"
                    trace.zero_selection_guard = "too_long"
                    trace.toast_message = msg
                    self._emit_toast(msg, "warning")
                    return None

                used_zero_selection = True
                trace.zero_selection_used = True

            trace.original_text = text

            # 5. Filtre rapide pour éviter les appels inutiles (URL seule, chiffres seuls…).
            skip, skip_reason = should_skip_text(text)
            if skip:
                if used_zero_selection:
                    ops.send_key(ops.VK_RIGHT)
                ops.restore_clipboard(backup)
                restored = True
                trace.outcome = "aborted"
                trace.zero_selection_guard = f"skip:{skip_reason}"
                trace.toast_message = skip_reason
                self._emit_toast(skip_reason, "info")
                return None

            # 6. Feedback visuel immédiat + icône tray active.
            self._emit_tray("busy")
            self._emit_toast(f"{action_word} ({win_ctx.display_source})…", "working")

            # 7. Construit le prompt système contextualisé et appelle le moteur LLM.
            fp_examples = (
                self.config.get_style_footprint_examples(win_ctx.profile_id)
                if (mode_name == "reformulate" and getattr(self.config, "style_footprint_enabled", False))
                else []
            )
            system_prompt = render_system_prompt(
                mode_cfg=mode_cfg,
                profile=profile,
                personal_dictionary=self.config.personal_dictionary,
                app_name=win_ctx.exe_name or win_ctx.wm_class,
                window_title=win_ctx.window_title,
                url=win_ctx.url,
                include_window_title=self.config.send_window_title_to_ai,
                natural_style_enabled=bool(getattr(self.config, "natural_style_enabled", True)),
                style_footprint_examples=fp_examples,
            )
            trace.system_prompt = system_prompt
            timeout_s = self.config.get_timeout_s(mode_name)
            use_direct_mock = provider_id == "gemini" and self._custom_gemini_engine
            engine_override = self.gemini if use_direct_mock else None

            t_llm = time.monotonic()
            result: CorrectionResult = self.router.process_text(
                text,
                mode_cfg,
                system_prompt,
                self.config,
                exe_name=exe_name,
                window_title=window_title,
                url=url,
                wm_class=wm_class,
                timeout_s=timeout_s,
                engine_override=engine_override,
                provider_override=provider_id,
                direct_mock=use_direct_mock,
            )
            trace.timings_ms["llm_ms"] = int((time.monotonic() - t_llm) * 1000)
            result.style_metrics = analyze_style_metrics(text, result.text).to_dict()

            trace.provider = getattr(result, "provider", "") or provider_id
            trace.engine_kind = str(getattr(result, "engine_kind", "") or "")
            trace.actual_model = result.model
            trace.corrected_text = result.text
            trace.raw_llm_output = getattr(result, "raw_output", "") or ""
            trace.fallback_note = result.fallback_note
            trace.input_tokens = result.input_tokens
            trace.output_tokens = result.output_tokens
            trace.thought_tokens = result.thought_tokens
            trace.ttft_ms = int(getattr(result, "ttft_ms", 0) or 0)
            trace.key_index = int(getattr(result, "key_index", 0) or 0)
            trace.routing_decision = str(getattr(result, "routing_decision", "") or "")
            trace.attempts = list(getattr(result, "attempts", []) or [])

            if self._cancel_event.is_set():
                if used_zero_selection:
                    ops.send_key(ops.VK_RIGHT)
                ops.restore_clipboard(backup)
                restored = True
                trace.outcome = "cancelled"
                trace.toast_message = "Requête annulée"
                log.info("Requête annulée par l'utilisateur après réponse")
                return None

            unchanged = result.text == text
            trace.unchanged = unchanged
            clipboard_fallback = False

            # 8. Détection changement de fenêtre OU d'onglet navigateur.
            current_hwnd = ops.get_foreground_window()
            current_title = self._get_window_title_safe(current_hwnd) if current_hwnd == hwnd else ""
            window_changed = bool(hwnd and current_hwnd != hwnd)
            tab_changed = bool(
                hwnd
                and current_hwnd == hwnd
                and window_title
                and current_title
                and current_title != window_title
            )
            left_target = window_changed or tab_changed
            trace.window_changed = window_changed
            trace.tab_changed = tab_changed
            trace.fg_after_title = current_title if current_hwnd == hwnd else ""

            entry = HistoryEntry(
                timestamp=datetime.datetime.now().strftime("%H:%M:%S"),
                mode_name=mode_name,
                mode_label=mode_cfg.label,
                source=win_ctx.display_source,
                profile_label=win_ctx.profile_label,
                model=result.model,
                latency_ms=result.latency_ms,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                thought_tokens=result.thought_tokens,
                original_text=text,
                corrected_text=result.text,
                used_zero_selection=used_zero_selection,
                unchanged=unchanged,
                clipboard_fallback=False,
                trace_id=trace.trace_id,
                provider=trace.provider,
                engine_kind=trace.engine_kind,
            )

            if unchanged:
                if used_zero_selection and not left_target:
                    ops.send_key(ops.VK_RIGHT)
                ops.restore_clipboard(backup)
                restored = True
                msg = f"Aucune faute détectée · {result.latency_ms / 1000:.2f}s"
                trace.outcome = "unchanged"
                trace.toast_message = msg
                self._emit_toast(msg, "success")
            elif left_target:
                policy = self.config.on_window_left
                if policy == "refocus_and_paste" and window_changed and hasattr(ops, "try_focus_window"):
                    focused = ops.try_focus_window(hwnd)
                    if focused:
                        time.sleep(0.12)
                        ops.set_clipboard_text(result.text)
                        paste_seq = ops.get_clipboard_sequence()
                        ops.wait_modifiers_released(0.15)
                        paste_ok = ops.send_ctrl_key("V")
                        trace.paste_ok = bool(paste_ok is not False)
                        auto_sent = False
                        if trace.paste_ok and self._should_auto_submit_ai_prompt(mode_name, win_ctx.profile_id):
                            auto_sent = self._send_enter_key(ops)
                        self._schedule_clipboard_restore(backup, paste_seq, delay_s=0.40)
                        restored = True
                        prefix = "Reformulé" if mode_name == "reformulate" else "Corrigé"
                        if trace.engine_kind == "classic_no_ai":
                            prefix = (
                                "Corrigé (Classique sans IA — pas de reformulation)"
                                if mode_name == "reformulate"
                                else "Corrigé (Classique sans IA)"
                            )
                        sent_suffix = " & envoyé ↵" if auto_sent else ""
                        model_hint = f" ({result.model})" if result.fallback_note else ""
                        msg = f"{prefix}{model_hint}{sent_suffix} (fenêtre ramenée) · {result.latency_ms / 1000:.2f}s"
                        trace.outcome = "success"
                        trace.toast_message = msg
                        self._emit_toast(msg, "success")
                    else:
                        ops.set_clipboard_text(result.text)
                        restored = True
                        clipboard_fallback = True
                        msg = f"Fenêtre changée — résultat copié (Ctrl+V) · {result.latency_ms / 1000:.2f}s"
                        trace.outcome = "clipboard_fallback"
                        trace.toast_message = msg
                        self._emit_toast(msg, "warning")
                elif policy == "paste_on_return":
                    ops.set_clipboard_text(result.text)
                    expected_seq = ops.get_clipboard_sequence()
                    restored = True
                    clipboard_fallback = True
                    label = "Onglet changé" if tab_changed else "Fenêtre changée"
                    msg = f"{label} — sera collé au retour (ou Ctrl+V) · {result.latency_ms / 1000:.2f}s"
                    trace.outcome = "clipboard_fallback"
                    trace.toast_message = msg
                    self._emit_toast(msg, "warning")
                    entry.clipboard_fallback = True
                    self._start_return_watcher(
                        hwnd=hwnd,
                        orig_title=window_title,
                        corrected_text=result.text,
                        backup=backup,
                        expected_clip_seq=expected_seq,
                        used_zero_selection=used_zero_selection,
                        entry=entry,
                        trace_id=trace.trace_id,
                    )
                else:
                    ops.set_clipboard_text(result.text)
                    restored = True
                    clipboard_fallback = True
                    label = "Onglet changé" if tab_changed else "Fenêtre changée"
                    msg = f"{label} — résultat copié (Ctrl+V) · {result.latency_ms / 1000:.2f}s"
                    trace.outcome = "clipboard_fallback"
                    trace.toast_message = msg
                    self._emit_toast(msg, "warning")
            else:
                ops.set_clipboard_text(result.text)
                paste_seq = ops.get_clipboard_sequence()
                ops.wait_modifiers_released(0.15)
                t_paste = time.monotonic()
                paste_ok = ops.send_ctrl_key("V")
                trace.timings_ms["paste_ms"] = int((time.monotonic() - t_paste) * 1000)
                trace.paste_ok = bool(paste_ok is not False)
                if paste_ok is False:
                    restored = True
                    clipboard_fallback = True
                    msg = "Ctrl+V bloqué (Admin / droits) — résultat copié dans le presse-papier"
                    trace.outcome = "clipboard_fallback"
                    trace.error_code = "TUX-OS-ADMIN"
                    trace.toast_message = msg
                    self._emit_toast(msg, "warning")
                else:
                    auto_sent = False
                    if self._should_auto_submit_ai_prompt(mode_name, win_ctx.profile_id):
                        auto_sent = self._send_enter_key(ops)
                    self._schedule_clipboard_restore(backup, paste_seq, delay_s=0.40)
                    restored = True
                    prefix = "Reformulé" if mode_name == "reformulate" else "Corrigé"
                    if trace.engine_kind == "classic_no_ai":
                        prefix = (
                            "Corrigé (Classique sans IA — pas de reformulation)"
                            if mode_name == "reformulate"
                            else "Corrigé (Classique sans IA)"
                        )
                    sent_suffix = " & envoyé ↵" if auto_sent else ""
                    model_hint = f" ({result.model})" if result.fallback_note else ""
                    msg = f"{prefix}{model_hint}{sent_suffix} · {result.latency_ms / 1000:.2f}s"
                    trace.outcome = "success"
                    trace.toast_message = msg
                    self._emit_toast(msg, "success")

            entry.clipboard_fallback = clipboard_fallback
            trace.clipboard_fallback = clipboard_fallback
            if not unchanged:
                with self._history_lock:
                    self._last_undo = {
                        "original_text": text,
                        "corrected_text": result.text,
                        "source": win_ctx.display_source,
                        "timestamp": entry.timestamp,
                        "mode_name": mode_name,
                    }
            log.info(
                "provider=%s mode=%s profile=%s exe=%s zero_sel=%s model=%s ms=%d tok=%d->%d unchanged=%s fallback=%s",
                trace.provider,
                mode_name,
                win_ctx.profile_id,
                win_ctx.exe_name or win_ctx.wm_class,
                used_zero_selection,
                result.model,
                result.latency_ms,
                result.input_tokens,
                result.output_tokens,
                unchanged,
                clipboard_fallback,
            )
            self._record_history(entry)
            return entry

        except Exception as exc:
            if used_zero_selection:
                try:
                    ops.send_key(ops.VK_RIGHT)
                except Exception:
                    pass
            if backup is not None and not restored:
                try:
                    ops.restore_clipboard(backup)
                    restored = True
                except Exception:
                    pass
            desc = classify_exception(exc, provider=provider_id)
            friendly = (
                format_catalog_error(exc, provider=provider_id, include_code=True)
                if isinstance(exc, TuxCatalogError)
                else format_provider_error(provider_id, exc)
            )
            trace.outcome = "error"
            trace.error_code = desc.code
            trace.error_type = type(exc).__name__
            trace.error_message = str(exc)[:500]
            trace.error_friendly = friendly
            trace.error_traceback = traceback.format_exc(limit=8)
            if isinstance(exc, TuxCatalogError) and exc.attempts:
                trace.attempts = list(exc.attempts)
            trace.toast_message = f"Erreur : {friendly}"
            log.error("Erreur pendant handle_hotkey(%s/%s) [%s]: %s", provider_id, mode_name, desc.code, friendly)
            self._emit_toast(f"Erreur : {friendly}", "error")
            return None
        finally:
            self._finalize_trace(trace, t_start)
            self._emit_tray("paused" if self.paused else "ready")
            self._busy_lock.release()

    def run_sandbox_test(
        self,
        text: str,
        mode_name: str,
        profile_id: str,
        config_override: Optional[AppConfig] = None,
    ) -> CorrectionResult:
        """Exécute un test direct depuis la zone Bac à sable sans modifier la config active."""
        cfg = config_override or self.config
        provider_id, engine = self._get_engine_for_mode(mode_name, cfg)
        is_override = config_override is not None and config_override is not self.config
        use_direct_mock = not isinstance(engine, (GeminiEngine, ClaudeEngine, OpenAICompatibleEngine))
        if not use_direct_mock and not self.router.has_any_available_provider(mode_name, cfg):
            raise TuxCatalogError(
                "TUX-API-KEY-MISSING",
                f"Clé API manquante pour {provider_id}. Configure-la dans l'onglet Général & API.",
                provider=provider_id,
            )
        if not text.strip():
            raise RuntimeError("Saisis un texte d'exemple avant de lancer le test.")

        mode_cfg = cfg.get_mode(mode_name)
        profile = cfg.get_profile_by_id(profile_id)
        fake_apps = {
            "chat": ("Discord.exe", "#general | Serveur Test - Discord", ""),
            "mail_pro": ("OUTLOOK.EXE", "Nouveau message - Outlook", ""),
            "forum": ("chrome.exe", "Reddit - Discussion", "https://www.reddit.com"),
            "ai_prompt": ("chrome.exe", "ChatGPT - Google Chrome", "https://chatgpt.com"),
            "default": ("notepad.exe", "Sans titre - Bloc-notes", ""),
        }
        app_name, title, url = fake_apps.get(profile.id, ("test.exe", profile.label, ""))
        fp_examples = (
            cfg.get_style_footprint_examples(profile.id)
            if (mode_name == "reformulate" and getattr(cfg, "style_footprint_enabled", False))
            else []
        )
        system_prompt = render_system_prompt(
            mode_cfg=mode_cfg,
            profile=profile,
            personal_dictionary=cfg.personal_dictionary,
            app_name=app_name,
            window_title=title,
            url=url,
            include_window_title=cfg.send_window_title_to_ai,
            natural_style_enabled=bool(getattr(cfg, "natural_style_enabled", True)),
            style_footprint_examples=fp_examples,
        )

        t_start = time.monotonic()
        trace = OperationTrace(
            event_type="sandbox",
            trigger_source="sandbox",
            mode_name=mode_name,
            mode_label=mode_cfg.label,
            exe_name=app_name,
            window_title=title,
            url=url,
            resolved_profile_id=profile.id,
            resolved_profile_label=profile.label,
            provider=provider_id,
            requested_model=mode_cfg.model,
            power_level=mode_cfg.power_level,
            temperature=mode_cfg.temperature,
            timeout_s=cfg.get_timeout_s(mode_name),
            system_prompt=system_prompt,
            original_text=text,
        )
        try:
            result = self.router.process_text(
                text,
                mode_cfg,
                system_prompt,
                cfg,
                exe_name=app_name,
                window_title=title,
                url=url,
                timeout_s=cfg.get_timeout_s(mode_name),
                engine_override=engine,
                provider_override=provider_id,
                direct_mock=use_direct_mock,
                isolate_engines=is_override,
            )
            result.style_metrics = analyze_style_metrics(text, result.text).to_dict()
            trace.provider = getattr(result, "provider", "") or provider_id
            trace.engine_kind = str(getattr(result, "engine_kind", "") or "")
            trace.actual_model = result.model
            trace.corrected_text = result.text
            trace.raw_llm_output = getattr(result, "raw_output", "") or ""
            trace.fallback_note = result.fallback_note
            trace.unchanged = result.text == text
            trace.input_tokens = result.input_tokens
            trace.output_tokens = result.output_tokens
            trace.thought_tokens = result.thought_tokens
            trace.ttft_ms = int(getattr(result, "ttft_ms", 0) or 0)
            trace.key_index = int(getattr(result, "key_index", 0) or 0)
            trace.routing_decision = str(getattr(result, "routing_decision", "") or "")
            trace.attempts = list(getattr(result, "attempts", []) or [])
            trace.timings_ms["llm_ms"] = result.latency_ms
            trace.outcome = "unchanged" if trace.unchanged else "success"
            result.trace_id = trace.trace_id
            self._finalize_trace(trace, t_start)

            entry = HistoryEntry(
                timestamp=datetime.datetime.now().strftime("%H:%M:%S"),
                mode_name=mode_name,
                mode_label=mode_cfg.label,
                source="Bac à sable",
                profile_label=profile.label,
                model=result.model,
                latency_ms=result.latency_ms,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                thought_tokens=result.thought_tokens,
                original_text=text,
                corrected_text=result.text,
                unchanged=(result.text == text),
                trace_id=trace.trace_id,
                provider=trace.provider,
                engine_kind=trace.engine_kind,
            )
            self._record_history(entry)
            return result
        except Exception as exc:
            desc = classify_exception(exc, provider=provider_id)
            friendly = (
                format_catalog_error(exc, provider=provider_id, include_code=True)
                if isinstance(exc, TuxCatalogError)
                else format_provider_error(provider_id, exc)
            )
            trace.outcome = "error"
            trace.error_code = desc.code
            trace.error_type = type(exc).__name__
            trace.error_message = str(exc)[:500]
            trace.error_friendly = friendly
            trace.error_traceback = traceback.format_exc(limit=8)
            if isinstance(exc, TuxCatalogError) and exc.attempts:
                trace.attempts = list(exc.attempts)
            self._finalize_trace(trace, t_start)
            raise

    def list_models_async(
        self,
        on_done: Callable[[list[str]], None],
        on_error: Callable[[str], None],
        provider: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> None:
        pid = provider or self.config.active_provider

        def _worker() -> None:
            try:
                engine = self.llm_registry.get_engine(
                    pid,
                    config=self.config,
                    api_key_override=api_key,
                    base_url_override=base_url,
                )
                models = engine.list_available_models()
                on_done(models)
            except Exception as exc:
                on_error(format_provider_error(pid, exc))

        threading.Thread(target=_worker, daemon=True).start()

    def test_connection_async(
        self,
        on_done: Callable[[bool, str], None],
        api_key: Optional[str] = None,
        provider: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
    ) -> None:
        pid = provider or self.config.active_provider
        target_model = model if model is not None else self.config.fast_mode.model

        def _worker() -> None:
            engine = self.llm_registry.get_engine(
                pid,
                config=self.config,
                api_key_override=api_key if api_key is not None else self.config.get_effective_api_key(pid),
                base_url_override=base_url,
            )
            ok, msg = engine.test_connection(target_model)
            on_done(ok, msg)

        threading.Thread(target=_worker, daemon=True).start()
