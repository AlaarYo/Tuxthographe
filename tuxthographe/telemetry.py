"""Télémétrie de test enrichie, retours utilisateur et export Markdown / JSON sanitisé."""

from __future__ import annotations

import collections
import datetime
import difflib
import json
import os
import re
import sys
import threading
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

from tuxthographe import __version__
from tuxthographe.config import AppConfig, get_reports_dir
from tuxthographe.logging_setup import get_log_path

FEEDBACK_CATEGORIES: list[tuple[str, str]] = [
    ("bad_correction", "Mauvaise correction / reformulation"),
    ("app_bug", "Bug dans une application"),
    ("wrong_context", "Mauvais contexte / ton"),
    ("latency_error", "Latence / timeout / erreur API"),
    ("ui_ux", "Ergonomie / accessibilité"),
    ("suggestion", "Suggestion / autre"),
]

FEEDBACK_SEVERITIES: list[str] = ["Mineur", "Gênant", "Bloquant"]

CATEGORY_LABELS: dict[str, str] = dict(FEEDBACK_CATEGORIES)

_SENSITIVE_KEY_TOKENS = (
    "api_key",
    "apikey",
    "provider_api_keys",
    "provider_api_key_pools",
    "api_key_pool",
    "x-api-key",
    "authorization",
    "secret",
    "password",
    "access_token",
)

_SECRET_TEXT_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
    re.compile(r"\bgsk_[0-9A-Za-z_\-]{16,}\b"),
    re.compile(r"\bAQ\.[0-9A-Za-z_\-]{16,}\b"),
    re.compile(r"\bghp_[0-9A-Za-z]{20,}\b"),
    re.compile(r"\bgithub_pat_[0-9A-Za-z_]{20,}\b"),
    re.compile(r"\bdpapi:[A-Za-z0-9+/=]{12,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{12,}", re.IGNORECASE),
]

_MAX_PERSISTED_TRACES = 500
_RING_BUFFER_SIZE = 200


