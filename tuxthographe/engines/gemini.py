"""Client Google Gemini v0.5 : HTTP/2 + streaming SSE + TTFT strict + rétrocompat SDK/REST."""

from __future__ import annotations

import threading
import time
import urllib.parse
from collections import OrderedDict
from typing import Any, Optional

import requests

from tuxthographe.config import ModeConfig
from tuxthographe.core.error_catalog import classify_exception
from tuxthographe.core.http_transport import (
    HTTPTransport,
    HTTPTransportError,
    SSEEvent,
    TTFTTimeoutError,
    get_shared_transport,
)
from tuxthographe.core.routing import AttemptMetric
from tuxthographe.engines.base import compute_effective_ttft_timeout, parse_sse_json
from tuxthographe.llm_common import (
    PRESET_GEMINI_MODELS,
    CorrectionResult,
    finalize_llm_output,
    preserve_surrounding_whitespace,
    should_skip_text,
    strip_outer_code_fence as _strip_outer_code_fence,
    strip_wrapper_tags as _strip_wrapper_tags,
)

try:
    from google import genai  # type: ignore
    from google.genai import types  # type: ignore

    _HAS_GENAI_SDK = True
except Exception:  # pragma: no cover - ex. environnement NixOS sans google-genai
    genai = None  # type: ignore[assignment]
    types = None  # type: ignore[assignment]
    _HAS_GENAI_SDK = False

PRESET_MODELS: list[str] = list(PRESET_GEMINI_MODELS)

_EXCLUDED_MODEL_TOKENS = (
    "embedding",
    "imagen",
    "image",
    "nano-banana",
    "omni",
    "veo",
    "tts",
    "audio",
    "robotics",
    "computer-use",
    "aqa",
)

GEMINI_REST_BASE = "https://generativelanguage.googleapis.com/v1beta"

_COOLDOWN_QUOTA_S = 90.0
_COOLDOWN_TRANSIENT_S = 45.0
_FAST_CACHE_TTL_S = 180.0
_FAST_CACHE_MAX_ENTRIES = 32


def format_gemini_error(exc: Exception) -> str:
    """Traduit les erreurs API/réseau courantes en messages français clairs."""
    raw = str(exc or "").strip()
    low = raw.lower()
    if "429" in low or "resource_exhausted" in low or "quota" in low:
        return "Quota Gemini atteint (429) — réessaie dans quelques secondes ou change de modèle."
    if "504" in low or "deadline_exceeded" in low:
        return "Délai dépassé côté Gemini (504 — modèle trop lent ou surchargé) — réessaie ou baisse la puissance."
    if "503" in low or "unavailable" in low:
        return "Serveur Gemini surchargé (503) — réessaie ou change de modèle."
    if "401" in low or "403" in low or "api_key_invalid" in low or "api key not valid" in low or "unauthenticated" in low:
        return "Clé API Gemini invalide ou refusée — vérifie-la dans Général & API."
    if "404" in low or "not found" in low:
        return "Modèle Gemini introuvable (404) — recharge la liste des modèles."
    if "timeout" in low or "timed out" in low or "deadline" in low or "ttft" in low:
        return "Délai dépassé — vérifie ta connexion ou augmente le timeout."
    if any(tok in low for tok in ("getaddrinfo", "connection error", "network", "unreachable", "dns", "ssl", "connecterror")):
        return "Connexion internet impossible — vérifie ton réseau."
    first_line = raw.splitlines()[0][:120] if raw else "Erreur inconnue"
    return first_line


def _is_quota_error(exc: Exception) -> bool:
    status = int(getattr(exc, "status_code", 0) or 0)
    if status == 429:
        return True
    low = str(exc or "").lower()
    return any(tok in low for tok in ("429", "resource_exhausted", "quota"))


def _is_timeout_error(exc: Exception) -> bool:
    status = int(getattr(exc, "status_code", 0) or 0)
    if status == 504:
        return True
    if isinstance(exc, (TTFTTimeoutError, TimeoutError)):
        return True
    low = str(exc or "").lower()
    return any(tok in low for tok in ("504", "deadline", "timed out", "timeout", "ttft"))


def _is_transient_overload_error(exc: Exception) -> bool:
    """Détecte une surcharge serveur, un timeout ou un quota modèle justifiant une bascule."""
    status = int(getattr(exc, "status_code", 0) or 0)
    if status in (429, 500, 502, 503, 504):
        return True
    if isinstance(exc, (TTFTTimeoutError, TimeoutError)):
        return True
    low = str(exc or "").lower()
    return any(
        tok in low
        for tok in (
            "503",
            "504",
            "unavailable",
            "deadline",
            "timed out",
            "timeout",
            "ttft",
            "overloaded",
            "500",
            "internal",
            "429",
            "resource_exhausted",
            "quota",
        )
    )


def _is_model_not_found_error(exc: Exception) -> bool:
    status = int(getattr(exc, "status_code", 0) or 0)
    if status == 404:
        return True
    low = str(exc or "").lower()
    return "404" in low or "not found" in low


def _fallback_reason_label(exc: Exception) -> str:
    if _is_model_not_found_error(exc):
        return "modèle introuvable"
    if _is_quota_error(exc):
        return "quota"
    if _is_timeout_error(exc):
        return "délai dépassé"
    return "surcharge"


def _pick_fallback_models(primary_model: str, mode_name: str, max_fallbacks: int = 2) -> list[str]:
    """Retourne une chaîne ordonnée de modèles de secours rapides et fiables."""
    primary = (primary_model or "").strip().lower()
    if mode_name == "reformulate":
        candidates = (
            "gemini-3.6-flash",
            "gemini-3.5-flash",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
        )
    else:
        candidates = (
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-3.6-flash",
        )
    selected: list[str] = []
    for cand in candidates:
        if cand.lower() == primary:
            continue
        selected.append(cand)
        if len(selected) >= max_fallbacks:
            break
    return selected


