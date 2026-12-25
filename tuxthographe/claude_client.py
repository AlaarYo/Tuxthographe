"""Client Anthropic Claude via HTTP (API Messages moderne + Adaptive Thinking)."""

from __future__ import annotations

import threading
import time
from typing import Optional

import requests

from tuxthographe.config import ModeConfig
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

    def __init__(self, message: str, status_code: int = 0) -> None:
        super().__init__(message)
        self.status_code = status_code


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
    if "timeout" in low or "timed out" in low:
        return "Délai dépassé — vérifie ta connexion ou augmente le timeout."
    if any(tok in low for tok in ("getaddrinfo", "connection error", "connectionerror", "network", "unreachable", "dns", "ssl")):
        return "Connexion internet impossible — vérifie ton réseau."
    first_line = raw.splitlines()[0][:140] if raw else "Erreur inconnue"
    return first_line


def _is_transient_overload_error(exc: Exception) -> bool:
    status = getattr(exc, "status_code", 0)
    if status in (503, 504, 529):
        return True
    low = str(exc or "").lower()
    return any(tok in low for tok in ("529", "503", "504", "overloaded", "timed out", "timeout"))


def _is_thinking_param_error(exc: Exception) -> bool:
    status = getattr(exc, "status_code", 0)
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


class ClaudeEngine:
    """Wrapper persistant autour de l'API Messages Anthropic (keep-alive HTTP)."""

    provider_id = "claude"

    def __init__(self, api_key: str = "") -> None:
        self._lock = threading.Lock()
        self._api_key = (api_key or "").strip()
        self._session: Optional[requests.Session] = None
        self._no_thinking_models: set[str] = set()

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

    def _headers(self) -> dict[str, str]:
        with self._lock:
            key = self._api_key
        if not key:
            raise RuntimeError("Clé API Anthropic manquante. Ajoute-la dans l'onglet Général & API.")
        return {
            "x-api-key": key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

    def _post_messages(self, payload: dict[str, object], timeout_s: float) -> dict:
        session = self._get_session()
        resp = session.post(
            f"{ANTHROPIC_API_BASE}/messages",
            headers=self._headers(),
            json=payload,
            timeout=max(10.0, float(timeout_s)),
        )
        if resp.status_code >= 400:
            raise ClaudeAPIError(_extract_error_detail(resp), status_code=resp.status_code)
        return resp.json()

    def process_text(
        self,
        text: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        timeout_s: Optional[float] = None,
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
                fb_mode_cfg = ModeConfig(
                    name=mode_cfg.name,
                    label=mode_cfg.label,
                    hotkey=mode_cfg.hotkey,
                    model=fallback_model,
                    power_level=mode_cfg.power_level,
                    temperature=mode_cfg.temperature,
                    system_prompt=mode_cfg.system_prompt,
                    max_output_tokens=mode_cfg.max_output_tokens,
                    provider="claude",
                )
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
        resp = self._get_session().get(
            f"{ANTHROPIC_API_BASE}/models?limit=100",
            headers=self._headers(),
            timeout=15.0,
        )
        if resp.status_code >= 400:
            raise ClaudeAPIError(_extract_error_detail(resp), status_code=resp.status_code)
        body = resp.json()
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
