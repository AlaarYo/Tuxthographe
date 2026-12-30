"""Client générique OpenAI-compatible v0.5 (HTTP/2 SSE + TTFT strict + rétrocompat REST)."""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Optional

import requests

from tuxthographe.config import ModeConfig
from tuxthographe.core.http_transport import HTTPTransport, HTTPTransportError, SSEEvent, get_shared_transport
from tuxthographe.core.privacy import is_local_openai_url
from tuxthographe.core.routing import AttemptMetric
from tuxthographe.engines.base import compute_effective_ttft_timeout, parse_sse_json
from tuxthographe.llm_common import CorrectionResult, finalize_llm_output

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
_THINK_BLOCK_RE = re.compile(r"^\s*<think>[\s\S]*?</think>\s*", re.IGNORECASE)


def format_openai_compat_error(exc: Exception) -> str:
    raw = str(exc or "").strip()
    low = raw.lower()
    if "429" in low or "rate limit" in low or "quota" in low:
        return "Limite de requêtes / quota atteint (429)."
    if "401" in low or "403" in low or "invalid api key" in low or "unauthorized" in low:
        return "Clé API invalide ou refusée — vérifie-la dans Général & API."
    if "404" in low or "not found" in low:
        return "Endpoint ou modèle introuvable (404) — vérifie l'URL de base et le modèle."
    if "timeout" in low or "timed out" in low or "ttft" in low:
        return "Délai dépassé — vérifie la connexion ou le serveur local."
    if any(tok in low for tok in ("connection refused", "connectionerror", "connecterror", "getaddrinfo", "unreachable")):
        return "Impossible de joindre le serveur API — vérifie l'URL et le réseau."
    return raw.splitlines()[0][:140] if raw else "Erreur inconnue"


def _extract_openai_delta_text(obj: dict) -> str:
    choices = obj.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return ""
    delta = choices[0].get("delta") or {}
    if isinstance(delta, dict) and delta.get("content"):
        return str(delta["content"])
    msg = choices[0].get("message") or {}
    if isinstance(msg, dict) and msg.get("content"):
        return str(msg["content"])
    return ""


def _is_openai_token_event(ev: SSEEvent) -> bool:
    obj = parse_sse_json(ev.data)
    if obj is None:
        return False
    return bool(_extract_openai_delta_text(obj))


def _is_openai_activity_event(ev: SSEEvent) -> bool:
    obj = parse_sse_json(ev.data)
    if obj is None:
        return False
    if _extract_openai_delta_text(obj):
        return True
    choices = obj.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return False
    delta = choices[0].get("delta") or {}
    if isinstance(delta, dict) and (delta.get("reasoning_content") or delta.get("reasoning")):
        return True
    return False