def sanitize_string(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Masque tout motif de clé API / token dans une chaîne."""
    out = text or ""
    if not out:
        return out
    for secret in extra_secrets:
        s = (secret or "").strip()
        if len(s) >= 8 and s in out:
            out = out.replace(s, "[SECRET_MASQUÉ]")
    for pattern in _SECRET_TEXT_PATTERNS:
        out = pattern.sub("[SECRET_MASQUÉ]", out)
    return out


def sanitize_secrets(data: Any, extra_secrets: Iterable[str] = ()) -> Any:
    """Nettoie récursivement dicts/listes/chaînes pour éviter toute fuite de clé API."""
    secrets_tuple = tuple(s for s in extra_secrets if s and len(s.strip()) >= 8)
    if isinstance(data, str):
        return sanitize_string(data, secrets_tuple)
    if isinstance(data, dict):
        cleaned: dict[str, Any] = {}
        for k, v in data.items():
            key_low = str(k).lower()
            if any(tok in key_low for tok in _SENSITIVE_KEY_TOKENS):
                if isinstance(v, dict):
                    sanitized_dict: dict[str, Any] = {}
                    for sub_k, sub_v in v.items():
                        if isinstance(sub_v, (list, tuple)):
                            sanitized_dict[str(sub_k)] = [
                                "[CONFIGURÉE]" if item else "" for item in sub_v
                            ]
                        else:
                            sanitized_dict[str(sub_k)] = "[CONFIGURÉE]" if sub_v else ""
                    cleaned[str(k)] = sanitized_dict
                elif isinstance(v, (list, tuple)):
                    cleaned[str(k)] = ["[MASQUÉ]" if item else "" for item in v]
                elif v:
                    cleaned[str(k)] = "[MASQUÉ]"
                else:
                    cleaned[str(k)] = ""
            else:
                cleaned[str(k)] = sanitize_secrets(v, secrets_tuple)
        return cleaned
    if isinstance(data, (list, tuple)):
        return [sanitize_secrets(item, secrets_tuple) for item in data]
    return data


def _now_iso_and_local() -> tuple[str, str]:
    now = datetime.datetime.now().astimezone()
    return (now.isoformat(timespec="seconds"), now.strftime("%Y-%m-%d %H:%M:%S"))


@dataclass
class OperationTrace:
    """Trace technique exhaustive d'une tentative (succès, refus, abort, timeout ou erreur)."""

    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    timestamp_iso: str = ""
    local_time: str = ""
    event_type: str = "hotkey"  # "hotkey" | "sandbox" | "feedback_snapshot"
    trigger_source: str = "hotkey"
    mode_name: str = ""
    mode_label: str = ""

    # Contexte fenêtre / application
    window_id: int = 0
    exe_name: str = ""
    wm_class: str = ""
    pid: int = 0
    window_title: str = ""
    url: str = ""
    url_skipped_by_profile: bool = False
    is_browser: bool = False
    is_ide: bool = False
    resolved_profile_id: str = ""
    resolved_profile_label: str = ""
    matched_keyword: str = ""

    # Éditabilité / Focus
    editable_checked: bool = False
    editable: bool = False
    editable_reason: str = ""
    focus_details: dict[str, Any] = field(default_factory=dict)

    # Pipeline OS (presse-papier & clavier)
    clipboard_backend: str = ""
    key_backend: str = ""
    clipboard_backup_formats: list[int] = field(default_factory=list)
    initial_copy_sent_ok: Optional[bool] = None
    initial_copy_changed: Optional[bool] = None
    zero_selection_attempted: bool = False
    zero_selection_used: bool = False
    zero_selection_guard: str = ""
    window_changed: bool = False
    tab_changed: bool = False
    fg_after_exe: str = ""
    fg_after_title: str = ""
    paste_policy: str = ""
    paste_ok: Optional[bool] = None
    pasted_on_return: bool = False
    clipboard_fallback: bool = False
    timings_ms: dict[str, int] = field(default_factory=dict)

    # LLM
    provider: str = ""
    requested_model: str = ""
    actual_model: str = ""
    power_level: str = ""
    temperature: float = 0.0
    timeout_s: int = 0
    fallback_note: str = ""
    system_prompt: str = ""
    original_text: str = ""
    corrected_text: str = ""
    raw_llm_output: str = ""
    unchanged: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    thought_tokens: int = 0

    # Résultat & erreurs
    outcome: str = "started"  # success | unchanged | clipboard_fallback | pasted_on_return | aborted | error | cancelled
    toast_message: str = ""
    error_code: str = ""
    error_type: str = ""
    error_message: str = ""
    error_friendly: str = ""
    error_traceback: str = ""
    ttft_ms: int = 0
    key_index: int = -1
    routing_decision: str = ""
    attempts: list[dict[str, Any]] = field(default_factory=list)
    engine_kind: str = ""

    def __post_init__(self) -> None:
        if not self.timestamp_iso or not self.local_time:
            iso, loc = _now_iso_and_local()
            if not self.timestamp_iso:
                self.timestamp_iso = iso
            if not self.local_time:
                self.local_time = loc

    @property
    def is_anomaly(self) -> bool:
        return self.outcome in ("error", "aborted", "cancelled") or bool(self.error_message) or (self.paste_ok is False)

    @property
    def short_summary(self) -> str:
        t = self.local_time.split(" ")[-1] if self.local_time else ""
        app = self.exe_name or self.wm_class or self.event_type
        mode = self.mode_name or "-"
        return f"[{t}] {app} · {mode} · {self.outcome}"

    def to_dict(self, include_texts: bool = True) -> dict[str, Any]:
        data = asdict(self)
        if not include_texts:
            data["original_text"] = f"[Texte masqué — {len(self.original_text)} car.]" if self.original_text else ""
            data["corrected_text"] = f"[Texte masqué — {len(self.corrected_text)} car.]" if self.corrected_text else ""
            data["raw_llm_output"] = ""
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OperationTrace":
        valid = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        return cls(**valid)


@dataclass
class FeedbackReport:
    """Retour utilisateur structuré lié à une trace ou à la fenêtre active."""

    report_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    timestamp_iso: str = ""
    local_datetime: str = ""
    category: str = "app_bug"
    category_label: str = ""
    severity: str = "Gênant"
    comment: str = ""
    expected_text: str = ""
    linked_trace_id: str = ""
    linked_trace: Optional[dict[str, Any]] = None
    active_window_snapshot: dict[str, Any] = field(default_factory=dict)
    include_texts: bool = True
    include_tech_details: bool = True

    def __post_init__(self) -> None:
        if not self.timestamp_iso or not self.local_datetime:
            iso, loc = _now_iso_and_local()
            if not self.timestamp_iso:
                self.timestamp_iso = iso
            if not self.local_datetime:
                self.local_datetime = loc
        if not self.category_label:
            self.category_label = CATEGORY_LABELS.get(self.category, self.category)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FeedbackReport":
        valid = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        return cls(**valid)


def _slug_token(raw: str, fallback: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "", (raw or "").lower())
    return clean or fallback


def _safe_unified_diff(original: str, corrected: str) -> str:
    if not original and not corrected:
        return ""
    if original == corrected:
        return "(aucune différence)"
    lines = list(
        difflib.unified_diff(
            original.splitlines(),
            corrected.splitlines(),
            fromfile="original",
            tofile="resultat",
            lineterm="",
        )
    )
    return "\n".join(lines[:60])


class TelemetryManager:
    """Collecte, persiste et exporte les traces techniques et retours utilisateur."""

    def __init__(
        self,
        storage_dir: Optional[Path] = None,
        persist: bool = True,
        extra_secrets_provider: Optional[Any] = None,
    ) -> None:
        self.storage_dir = storage_dir or get_reports_dir()
        self.persist = bool(persist)
        self._extra_secrets_provider = extra_secrets_provider
        self._lock = threading.Lock()
        self._traces: collections.deque[OperationTrace] = collections.deque(maxlen=_RING_BUFFER_SIZE)
        self._feedbacks: list[FeedbackReport] = []

        if self.persist:
            self._load_existing()

    @property
    def traces_path(self) -> Path:
        return self.storage_dir / "traces.jsonl"

    @property
    def feedbacks_path(self) -> Path:
        return self.storage_dir / "feedback.jsonl"

    def _get_extra_secrets(self) -> list[str]:
        if callable(self._extra_secrets_provider):
            try:
                vals = self._extra_secrets_provider()
                return [str(v) for v in vals if v]
            except Exception:
                return []
        return []

    def _load_existing(self) -> None:
        if self.traces_path.exists():
            try:
                lines = self.traces_path.read_text(encoding="utf-8", errors="replace").splitlines()
                tail = lines[-_RING_BUFFER_SIZE:]
                with self._lock:
                    self._traces.clear()
                    for line in tail:
                        if not line.strip():
                            continue
                        obj = json.loads(line)
                        if isinstance(obj, dict):
                            self._traces.appendleft(OperationTrace.from_dict(obj))
            except Exception:
                pass

        if self.feedbacks_path.exists():
            try:
                lines = self.feedbacks_path.read_text(encoding="utf-8", errors="replace").splitlines()
                loaded: list[FeedbackReport] = []
                for line in lines:
                    if not line.strip():
                        continue
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        loaded.append(FeedbackReport.from_dict(obj))
                with self._lock:
                    self._feedbacks = list(reversed(loaded))
            except Exception:
                pass

    def _rewrite_traces_file_locked(self) -> None:
        if not self.persist:
            return
        try:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            secrets = self._get_extra_secrets()
            ordered = list(reversed(self._traces))[-_MAX_PERSISTED_TRACES:]
            tmp = self.traces_path.with_suffix(".tmp")
            payload = "\n".join(
                json.dumps(sanitize_secrets(t.to_dict(include_texts=True), secrets), ensure_ascii=False)
                for t in ordered
            )
            tmp.write_text((payload + "\n") if payload else "", encoding="utf-8")
            tmp.replace(self.traces_path)
        except Exception:
            pass

    def _append_feedback_file_locked(self, report: FeedbackReport) -> None:
        if not self.persist:
            return
        try:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            secrets = self._get_extra_secrets()
            line = json.dumps(sanitize_secrets(report.to_dict(), secrets), ensure_ascii=False)
            with self.feedbacks_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass

    def record_trace(self, trace: OperationTrace) -> OperationTrace:
        secrets = self._get_extra_secrets()
        safe_dict = sanitize_secrets(trace.to_dict(include_texts=True), secrets)
        clean_trace = OperationTrace.from_dict(safe_dict)
        with self._lock:
            self._traces.appendleft(clean_trace)
            if self.persist:
                try:
                    self.storage_dir.mkdir(parents=True, exist_ok=True)
                    with self.traces_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(safe_dict, ensure_ascii=False) + "\n")
                    # Compacte occasionnellement si trop de lignes
                    if len(self._traces) >= _RING_BUFFER_SIZE and self.traces_path.stat().st_size > 2 * 1024 * 1024:
                        self._rewrite_traces_file_locked()
                except Exception:
                    pass
        return clean_trace

    def update_trace(self, trace_id: str, **updates: Any) -> Optional[OperationTrace]:
        if not trace_id:
            return None
        secrets = self._get_extra_secrets()
        safe_updates = sanitize_secrets(updates, secrets)
        with self._lock:
            target: Optional[OperationTrace] = None
            for t in self._traces:
                if t.trace_id == trace_id:
                    for k, v in safe_updates.items():
                        if hasattr(t, k):
                            setattr(t, k, v)
                    target = t
                    break
            if target is not None:
                self._rewrite_traces_file_locked()
            return target

    def get_trace_by_id(self, trace_id: str) -> Optional[OperationTrace]:
        if not trace_id:
            return None
        with self._lock:
            for t in self._traces:
                if t.trace_id == trace_id:
                    return t
        return None

    def get_recent_traces(self, limit: int = 50) -> list[OperationTrace]:
        with self._lock:
            return list(self._traces)[: max(1, limit)]

    def record_feedback(
        self,
        category: str,
        comment: str,
        severity: str = "Gênant",
        expected_text: str = "",
        linked_trace_id: str = "",
        active_window_snapshot: Optional[dict[str, Any]] = None,
        include_texts: bool = True,
        include_tech_details: bool = True,
    ) -> FeedbackReport:
        secrets = self._get_extra_secrets()
        linked_obj = self.get_trace_by_id(linked_trace_id) if linked_trace_id else None
        linked_dict: Optional[dict[str, Any]] = None
        if linked_obj is not None:
            if include_tech_details:
                linked_dict = sanitize_secrets(linked_obj.to_dict(include_texts=include_texts), secrets)
            else:
                linked_dict = {
                    "trace_id": linked_obj.trace_id,
                    "local_time": linked_obj.local_time,
                    "mode_name": linked_obj.mode_name,
                    "exe_name": linked_obj.exe_name,
                    "outcome": linked_obj.outcome,
                    "original_text": sanitize_string(linked_obj.original_text, secrets) if include_texts else "",
                    "corrected_text": sanitize_string(linked_obj.corrected_text, secrets) if include_texts else "",
                }

        snap = sanitize_secrets(active_window_snapshot or {}, secrets) if include_tech_details else {}
        report = FeedbackReport(
            category=category,
            category_label=CATEGORY_LABELS.get(category, category),
            severity=severity if severity in FEEDBACK_SEVERITIES else "Gênant",
            comment=sanitize_string((comment or "").strip(), secrets),
            expected_text=sanitize_string((expected_text or "").strip(), secrets) if include_texts else "",
            linked_trace_id=linked_trace_id,
            linked_trace=linked_dict,
            active_window_snapshot=snap,
            include_texts=bool(include_texts),
            include_tech_details=bool(include_tech_details),
        )
        with self._lock:
            self._feedbacks.insert(0, report)
            self._append_feedback_file_locked(report)
        return report

    def get_feedbacks(self) -> list[FeedbackReport]:
        with self._lock:
            return list(self._feedbacks)

    def clear_test_data(self) -> None:
        with self._lock:
            self._traces.clear()
            self._feedbacks.clear()
            if self.persist:
                for p in (self.traces_path, self.feedbacks_path):
                    try:
                        if p.exists():
                            p.unlink()
                    except OSError:
                        pass

    def collect_environment_snapshot(
        self,
        config: AppConfig,
        ops_module: object = None,
        hotkey_errors: Optional[list[str]] = None,
        local_ai_manager: Any = None,
    ) -> dict[str, Any]:
        """Rassemble les infos système/config 100 % sanitisées pour le rapport debug."""
        plat_info: dict[str, Any] = {}
        diag_fn = getattr(ops_module, "get_platform_diagnostics", None)
        if callable(diag_fn):
            try:
                plat_info = dict(diag_fn())
            except Exception as exc:
                plat_info = {"os": sys.platform, "diag_error": str(exc)}
        else:
            plat_info = {"os": sys.platform}

        secrets = self._get_extra_secrets()
        env_keys = {
            "GEMINI_API_KEY": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
            "ANTHROPIC_API_KEY": bool(os.environ.get("ANTHROPIC_API_KEY", "").strip()),
            "OPENAI_API_KEY": bool(os.environ.get("OPENAI_API_KEY", "").strip()),
        }
        stored_keys = {
            pid: bool(config.get_stored_api_key(pid))
            for pid in ("gemini", "claude", "openai_compatible")
        }
        stored_key_counts = {
            pid: len(config.get_stored_api_keys(pid))
            if hasattr(config, "get_stored_api_keys")
            else (1 if config.get_stored_api_key(pid) else 0)
            for pid in ("gemini", "claude", "openai_compatible")
        }

        try:
            from tuxthographe.core.bug_reporter import resolve_worker_url

            bug_report_worker_configured = bool(resolve_worker_url(config))
        except Exception:
            bug_report_worker_configured = bool(
                str(getattr(config, "bug_report_worker_url", "") or "").strip()
                or os.environ.get("TUXTHOGRAPHE_REPORTS_URL", "").strip()
            )

        cfg_summary = {
            "active_provider": config.active_provider,
            "openai_base_url": config.openai_base_url,
            "ttft_timeout_s": getattr(config, "ttft_timeout_s", 4.0),
            "routing_policy": getattr(config, "routing_policy", "auto"),
            "auto_provider_fallback": bool(getattr(config, "auto_provider_fallback", True)),
            "privacy_blacklist_enabled": bool(getattr(config, "privacy_blacklist_enabled", True)),
            "privacy_blacklist_count": len(getattr(config, "privacy_blacklist_apps", ()))
            + len(getattr(config, "privacy_blacklist_keywords", ())),
            "test_mode": config.test_mode,
            "feedback_hotkey": config.feedback_hotkey,
            "fast_mode": {
                "provider": config.get_mode_provider("fast"),
                "model": config.fast_mode.model,
                "hotkey": config.fast_mode.hotkey,
                "power_level": config.fast_mode.power_level,
                "temperature": config.fast_mode.temperature,
                "timeout_s": config.get_timeout_s("fast"),
            },
            "reformulate_mode": {
                "provider": config.get_mode_provider("reformulate"),
                "model": config.reformulate_mode.model,
                "hotkey": config.reformulate_mode.hotkey,
                "power_level": config.reformulate_mode.power_level,
                "temperature": config.reformulate_mode.temperature,
                "timeout_s": config.get_timeout_s("reformulate"),
            },
            "zero_selection_mode": config.zero_selection_mode,
            "zero_selection_max_chars": config.zero_selection_max_chars,
            "zero_selection_max_lines": config.zero_selection_max_lines,
            "read_browser_url": config.read_browser_url,
            "on_window_left": config.on_window_left,
            "send_window_title_to_ai": config.send_window_title_to_ai,
            "auto_submit_ai_prompt": config.auto_submit_ai_prompt,
            "persist_history": config.persist_history,
            "show_toast": config.show_toast,
            "theme_mode": config.theme_mode,
            "ui_scale": config.ui_scale,
            "toast_duration_scale": config.toast_duration_scale,
            "sound_feedback": config.sound_feedback,
            "accessible_diff_markers": config.accessible_diff_markers,
            "reduced_motion": config.reduced_motion,
            "natural_style_enabled": bool(getattr(config, "natural_style_enabled", True)),
            "surgical_patch_enabled": bool(getattr(config, "surgical_patch_enabled", True)),
            "surgical_patch_min_chars": int(getattr(config, "surgical_patch_min_chars", 200)),
            "style_footprint_enabled": bool(getattr(config, "style_footprint_enabled", False)),
            "style_footprint_scope": str(getattr(config, "style_footprint_scope", "per_profile")),
            "style_footprint_count": (
                len(getattr(config, "style_footprint_examples", ()))
                + sum(len(v) for v in (getattr(config, "style_footprint_by_profile", {}) or {}).values())
            ),
            "local_tier_override": str(getattr(config, "local_tier_override", "auto")),
            "local_selected_model_id": str(getattr(config, "local_selected_model_id", "")),
            "local_idle_unload_s": int(getattr(config, "local_idle_unload_s", 300)),
            "local_grammalecte_enabled": bool(getattr(config, "local_grammalecte_enabled", True)),
            "battery_saver_enabled": bool(getattr(config, "battery_saver_enabled", True)),
            "battery_saver_os_only": bool(getattr(config, "battery_saver_os_only", True)),
            "battery_saver_threshold_pct": int(getattr(config, "battery_saver_threshold_pct", 20)),
            "battery_saver_fallback": str(getattr(config, "battery_saver_fallback", "cloud")),
            "allow_metered_downloads": bool(getattr(config, "allow_metered_downloads", False)),
            "auto_check_updates": bool(getattr(config, "auto_check_updates", True)),
            "update_check_interval_hours": int(getattr(config, "update_check_interval_hours", 0)),
            "include_prerelease_updates": bool(getattr(config, "include_prerelease_updates", False)),
            "bug_report_worker_configured": bug_report_worker_configured,
            "stored_api_keys_present": stored_keys,
            "stored_key_counts": stored_key_counts,
            "env_api_keys_present": env_keys,
            "profiles": [
                {"id": p.id, "label": p.label, "keywords_count": len(p.keywords)}
                for p in config.profiles
            ],
            "personal_dictionary_count": len(config.personal_dictionary),
        }

        hw_info: dict[str, Any] = {}
        try:
            from tuxthographe.core.hardware_probe import probe_hardware

            models_dir = config.get_models_dir() if hasattr(config, "get_models_dir") else None
            hw_info = probe_hardware(
                models_dir=models_dir,
                tier_override=str(getattr(config, "local_tier_override", "auto")),
            ).to_dict()
        except Exception as exc:
            hw_info = {"error": str(exc)[:160]}

        net_info: dict[str, Any] = {}
        try:
            from tuxthographe.core.network_probe import probe_network

            net_info = probe_network().to_dict()
        except Exception as exc:
            net_info = {"error": str(exc)[:160]}

        local_ai_info: dict[str, Any] = {}
        try:
            if local_ai_manager is not None:
                local_ai_info = local_ai_manager.get_status_snapshot()
            else:
                from tuxthographe.core.local_runtime import get_local_ai_status_snapshot

                models_dir = config.get_models_dir() if hasattr(config, "get_models_dir") else Path.home() / ".local" / "share" / "tuxthographe" / "models"
                local_ai_info = get_local_ai_status_snapshot(
                    models_dir=models_dir,
                    selected_model_id=str(getattr(config, "local_selected_model_id", "")),
                )
        except Exception as exc:
            local_ai_info = {"error": str(exc)[:160]}

        return sanitize_secrets(
            {
                "app_version": __version__,
                "generated_at": _now_iso_and_local()[1],
                "python_version": sys.version.split()[0],
                "platform": plat_info,
                "hardware": hw_info,
                "network": net_info,
                "local_ai": local_ai_info,
                "config": cfg_summary,
                "hotkey_errors": list(hotkey_errors or []),
            },
            secrets,
        )

    def _read_log_tail(self, max_lines: int = 80) -> list[str]:
        log_path = get_log_path()
        if not log_path.exists():
            return []
        try:
            secrets = self._get_extra_secrets()
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            return [sanitize_string(line, secrets) for line in lines[-max_lines:]]
        except Exception:
            return []

    def get_summary_stats(self) -> dict[str, int]:
        with self._lock:
            traces = list(self._traces)
            fb_count = len(self._feedbacks)
        anomalies = sum(1 for t in traces if t.is_anomaly)
        successes = sum(1 for t in traces if t.outcome in ("success", "unchanged", "pasted_on_return", "clipboard_fallback"))
        return {
            "traces": len(traces),
            "successes": successes,
            "anomalies": anomalies,
            "feedbacks": fb_count,
        }

    def _build_app_matrix(self, traces: list[OperationTrace]) -> list[dict[str, Any]]:
        buckets: dict[tuple[str, str], dict[str, Any]] = {}
        for t in traces:
            app = t.exe_name or t.wm_class or ("Bac à sable" if t.event_type == "sandbox" else "?")
            prof = t.resolved_profile_label or t.resolved_profile_id or "-"
            key = (app, prof)
            b = buckets.setdefault(
                key,
                {"app": app, "profile": prof, "total": 0, "ok": 0, "zero_sel": 0, "fail": 0, "lat_sum": 0, "lat_n": 0},
            )
            b["total"] += 1
            if t.zero_selection_used:
                b["zero_sel"] += 1
            if t.is_anomaly:
                b["fail"] += 1
            elif t.outcome in ("success", "unchanged", "pasted_on_return", "clipboard_fallback"):
                b["ok"] += 1
            total_ms = t.timings_ms.get("llm_ms") or t.timings_ms.get("total_ms")
            if isinstance(total_ms, int) and total_ms > 0:
                b["lat_sum"] += total_ms
                b["lat_n"] += 1
        rows = list(buckets.values())
        rows.sort(key=lambda r: (-r["fail"], -r["total"], r["app"]))
        for r in rows:
            r["avg_ms"] = int(r["lat_sum"] / r["lat_n"]) if r["lat_n"] else 0
        return rows

    def generate_markdown_report(self, env_snapshot: dict[str, Any]) -> str:
        """Génère un rapport de test Markdown très lisible et exhaustif."""
        with self._lock:
            traces = list(self._traces)
            feedbacks = list(self._feedbacks)

        plat = env_snapshot.get("platform") or {}
        cfg = env_snapshot.get("config") or {}
        fast = cfg.get("fast_mode") or {}
        ref = cfg.get("reformulate_mode") or {}
        stats = self.get_summary_stats()
        anomalies = [t for t in traces if t.is_anomaly]
        app_rows = self._build_app_matrix(traces)
        log_tail = self._read_log_tail(80)

        os_label = plat.get("pretty_name") or plat.get("platform") or plat.get("os") or sys.platform
        prov_label = cfg.get("active_provider", "gemini")

        lines: list[str] = [
            f"# Rapport de test — Tuxthographe v{env_snapshot.get('app_version', __version__)}",
            "",
            f"> Généré le **{env_snapshot.get('generated_at', '')}** · OS : **{os_label}** · Fournisseur actif : **{prov_label}**",
            "",
            "## 1. Environnement & Configuration (sanitisée)",
            "",
            "| Paramètre | Valeur |",
            "| :--- | :--- |",
            f"| OS / Distribution | `{os_label}` |",
            f"| Session / Compositeur | `{plat.get('session_type', '?')}` / `{plat.get('compositor', '?')}` |",
            f"| Python | `{env_snapshot.get('python_version', '?')}` |",
            f"| Backends I/O | Presse-papier : `{plat.get('clipboard_backend', '?')}` · Clavier : `{plat.get('key_backend', '?')}` |",
            f"| Fournisseur actif | `{prov_label}` |",
            f"| Mode Rapide | `{fast.get('provider', '?')}` / `{fast.get('model', '?')}` · `{fast.get('hotkey', '?')}` · réflexion `{fast.get('power_level', '?')}` · timeout `{fast.get('timeout_s', '?')}s` |",
            f"| Mode Reformulation | `{ref.get('provider', '?')}` / `{ref.get('model', '?')}` · `{ref.get('hotkey', '?')}` · réflexion `{ref.get('power_level', '?')}` · timeout `{ref.get('timeout_s', '?')}s` |",
            f"| Zéro Sélection | `{cfg.get('zero_selection_mode', '?')}` (max `{cfg.get('zero_selection_max_chars', '?')}` car.) |",
            f"| Si fenêtre quittée | `{cfg.get('on_window_left', '?')}` |",
            f"| URL navigateur / Titre IA | URL=`{cfg.get('read_browser_url')}` · Titre=`{cfg.get('send_window_title_to_ai')}` |",
            "",
        ]

        hk_errors = env_snapshot.get("hotkey_errors") or []
        if hk_errors:
            lines.append("**Alertes raccourcis :**")
            for err in hk_errors:
                lines.append(f"- {err}")
            lines.append("")

        tools = plat.get("tools")
        if isinstance(tools, dict) and tools:
            installed = [k for k, v in tools.items() if v]
            missing = [k for k, v in tools.items() if not v]
            lines.append(f"- **Outils Linux détectés :** `{', '.join(installed) or 'aucun'}`")
            if missing:
                lines.append(f"- **Outils absents :** `{', '.join(missing)}`")
            lines.append("")

        lines += [
            "## 2. Statistiques de la session",
            "",
            f"- **Retours utilisateur enregistrés :** {stats['feedbacks']}",
            f"- **Tentatives tracées :** {stats['traces']} (succès/repli : {stats['successes']} · anomalies : {stats['anomalies']})",
            "",
            "## 3. Retours utilisateur détaillés",
            "",
        ]

        if not feedbacks:
            lines.append("_Aucun retour utilisateur enregistré pour le moment._")
            lines.append("")
        else:
            for idx, fb in enumerate(feedbacks, 1):
                lines += [
                    f"### Retour #{idx} — {fb.category_label} (`{fb.severity}`)",
                    f"- **Date / Heure :** `{fb.local_datetime}` · ID : `{fb.report_id}`",
                    f"- **Commentaire :** {fb.comment or '_(vide)_'}",
                ]
                if fb.expected_text:
                    lines.append(f"- **Texte attendu :**")
                    lines.append("```text")
                    lines.append(fb.expected_text)
                    lines.append("```")

                lt = fb.linked_trace or {}
                snap = fb.active_window_snapshot or {}
                if lt:
                    app = lt.get("exe_name") or lt.get("wm_class") or lt.get("event_type") or "?"
                    lines += [
                        f"- **Trace liée :** `{lt.get('trace_id', fb.linked_trace_id)}` (`{lt.get('local_time', '')}`) — Issue : **`{lt.get('outcome', '?')}`**",
                        f"- **Application / Fenêtre :** `{app}` — {lt.get('window_title') or '(sans titre)'}",
                    ]
                    if lt.get("url"):
                        lines.append(f"- **URL :** `{lt.get('url')}`")
                    if lt.get("resolved_profile_label") or lt.get("resolved_profile_id"):
                        kw = f" (mot-clé `{lt.get('matched_keyword')}`)" if lt.get("matched_keyword") else ""
                        lines.append(f"- **Profil résolu :** `{lt.get('resolved_profile_label')}` (`{lt.get('resolved_profile_id')}`){kw}")
                    if lt.get("provider") or lt.get("actual_model"):
                        fb_note = f" · Fallback : {lt.get('fallback_note')}" if lt.get("fallback_note") else ""
                        lines.append(
                            f"- **LLM :** `{lt.get('provider', '?')}` / `{lt.get('actual_model') or lt.get('requested_model', '?')}` "
                            f"(réflexion `{lt.get('power_level', '?')}`, temp `{lt.get('temperature', '?')}`){fb_note}"
                        )
                    if lt.get("editable_checked") or lt.get("editable_reason"):
                        lines.append(
                            f"- **Focus / Éditabilité :** `editable={lt.get('editable')}` · raison `{lt.get('editable_reason', '')}`"
                        )
                    if lt.get("timings_ms"):
                        lines.append(f"- **Timings (ms) :** `{json.dumps(lt.get('timings_ms'), ensure_ascii=False)}`")
                    if lt.get("clipboard_backend") or lt.get("key_backend"):
                        lines.append(
                            f"- **Backends :** clipboard=`{lt.get('clipboard_backend', '')}`, key=`{lt.get('key_backend', '')}`, "
                            f"paste_ok=`{lt.get('paste_ok')}`, zero_sel=`{lt.get('zero_selection_used')}`, "
                            f"win_changed=`{lt.get('window_changed')}`, tab_changed=`{lt.get('tab_changed')}`"
                        )
                    if lt.get("error_friendly") or lt.get("error_message") or lt.get("error_code"):
                        code_prefix = f"[{lt.get('error_code')}] " if lt.get("error_code") else ""
                        lines.append(
                            f"- **Erreur :** `{code_prefix}{lt.get('error_type', '')}` — {lt.get('error_friendly') or lt.get('error_message')}"
                        )
                    if lt.get("attempts"):
                        lines.append(
                            f"- **Tentatives de routage :** `{json.dumps(lt.get('attempts'), ensure_ascii=False)}`"
                        )
                    if fb.include_texts and (lt.get("original_text") or lt.get("corrected_text")):
                        orig = str(lt.get("original_text") or "")
                        corr = str(lt.get("corrected_text") or "")
                        diff_txt = _safe_unified_diff(orig, corr)
                        lines += [
                            "<details><summary>Original / Résultat / Diff</summary>",
                            "",
                            "**Original :**",
                            "```text",
                            orig,
                            "```",
                            "**Résultat obtenu :**",
                            "```text",
                            corr,
                            "```",
                        ]
                        if diff_txt:
                            lines += ["**Diff :**", "```diff", diff_txt, "```"]
                        lines += ["</details>", ""]
                    if fb.include_tech_details and lt.get("system_prompt"):
                        lines += [
                            "<details><summary>Prompt système envoyé + Focus details</summary>",
                            "",
                            "```text",
                            str(lt.get("system_prompt") or ""),
                            "```",
                        ]
                        if lt.get("focus_details"):
                            lines += [
                                "```json",
                                json.dumps(lt.get("focus_details"), ensure_ascii=False, indent=2),
                                "```",
                            ]
                        if lt.get("error_traceback"):
                            lines += [
                                "**Traceback :**",
                                "```text",
                                str(lt.get("error_traceback")),
                                "```",
                            ]
                        lines += ["</details>", ""]
                elif snap:
                    lines.append(
                        f"- **Fenêtre capturée :** `{snap.get('exe_name') or snap.get('wm_class') or '?'}` — "
                        f"{snap.get('window_title') or '(sans titre)'}"
                    )
                    if snap.get("url"):
                        lines.append(f"- **URL :** `{snap.get('url')}`")
                    if snap.get("focus_details"):
                        lines += [
                            "<details><summary>Détails fenêtre & focus</summary>",
                            "",
                            "```json",
                            json.dumps(snap, ensure_ascii=False, indent=2),
                            "```",
                            "</details>",
                        ]
                lines.append("")

        lines += ["## 4. Anomalies automatiques détectées (erreurs / refus / timeouts)", ""]
        if not anomalies:
            lines.append("_Aucune anomalie automatique détectée._")
            lines.append("")
        else:
            for t in anomalies[:25]:
                app = t.exe_name or t.wm_class or t.event_type
                reason = t.error_friendly or t.toast_message or t.zero_selection_guard or t.error_message or t.outcome
                lines.append(
                    f"- **`{t.local_time}`** · `{app}` (`{t.resolved_profile_id}`) · `{t.mode_name or '-'}` · "
                    f"**`{t.outcome}`** — {reason} _(id `{t.trace_id}`)_"
                )
            lines.append("")

        lines += ["## 5. Récapitulatif par application testée", ""]
        if not app_rows:
            lines.append("_Aucune application testée pour le moment._")
            lines.append("")
        else:
            lines += [
                "| Application | Profil | Total | Succès | Zéro-Sél | Anomalies | Latence moy. |",
                "| :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
            ]
            for r in app_rows:
                lat_str = f"{r['avg_ms']} ms" if r["avg_ms"] else "-"
                lines.append(
                    f"| `{r['app']}` | {r['profile']} | {r['total']} | {r['ok']} | {r['zero_sel']} | {r['fail']} | {lat_str} |"
                )
            lines.append("")

        lines += [
            "## 6. 30 dernières traces techniques",
            "",
            "| Heure | App | Mode | Profil | Fournisseur/Modèle | Issue | ms | Tok |",
            "| :--- | :--- | :--- | :--- | :--- | :--- | ---: | :--- |",
        ]
        for t in traces[:30]:
            hhmmss = t.local_time.split(" ")[-1] if t.local_time else "-"
            app = t.exe_name or t.wm_class or t.event_type
            llm = f"{t.provider}/{t.actual_model or t.requested_model}" if (t.provider or t.requested_model) else "-"
            ms = t.timings_ms.get("llm_ms") or t.timings_ms.get("total_ms") or 0
            tok = f"{t.input_tokens}→{t.output_tokens}" if (t.input_tokens or t.output_tokens) else "-"
            lines.append(f"| `{hhmmss}` | `{app}` | `{t.mode_name or '-'}` | `{t.resolved_profile_id or '-'}` | `{llm}` | `{t.outcome}` | {ms} | {tok} |")
        lines.append("")

        if log_tail:
            lines += [
                "## 7. Extrait `tuxthographe.log` (80 dernières lignes, sanitisées)",
                "",
                "```text",
                *log_tail,
                "```",
                "",
            ]

        return "\n".join(lines).strip() + "\n"

    def generate_json_bundle(self, env_snapshot: dict[str, Any]) -> dict[str, Any]:
        """Génère le bundle JSON structuré complet et sanitisé."""
        with self._lock:
            raw_traces = list(self._traces)
            traces = [t.to_dict(include_texts=True) for t in raw_traces]
            feedbacks = [f.to_dict() for f in self._feedbacks]
        secrets = self._get_extra_secrets()
        return sanitize_secrets(
            {
                "schema_version": "1.0",
                "environment": env_snapshot,
                "stats": self.get_summary_stats(),
                "app_summary": self._build_app_matrix(raw_traces),
                "feedbacks": feedbacks,
                "traces": traces,
                "log_tail": self._read_log_tail(120),
            },
            secrets,
        )

    def get_export_paths(self, env_snapshot: dict[str, Any], target_dir: Optional[Path] = None) -> tuple[Path, Path]:
        plat = env_snapshot.get("platform") or {}
        cfg = env_snapshot.get("config") or {}
        os_slug = _slug_token(
            "nixos" if plat.get("is_nixos") else str(plat.get("os") or sys.platform),
            "os",
        )
        prov_slug = _slug_token(str(cfg.get("active_provider") or "llm"), "llm")
        out_dir = target_dir or self.storage_dir
        md_path = out_dir / f"tuxthographe_rapport_test_{os_slug}_{prov_slug}.md"
        json_path = out_dir / f"tuxthographe_debug_{os_slug}_{prov_slug}.json"
        return (md_path, json_path)

    def export_reports(
        self,
        env_snapshot: dict[str, Any],
        target_dir: Optional[Path] = None,
    ) -> tuple[Path, Path]:
        """Écrit de manière atomique le rapport Markdown et le bundle JSON debug."""
        md_path, json_path = self.get_export_paths(env_snapshot, target_dir=target_dir)
        md_path.parent.mkdir(parents=True, exist_ok=True)

        md_content = self.generate_markdown_report(env_snapshot)
        md_tmp = md_path.with_suffix(".md.tmp")
        md_tmp.write_text(md_content, encoding="utf-8")
        md_tmp.replace(md_path)

        json_bundle = self.generate_json_bundle(env_snapshot)
        json_tmp = json_path.with_suffix(".json.tmp")
        json_tmp.write_text(json.dumps(json_bundle, ensure_ascii=False, indent=2), encoding="utf-8")
        json_tmp.replace(json_path)

        return (md_path, json_path)
