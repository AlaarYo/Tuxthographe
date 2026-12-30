"""Client de rapport de bug schéma v2 compatible Cloudflare Worker (AlaarYo/Tuxthographe-reports)."""

from __future__ import annotations

import datetime
import json
import locale
import os
import platform as py_platform
import re
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

import httpx

from tuxthographe import __version__
from tuxthographe.config import AppConfig
from tuxthographe.logging_setup import get_log_path
from tuxthographe.telemetry import sanitize_secrets, sanitize_string

SCHEMA_VERSION = 2
MAX_REPORT_BYTES = 128 * 1024
MAX_LOG_TAIL_LINES = 50
MAX_BREADCRUMBS = 40

ALLOWED_PLATFORMS: tuple[str, ...] = ("windows", "linux", "nixos", "android", "android-bulle")
ALLOWED_TYPES: tuple[str, ...] = ("crash", "bug", "latency", "ux", "context", "local-ai")
ALLOWED_SEVERITIES: tuple[str, ...] = ("bloquant", "genant", "mineur")
ALLOWED_AREAS: tuple[str, ...] = ("ime", "llm-routing", "ui", "updater", "uia-win32", "wayland")

REPORTS_WORKER_ENV_VAR = "TUXTHOGRAPHE_REPORTS_URL"
DEFAULT_REPORTS_WORKER_URL = "https://tuxthographe-reports.alaaryo.workers.dev/report"
DEFAULT_GITHUB_ISSUES_URL = "https://github.com/AlaarYo/Tuxthographe/issues/new"

_ALLOWED_FOCUS_KEYS = ("depth", "control_type", "class_name", "aria_role")
_WIN_USER_PATH_RE = re.compile(r"(?i)[A-Z]:\\{1,2}Users\\{1,2}[^\\/\s:\"']+")
_WIN_USER_SLASH_RE = re.compile(r"(?i)[A-Z]:/Users/[^/\s:\"']+")
_POSIX_HOME_RE = re.compile(r"/home/[^/\s:\"']+")
_MAC_HOME_RE = re.compile(r"/Users/[^/\s:\"']+")