class OpenAICompatibleEngine:
    """Wrapper persistant compatible `/chat/completions` et `/models` (SSE + HTTP/2)."""

    provider_id = "openai_compatible"

    def __init__(
        self,
        api_key: str = "",
        base_url: str = DEFAULT_OPENAI_BASE_URL,
        transport: Optional[HTTPTransport] = None,
    ) -> None:
        self._lock = threading.Lock()
        self._api_key = (api_key or "").strip()
        self._base_url = (base_url or DEFAULT_OPENAI_BASE_URL).strip().rstrip("/")
        self._transport: Optional[HTTPTransport] = transport
        self._session: Optional[requests.Session] = None

    def _get_transport(self) -> HTTPTransport:
        with self._lock:
            if self._transport is None:
                self._transport = get_shared_transport()
            return self._transport

    def set_api_key(self, api_key: str) -> None:
        with self._lock:
            self._api_key = (api_key or "").strip()

    def set_base_url(self, base_url: str) -> None:
        clean = (base_url or DEFAULT_OPENAI_BASE_URL).strip().rstrip("/")
        with self._lock:
            self._base_url = clean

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
        headers = {"content-type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if accept_sse:
            headers["accept"] = "text/event-stream"
        return headers

    def _endpoint(self, suffix: str) -> str:
        with self._lock:
            base = self._base_url
        return f"{base}{suffix}"

    def get_attempt_models(self, primary_model: str, mode_name: str) -> tuple[list[str], str]:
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
            provider="openai_compatible",
        )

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
        extra_body: Optional[dict[str, Any]] = None,
        is_local_runtime: bool = False,
    ) -> tuple[CorrectionResult, AttemptMetric]:
        """Exécute UNE tentative stricte OpenAI-compat SSE (pour HybridRouter / IA locale)."""
        model_name = (mode_cfg.model or "").strip()
        if not model_name:
            raise RuntimeError("Aucun modèle configuré pour le fournisseur OpenAI / Local.")

        with self._lock:
            base_url = self._base_url
        is_local = bool(is_local_runtime) or is_local_openai_url(base_url)

        cleaned_input = text.strip()
        payload: dict[str, Any] = {
            "model": model_name,
            "temperature": max(0.0, min(2.0, float(mode_cfg.temperature))),
            "max_tokens": max(64, int(mode_cfg.max_output_tokens)),
            "stream": True,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"<texte>\n{cleaned_input}\n</texte>"},
            ],
        }
        if extra_body:
            payload.update(extra_body)

        eff_total = max(float(timeout_s), 60.0) if is_local else float(timeout_s)
        eff_ttft = compute_effective_ttft_timeout(mode_cfg, ttft_timeout_s, eff_total)
        if is_local:
            eff_ttft = min(eff_total, max(eff_ttft, 20.0))

        resp = self._get_transport().stream_post_sse(
            self._endpoint("/chat/completions"),
            headers=self._headers(api_key_override=api_key, accept_sse=True),
            json_payload=payload,
            ttft_timeout_s=eff_ttft,
            total_timeout_s=eff_total,
            is_token_event=_is_openai_token_event,
            is_activity_event=_is_openai_activity_event,
        )

        actual_model = model_name
        text_parts: list[str] = []
        in_tok = 0
        out_tok = 0
        if resp.is_sse:
            for ev in resp.events:
                obj = parse_sse_json(ev.data)
                if obj is None:
                    continue
                if "error" in obj and isinstance(obj["error"], dict):
                    err = obj["error"]
                    msg = str(err.get("message", "Erreur SSE OpenAI"))
                    code = int(err.get("code", 500) or 500) if str(err.get("code", "")).isdigit() else 500
                    raise HTTPTransportError(code, msg, latency_ms=resp.latency_ms)
                if obj.get("model"):
                    actual_model = str(obj["model"])
                chunk_text = _extract_openai_delta_text(obj)
                if chunk_text:
                    text_parts.append(chunk_text)
                usage = obj.get("usage")
                if isinstance(usage, dict):
                    in_tok = int(usage.get("prompt_tokens", in_tok) or 0)
                    out_tok = int(usage.get("completion_tokens", out_tok) or 0)
        elif isinstance(resp.json_body, dict):
            data = resp.json_body
            actual_model = str(data.get("model") or model_name)
            text_parts.append(_extract_openai_delta_text(data))
            usage = data.get("usage") or {}
            if isinstance(usage, dict):
                in_tok = int(usage.get("prompt_tokens", 0) or 0)
                out_tok = int(usage.get("completion_tokens", 0) or 0)

        raw_output = "".join(text_parts)
        if not raw_output.strip():
            raise RuntimeError("Réponse vide renvoyée par le serveur OpenAI-compatible.")
        cleaned_raw = _THINK_BLOCK_RE.sub("", raw_output) if is_local else raw_output
        if not cleaned_raw.strip():
            cleaned_raw = raw_output

        final_text = finalize_llm_output(
            text,
            cleaned_raw,
            natural_style_cleanup=natural_style_cleanup,
        )
        engine_kind = "local_llm" if is_local else "cloud_llm"
        res = CorrectionResult(
            text=final_text,
            model=actual_model,
            latency_ms=resp.latency_ms,
            input_tokens=in_tok,
            output_tokens=out_tok,
            thought_tokens=0,
            final_system_prompt=system_prompt,
            fallback_note="",
            provider="openai_compatible",
            raw_output=raw_output,
            ttft_ms=resp.ttft_ms,
            key_index=key_index,
            engine_kind=engine_kind,
        )
        metric = AttemptMetric(
            provider="openai_compatible",
            model=actual_model,
            key_index=key_index,
            http_status=200,
            ttft_ms=resp.ttft_ms,
            latency_ms=resp.latency_ms,
            outcome="success",
            streamed=resp.is_sse,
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
        model_name = (mode_cfg.model or "").strip()
        if not model_name:
            raise RuntimeError("Aucun modèle configuré pour le fournisseur OpenAI / Local.")

        effective_timeout = (
            float(timeout_s)
            if timeout_s is not None
            else (35.0 if mode_cfg.name == "reformulate" else 15.0)
        )

        # Chemin v0.5 par défaut : HTTP/2 + streaming SSE + TTFT strict
        if self._session is None:
            res, _metric = self.process_single_attempt(
                text,
                mode_cfg,
                system_prompt,
                timeout_s=effective_timeout,
                ttft_timeout_s=ttft_timeout_s,
            )
            return res

        # Compatibilité tests unitaires legacy : mock requests.Session injecté
        cleaned_input = text.strip()
        payload = {
            "model": model_name,
            "temperature": max(0.0, min(2.0, float(mode_cfg.temperature))),
            "max_tokens": max(64, int(mode_cfg.max_output_tokens)),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"<texte>\n{cleaned_input}\n</texte>"},
            ],
        }

        start = time.monotonic()
        resp = self._session.post(
            self._endpoint("/chat/completions"),
            headers=self._headers(),
            json=payload,
            timeout=max(10.0, effective_timeout),
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"{resp.status_code} {resp.text[:240]}")

        latency_ms = int((time.monotonic() - start) * 1000)
        data = resp.json()
        choices = data.get("choices") or []
        msg = (choices[0].get("message") if choices and isinstance(choices[0], dict) else {}) or {}
        raw_output = str(msg.get("content", ""))
        if not raw_output.strip():
            raise RuntimeError("Réponse vide renvoyée par le serveur OpenAI-compatible.")

        final_text = finalize_llm_output(text, raw_output)
        usage = data.get("usage") or {}
        return CorrectionResult(
            text=final_text,
            model=str(data.get("model") or model_name),
            latency_ms=latency_ms,
            input_tokens=int(usage.get("prompt_tokens", 0) or 0),
            output_tokens=int(usage.get("completion_tokens", 0) or 0),
            thought_tokens=0,
            final_system_prompt=system_prompt,
            fallback_note="",
            provider="openai_compatible",
            raw_output=raw_output,
        )

    def list_available_models(self) -> list[str]:
        url = self._endpoint("/models")
        if self._session is not None:
            resp = self._session.get(url, headers=self._headers(), timeout=15.0)
            if resp.status_code >= 400:
                raise RuntimeError(f"{resp.status_code} {resp.text[:240]}")
            body = resp.json()
        else:
            body = self._get_transport().request_json("GET", url, headers=self._headers(), timeout_s=15.0)
        discovered: list[str] = []
        seen: set[str] = set()
        for item in (body.get("data") or []):
            if isinstance(item, dict):
                mid = str(item.get("id", "")).strip()
                if mid and mid not in seen:
                    seen.add(mid)
                    discovered.append(mid)
        discovered.sort()
        return discovered

    def test_connection(self, model: str = "") -> tuple[bool, str]:
        try:
            models = self.list_available_models()
            count = len(models)
            if model and model in models:
                return (True, f"Connexion API réussie ({count} modèles, '{model}' disponible).")
            return (True, f"Connexion API réussie ({count} modèles détectés).")
        except Exception as exc:
            return (False, f"Échec de connexion API : {format_openai_compat_error(exc)}")