def _pick_fallback_model(primary_model: str, mode_name: str) -> str:
    """Choisit un modèle de secours rapide et fiable en cas de surcharge."""
    models = _pick_fallback_models(primary_model, mode_name, max_fallbacks=1)
    return models[0] if models else ""


def _cap_fallback_power(power_level: str, fallback_model: str, mode_name: str) -> str:
    """Plafonne le niveau de réflexion sur un modèle de secours pour éviter une nouvelle latence."""
    lvl = (power_level or "minimal").strip().lower()
    if mode_name != "reformulate" or "flash-lite" in (fallback_model or "").lower():
        return "off" if lvl == "off" else "minimal"
    if lvl in ("off", "minimal"):
        return lvl
    return "low"


def _compute_primary_timeout(mode_cfg: ModeConfig, effective_timeout: float, has_fallback: bool) -> float:
    if not has_fallback:
        return effective_timeout
    if mode_cfg.name == "reformulate":
        lvl = (mode_cfg.power_level or "").strip().lower()
        primary_cap = 25.0 if lvl in ("low", "medium", "high", "xhigh") else 18.0
    else:
        primary_cap = 12.0
    return min(effective_timeout, primary_cap)


def _compute_fallback_timeout(mode_cfg: ModeConfig, effective_timeout: float) -> float:
    cap = 20.0 if mode_cfg.name == "reformulate" else 12.0
    return min(effective_timeout, cap)


def build_thinking_config(model_name: str, power_level: str):
    """Construit un ThinkingConfig compatible selon la génération du modèle Gemini."""
    if not _HAS_GENAI_SDK or types is None:
        return None

    name = (model_name or "").strip().lower()
    level = (power_level or "minimal").strip().lower()

    if any(tag in name for tag in ("gemini-3", "gemini-4", "helium")):
        level_map = {
            "off": types.ThinkingLevel.MINIMAL,
            "minimal": types.ThinkingLevel.MINIMAL,
            "low": types.ThinkingLevel.LOW,
            "medium": types.ThinkingLevel.MEDIUM,
            "high": types.ThinkingLevel.HIGH,
            "xhigh": getattr(types.ThinkingLevel, "XHIGH", types.ThinkingLevel.HIGH),
        }
        chosen = level_map.get(level, types.ThinkingLevel.MINIMAL)
        return types.ThinkingConfig(
            thinking_level=chosen,
            include_thoughts=False,
        )

    if "gemini-2.5" in name:
        is_pro = "pro" in name
        budget_map = {
            "off": 128 if is_pro else 0,
            "minimal": 128 if is_pro else 0,
            "low": 1024,
            "medium": 4096,
            "high": 8192,
            "xhigh": 16384,
        }
        chosen_budget = budget_map.get(level, 128 if is_pro else 0)
        return types.ThinkingConfig(
            thinking_budget=chosen_budget,
            include_thoughts=False,
        )

    return None


def _build_rest_thinking_config(model_name: str, power_level: str) -> Optional[dict[str, object]]:
    name = (model_name or "").strip().lower()
    level = (power_level or "minimal").strip().lower()
    if any(tag in name for tag in ("gemini-3", "gemini-4", "helium")):
        mapping = {
            "off": "MINIMAL",
            "minimal": "MINIMAL",
            "low": "LOW",
            "medium": "MEDIUM",
            "high": "HIGH",
            "xhigh": "XHIGH",
        }
        return {"thinkingLevel": mapping.get(level, "MINIMAL"), "includeThoughts": False}
    if "gemini-2.5" in name:
        is_pro = "pro" in name
        budget_map = {
            "off": 128 if is_pro else 0,
            "minimal": 128 if is_pro else 0,
            "low": 1024,
            "medium": 4096,
            "high": 8192,
            "xhigh": 16384,
        }
        return {"thinkingBudget": budget_map.get(level, 128 if is_pro else 0), "includeThoughts": False}
    return None


def _is_thinking_config_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "thinking" in msg or "thinking_level" in msg or "thinking_budget" in msg or "thinkingconfig" in msg


def _extract_gemini_parts_text(data: dict[str, Any]) -> str:
    candidates = data.get("candidates") or []
    parts = (((candidates[0] if candidates else {}) or {}).get("content") or {}).get("parts") or []
    return "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict) and not p.get("thought"))


def _is_gemini_token_event(ev: SSEEvent) -> bool:
    obj = parse_sse_json(ev.data)
    if obj is None:
        return False
    return bool(_extract_gemini_parts_text(obj))