def sanitize_user_paths(text: str) -> str:
    """Remplace les chemins personnels contenant un nom d'utilisateur par `<USER_HOME>`."""
    out = text or ""
    if not out:
        return out
    candidates: list[str] = []
    try:
        candidates.append(str(Path.home()))
    except Exception:
        pass
    for env_key in ("USERPROFILE", "HOME"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            candidates.append(val)
    # Longs d'abord pour éviter les remplacements partiels
    for raw in sorted({c for c in candidates if len(c) >= 4}, key=len, reverse=True):
        out = out.replace(raw, "<USER_HOME>")
        alt = raw.replace("\\", "/")
        if alt != raw:
            out = out.replace(alt, "<USER_HOME>")
    out = _WIN_USER_PATH_RE.sub("<USER_HOME>", out)
    out = _WIN_USER_SLASH_RE.sub("<USER_HOME>", out)
    out = _POSIX_HOME_RE.sub("<USER_HOME>", out)
    out = _MAC_HOME_RE.sub("<USER_HOME>", out)
    return out


def sanitize_crash_text(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Masque à la fois les secrets API/tokens et les chemins contenant le nom d'utilisateur."""
    return sanitize_user_paths(sanitize_string(text or "", extra_secrets))


def _sanitize_tree(value: Any, extra_secrets: tuple[str, ...]) -> Any:
    cleaned = sanitize_secrets(value, extra_secrets)
    return _sanitize_paths_recursive(cleaned)


def _sanitize_paths_recursive(value: Any) -> Any:
    if isinstance(value, str):
        return sanitize_user_paths(value)
    if isinstance(value, dict):
        return {str(k): _sanitize_paths_recursive(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_paths_recursive(item) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_paths_recursive(item) for item in value]
    return value


def _detect_platform_slug(plat_info: Optional[dict[str, Any]] = None) -> str:
    if plat_info and plat_info.get("is_nixos"):
        return "nixos"
    if sys.platform == "win32":
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    return "windows"


def _detect_os_detail(plat_info: Optional[dict[str, Any]] = None) -> str:
    if plat_info:
        pretty = str(plat_info.get("pretty_name") or plat_info.get("platform") or "").strip()
        session = str(plat_info.get("session_type") or "").strip()
        comp = str(plat_info.get("compositor") or "").strip()
        parts = [p for p in (pretty, session, comp) if p and p != "?"]
        if parts:
            return " ".join(parts)[:140]
    return f"{py_platform.system()} {py_platform.release()}"[:140]


def _read_safe_log_tail(max_lines: int = MAX_LOG_TAIL_LINES, extra_secrets: Iterable[str] = ()) -> list[str]:
    try:
        log_path = get_log_path()
        if not log_path.exists():
            return []
        max_bytes = 65536
        size = log_path.stat().st_size
        with log_path.open("rb") as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
            raw = fh.read()
        text = raw.decode("utf-8", errors="replace")
        lines = text.splitlines()
        if size > max_bytes and lines:
            lines = lines[1:]
        secrets_tuple = tuple(s for s in extra_secrets if s and len(s.strip()) >= 8)
        return [sanitize_crash_text(line, secrets_tuple)[:400] for line in lines[-max_lines:]]
    except Exception:
        return []


def _sanitize_focus_chain(raw_chain: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_chain, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_chain[:12]:
        if not isinstance(item, dict):
            continue
        filtered = {k: item[k] for k in _ALLOWED_FOCUS_KEYS if k in item}
        if filtered:
            out.append(filtered)
    return out


def _sanitize_attempts(raw_attempts: Any, extra_secrets: tuple[str, ...]) -> list[dict[str, Any]]:
    if not isinstance(raw_attempts, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_attempts[:20]:
        if not isinstance(item, dict):
            continue
        entry: dict[str, Any] = {}
        for k in ("provider", "key_idx", "key_index", "model", "status", "status_code", "ttft_ms", "total_ms", "latency_ms", "error", "error_code"):
            if k in item:
                val = item[k]
                entry[k] = sanitize_crash_text(str(val), extra_secrets)[:120] if isinstance(val, str) else val
        if entry:
            out.append(entry)
    return out


def _json_byte_len(payload: dict[str, Any]) -> int:
    return len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def enforce_payload_size_limit(payload: dict[str, Any], max_bytes: int = MAX_REPORT_BYTES) -> dict[str, Any]:
    """Garantit un JSON UTF-8 valide strictement inférieur ou égal à `max_bytes`."""
    data = json.loads(json.dumps(payload, ensure_ascii=False))
    if _json_byte_len(data) <= max_bytes:
        return data

    # 1. Réduire progressivement log_tail
    logs = list(data.get("log_tail") or [])
    while logs and _json_byte_len(data) > max_bytes:
        cut = max(1, len(logs) // 2)
        logs = logs[-max(0, len(logs) - cut) :] if cut < len(logs) else []
        data["log_tail"] = logs

    # 2. Réduire breadcrumbs
    crumbs = list(data.get("breadcrumbs") or [])
    while crumbs and _json_byte_len(data) > max_bytes:
        crumbs = crumbs[max(1, len(crumbs) // 2) :]
        data["breadcrumbs"] = crumbs

    # 3. Tronquer stacktrace
    stack = str(data.get("stacktrace") or "")
    for limit in (16000, 8000, 4000, 2000, 1000, 400, 120):
        if _json_byte_len(data) <= max_bytes:
            break
        if len(stack) > limit:
            data["stacktrace"] = stack[:limit] + "\n...[tronqué]"
            stack = data["stacktrace"]

    # 4. Tronquer summary en dernier recours
    summary = str(data.get("summary") or "")
    if _json_byte_len(data) > max_bytes and len(summary) > 120:
        data["summary"] = summary[:120] + "...[tronqué]"

    # 5. Réduire routing.attempts si toujours au-dessus de la limite
    routing = data.get("routing")
    if isinstance(routing, dict):
        attempts = list(routing.get("attempts") or [])
        while attempts and _json_byte_len(data) > max_bytes:
            cut = max(1, len(attempts) // 2)
            attempts = attempts[: max(0, len(attempts) - cut)] if cut < len(attempts) else []
            routing["attempts"] = attempts

    # 6. Réduire incident.focus_chain si toujours au-dessus de la limite
    incident = data.get("incident")
    if isinstance(incident, dict):
        chain = list(incident.get("focus_chain") or [])
        while chain and _json_byte_len(data) > max_bytes:
            cut = max(1, len(chain) // 2)
            chain = chain[: max(0, len(chain) - cut)] if cut < len(chain) else []
            incident["focus_chain"] = chain

    return data


def _normalize_severity(raw: str) -> str:
    low = (raw or "").strip().lower()
    low = low.replace("ê", "e").replace("é", "e")
    if low in ALLOWED_SEVERITIES:
        return low
    return "genant"


def _offline_tier_from_snapshot(config: Optional[AppConfig], local_ai: Optional[dict[str, Any]]) -> int:
    if local_ai:
        tier_raw = local_ai.get("active_tier")
        if tier_raw not in ("puissant", "equilibre", "classique"):
            hw = local_ai.get("hardware") if isinstance(local_ai.get("hardware"), dict) else {}
            tier_raw = hw.get("effective_tier") or hw.get("recommended_tier")
        if tier_raw in ("puissant", "equilibre", "classique"):
            return {"classique": 0, "equilibre": 1, "puissant": 2}[str(tier_raw)]
    override = str(getattr(config, "local_tier_override", "auto") or "auto").lower() if config else "auto"
    if override == "classique":
        return 0
    if override == "equilibre":
        return 1
    if override == "puissant":
        return 2
    return -1


def build_v2_report_payload(
    *,
    report_type: str = "bug",
    severity: str = "genant",
    area: str = "ui",
    error_code: str = "",
    summary: str = "",
    stacktrace: str = "",
    breadcrumbs: Optional[list[str]] = None,
    log_tail: Optional[list[str]] = None,
    config: Optional[AppConfig] = None,
    env_snapshot: Optional[dict[str, Any]] = None,
    trace_dict: Optional[dict[str, Any]] = None,
    trigger_source: str = "feedback",
    simple_mode: bool = True,
    keys_in_cooldown: int = 0,
    extra_secrets: Iterable[str] = (),
    include_log_tail: bool = True,
) -> dict[str, Any]:
    """Construit un payload strictement conforme à `ISSUE_SCHEMA.md` (`schema_version: 2`).

    Par défaut, aucun texte saisi par l'utilisateur (`original_text`, `corrected_text`,
    titre complet de fenêtre, URL complète) n'est inclus.
    """
    secrets_list = [str(s) for s in extra_secrets if s and len(str(s).strip()) >= 8]
    if config is not None:
        for pid in ("gemini", "claude", "openai_compatible"):
            for k in config.get_effective_api_keys(pid):
                if k and len(k) >= 8 and k not in secrets_list:
                    secrets_list.append(k)
    secrets_tuple = tuple(secrets_list)

    env = env_snapshot or {}
    plat = env.get("platform") if isinstance(env.get("platform"), dict) else {}
    hw = env.get("hardware") if isinstance(env.get("hardware"), dict) else {}
    net = env.get("network") if isinstance(env.get("network"), dict) else {}
    local_ai = env.get("local_ai") if isinstance(env.get("local_ai"), dict) else {}
    trace = trace_dict or {}

    norm_plat = _detect_platform_slug(plat)
    norm_type = report_type if report_type in ALLOWED_TYPES else "bug"
    norm_sev = _normalize_severity(severity)
    norm_area = area if area in ALLOWED_AREAS else "ui"

    try:
        loc_info = locale.getlocale()
        loc_str = loc_info[0] or "fr_FR"
    except Exception:
        loc_str = "fr_FR"

    ram_total_mb = int(hw.get("ram_total_mb") or (float(hw.get("ram_total_gb") or 0.0) * 1024))
    ram_avail_mb = int(hw.get("ram_available_mb") or (float(hw.get("ram_available_gb") or 0.0) * 1024))
    disk_free_mb = int(hw.get("disk_free_mb") or (float(hw.get("disk_free_gb") or 0.0) * 1024))

    batt_pct = hw.get("battery_percent")
    if batt_pct is None and isinstance(hw.get("battery"), dict):
        batt_pct = hw["battery"].get("percent")
    is_charging = hw.get("is_charging")
    if is_charging is None and isinstance(hw.get("battery"), dict):
        is_charging = hw["battery"].get("plugged")

    keys_counts: dict[str, int] = {}
    if config is not None:
        keys_counts = {
            pid: len(config.get_stored_api_keys(pid))
            for pid in ("gemini", "claude", "openai_compatible")
        }
    elif isinstance(env.get("config"), dict):
        raw_counts = env["config"].get("stored_key_counts")
        if isinstance(raw_counts, dict):
            keys_counts = {str(k): int(v or 0) for k, v in raw_counts.items()}

    orig_text = str(trace.get("original_text") or "")
    corr_text = str(trace.get("corrected_text") or "")
    input_chars = int(trace.get("input_chars") if trace.get("input_chars") is not None else len(orig_text))
    output_chars = int(trace.get("output_chars") if trace.get("output_chars") is not None else len(corr_text))
    input_lines = int(
        trace.get("input_lines")
        if trace.get("input_lines") is not None
        else (len(orig_text.splitlines()) if orig_text else 0)
    )

    focus_details = trace.get("focus_details") if isinstance(trace.get("focus_details"), dict) else {}
    raw_chain = focus_details.get("chain") or focus_details.get("focus_chain") or trace.get("focus_chain") or []

    final_model = str(trace.get("actual_model") or trace.get("requested_model") or "")
    attempts_clean = _sanitize_attempts(trace.get("attempts"), secrets_tuple)
    timings = trace.get("timings_ms") if isinstance(trace.get("timings_ms"), dict) else {}
    clean_timings: dict[str, int] = {}
    for k in ("window_ms", "editable_ms", "copy_ms", "ttft_ms", "llm_ms", "paste_ms", "total_ms"):
        val = timings.get(k)
        if isinstance(val, (int, float)):
            clean_timings[k] = int(val)
    if "ttft_ms" not in clean_timings and isinstance(trace.get("ttft_ms"), (int, float)) and trace.get("ttft_ms"):
        clean_timings["ttft_ms"] = int(trace["ttft_ms"])

    clean_crumbs = [sanitize_crash_text(str(c), secrets_tuple)[:240] for c in (breadcrumbs or [])[-MAX_BREADCRUMBS:]]
    if log_tail is not None:
        clean_logs = [sanitize_crash_text(str(l), secrets_tuple)[:400] for l in log_tail[-MAX_LOG_TAIL_LINES:]]
    elif include_log_tail:
        clean_logs = _read_safe_log_tail(MAX_LOG_TAIL_LINES, secrets_tuple)
    else:
        clean_logs = []

    raw_online = net.get("online")
    raw_metered = net.get("metered")
    raw_transport = str(
        net.get("transport")
        or net.get("connection_kind")
        or net.get("connection_type")
        or ("offline" if raw_online is False else "unknown")
    )

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "report_id": uuid.uuid4().hex[:10],
        "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "app_version": str(env.get("app_version") or __version__),
        "platform": norm_plat,
        "os_detail": _detect_os_detail(plat),
        "type": norm_type,
        "severity": norm_sev,
        "area": norm_area,
        "error_code": str(error_code or trace.get("error_code") or "")[:32],
        "summary": sanitize_crash_text(summary or "Rapport utilisateur", secrets_tuple)[:1200],
        "system": {
            "arch": py_platform.machine() or "unknown",
            "python_or_sdk": sys.version.split()[0],
            "ram_total_mb": ram_total_mb,
            "ram_available_mb": ram_avail_mb,
            "disk_free_mb": disk_free_mb,
            "battery_percent": batt_pct,
            "is_charging": is_charging,
            "session_type": str(plat.get("session_type") or ("win32" if sys.platform == "win32" else "unknown")),
            "compositor_or_launcher": str(plat.get("compositor") or ("DWM" if sys.platform == "win32" else "unknown")),
            "locale": loc_str,
            "ui_scale": float(getattr(config, "ui_scale", 1.0)) if config else 1.0,
            "theme_mode": str(getattr(config, "theme_mode", "system")) if config else "system",
        },
        "network": {
            "online": True if raw_online is None else bool(raw_online),
            "metered_or_4g": bool(raw_metered) if raw_metered is not None else False,
            "transport": raw_transport,
        },
        "config_snapshot": {
            "simple_mode": bool(simple_mode),
            "active_provider": str(getattr(config, "active_provider", "gemini")) if config else "gemini",
            "keys_configured_counts": keys_counts,
            "keys_in_cooldown": int(keys_in_cooldown),
            "offline_tier": _offline_tier_from_snapshot(config, local_ai),
            "zero_selection_mode": str(getattr(config, "zero_selection_mode", "smart")) if config else "smart",
            "on_window_left": str(getattr(config, "on_window_left", "paste_on_return")) if config else "paste_on_return",
            "blacklist_count": (
                len(getattr(config, "privacy_blacklist_apps", ()))
                + len(getattr(config, "privacy_blacklist_keywords", ()))
                if config
                else 0
            ),
            "android_ime_enabled": False,
            "android_ime_is_default": False,
            "android_has_accessibility": False,
        },
        "incident": {
            "trigger_source": str(trigger_source or trace.get("trigger_source") or "feedback")[:32],
            "target_app": str(trace.get("exe_name") or trace.get("wm_class") or "")[:80],
            "profile_id": str(trace.get("resolved_profile_id") or "")[:40],
            "matched_keyword": str(trace.get("matched_keyword") or "")[:40],
            "editable": bool(trace.get("editable", False)),
            "editable_reason": str(trace.get("editable_reason") or "")[:64],
            "focus_chain": _sanitize_focus_chain(raw_chain),
            "clipboard_backend": str(trace.get("clipboard_backend") or plat.get("clipboard_backend") or "")[:48],
            "key_backend": str(trace.get("key_backend") or plat.get("key_backend") or "")[:48],
            "zero_selection_used": bool(trace.get("zero_selection_used", False)),
            "window_changed": bool(trace.get("window_changed", False)),
            "tab_changed": bool(trace.get("tab_changed", False)),
            "paste_ok": trace.get("paste_ok"),
            "input_chars": input_chars,
            "output_chars": output_chars,
            "input_lines": input_lines,
        },
        "routing": {
            "mode": str(trace.get("mode_name") or "")[:24],
            "final_provider": str(trace.get("provider") or "")[:32],
            "final_model": final_model[:80],
            "power_level": str(trace.get("power_level") or "")[:24],
            "fallback_used": bool(trace.get("fallback_note")) or len(attempts_clean) > 1,
            "attempts": attempts_clean,
        },
        "timings_ms": clean_timings,
        "breadcrumbs": clean_crumbs,
        "stacktrace": sanitize_crash_text(stacktrace or "", secrets_tuple),
        "log_tail": clean_logs,
    }

    sanitized = _sanitize_tree(payload, secrets_tuple)
    return enforce_payload_size_limit(sanitized, MAX_REPORT_BYTES)


def format_readable_preview(payload: dict[str, Any]) -> str:
    """Formate un aperçu lisible en français simple avant envoi."""
    sys_info = payload.get("system") or {}
    net_info = payload.get("network") or {}
    inc = payload.get("incident") or {}
    routing = payload.get("routing") or {}
    lines = [
        f"Rapport #{payload.get('report_id', '?')} — Tuxthographe {payload.get('app_version', '?')}",
        f"Type : {payload.get('type', 'bug')} · Gravité : {payload.get('severity', 'genant')} · Zone : {payload.get('area', 'ui')}",
        f"Système : {payload.get('os_detail', '?')} ({sys_info.get('arch', '?')}, RAM {sys_info.get('ram_total_mb', 0)} Mo)",
        f"Réseau : {'en ligne' if net_info.get('online') else 'hors-ligne'} ({net_info.get('transport', '?')})",
    ]
    if payload.get("error_code"):
        lines.append(f"Code erreur : {payload['error_code']}")
    if inc.get("target_app"):
        lines.append(f"Application : {inc['target_app']} (profil : {inc.get('profile_id') or '-'})")
    if routing.get("final_model"):
        lines.append(f"Moteur : {routing.get('final_provider', '?')} / {routing['final_model']}")
    lines += [
        "",
        "Résumé :",
        str(payload.get("summary") or "(vide)"),
        "",
        "Confidentialité (100 % anonyme) : aucun prénom, aucun contact, aucune clé API, aucun texte rédigé ni nom d'utilisateur n'est inclus.",
    ]
    return "\n".join(lines)


def format_offline_markdown(payload: dict[str, Any]) -> str:
    """Génère un rapport Markdown prêt à copier-coller (secours hors-ligne)."""
    code = payload.get("error_code") or ""
    title_prefix = f"[{code}] " if code else ""
    summary = str(payload.get("summary") or "Rapport utilisateur")
    first_line = (summary.splitlines() or ["Rapport utilisateur"])[0][:80]
    body_lines = [
        f"## Rapport Tuxthographe — {title_prefix}{first_line}",
        "",
        f"- **ID :** `{payload.get('report_id', '')}`",
        f"- **Version :** `{payload.get('app_version', '')}`",
        f"- **Plateforme :** `{payload.get('platform', '')}` ({payload.get('os_detail', '')})",
        f"- **Type / Gravité / Zone :** `{payload.get('type', '')}` / `{payload.get('severity', '')}` / `{payload.get('area', '')}`",
        "",
        "### Résumé",
        summary,
        "",
        "<details><summary>Données structurées (JSON sanitisé v2)</summary>",
        "",
        "```json",
        json.dumps(payload, ensure_ascii=False, indent=2),
        "```",
        "",
        "</details>",
    ]
    return "\n".join(body_lines) + "\n"


def export_v2_report_files(payload: dict[str, Any], target_dir: Path) -> tuple[Path, Path]:
    """Écrit de manière atomique le rapport v2 en `.md` et `.json`."""
    out_dir = Path(target_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = re.sub(r"[^a-zA-Z0-9_-]+", "", str(payload.get("report_id") or ""))[:16] or uuid.uuid4().hex[:10]
    md_path = out_dir / f"tuxthographe_report_{rid}.md"
    json_path = out_dir / f"tuxthographe_report_{rid}.json"

    md_tmp = md_path.with_suffix(".md.tmp")
    md_tmp.write_text(format_offline_markdown(payload), encoding="utf-8")
    md_tmp.replace(md_path)

    json_tmp = json_path.with_suffix(".json.tmp")
    json_tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    json_tmp.replace(json_path)

    return (md_path, json_path)


def resolve_worker_url(config: Optional[AppConfig] = None) -> str:
    """Résout l'URL du relais Cloudflare Worker (`env` > `config` > `DEFAULT_REPORTS_WORKER_URL`)."""
    env_url = (os.environ.get(REPORTS_WORKER_ENV_VAR) or "").strip()
    if env_url:
        return env_url
    if config is not None:
        cfg_url = str(getattr(config, "bug_report_worker_url", "") or "").strip()
        if cfg_url:
            return cfg_url
    return DEFAULT_REPORTS_WORKER_URL.strip()


@dataclass(frozen=True)
class BugReportSendResult:
    """Résultat d'envoi d'un rapport vers le Cloudflare Worker."""

    ok: bool
    status_code: int = 0
    issue_number: Optional[int] = None
    report_id: str = ""
    offline_fallback: bool = False
    message: str = ""
    fallback_markdown: str = ""
    github_issues_url: str = DEFAULT_GITHUB_ISSUES_URL


class BugReportClient:
    """Client HTTP vers le relais anonyme Cloudflare Worker (`AlaarYo/Tuxthographe-reports`)."""

    def __init__(
        self,
        worker_url: str = "",
        *,
        timeout_s: float = 10.0,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self.worker_url = (worker_url or "").strip().rstrip("/")
        self.timeout_s = max(1.0, float(timeout_s))
        self._transport = transport

    @property
    def report_endpoint(self) -> str:
        if not self.worker_url:
            return ""
        if self.worker_url.endswith("/report"):
            return self.worker_url
        return self.worker_url + "/report"

    @property
    def health_endpoint(self) -> str:
        if not self.worker_url:
            return ""
        base = self.worker_url[:-7] if self.worker_url.endswith("/report") else self.worker_url
        return base.rstrip("/") + "/health"

    def _client_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(self.timeout_s, connect=min(5.0, self.timeout_s), read=self.timeout_s),
            "follow_redirects": False,
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return kwargs

    def check_health(self) -> tuple[bool, dict[str, Any]]:
        """Interroge `GET /health` sur le Worker."""
        endpoint = self.health_endpoint
        if not endpoint:
            return (False, {"error": "worker_url_not_configured"})
        try:
            with httpx.Client(**self._client_kwargs()) as client:
                resp = client.get(endpoint)
            if resp.status_code == 200:
                data = resp.json()
                return (bool(isinstance(data, dict) and data.get("ok")), data if isinstance(data, dict) else {})
            return (False, {"status_code": resp.status_code})
        except Exception as exc:
            return (False, {"error": type(exc).__name__})

    def send_report(
        self,
        payload: dict[str, Any],
        *,
        extra_secrets: Iterable[str] = (),
    ) -> BugReportSendResult:
        """Envoie un rapport v2 sanitisé au Worker, avec secours hors-ligne garanti."""
        secrets_tuple = tuple(s for s in extra_secrets if s and len(str(s).strip()) >= 8)
        safe_payload = enforce_payload_size_limit(_sanitize_tree(payload, secrets_tuple), MAX_REPORT_BYTES)
        fallback_md = format_offline_markdown(safe_payload)
        report_id = str(safe_payload.get("report_id") or "")

        endpoint = self.report_endpoint
        if not endpoint:
            return BugReportSendResult(
                ok=False,
                report_id=report_id,
                offline_fallback=True,
                message="Le relais d'envoi automatique n'est pas encore configuré. Tu peux copier le rapport ou l'exporter en fichier.",
                fallback_markdown=fallback_md,
            )

        try:
            body_bytes = json.dumps(safe_payload, ensure_ascii=False).encode("utf-8")
            with httpx.Client(**self._client_kwargs()) as client:
                resp = client.post(
                    endpoint,
                    content=body_bytes,
                    headers={
                        "Content-Type": "application/json; charset=utf-8",
                        "User-Agent": f"Tuxthographe/{__version__}",
                    },
                )
        except Exception:
            return BugReportSendResult(
                ok=False,
                report_id=report_id,
                offline_fallback=True,
                message="Impossible d'envoyer le rapport pour le moment (hors-ligne ou serveur inaccessible). Copie le rapport ou exporte-le.",
                fallback_markdown=fallback_md,
            )

        if 200 <= resp.status_code < 300:
            issue_num: Optional[int] = None
            try:
                parsed = resp.json()
                if isinstance(parsed, dict) and parsed.get("issue_number") is not None:
                    issue_num = int(parsed["issue_number"])
            except Exception:
                pass
            suffix = f" (n°{issue_num})" if issue_num is not None else ""
            return BugReportSendResult(
                ok=True,
                status_code=resp.status_code,
                issue_number=issue_num,
                report_id=report_id,
                offline_fallback=False,
                message=f"Merci ! Ton rapport a bien été transmis{suffix}.",
                fallback_markdown=fallback_md,
            )

        return BugReportSendResult(
            ok=False,
            status_code=resp.status_code,
            report_id=report_id,
            offline_fallback=True,
            message=f"Le serveur n'a pas pu enregistrer le rapport (code {resp.status_code}). Copie le rapport ou exporte-le.",
            fallback_markdown=fallback_md,
        )
