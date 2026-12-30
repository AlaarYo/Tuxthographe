"""Crash Guard global : hooks Python / Threads / Tkinter et écriture atomique `last_crash.json` (schéma v2)."""

from __future__ import annotations

import collections
import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from tuxthographe.config import AppConfig, get_config_path
from tuxthographe.core.bug_reporter import (
    MAX_BREADCRUMBS,
    MAX_REPORT_BYTES,
    build_v2_report_payload,
    enforce_payload_size_limit,
    sanitize_crash_text,
    sanitize_user_paths,
)

__all__ = [
    "BreadcrumbRecorder",
    "CrashGuard",
    "get_breadcrumb_recorder",
    "get_last_crash_path",
    "record_breadcrumb",
    "sanitize_crash_text",
    "sanitize_user_paths",
]


def get_last_crash_path() -> Path:
    """Retourne le chemin par défaut du dernier rapport de crash sanitisé."""
    return get_config_path().parent / "last_crash.json"


class BreadcrumbRecorder:
    """Tampon circulaire thread-safe des derniers événements internes (zéro texte perso)."""

    def __init__(self, maxlen: int = MAX_BREADCRUMBS) -> None:
        self._items: collections.deque[tuple[float, str]] = collections.deque(maxlen=max(1, maxlen))
        self._lock = threading.Lock()
        self._t0 = time.monotonic()

    def record(self, event: str, detail: str = "") -> None:
        now = time.monotonic()
        clean_event = sanitize_crash_text((event or "").strip())[:48]
        clean_detail = sanitize_crash_text((detail or "").strip())[:160]
        if not clean_event:
            return
        entry = f"{clean_event} {clean_detail}".strip()
        with self._lock:
            self._items.append((now, entry))

    def snapshot(self) -> list[str]:
        now = time.monotonic()
        with self._lock:
            items = list(self._items)
        out: list[str] = []
        for ts, msg in items:
            delta = max(0.0, now - ts)
            out.append(f"-{delta:.1f}s {msg}")
        return out

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


_GLOBAL_BREADCRUMBS = BreadcrumbRecorder()


def get_breadcrumb_recorder() -> BreadcrumbRecorder:
    return _GLOBAL_BREADCRUMBS


def record_breadcrumb(event: str, detail: str = "") -> None:
    """Enregistre un événement interne léger dans le tampon global."""
    _GLOBAL_BREADCRUMBS.record(event, detail)


