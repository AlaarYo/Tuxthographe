"""Client Anthropic Claude v0.5 : HTTP/2 + streaming SSE + Adaptive Thinking + rétrocompat REST."""

from __future__ import annotations

import threading
import time
from typing import Any, Optional

import requests

from tuxthographe.config import ModeConfig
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
    PRESET_CLAUDE_MODELS,
    CorrectionResult,
    finalize_llm_output,
)

ANTHROPIC_API_BASE = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"

_EFFORT_MAP: dict[str, str] = {
    "low": "low",
    "medium": "medium",
    "high": "high",
    "xhigh": "max",
}


class ClaudeAPIError(RuntimeError):
    """Erreur retournée par l'API Anthropic avec code HTTP optionnel."""

    def __init__(self, message: str, status_code: int = 0, retry_after_s: Optional[float] = None) -> None:
        super().__init__(message)
        self.status_code = int(status_code or 0)
        self.retry_after_s = retry_after_s


def format_claude_error(exc: Exception) -> str:
    """Traduit les erreurs API/réseau Anthropic en messages français clairs."""
    raw = str(exc or "").strip()
    low = raw.lower()
    if "credit balance" in low or "insufficient_quota" in low or "billing" in low:
        return "Crédits Anthropic insuffisants — vérifie ta facturation sur console.anthropic.com."
    if "429" in low or "rate_limit" in low:
        return "Limite de requêtes Claude atteinte (429) — réessaie dans quelques secondes."
    if "529" in low or "overloaded" in low or "503" in low or "504" in low:
        return "Serveur Claude surchargé (529/503) — réessaie ou change de modèle."
    if "401" in low or "403" in low or "authentication_error" in low or "invalid x-api-key" in low or "permission_error" in low:
        return "Clé API Anthropic invalide ou refusée — vérifie-la dans Général & API."
    if "404" in low or "not_found" in low:
        return "Modèle Claude introuvable (404) — recharge la liste des modèles."
    if "timeout" in low or "timed out" in low or "ttft" in low:
        return "Délai dépassé — vérifie ta connexion ou augmente le timeout."
    if any(tok in low for tok in ("getaddrinfo", "connection error", "connectionerror", "connecterror", "network", "unreachable", "dns", "ssl")):
        return "Connexion internet impossible — vérifie ton réseau."
    first_line = raw.splitlines()[0][:140] if raw else "Erreur inconnue"
    return first_line


def _is_transient_overload_error(exc: Exception) -> bool:
    status = int(getattr(exc, "status_code", 0) or 0)
    if status in (503, 504, 529):
        return True
    if isinstance(exc, (TTFTTimeoutError, TimeoutError)):
        return True
    low = str(exc or "").lower()
    return any(tok in low for tok in ("529", "503", "504", "overloaded", "timed out", "timeout", "ttft"))


def _is_thinking_param_error(exc: Exception) -> bool:
    status = int(getattr(exc, "status_code", 0) or 0)
    if status and status != 400:
        return False
    low = str(exc or "").lower()
    return any(tok in low for tok in ("thinking", "output_config", "effort", "temperature"))


def _pick_fallback_model(primary_model: str, mode_name: str) -> str:
    primary = (primary_model or "").strip().lower()
    if mode_name == "reformulate":
        if primary != "claude-sonnet-5-6":
            return "claude-sonnet-5-6"
        return "claude-sonnet-4-6"
    if primary != "claude-haiku-5-5":
        return "claude-haiku-5-5"
    return "claude-haiku-4-5"


def build_claude_request_payload(
    text: str,
    mode_cfg: ModeConfig,
    system_prompt: str,
    include_thinking: bool = True,
    *,
    stream: bool = False,
) -> dict[str, object]:
    """Construit la payload Messages API Anthropic (Adaptive Thinking + effort si activé).

    Important : Anthropic refuse `temperature` lorsque `thinking` est activé, et les
    tokens de réflexion comptent dans `max_tokens` (on garantit donc >= 4096).
    """
    model_name = (mode_cfg.model or "").strip()
    power = (mode_cfg.power_level or "minimal").strip().lower()
    use_thinking = include_thinking and power in _EFFORT_MAP

    cleaned_input = text.strip()
    payload: dict[str, object] = {
        "model": model_name,
        "system": system_prompt,
        "messages": [
            {
                "role": "user",
                "content": f"<texte>\n{cleaned_input}\n</texte>",
            }
        ],
    }

    if use_thinking:
        payload["max_tokens"] = max(4096, int(mode_cfg.max_output_tokens))
        payload["thinking"] = {"type": "adaptive"}
        payload["output_config"] = {"effort": _EFFORT_MAP[power]}
    else:
        payload["max_tokens"] = max(128, int(mode_cfg.max_output_tokens))
        payload["temperature"] = max(0.0, min(1.0, float(mode_cfg.temperature)))

    if stream:
        payload["stream"] = True

    return payload


