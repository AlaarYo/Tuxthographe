"""Client générique OpenAI-compatible (OpenAI, Mistral, Groq, OpenRouter, Ollama local…)."""

from __future__ import annotations

import threading
import time
from typing import Optional

import requests

from tuxthographe.config import ModeConfig
from tuxthographe.llm_common import CorrectionResult, finalize_llm_output

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"


def format_openai_compat_error(exc: Exception) -> str:
    raw = str(exc or "").strip()
    low = raw.lower()
    if "429" in low or "rate limit" in low or "quota" in low:
        return "Limite de requêtes / quota atteint (429)."
    if "401" in low or "403" in low or "invalid api key" in low or "unauthorized" in low:
        return "Clé API invalide ou refusée — vérifie-la dans Général & API."
    if "404" in low or "not found" in low:
        return "Endpoint ou modèle introuvable (404) — vérifie l'URL de base et le modèle."
    if "timeout" in low or "timed out" in low:
        return "Délai dépassé — vérifie la connexion ou le serveur local."
    if any(tok in low for tok in ("connection refused", "connectionerror", "getaddrinfo", "unreachable")):
        return "Impossible de joindre le serveur API — vérifie l'URL et le réseau."
    return raw.splitlines()[0][:140] if raw else "Erreur inconnue"


class OpenAICompatibleEngine:
    """Wrapper persistant compatible `/chat/completions` et `/models`."""

    provider_id = "openai_compatible"

    def __init__(self, api_key: str = "", base_url: str = DEFAULT_OPENAI_BASE_URL) -> None:
        self._lock = threading.Lock()
        self._api_key = (api_key or "").strip()
        self._base_url = (base_url or DEFAULT_OPENAI_BASE_URL).strip().rstrip("/")
        self._session: Optional[requests.Session] = None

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

    def _headers(self) -> dict[str, str]:
        with self._lock:
            key = self._api_key
        headers = {"content-type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    def _endpoint(self, suffix: str) -> str:
        with self._lock:
            base = self._base_url
        return f"{base}{suffix}"

    def process_text(
        self,
        text: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        timeout_s: Optional[float] = None,
    ) -> CorrectionResult:
        model_name = (mode_cfg.model or "").strip()
        if not model_name:
            raise RuntimeError("Aucun modèle configuré pour le fournisseur OpenAI / Local.")

        effective_timeout = (
            float(timeout_s)
            if timeout_s is not None
            else (35.0 if mode_cfg.name == "reformulate" else 15.0)
        )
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
        resp = self._get_session().post(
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
        resp = self._get_session().get(
            self._endpoint("/models"),
            headers=self._headers(),
            timeout=15.0,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"{resp.status_code} {resp.text[:240]}")
        body = resp.json()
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