class CrashGuard:
    """Intercepte les exceptions non gérées et sauvegarde `last_crash.json` sanitisé (schéma v2)."""

    def __init__(
        self,
        *,
        storage_path: Optional[Path] = None,
        config_provider: Optional[Callable[[], Optional[AppConfig]]] = None,
        extra_secrets_provider: Optional[Callable[[], Iterable[str]]] = None,
        ops_module: object = None,
        breadcrumbs: Optional[BreadcrumbRecorder] = None,
    ) -> None:
        self.storage_path = Path(storage_path) if storage_path is not None else get_last_crash_path()
        self._config_provider = config_provider
        self._extra_secrets_provider = extra_secrets_provider
        self._ops_module = ops_module
        self._breadcrumbs = breadcrumbs if breadcrumbs is not None else _GLOBAL_BREADCRUMBS

        self._installed = False
        self._prev_sys_hook: Any = None
        self._prev_thread_hook: Any = None
        self._tk_root: Any = None
        self._prev_tk_hook: Any = None
        self._write_lock = threading.Lock()

    def _get_config(self) -> Optional[AppConfig]:
        if callable(self._config_provider):
            try:
                return self._config_provider()
            except Exception:
                return None
        return None

    def _get_extra_secrets(self) -> list[str]:
        out: list[str] = []
        if callable(self._extra_secrets_provider):
            try:
                for item in self._extra_secrets_provider():
                    if item:
                        out.append(str(item))
            except Exception:
                pass
        return out

    def _collect_env_snapshot(self) -> dict[str, Any]:
        plat_info: dict[str, Any] = {}
        diag_fn = getattr(self._ops_module, "get_platform_diagnostics", None)
        if callable(diag_fn):
            try:
                plat_info = dict(diag_fn())
            except Exception:
                plat_info = {"os": sys.platform}
        else:
            plat_info = {"os": sys.platform}
        return {"platform": plat_info}

    def capture_exception(
        self,
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: Any,
        *,
        area: str = "ui",
        trigger_source: str = "crash_guard",
        extra_context: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Formate, sanitise et écrit atomiquement `last_crash.json` conforme au schéma v2."""
        extra_secrets = self._get_extra_secrets()
        raw_tb = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        exc_name = getattr(exc_type, "__name__", "Exception")
        exc_msg = sanitize_crash_text(str(exc_value or ""), extra_secrets)
        summary = f"{exc_name}: {exc_msg}" if exc_msg else exc_name

        error_code = ""
        if hasattr(exc_value, "code") and isinstance(getattr(exc_value, "code"), str):
            cand = str(getattr(exc_value, "code"))
            if cand.startswith("TUX-"):
                error_code = cand

        payload = build_v2_report_payload(
            report_type="crash",
            severity="bloquant",
            area=area,
            error_code=error_code,
            summary=summary,
            stacktrace=raw_tb,
            breadcrumbs=self._breadcrumbs.snapshot(),
            config=self._get_config(),
            env_snapshot=self._collect_env_snapshot(),
            trace_dict=extra_context,
            trigger_source=trigger_source,
            extra_secrets=extra_secrets,
        )
        payload = enforce_payload_size_limit(payload, MAX_REPORT_BYTES)

        with self._write_lock:
            try:
                self.storage_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.storage_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                if sys.platform != "win32":
                    try:
                        os.chmod(tmp, 0o600)
                    except OSError:
                        pass
                tmp.replace(self.storage_path)
                if sys.platform != "win32":
                    try:
                        os.chmod(self.storage_path, 0o600)
                    except OSError:
                        pass
            except OSError:
                pass
        return payload

    def attach_tk(self, tk_root: Any) -> None:
        """Branche `tk_root.report_callback_exception` pour capturer les erreurs de callbacks UI."""
        if tk_root is None:
            return
        existing_hook = getattr(tk_root, "report_callback_exception", None)
        if self._tk_root is tk_root or getattr(existing_hook, "_tux_crash_guard_hook", False):
            return
        self._tk_root = tk_root
        self._prev_tk_hook = existing_hook

        def _tk_handler(exc_type: type[BaseException], exc_value: BaseException, exc_tb: Any) -> None:
            try:
                self.capture_exception(exc_type, exc_value, exc_tb, area="ui", trigger_source="crash_guard")
            except Exception:
                pass
            if callable(self._prev_tk_hook):
                try:
                    self._prev_tk_hook(exc_type, exc_value, exc_tb)
                except Exception:
                    pass

        _tk_handler._tux_crash_guard_hook = True  # type: ignore[attr-defined]
        try:
            tk_root.report_callback_exception = _tk_handler
        except Exception:
            pass

    def install(self, tk_root: Any = None) -> None:
        """Installe les hooks globaux (`sys.excepthook`, `threading.excepthook` et Tk si fourni)."""
        if not self._installed:
            self._prev_sys_hook = sys.excepthook
            self._prev_thread_hook = getattr(threading, "excepthook", None)

            def _sys_handler(exc_type: type[BaseException], exc_value: BaseException, exc_tb: Any) -> None:
                if not issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
                    try:
                        self.capture_exception(exc_type, exc_value, exc_tb, area="ui", trigger_source="crash_guard")
                    except Exception:
                        pass
                if callable(self._prev_sys_hook):
                    self._prev_sys_hook(exc_type, exc_value, exc_tb)

            def _thread_handler(args: Any) -> None:
                exc_type = getattr(args, "exc_type", Exception)
                exc_value = getattr(args, "exc_value", Exception("thread_error"))
                exc_tb = getattr(args, "exc_traceback", None)
                if exc_type is not SystemExit:
                    try:
                        self.capture_exception(exc_type, exc_value, exc_tb, area="llm-routing", trigger_source="crash_guard")
                    except Exception:
                        pass
                if callable(self._prev_thread_hook):
                    self._prev_thread_hook(args)

            sys.excepthook = _sys_handler
            if hasattr(threading, "excepthook"):
                threading.excepthook = _thread_handler
            self._installed = True

        if tk_root is not None:
            self.attach_tk(tk_root)

    def uninstall(self) -> None:
        """Restaure proprement les hooks d'origine."""
        if self._installed:
            if self._prev_sys_hook is not None:
                sys.excepthook = self._prev_sys_hook
            if hasattr(threading, "excepthook") and self._prev_thread_hook is not None:
                threading.excepthook = self._prev_thread_hook
            self._installed = False
        if self._tk_root is not None and self._prev_tk_hook is not None:
            try:
                self._tk_root.report_callback_exception = self._prev_tk_hook
            except Exception:
                pass
            self._tk_root = None
            self._prev_tk_hook = None

    def load_pending_crash(self) -> Optional[dict[str, Any]]:
        """Charge `last_crash.json` s'il existe et est valide."""
        if not self.storage_path.exists():
            return None
        try:
            data = json.loads(self.storage_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("schema_version") == 2:
                return data
            return None
        except Exception:
            return None

    def clear_pending_crash(self) -> bool:
        """Supprime `last_crash.json` après envoi ou fermeture par l'utilisateur."""
        try:
            if self.storage_path.exists():
                self.storage_path.unlink()
                return True
            return False
        except OSError:
            return False