class GeminiEngine:
    """Client Google Gemini v0.5 : HTTP/2 + streaming SSE + TTFT strict + cache local rapide."""

    provider_id = "gemini"

    def __init__(
        self,
        api_key: str = "",
        base_url: str = GEMINI_REST_BASE,
        transport: Optional[HTTPTransport] = None,
    ) -> None:
        self._lock = threading.Lock()
        self._api_key = (api_key or "").strip()
        self._base_url = (base_url or GEMINI_REST_BASE).strip().rstrip("/")
        self._transport: Optional[HTTPTransport] = transport
        self._client = None
        self._session: Optional[requests.Session] = None
        self._not_found_models: set[str] = set()
        self._no_thinking_models: set[str] = set()
        self._model_cooldowns: dict[str, tuple[float, str]] = {}
        self._fast_cache: OrderedDict[tuple[str, str, str, str, bool], tuple[float, str, str]] = OrderedDict()

    def _get_transport(self) -> HTTPTransport:
        with self._lock:
            if self._transport is None:
                self._transport = get_shared_transport()
            return self._transport

    def set_base_url(self, base_url: str) -> None:
        clean = (base_url or GEMINI_REST_BASE).strip().rstrip("/")
        with self._lock:
            self._base_url = clean

    def clear_caches(self) -> None:
        """Réinitialise la mémoire de santé des modèles et le cache local rapide."""
        with self._lock:
            self._not_found_models.clear()
            self._no_thinking_models.clear()
            self._model_cooldowns.clear()
            self._fast_cache.clear()

    def set_api_key(self, api_key: str) -> None:
        clean = (api_key or "").strip()
        with self._lock:
            if clean != self._api_key:
                self._api_key = clean
                self._client = None
                self._not_found_models.clear()
                self._no_thinking_models.clear()
                self._model_cooldowns.clear()
                self._fast_cache.clear()

    def _should_include_thinking(self, model_name: str) -> bool:
        low = (model_name or "").strip().lower()
        with self._lock:
            return low not in self._no_thinking_models

    def _mark_no_thinking(self, model_name: str) -> None:
        low = (model_name or "").strip().lower()
        if not low:
            return
        with self._lock:
            self._no_thinking_models.add(low)

    def _mark_model_not_found(self, model_name: str) -> None:
        low = (model_name or "").strip().lower()
        if not low:
            return
        with self._lock:
            self._not_found_models.add(low)
            self._model_cooldowns.pop(low, None)

    def _mark_model_cooldown(self, model_name: str, exc: Exception) -> None:
        low = (model_name or "").strip().lower()
        if not low:
            return
        ttl = _COOLDOWN_QUOTA_S if _is_quota_error(exc) else _COOLDOWN_TRANSIENT_S
        reason = _fallback_reason_label(exc)
        with self._lock:
            self._model_cooldowns[low] = (time.monotonic() + ttl, reason)

    def _clear_model_cooldown(self, model_name: str) -> None:
        low = (model_name or "").strip().lower()
        if not low:
            return
        with self._lock:
            self._model_cooldowns.pop(low, None)

    def record_model_error(self, model_name: str, exc: Exception, status_code: int = 0) -> None:
        """Hook utilisé par HybridRouter pour mémoriser 404 ou surcharge modèle."""
        if status_code == 404 or _is_model_not_found_error(exc):
            self._mark_model_not_found(model_name)
        elif _is_transient_overload_error(exc):
            self._mark_model_cooldown(model_name, exc)

    def _get_model_skip_reason(self, model_name: str, now: float) -> Optional[str]:
        """À appeler en détenant self._lock."""
        low = (model_name or "").strip().lower()
        if not low:
            return None
        if low in self._not_found_models:
            return "modèle introuvable"
        entry = self._model_cooldowns.get(low)
        if entry is None:
            return None
        expires, reason = entry
        if now < expires:
            return reason
        self._model_cooldowns.pop(low, None)
        return None

    def _plan_attempt_order(self, primary_model: str, fallback_models: list[str]) -> tuple[str, list[str], str]:
        with self._lock:
            now = time.monotonic()
            healthy_fallbacks = [m for m in fallback_models if self._get_model_skip_reason(m, now) is None]
            non_404_fallbacks = [m for m in fallback_models if m.strip().lower() not in self._not_found_models]
            primary_reason = self._get_model_skip_reason(primary_model, now)
            if primary_reason is not None and healthy_fallbacks:
                chosen = healthy_fallbacks[0]
                direct_note = f"Routage direct vers {chosen} ({primary_reason} récente sur {primary_model})"
                return (chosen, healthy_fallbacks[1:], direct_note)
            if healthy_fallbacks:
                ordered_fallbacks = healthy_fallbacks
            elif non_404_fallbacks:
                ordered_fallbacks = non_404_fallbacks
            else:
                ordered_fallbacks = list(fallback_models)
            return (primary_model, ordered_fallbacks, "")

    def get_attempt_models(self, primary_model: str, mode_name: str) -> tuple[list[str], str]:
        """Retourne la liste ordonnée des modèles à tenter + éventuelle note de routage direct."""
        fallbacks = _pick_fallback_models(primary_model, mode_name)
        first_model, rest, direct_note = self._plan_attempt_order(primary_model, fallbacks)
        return ([first_model] + rest, direct_note)

    @staticmethod
    def build_attempt_mode_config(mode_cfg: ModeConfig, model_name: str, is_fallback: bool = False) -> ModeConfig:
        power = _cap_fallback_power(mode_cfg.power_level, model_name, mode_cfg.name) if is_fallback else mode_cfg.power_level
        return ModeConfig(
            name=mode_cfg.name,
            label=mode_cfg.label,
            hotkey=mode_cfg.hotkey,
            model=model_name,
            power_level=power,
            temperature=mode_cfg.temperature,
            system_prompt=mode_cfg.system_prompt,
            max_output_tokens=mode_cfg.max_output_tokens,
            provider="gemini",
        )

    @staticmethod
    def _fast_cache_key(
        mode_cfg: ModeConfig,
        system_prompt: str,
        cleaned_input: str,
        natural_style_cleanup: bool = True,
    ) -> Optional[tuple[str, str, str, str, bool]]:
        if mode_cfg.name != "fast" or float(mode_cfg.temperature) > 0.2:
            return None
        return (
            (mode_cfg.model or "").strip().lower(),
            (mode_cfg.power_level or "").strip().lower(),
            system_prompt,
            cleaned_input,
            bool(natural_style_cleanup),
        )

    def _lookup_fast_cache(
        self,
        mode_cfg: ModeConfig,
        system_prompt: str,
        cleaned_input: str,
        natural_style_cleanup: bool = True,
    ) -> Optional[tuple[str, str]]:
        key = self._fast_cache_key(mode_cfg, system_prompt, cleaned_input, natural_style_cleanup)
        if key is None:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._fast_cache.get(key)
            if entry is None:
                return None
            expires, used_model, core_text = entry
            if now < expires:
                self._fast_cache.move_to_end(key)
                return (used_model, core_text)
            self._fast_cache.pop(key, None)
            return None

    def _store_fast_cache(
        self,
        mode_cfg: ModeConfig,
        system_prompt: str,
        cleaned_input: str,
        used_model: str,
        core_text: str,
        natural_style_cleanup: bool = True,
    ) -> None:
        if not core_text.strip():
            return
        key = self._fast_cache_key(mode_cfg, system_prompt, cleaned_input, natural_style_cleanup)
        if key is None:
            return
        expires = time.monotonic() + _FAST_CACHE_TTL_S
        with self._lock:
            self._fast_cache[key] = (expires, used_model, core_text)
            self._fast_cache.move_to_end(key)
            while len(self._fast_cache) > _FAST_CACHE_MAX_ENTRIES:
                self._fast_cache.popitem(last=False)

    def _get_session(self) -> requests.Session:
        with self._lock:
            if self._session is None:
                self._session = requests.Session()
            return self._session

    def _get_client(self):
        with self._lock:
            if not self._api_key:
                raise RuntimeError("Clé API Gemini manquante. Ajoute-la dans l'onglet Général & API.")
            if not _HAS_GENAI_SDK or genai is None:
                raise RuntimeError("SDK google-genai absent.")
            if self._client is None:
                self._client = genai.Client(api_key=self._api_key)
            return self._client

    def _build_rest_payload(
        self,
        model_name: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        wrapped_contents: str,
        include_thinking: bool,
    ) -> dict[str, object]:
        tcfg = _build_rest_thinking_config(model_name, mode_cfg.power_level) if include_thinking else None
        max_out = max(64, int(mode_cfg.max_output_tokens))
        if tcfg is not None and (mode_cfg.power_level or "").strip().lower() in ("low", "medium", "high", "xhigh"):
            max_out = max(2048, max_out)
        gen_cfg: dict[str, object] = {
            "temperature": max(0.0, min(2.0, float(mode_cfg.temperature))),
            "maxOutputTokens": max_out,
        }
        if tcfg is not None:
            gen_cfg["thinkingConfig"] = tcfg
        return {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": wrapped_contents}]}],
            "generationConfig": gen_cfg,
        }

    def _stream_sse_once(
        self,
        api_key: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        wrapped_contents: str,
        *,
        ttft_timeout_s: float,
        total_timeout_s: float,
    ) -> tuple[str, dict[str, Any], int, int, str, bool]:
        """Appelle Gemini en streaming SSE HTTP/2 avec timeout TTFT strict et 0 retry caché."""
        model_name = (mode_cfg.model or "").strip()
        with self._lock:
            base_url = self._base_url
        url = f"{base_url}/models/{urllib.parse.quote(model_name, safe='')}:streamGenerateContent?alt=sse"
        headers = {
            "x-goog-api-key": api_key,
            "content-type": "application/json",
            "accept": "text/event-stream",
        }
        transport = self._get_transport()
        include_thinking = self._should_include_thinking(model_name)
        thinking_note = ""

        def _call(inc_think: bool):
            payload = self._build_rest_payload(model_name, mode_cfg, system_prompt, wrapped_contents, inc_think)
            resp = transport.stream_post_sse(
                url,
                headers=headers,
                json_payload=payload,
                ttft_timeout_s=ttft_timeout_s,
                total_timeout_s=total_timeout_s,
                is_token_event=_is_gemini_token_event,
            )
            return resp, ("thinkingConfig" in payload.get("generationConfig", {}))  # type: ignore[operator]

        try:
            resp, _has_t = _call(include_thinking)
        except HTTPTransportError as exc:
            if exc.status_code == 400 and include_thinking and _is_thinking_config_error(exc):
                self._mark_no_thinking(model_name)
                thinking_note = "Paramètre de réflexion ignoré (non supporté par ce modèle)."
                resp, _has_t = _call(False)
            else:
                raise

        text_parts: list[str] = []
        usage: dict[str, Any] = {}
        if resp.is_sse:
            for ev in resp.events:
                obj = parse_sse_json(ev.data)
                if obj is None:
                    continue
                if "error" in obj and isinstance(obj["error"], dict):
                    err_info = obj["error"]
                    code = int(err_info.get("code", 500) or 500)
                    msg = str(err_info.get("message", "Erreur SSE Gemini"))
                    raise HTTPTransportError(code, msg, latency_ms=resp.latency_ms, url=url)
                chunk_text = _extract_gemini_parts_text(obj)
                if chunk_text:
                    text_parts.append(chunk_text)
                if isinstance(obj.get("usageMetadata"), dict):
                    usage = obj["usageMetadata"]
        elif isinstance(resp.json_body, dict):
            text_parts.append(_extract_gemini_parts_text(resp.json_body))
            if isinstance(resp.json_body.get("usageMetadata"), dict):
                usage = resp.json_body["usageMetadata"]

        raw_output = "".join(text_parts)
        return (raw_output, usage, resp.ttft_ms, resp.latency_ms, thinking_note, resp.is_sse)

    def process_single_attempt(
        self,
        text: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        *,
        api_key: str = "",
        key_index: int = 0,
        timeout_s: float = 35.0,
        ttft_timeout_s: float = 4.0,
        natural_style_cleanup: bool = True,
    ) -> tuple[CorrectionResult, AttemptMetric]:
        """Exécute UNE tentative stricte (pour orchestration fine par HybridRouter)."""
        # Si un client SDK mocké est injecté, délègue à ce chemin
        if self._client is not None:
            t0 = time.monotonic()
            model_name = (mode_cfg.model or "").strip()
            cleaned_input = text.strip()
            wrapped_contents = f"<texte>\n{cleaned_input}\n</texte>"
            response, thinking_note = self._generate_sdk_once(
                self._client, mode_cfg, system_prompt, wrapped_contents, float(timeout_s)
            )
            lat_ms = int((time.monotonic() - t0) * 1000)
            raw_output = getattr(response, "text", None)
            if not isinstance(raw_output, str) or not raw_output.strip():
                raise RuntimeError("Réponse vide renvoyée par Gemini.")
            final_text = finalize_llm_output(
                text,
                raw_output,
                natural_style_cleanup=natural_style_cleanup,
            )
            self._clear_model_cooldown(model_name)
            usage = getattr(response, "usage_metadata", None)
            in_tok = int(getattr(usage, "prompt_token_count", 0) or 0) if usage else 0
            out_tok = int(getattr(usage, "candidates_token_count", 0) or 0) if usage else 0
            thought_tok = int(getattr(usage, "thoughts_token_count", 0) or 0) if usage else 0
            res = CorrectionResult(
                text=final_text,
                model=model_name,
                latency_ms=lat_ms,
                input_tokens=in_tok,
                output_tokens=out_tok,
                thought_tokens=thought_tok,
                final_system_prompt=system_prompt,
                fallback_note=thinking_note,
                provider="gemini",
                raw_output=raw_output,
                ttft_ms=lat_ms,
                key_index=key_index,
            )
            metric = AttemptMetric(
                provider="gemini",
                model=model_name,
                key_index=key_index,
                http_status=200,
                ttft_ms=lat_ms,
                latency_ms=lat_ms,
                outcome="success",
                streamed=False,
            )
            return (res, metric)

        eff_key = (api_key or "").strip()
        if not eff_key:
            with self._lock:
                eff_key = self._api_key
        if not eff_key:
            raise RuntimeError("Clé API Gemini manquante. Ajoute-la dans l'onglet Général & API.")

        model_name = (mode_cfg.model or "").strip()
        if not model_name:
            raise RuntimeError("Aucun modèle Gemini configuré pour ce mode.")

        cleaned_input = text.strip()
        cached = self._lookup_fast_cache(
            mode_cfg,
            system_prompt,
            cleaned_input,
            natural_style_cleanup=natural_style_cleanup,
        )
        if cached is not None:
            cached_model, cached_core = cached
            res = CorrectionResult(
                text=preserve_surrounding_whitespace(text, cached_core),
                model=cached_model,
                latency_ms=0,
                input_tokens=0,
                output_tokens=0,
                thought_tokens=0,
                final_system_prompt=system_prompt,
                fallback_note="Cache local (0 jeton)",
                provider="gemini",
                raw_output=cached_core,
                ttft_ms=0,
                key_index=key_index,
            )
            metric = AttemptMetric(
                provider="gemini",
                model=cached_model,
                key_index=key_index,
                http_status=200,
                ttft_ms=0,
                latency_ms=0,
                outcome="success",
                streamed=False,
            )
            return (res, metric)

        wrapped_contents = f"<texte>\n{cleaned_input}\n</texte>"
        eff_ttft = compute_effective_ttft_timeout(mode_cfg, ttft_timeout_s, timeout_s)
        raw_output, usage, ttft_ms, latency_ms, thinking_note, streamed = self._stream_sse_once(
            eff_key,
            mode_cfg,
            system_prompt,
            wrapped_contents,
            ttft_timeout_s=eff_ttft,
            total_timeout_s=float(timeout_s),
        )
        if not raw_output.strip():
            raise RuntimeError("Réponse vide renvoyée par Gemini.")

        final_text = finalize_llm_output(
            text,
            raw_output,
            natural_style_cleanup=natural_style_cleanup,
        )
        self._clear_model_cooldown(model_name)
        self._store_fast_cache(
            mode_cfg,
            system_prompt,
            cleaned_input,
            model_name,
            final_text.strip(),
            natural_style_cleanup=natural_style_cleanup,
        )
        res = CorrectionResult(
            text=final_text,
            model=model_name,
            latency_ms=latency_ms,
            input_tokens=int(usage.get("promptTokenCount", 0) or 0),
            output_tokens=int(usage.get("candidatesTokenCount", 0) or 0),
            thought_tokens=int(usage.get("thoughtsTokenCount", 0) or 0),
            final_system_prompt=system_prompt,
            fallback_note=thinking_note,
            provider="gemini",
            raw_output=raw_output,
            ttft_ms=ttft_ms,
            key_index=key_index,
        )
        metric = AttemptMetric(
            provider="gemini",
            model=model_name,
            key_index=key_index,
            http_status=200,
            ttft_ms=ttft_ms,
            latency_ms=latency_ms,
            outcome="success",
            streamed=streamed,
        )
        return (res, metric)

    def _build_config(
        self,
        mode_cfg: ModeConfig,
        system_prompt: str,
        include_thinking: bool = True,
        timeout_s: float = 15.0,
    ):
        thinking_cfg = (
            build_thinking_config(mode_cfg.model, mode_cfg.power_level)
            if include_thinking
            else None
        )
        timeout_ms = max(10_000, int(timeout_s * 1000))
        max_out = max(64, int(mode_cfg.max_output_tokens))
        if thinking_cfg is not None and (mode_cfg.power_level or "").strip().lower() in ("low", "medium", "high", "xhigh"):
            max_out = max(2048, max_out)
        kwargs: dict[str, object] = {
            "system_instruction": system_prompt,
            "temperature": max(0.0, min(2.0, float(mode_cfg.temperature))),
            "max_output_tokens": max_out,
            "http_options": types.HttpOptions(timeout=timeout_ms),
        }
        if thinking_cfg is not None:
            kwargs["thinking_config"] = thinking_cfg
        return types.GenerateContentConfig(**kwargs)

    def _generate_sdk_once(
        self,
        client,
        mode_cfg: ModeConfig,
        system_prompt: str,
        wrapped_contents: str,
        timeout_s: float,
    ) -> tuple[object, str]:
        include_thinking = self._should_include_thinking(mode_cfg.model)
        gen_cfg = self._build_config(
            mode_cfg,
            system_prompt,
            include_thinking=include_thinking,
            timeout_s=timeout_s,
        )
        try:
            response = client.models.generate_content(
                model=mode_cfg.model,
                contents=wrapped_contents,
                config=gen_cfg,
            )
            return (response, "")
        except Exception as exc:
            if gen_cfg.thinking_config is not None and _is_thinking_config_error(exc):
                self._mark_no_thinking(mode_cfg.model)
                gen_cfg_fallback = self._build_config(
                    mode_cfg,
                    system_prompt,
                    include_thinking=False,
                    timeout_s=timeout_s,
                )
                response = client.models.generate_content(
                    model=mode_cfg.model,
                    contents=wrapped_contents,
                    config=gen_cfg_fallback,
                )
                return (response, "Paramètre de réflexion ignoré (non supporté par ce modèle).")
            raise

    def _post_rest_once(
        self,
        session: requests.Session,
        api_key: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        wrapped_contents: str,
        timeout_s: float,
    ) -> tuple[dict, str]:
        model_name = (mode_cfg.model or "").strip()
        effective_timeout = max(10.0, float(timeout_s))
        with self._lock:
            base_url = self._base_url
        url = f"{base_url}/models/{urllib.parse.quote(model_name, safe='')}:generateContent"

        headers = {"x-goog-api-key": api_key, "content-type": "application/json"}
        thinking_note = ""
        include_thinking = self._should_include_thinking(model_name)
        payload = self._build_rest_payload(model_name, mode_cfg, system_prompt, wrapped_contents, include_thinking)
        resp = session.post(url, headers=headers, json=payload, timeout=effective_timeout)
        has_thinking = "thinkingConfig" in payload.get("generationConfig", {})  # type: ignore[operator]
        if resp.status_code == 400 and has_thinking and _is_thinking_config_error(Exception(resp.text)):
            self._mark_no_thinking(model_name)
            thinking_note = "Paramètre de réflexion ignoré (non supporté par ce modèle)."
            resp = session.post(
                url,
                headers=headers,
                json=self._build_rest_payload(model_name, mode_cfg, system_prompt, wrapped_contents, False),
                timeout=effective_timeout,
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"{resp.status_code} {resp.text[:240]}")
        return (resp.json(), thinking_note)

    def _process_text_rest(
        self,
        text: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        timeout_s: float,
    ) -> CorrectionResult:
        """Chemin REST legacy (conservé pour tests unitaires injectant self._session)."""
        with self._lock:
            api_key = self._api_key
        if not api_key:
            raise RuntimeError("Clé API Gemini manquante. Ajoute-la dans l'onglet Général & API.")

        model_name = (mode_cfg.model or "").strip()
        cleaned_input = text.strip()
        cached = self._lookup_fast_cache(mode_cfg, system_prompt, cleaned_input)
        if cached is not None:
            cached_model, cached_core = cached
            return CorrectionResult(
                text=preserve_surrounding_whitespace(text, cached_core),
                model=cached_model,
                latency_ms=0,
                input_tokens=0,
                output_tokens=0,
                thought_tokens=0,
                final_system_prompt=system_prompt,
                fallback_note="Cache local (0 jeton)",
                provider="gemini",
                raw_output=cached_core,
            )

        wrapped_contents = f"<texte>\n{cleaned_input}\n</texte>"
        fallback_models = _pick_fallback_models(model_name, mode_cfg.name)
        first_model, remaining_fallbacks, direct_note = self._plan_attempt_order(model_name, fallback_models)
        if direct_note:
            first_cfg = self.build_attempt_mode_config(mode_cfg, first_model, is_fallback=True)
            first_timeout = _compute_fallback_timeout(mode_cfg, float(timeout_s))
        else:
            first_cfg = mode_cfg
            first_timeout = _compute_primary_timeout(mode_cfg, float(timeout_s), bool(remaining_fallbacks))

        used_model = first_model
        fallback_note = ""
        session = self._get_session()
        start = time.monotonic()
        data: Optional[dict] = None
        try:
            data, thinking_note = self._post_rest_once(
                session, api_key, first_cfg, system_prompt, wrapped_contents, first_timeout
            )
            fallback_note = f"{direct_note} — {thinking_note}" if (direct_note and thinking_note) else (direct_note or thinking_note)
        except Exception as exc:
            is_not_found = _is_model_not_found_error(exc)
            is_transient = _is_transient_overload_error(exc)
            if is_not_found:
                self._mark_model_not_found(first_model)
            elif is_transient:
                self._mark_model_cooldown(first_model, exc)
            if not remaining_fallbacks or not (is_transient or is_not_found):
                raise
            primary_reason = _fallback_reason_label(exc)
            last_exc: Exception = exc
            fb_timeout = _compute_fallback_timeout(mode_cfg, float(timeout_s))
            for fb_model in remaining_fallbacks:
                fb_mode_cfg = self.build_attempt_mode_config(mode_cfg, fb_model, is_fallback=True)
                try:
                    data, thinking_note = self._post_rest_once(
                        session, api_key, fb_mode_cfg, system_prompt, wrapped_contents, fb_timeout
                    )
                    used_model = fb_model
                    fallback_note = f"Bascule auto vers {fb_model} ({primary_reason} {first_model})"
                    if thinking_note:
                        fallback_note = f"{fallback_note} — {thinking_note}"
                    break
                except Exception as fb_exc:
                    if _is_model_not_found_error(fb_exc):
                        self._mark_model_not_found(fb_model)
                        last_exc = fb_exc
                        continue
                    if _is_transient_overload_error(fb_exc):
                        self._mark_model_cooldown(fb_model, fb_exc)
                        last_exc = fb_exc
                        continue
                    raise
            if data is None:
                raise last_exc

        latency_ms = int((time.monotonic() - start) * 1000)
        raw_output = _extract_gemini_parts_text(data)
        if not raw_output.strip():
            raise RuntimeError("Réponse vide renvoyée par Gemini.")

        final_text = finalize_llm_output(text, raw_output)
        self._clear_model_cooldown(used_model)
        self._store_fast_cache(mode_cfg, system_prompt, cleaned_input, used_model, final_text.strip())
        usage = data.get("usageMetadata") or {}
        return CorrectionResult(
            text=final_text,
            model=used_model,
            latency_ms=latency_ms,
            input_tokens=int(usage.get("promptTokenCount", 0) or 0),
            output_tokens=int(usage.get("candidatesTokenCount", 0) or 0),
            thought_tokens=int(usage.get("thoughtsTokenCount", 0) or 0),
            final_system_prompt=system_prompt,
            fallback_note=fallback_note,
            provider="gemini",
            raw_output=raw_output,
        )

    def _process_text_sse(
        self,
        text: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        effective_timeout: float,
        ttft_timeout_s: float = 4.0,
    ) -> CorrectionResult:
        model_name = (mode_cfg.model or "").strip()
        attempt_models, direct_note = self.get_attempt_models(model_name, mode_cfg.name)
        attempts: list[dict[str, object]] = []
        last_exc: Optional[Exception] = None
        first_reason = ""
        first_model = attempt_models[0]

        for idx, cand_model in enumerate(attempt_models):
            cand_cfg = self.build_attempt_mode_config(mode_cfg, cand_model, is_fallback=(idx > 0 or bool(direct_note)))
            try:
                res, metric = self.process_single_attempt(
                    text,
                    cand_cfg,
                    system_prompt,
                    timeout_s=effective_timeout,
                    ttft_timeout_s=ttft_timeout_s,
                )
                attempts.append(metric.to_dict())
                if idx > 0:
                    note = f"Bascule auto vers {cand_model} ({first_reason} {first_model})"
                    res.fallback_note = f"{note} — {res.fallback_note}" if res.fallback_note else note
                elif direct_note:
                    res.fallback_note = f"{direct_note} — {res.fallback_note}" if res.fallback_note else direct_note
                res.attempts = attempts
                return res
            except Exception as exc:
                last_exc = exc
                status_code = int(getattr(exc, "status_code", 0) or 0)
                desc = classify_exception(exc, provider="gemini")
                attempts.append(
                    AttemptMetric(
                        provider="gemini",
                        model=cand_model,
                        key_index=0,
                        http_status=status_code,
                        latency_ms=int(getattr(exc, "latency_ms", getattr(exc, "elapsed_ms", 0)) or 0),
                        outcome="error",
                        error_code=desc.code,
                        error_detail=str(exc)[:200],
                    ).to_dict()
                )
                is_not_found = _is_model_not_found_error(exc)
                is_transient = _is_transient_overload_error(exc)
                if is_not_found:
                    self._mark_model_not_found(cand_model)
                elif is_transient:
                    self._mark_model_cooldown(cand_model, exc)
                if not first_reason:
                    first_reason = _fallback_reason_label(exc)
                if idx + 1 >= len(attempt_models) or not (is_not_found or is_transient):
                    raise
        raise last_exc or RuntimeError("Échec Gemini sans réponse.")

    def process_text(
        self,
        text: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        timeout_s: Optional[float] = None,
        ttft_timeout_s: float = 4.0,
    ) -> CorrectionResult:
        """Envoie le texte encapsulé dans <texte>...</texte> à Gemini (SSE HTTP/2 par défaut)."""
        model_name = (mode_cfg.model or "").strip()
        if not model_name:
            raise RuntimeError("Aucun modèle Gemini configuré pour ce mode.")

        effective_timeout = (
            float(timeout_s)
            if timeout_s is not None
            else (35.0 if mode_cfg.name == "reformulate" else 12.0)
        )

        # Compatibilité tests unitaires : mock requests.Session injecté
        if self._session is not None and self._client is None:
            return self._process_text_rest(text, mode_cfg, system_prompt, effective_timeout)

        # Chemin v0.5 par défaut : HTTP/2 + streaming SSE + TTFT strict (0 retry caché)
        if self._client is None:
            return self._process_text_sse(text, mode_cfg, system_prompt, effective_timeout, ttft_timeout_s=ttft_timeout_s)

        # Compatibilité tests unitaires : mock google.genai.Client injecté dans self._client
        cleaned_input = text.strip()
        cached = self._lookup_fast_cache(mode_cfg, system_prompt, cleaned_input)
        if cached is not None:
            cached_model, cached_core = cached
            return CorrectionResult(
                text=preserve_surrounding_whitespace(text, cached_core),
                model=cached_model,
                latency_ms=0,
                input_tokens=0,
                output_tokens=0,
                thought_tokens=0,
                final_system_prompt=system_prompt,
                fallback_note="Cache local (0 jeton)",
                provider="gemini",
                raw_output=cached_core,
            )

        client = self._client
        fallback_models = _pick_fallback_models(model_name, mode_cfg.name)
        first_model, remaining_fallbacks, direct_note = self._plan_attempt_order(model_name, fallback_models)
        if direct_note:
            first_cfg = self.build_attempt_mode_config(mode_cfg, first_model, is_fallback=True)
            first_timeout = _compute_fallback_timeout(mode_cfg, effective_timeout)
        else:
            first_cfg = mode_cfg
            first_timeout = _compute_primary_timeout(mode_cfg, effective_timeout, bool(remaining_fallbacks))

        used_model = first_model
        start = time.monotonic()
        fallback_note = ""
        wrapped_contents = f"<texte>\n{cleaned_input}\n</texte>"

        response = None
        try:
            response, thinking_note = self._generate_sdk_once(
                client, first_cfg, system_prompt, wrapped_contents, first_timeout
            )
            fallback_note = f"{direct_note} — {thinking_note}" if (direct_note and thinking_note) else (direct_note or thinking_note)
        except Exception as exc:
            is_not_found = _is_model_not_found_error(exc)
            is_transient = _is_transient_overload_error(exc)
            if is_not_found:
                self._mark_model_not_found(first_model)
            elif is_transient:
                self._mark_model_cooldown(first_model, exc)
            if not remaining_fallbacks or not (is_transient or is_not_found):
                raise
            primary_reason = _fallback_reason_label(exc)
            last_exc: Exception = exc
            fb_timeout = _compute_fallback_timeout(mode_cfg, effective_timeout)
            for fb_model in remaining_fallbacks:
                fb_mode_cfg = self.build_attempt_mode_config(mode_cfg, fb_model, is_fallback=True)
                try:
                    response, thinking_note = self._generate_sdk_once(
                        client, fb_mode_cfg, system_prompt, wrapped_contents, fb_timeout
                    )
                    used_model = fb_model
                    fallback_note = f"Bascule auto vers {fb_model} ({primary_reason} {first_model})"
                    if thinking_note:
                        fallback_note = f"{fallback_note} — {thinking_note}"
                    break
                except Exception as fb_exc:
                    if _is_model_not_found_error(fb_exc):
                        self._mark_model_not_found(fb_model)
                        last_exc = fb_exc
                        continue
                    if _is_transient_overload_error(fb_exc):
                        self._mark_model_cooldown(fb_model, fb_exc)
                        last_exc = fb_exc
                        continue
                    raise
            if response is None:
                raise last_exc

        latency_ms = int((time.monotonic() - start) * 1000)
        raw_output = getattr(response, "text", None)
        if not isinstance(raw_output, str) or not raw_output.strip():
            raise RuntimeError("Réponse vide renvoyée par Gemini.")

        final_text = finalize_llm_output(text, raw_output)
        self._clear_model_cooldown(used_model)
        self._store_fast_cache(mode_cfg, system_prompt, cleaned_input, used_model, final_text.strip())

        usage = getattr(response, "usage_metadata", None)
        in_tok = int(getattr(usage, "prompt_token_count", 0) or 0) if usage else 0
        out_tok = int(getattr(usage, "candidates_token_count", 0) or 0) if usage else 0
        thought_tok = int(getattr(usage, "thoughts_token_count", 0) or 0) if usage else 0

        return CorrectionResult(
            text=final_text,
            model=used_model,
            latency_ms=latency_ms,
            input_tokens=in_tok,
            output_tokens=out_tok,
            thought_tokens=thought_tok,
            final_system_prompt=system_prompt,
            fallback_note=fallback_note,
            provider="gemini",
            raw_output=raw_output,
        )

    def _list_models_rest(self) -> list[str]:
        with self._lock:
            api_key = self._api_key
            base_url = self._base_url
        if not api_key:
            raise RuntimeError("Clé API Gemini manquante. Ajoute-la dans l'onglet Général & API.")
        url = f"{base_url}/models?pageSize=200"
        headers = {"x-goog-api-key": api_key}
        if self._session is not None:
            resp = self._session.get(url, headers=headers, timeout=15.0)
            if resp.status_code >= 400:
                raise RuntimeError(f"{resp.status_code} {resp.text[:240]}")
            body = resp.json()
        else:
            body = self._get_transport().request_json("GET", url, headers=headers, timeout_s=15.0)
        discovered: list[str] = []
        seen: set[str] = set()
        for model in (body.get("models") or []):
            short = str(model.get("name", "")).removeprefix("models/").strip()
            low = short.lower()
            if not low.startswith("gemini-"):
                continue
            if any(tok in low for tok in _EXCLUDED_MODEL_TOKENS):
                continue
            actions = model.get("supportedGenerationMethods") or []
            if actions and not any("generatecontent" in str(a).lower() for a in actions):
                continue
            if short not in seen:
                seen.add(short)
                discovered.append(short)
        discovered.sort(reverse=True)
        return discovered

    def list_available_models(self) -> list[str]:
        """Interroge l'API Gemini pour lister les modèles texte disponibles."""
        if self._client is None:
            return self._list_models_rest()

        client = self._client
        discovered: list[str] = []
        seen: set[str] = set()

        for model in client.models.list():
            raw_name = getattr(model, "name", "") or ""
            short = raw_name.removeprefix("models/").strip()
            low = short.lower()
            if not low.startswith("gemini-"):
                continue
            if any(tok in low for tok in _EXCLUDED_MODEL_TOKENS):
                continue
            actions = getattr(model, "supported_actions", None) or getattr(
                model, "supported_generation_methods", None
            )
            if actions:
                actions_low = {str(a).lower() for a in actions}
                if not any("generatecontent" in a for a in actions_low):
                    continue
            if short not in seen:
                seen.add(short)
                discovered.append(short)

        discovered.sort(reverse=True)
        return discovered

    def test_connection(self, model: str = "gemini-3.5-flash-lite") -> tuple[bool, str]:
        """Vérifie rapidement que la clé API fonctionne."""
        try:
            models = self.list_available_models()
            count = len(models)
            if model and model in models:
                return (True, f"Connexion Gemini réussie ({count} modèles détectés, '{model}' disponible).")
            return (True, f"Connexion Gemini réussie ({count} modèles détectés).")
        except Exception as exc:
            return (False, f"Échec de connexion Gemini : {format_gemini_error(exc)}")


__all__ = [
    "CorrectionResult",
    "GEMINI_REST_BASE",
    "GeminiEngine",
    "PRESET_MODELS",
    "_strip_outer_code_fence",
    "_strip_wrapper_tags",
    "build_thinking_config",
    "format_gemini_error",
    "preserve_surrounding_whitespace",
    "should_skip_text",
]