def _extract_claude_text(data: dict) -> str:
    content = data.get("content") or []
    parts: list[str] = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text", "")))
    return "".join(parts)


def _extract_error_detail(resp: requests.Response) -> str:
    try:
        body = resp.json()
        err = body.get("error") if isinstance(body, dict) else None
        if isinstance(err, dict):
            etype = str(err.get("type", ""))
            emsg = str(err.get("message", ""))
            return f"{resp.status_code} {etype}: {emsg}".strip()
    except Exception:
        pass
    return f"{resp.status_code} {resp.text[:240]}".strip()


def _is_claude_token_event(ev: SSEEvent) -> bool:
    obj = parse_sse_json(ev.data)
    if obj is None:
        return False
    if obj.get("type") == "content_block_delta":
        delta = obj.get("delta") or {}
        return isinstance(delta, dict) and delta.get("type") == "text_delta" and bool(delta.get("text"))
    return False


def _is_claude_activity_event(ev: SSEEvent) -> bool:
    obj = parse_sse_json(ev.data)
    if obj is None:
        return False
    ev_type = obj.get("type")
    if ev_type == "content_block_start":
        return True
    if ev_type == "content_block_delta":
        delta = obj.get("delta") or {}
        if isinstance(delta, dict):
            dtype = delta.get("type")
            if dtype == "text_delta" and bool(delta.get("text")):
                return True
            if dtype == "thinking_delta" and bool(delta.get("thinking")):
                return True
    return False


class ClaudeEngine:
    """Wrapper persistant autour de l'API Messages Anthropic (HTTP/2 SSE + keep-alive)."""

    provider_id = "claude"

    def __init__(
        self,
        api_key: str = "",
        base_url: str = ANTHROPIC_API_BASE,
        transport: Optional[HTTPTransport] = None,
    ) -> None:
        self._lock = threading.Lock()
        self._api_key = (api_key or "").strip()
        self._base_url = (base_url or ANTHROPIC_API_BASE).strip().rstrip("/")
        self._transport: Optional[HTTPTransport] = transport
        self._session: Optional[requests.Session] = None
        self._no_thinking_models: set[str] = set()

    def _get_transport(self) -> HTTPTransport:
        with self._lock:
            if self._transport is None:
                self._transport = get_shared_transport()
            return self._transport

    def set_base_url(self, base_url: str) -> None:
        clean = (base_url or ANTHROPIC_API_BASE).strip().rstrip("/")
        with self._lock:
            self._base_url = clean

    def clear_caches(self) -> None:
        """Réinitialise la mémoire des modèles sans Adaptive Thinking."""
        with self._lock:
            self._no_thinking_models.clear()

    def set_api_key(self, api_key: str) -> None:
        clean = (api_key or "").strip()
        with self._lock:
            if clean != self._api_key:
                self._api_key = clean
                self._no_thinking_models.clear()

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

    def _get_session(self) -> requests.Session:
        with self._lock:
            if self._session is None:
                self._session = requests.Session()
            return self._session

    def _headers(self, api_key_override: str = "", accept_sse: bool = False) -> dict[str, str]:
        if api_key_override:
            key = api_key_override.strip()
        else:
            with self._lock:
                key = self._api_key
        if not key:
            raise RuntimeError("Clé API Anthropic manquante. Ajoute-la dans l'onglet Général & API.")
        hdrs = {
            "x-api-key": key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        if accept_sse:
            hdrs["accept"] = "text/event-stream"
        return hdrs

    def get_attempt_models(self, primary_model: str, mode_name: str) -> tuple[list[str], str]:
        fb = _pick_fallback_model(primary_model, mode_name)
        if fb and fb.lower() != (primary_model or "").strip().lower():
            return ([primary_model, fb], "")
        return ([primary_model], "")

    @staticmethod
    def build_attempt_mode_config(mode_cfg: ModeConfig, model_name: str, is_fallback: bool = False) -> ModeConfig:
        return ModeConfig(
            name=mode_cfg.name,
            label=mode_cfg.label,
            hotkey=mode_cfg.hotkey,
            model=model_name,
            power_level=mode_cfg.power_level,
            temperature=mode_cfg.temperature,
            system_prompt=mode_cfg.system_prompt,
            max_output_tokens=mode_cfg.max_output_tokens,
            provider="claude",
        )

    def _post_messages(self, payload: dict[str, object], timeout_s: float) -> dict:
        session = self._get_session()
        with self._lock:
            base_url = self._base_url
        resp = session.post(
            f"{base_url}/messages",
            headers=self._headers(),
            json=payload,
            timeout=max(10.0, float(timeout_s)),
        )
        if resp.status_code >= 400:
            raise ClaudeAPIError(_extract_error_detail(resp), status_code=resp.status_code)
        return resp.json()

    def _stream_messages_sse(
        self,
        text: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        *,
        api_key: str,
        timeout_s: float,
        ttft_timeout_s: float,
    ) -> tuple[str, str, dict[str, int], int, int, str, bool]:
        model_name = (mode_cfg.model or "").strip()
        with self._lock:
            base_url = self._base_url
        url = f"{base_url}/messages"
        headers = self._headers(api_key_override=api_key, accept_sse=True)
        transport = self._get_transport()
        include_thinking = self._should_include_thinking(model_name)
        thinking_note = ""
        eff_ttft = compute_effective_ttft_timeout(mode_cfg, ttft_timeout_s, timeout_s)

        def _call(inc_think: bool):
            payload = build_claude_request_payload(
                text, mode_cfg, system_prompt, include_thinking=inc_think, stream=True
            )
            try:
                return transport.stream_post_sse(
                    url,
                    headers=headers,
                    json_payload=payload,
                    ttft_timeout_s=eff_ttft,
                    total_timeout_s=float(timeout_s),
                    is_token_event=_is_claude_token_event,
                    is_activity_event=_is_claude_activity_event,
                ), payload
            except HTTPTransportError as exc:
                raise ClaudeAPIError(
                    f"{exc.status_code} {exc.body[:240]}".strip(),
                    status_code=exc.status_code,
                    retry_after_s=exc.retry_after_s,
                ) from exc

        try:
            resp, payload = _call(include_thinking)
        except ClaudeAPIError as exc:
            if include_thinking and _is_thinking_param_error(exc):
                self._mark_no_thinking(model_name)
                thinking_note = "Paramètre de réflexion ignoré (non supporté par ce modèle)."
                resp, payload = _call(False)
            else:
                raise

        actual_model = model_name
        text_parts: list[str] = []
        usage_stats = {"input_tokens": 0, "output_tokens": 0, "thinking_tokens": 0}

        if resp.is_sse:
            for ev in resp.events:
                obj = parse_sse_json(ev.data)
                if obj is None:
                    continue
                ev_type = str(obj.get("type") or ev.event or "")
                if ev_type == "error":
                    err_info = obj.get("error") or {}
                    etype = str(err_info.get("type", "api_error"))
                    emsg = str(err_info.get("message", "Erreur SSE Claude"))
                    et_low = etype.lower()
                    if "rate_limit" in et_low:
                        code = 429
                    elif "authentication" in et_low:
                        code = 401
                    elif "permission" in et_low:
                        code = 403
                    elif "not_found" in et_low:
                        code = 404
                    elif "overloaded" in et_low:
                        code = 529
                    else:
                        code = 500
                    raise ClaudeAPIError(f"{code} {etype}: {emsg}", status_code=code)
                if ev_type == "message_start":
                    msg_obj = obj.get("message") or {}
                    if isinstance(msg_obj, dict):
                        if msg_obj.get("model"):
                            actual_model = str(msg_obj["model"])
                        u = msg_obj.get("usage") or {}
                        if isinstance(u, dict):
                            usage_stats["input_tokens"] = int(u.get("input_tokens", usage_stats["input_tokens"]) or 0)
                elif ev_type == "content_block_delta":
                    delta = obj.get("delta") or {}
                    if isinstance(delta, dict) and delta.get("type") == "text_delta":
                        text_parts.append(str(delta.get("text", "")))
                elif ev_type == "message_delta":
                    u = obj.get("usage") or {}
                    if isinstance(u, dict):
                        usage_stats["output_tokens"] = int(u.get("output_tokens", usage_stats["output_tokens"]) or 0)
                        details = u.get("output_tokens_details") or {}
                        if isinstance(details, dict):
                            usage_stats["thinking_tokens"] = int(
                                details.get("thinking_tokens", usage_stats["thinking_tokens"]) or 0
                            )
        elif isinstance(resp.json_body, dict):
            data = resp.json_body
            actual_model = str(data.get("model") or model_name)
            text_parts.append(_extract_claude_text(data))
            u = data.get("usage") or {}
            if isinstance(u, dict):
                out_details = u.get("output_tokens_details") or {}
                usage_stats["input_tokens"] = int(u.get("input_tokens", 0) or 0)
                usage_stats["output_tokens"] = int(u.get("output_tokens", 0) or 0)
                usage_stats["thinking_tokens"] = int(out_details.get("thinking_tokens", 0) or 0)

        return ("".join(text_parts), actual_model, usage_stats, resp.ttft_ms, resp.latency_ms, thinking_note, resp.is_sse)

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
        """Exécute UNE tentative stricte Claude SSE (pour HybridRouter)."""
        model_name = (mode_cfg.model or "").strip()
        if not model_name:
            raise RuntimeError("Aucun modèle Claude configuré pour ce mode.")

        raw_output, actual_model, usage, ttft_ms, latency_ms, thinking_note, streamed = self._stream_messages_sse(
            text,
            mode_cfg,
            system_prompt,
            api_key=api_key,
            timeout_s=float(timeout_s),
            ttft_timeout_s=float(ttft_timeout_s),
        )
        if not raw_output.strip():
            raise RuntimeError("Réponse vide renvoyée par Claude.")

        final_text = finalize_llm_output(
            text,
            raw_output,
            natural_style_cleanup=natural_style_cleanup,
        )
        res = CorrectionResult(
            text=final_text,
            model=actual_model,
            latency_ms=latency_ms,
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            thought_tokens=usage["thinking_tokens"],
            final_system_prompt=system_prompt,
            fallback_note=thinking_note,
            provider="claude",
            raw_output=raw_output,
            ttft_ms=ttft_ms,
            key_index=key_index,
        )
        metric = AttemptMetric(
            provider="claude",
            model=actual_model,
            key_index=key_index,
            http_status=200,
            ttft_ms=ttft_ms,
            latency_ms=latency_ms,
            outcome="success",
            streamed=streamed,
        )
        return (res, metric)

    def process_text(
        self,
        text: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        timeout_s: Optional[float] = None,
        ttft_timeout_s: float = 4.0,
    ) -> CorrectionResult:
        """Envoie le texte encapsulé dans <texte>...</texte> à Claude et retourne résultat + métriques."""
        model_name = (mode_cfg.model or "").strip()
        if not model_name:
            raise RuntimeError("Aucun modèle Claude configuré pour ce mode.")

        effective_timeout = (
            float(timeout_s)
            if timeout_s is not None
            else (35.0 if mode_cfg.name == "reformulate" else 15.0)
        )

        # Chemin v0.5 par défaut : HTTP/2 + streaming SSE + TTFT strict
        if self._session is None:
            fallback_model = _pick_fallback_model(model_name, mode_cfg.name)
            try:
                res, _metric = self.process_single_attempt(
                    text,
                    mode_cfg,
                    system_prompt,
                    timeout_s=effective_timeout,
                    ttft_timeout_s=ttft_timeout_s,
                )
                return res
            except Exception as exc:
                if fallback_model and _is_transient_overload_error(exc):
                    fb_cfg = self.build_attempt_mode_config(mode_cfg, fallback_model, is_fallback=True)
                    res, _metric = self.process_single_attempt(
                        text,
                        fb_cfg,
                        system_prompt,
                        timeout_s=effective_timeout,
                        ttft_timeout_s=ttft_timeout_s,
                    )
                    note = f"Bascule auto vers {fallback_model} (surcharge {model_name})"
                    res.fallback_note = f"{note} — {res.fallback_note}" if res.fallback_note else note
                    return res
                raise

        # Compatibilité tests unitaires legacy : mock requests.Session injecté
        fallback_model = _pick_fallback_model(model_name, mode_cfg.name)
        used_model = model_name
        fallback_note = ""

        start = time.monotonic()
        include_thinking = self._should_include_thinking(model_name)
        payload = build_claude_request_payload(
            text, mode_cfg, system_prompt, include_thinking=include_thinking
        )
        try:
            data = self._post_messages(payload, timeout_s=effective_timeout)
        except Exception as exc:
            if "thinking" in payload and _is_thinking_param_error(exc):
                self._mark_no_thinking(model_name)
                fallback_note = "Paramètre de réflexion ignoré (non supporté par ce modèle)."
                no_think_payload = build_claude_request_payload(
                    text,
                    mode_cfg,
                    system_prompt,
                    include_thinking=False,
                )
                data = self._post_messages(no_think_payload, timeout_s=effective_timeout)
            elif fallback_model and _is_transient_overload_error(exc):
                fb_mode_cfg = self.build_attempt_mode_config(mode_cfg, fallback_model, is_fallback=True)
                fb_include_thinking = self._should_include_thinking(fallback_model)
                fb_payload = build_claude_request_payload(
                    text,
                    fb_mode_cfg,
                    system_prompt,
                    include_thinking=fb_include_thinking,
                )
                try:
                    data = self._post_messages(fb_payload, timeout_s=effective_timeout)
                    used_model = fallback_model
                    fallback_note = f"Bascule auto vers {fallback_model} (surcharge {model_name})"
                except Exception as fb_exc:
                    if "thinking" in fb_payload and _is_thinking_param_error(fb_exc):
                        self._mark_no_thinking(fallback_model)
                        fb_no_think = build_claude_request_payload(
                            text,
                            fb_mode_cfg,
                            system_prompt,
                            include_thinking=False,
                        )
                        data = self._post_messages(fb_no_think, timeout_s=effective_timeout)
                        used_model = fallback_model
                        fallback_note = (
                            f"Bascule auto vers {fallback_model} (surcharge {model_name}) "
                            "— paramètre de réflexion ignoré"
                        )
                    else:
                        raise
            else:
                raise

        latency_ms = int((time.monotonic() - start) * 1000)
        raw_output = _extract_claude_text(data)
        if not raw_output.strip():
            raise RuntimeError("Réponse vide renvoyée par Claude.")

        final_text = finalize_llm_output(text, raw_output)
        usage = data.get("usage") or {}
        out_details = usage.get("output_tokens_details") or {}
        return CorrectionResult(
            text=final_text,
            model=str(data.get("model") or used_model),
            latency_ms=latency_ms,
            input_tokens=int(usage.get("input_tokens", 0) or 0),
            output_tokens=int(usage.get("output_tokens", 0) or 0),
            thought_tokens=int(out_details.get("thinking_tokens", 0) or 0),
            final_system_prompt=system_prompt,
            fallback_note=fallback_note,
            provider="claude",
            raw_output=raw_output,
        )

    def list_available_models(self) -> list[str]:
        """Interroge GET /v1/models pour lister les modèles Claude disponibles."""
        with self._lock:
            base_url = self._base_url
        url = f"{base_url}/models?limit=100"
        if self._session is not None:
            resp = self._session.get(url, headers=self._headers(), timeout=15.0)
            if resp.status_code >= 400:
                raise ClaudeAPIError(_extract_error_detail(resp), status_code=resp.status_code)
            body = resp.json()
        else:
            try:
                body = self._get_transport().request_json("GET", url, headers=self._headers(), timeout_s=15.0)
            except HTTPTransportError as exc:
                raise ClaudeAPIError(
                    f"{exc.status_code} {exc.body[:240]}".strip(),
                    status_code=exc.status_code,
                    retry_after_s=exc.retry_after_s,
                ) from exc
        discovered: list[str] = []
        seen: set[str] = set()
        for item in (body.get("data") or []):
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id", "")).strip()
            if mid and mid not in seen:
                seen.add(mid)
                discovered.append(mid)
        return discovered

    def test_connection(self, model: str = "claude-haiku-5-5") -> tuple[bool, str]:
        """Vérifie rapidement que la clé API Anthropic fonctionne."""
        try:
            models = self.list_available_models()
            count = len(models)
            if model and model in models:
                return (True, f"Connexion Claude réussie ({count} modèles détectés, '{model}' disponible).")
            return (True, f"Connexion Claude réussie ({count} modèles détectés).")
        except Exception as exc:
            return (False, f"Échec de connexion Claude : {format_claude_error(exc)}")


__all__ = [
    "ANTHROPIC_API_BASE",
    "ANTHROPIC_VERSION",
    "ClaudeAPIError",
    "ClaudeEngine",
    "PRESET_CLAUDE_MODELS",
    "build_claude_request_payload",
    "format_claude_error",
]
