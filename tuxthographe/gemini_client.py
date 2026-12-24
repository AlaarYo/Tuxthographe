"""Client Google Gemini persistant v0.3 : SDK google-genai prioritaire + fallback REST sans SDK."""

from __future__ import annotations

import threading
import time
from typing import Optional

import requests

from tuxthographe.config import ModeConfig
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


def format_gemini_error(exc: Exception) -> str:
    """Traduit les erreurs API/réseau courantes en messages français clairs."""
    raw = str(exc or "").strip()
    low = raw.lower()
    if "429" in low or "resource_exhausted" in low or "quota" in low:
        return "Quota Gemini atteint (429) — réessaie dans quelques secondes."
    if "503" in low or "504" in low or "unavailable" in low:
        return "Serveur Gemini surchargé (503/504) — réessaie ou change de modèle."
    if "401" in low or "403" in low or "api_key_invalid" in low or "api key not valid" in low or "unauthenticated" in low:
        return "Clé API Gemini invalide ou refusée — vérifie-la dans Général & API."
    if "404" in low or "not found" in low:
        return "Modèle Gemini introuvable (404) — recharge la liste des modèles."
    if "timeout" in low or "timed out" in low or "deadline" in low:
        return "Délai dépassé — vérifie ta connexion ou augmente le timeout."
    if any(tok in low for tok in ("getaddrinfo", "connection error", "network", "unreachable", "dns", "ssl")):
        return "Connexion internet impossible — vérifie ton réseau."
    first_line = raw.splitlines()[0][:120] if raw else "Erreur inconnue"
    return first_line


def _is_transient_overload_error(exc: Exception) -> bool:
    """Détecte une surcharge serveur / timeout temporaire justifiant une bascule de modèle."""
    low = str(exc or "").lower()
    return any(tok in low for tok in ("503", "504", "unavailable", "deadline", "timed out", "timeout"))


def _pick_fallback_model(primary_model: str, mode_name: str) -> str:
    """Choisit un modèle de secours rapide et fiable en cas de surcharge."""
    primary = (primary_model or "").strip().lower()
    if mode_name == "reformulate":
        if primary != "gemini-4-helium":
            return "gemini-4-helium"
        return "gemini-helium"
    if primary != "gemini-3.5-flash-lite":
        return "gemini-3.5-flash-lite"
    return "gemini-3.1-flash-lite"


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
            "xhigh": types.ThinkingLevel.XHIGH,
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


class GeminiEngine:
    """Wrapper persistant autour de google.genai.Client (avec fallback REST si SDK absent)."""

    provider_id = "gemini"

    def __init__(self, api_key: str = "") -> None:
        self._lock = threading.Lock()
        self._api_key = (api_key or "").strip()
        self._client = None
        self._session: Optional[requests.Session] = None

    def set_api_key(self, api_key: str) -> None:
        clean = (api_key or "").strip()
        with self._lock:
            if clean != self._api_key:
                self._api_key = clean
                self._client = None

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
        # Gemini API rejette tout deadline manuel < 10s (400 INVALID_ARGUMENT).
        timeout_ms = max(10_000, int(timeout_s * 1000))
        kwargs: dict[str, object] = {
            "system_instruction": system_prompt,
            "temperature": max(0.0, min(2.0, float(mode_cfg.temperature))),
            "max_output_tokens": max(64, int(mode_cfg.max_output_tokens)),
            "http_options": types.HttpOptions(timeout=timeout_ms),
        }
        if thinking_cfg is not None:
            kwargs["thinking_config"] = thinking_cfg
        return types.GenerateContentConfig(**kwargs)

    def _process_text_rest(
        self,
        text: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        timeout_s: float,
    ) -> CorrectionResult:
        """Fallback REST pur (ex. NixOS sans google-genai installé)."""
        with self._lock:
            api_key = self._api_key
        if not api_key:
            raise RuntimeError("Clé API Gemini manquante. Ajoute-la dans l'onglet Général & API.")

        model_name = (mode_cfg.model or "").strip()
        cleaned_input = text.strip()
        wrapped_contents = f"<texte>\n{cleaned_input}\n</texte>"
        effective_timeout = max(10.0, float(timeout_s))
        url = f"{GEMINI_REST_BASE}/models/{model_name}:generateContent"

        def _make_payload(include_thinking: bool) -> dict[str, object]:
            gen_cfg: dict[str, object] = {
                "temperature": max(0.0, min(2.0, float(mode_cfg.temperature))),
                "maxOutputTokens": max(64, int(mode_cfg.max_output_tokens)),
            }
            if include_thinking:
                tcfg = _build_rest_thinking_config(model_name, mode_cfg.power_level)
                if tcfg is not None:
                    gen_cfg["thinkingConfig"] = tcfg
            return {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": wrapped_contents}]}],
                "generationConfig": gen_cfg,
            }

        session = self._get_session()
        start = time.monotonic()
        fallback_note = ""
        resp = session.post(
            url,
            headers={"x-goog-api-key": api_key, "content-type": "application/json"},
            json=_make_payload(True),
            timeout=effective_timeout,
        )
        if resp.status_code == 400 and "thinking" in resp.text.lower():
            fallback_note = "Paramètre de réflexion ignoré (non supporté par ce modèle)."
            resp = session.post(
                url,
                headers={"x-goog-api-key": api_key, "content-type": "application/json"},
                json=_make_payload(False),
                timeout=effective_timeout,
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"{resp.status_code} {resp.text[:240]}")

        latency_ms = int((time.monotonic() - start) * 1000)
        data = resp.json()
        candidates = data.get("candidates") or []
        parts = (((candidates[0] if candidates else {}) or {}).get("content") or {}).get("parts") or []
        raw_output = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
        if not raw_output.strip():
            raise RuntimeError("Réponse vide renvoyée par Gemini.")

        final_text = finalize_llm_output(text, raw_output)
        usage = data.get("usageMetadata") or {}
        return CorrectionResult(
            text=final_text,
            model=model_name,
            latency_ms=latency_ms,
            input_tokens=int(usage.get("promptTokenCount", 0) or 0),
            output_tokens=int(usage.get("candidatesTokenCount", 0) or 0),
            thought_tokens=int(usage.get("thoughtsTokenCount", 0) or 0),
            final_system_prompt=system_prompt,
            fallback_note=fallback_note,
            provider="gemini",
            raw_output=raw_output,
        )

    def process_text(
        self,
        text: str,
        mode_cfg: ModeConfig,
        system_prompt: str,
        timeout_s: Optional[float] = None,
    ) -> CorrectionResult:
        """Envoie le texte encapsulé dans <texte>...</texte> à Gemini et retourne résultat + métriques."""
        model_name = (mode_cfg.model or "").strip()
        if not model_name:
            raise RuntimeError("Aucun modèle Gemini configuré pour ce mode.")

        effective_timeout = (
            float(timeout_s)
            if timeout_s is not None
            else (35.0 if mode_cfg.name == "reformulate" else 12.0)
        )

        # Permet les tests unitaires avec un mock injecté dans self._client même sans SDK
        if not _HAS_GENAI_SDK and self._client is None:
            return self._process_text_rest(text, mode_cfg, system_prompt, effective_timeout)

        client = self._get_client() if self._client is None else self._client
        fallback_model = _pick_fallback_model(model_name, mode_cfg.name)
        is_deep_reformulate = (
            mode_cfg.name == "reformulate"
            and (mode_cfg.power_level or "").lower() in ("medium", "high", "xhigh")
        )
        primary_cap = 25.0 if is_deep_reformulate else 12.0
        primary_timeout = min(effective_timeout, primary_cap) if fallback_model else effective_timeout
        used_model = model_name

        start = time.monotonic()
        fallback_note = ""
        cleaned_input = text.strip()
        wrapped_contents = f"<texte>\n{cleaned_input}\n</texte>"

        gen_cfg = self._build_config(
            mode_cfg,
            system_prompt,
            include_thinking=True,
            timeout_s=primary_timeout,
        )
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=wrapped_contents,
                config=gen_cfg,
            )
        except Exception as exc:
            if gen_cfg.thinking_config is not None and _is_thinking_config_error(exc):
                fallback_note = "Paramètre de réflexion ignoré (non supporté par ce modèle)."
                gen_cfg_fallback = self._build_config(
                    mode_cfg,
                    system_prompt,
                    include_thinking=False,
                    timeout_s=primary_timeout,
                )
                response = client.models.generate_content(
                    model=model_name,
                    contents=wrapped_contents,
                    config=gen_cfg_fallback,
                )
            elif fallback_model and _is_transient_overload_error(exc):
                fb_power = (
                    "high"
                    if (mode_cfg.name == "reformulate" and "helium" in fallback_model.lower())
                    else mode_cfg.power_level
                )
                fb_mode_cfg = ModeConfig(
                    name=mode_cfg.name,
                    label=mode_cfg.label,
                    hotkey=mode_cfg.hotkey,
                    model=fallback_model,
                    power_level=fb_power,
                    temperature=mode_cfg.temperature,
                    system_prompt=mode_cfg.system_prompt,
                    max_output_tokens=mode_cfg.max_output_tokens,
                )
                fb_gen_cfg = self._build_config(
                    fb_mode_cfg,
                    system_prompt,
                    include_thinking=True,
                    timeout_s=effective_timeout,
                )
                response = client.models.generate_content(
                    model=fallback_model,
                    contents=wrapped_contents,
                    config=fb_gen_cfg,
                )
                used_model = fallback_model
                fallback_note = f"Bascule auto vers {fallback_model} (surcharge {model_name})"
            else:
                raise

        latency_ms = int((time.monotonic() - start) * 1000)

        raw_output = getattr(response, "text", None)
        if not isinstance(raw_output, str) or not raw_output.strip():
            raise RuntimeError("Réponse vide renvoyée par Gemini.")

        final_text = finalize_llm_output(text, raw_output)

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
        if not api_key:
            raise RuntimeError("Clé API Gemini manquante. Ajoute-la dans l'onglet Général & API.")
        resp = self._get_session().get(
            f"{GEMINI_REST_BASE}/models?pageSize=200",
            headers={"x-goog-api-key": api_key},
            timeout=15.0,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"{resp.status_code} {resp.text[:240]}")
        discovered: list[str] = []
        seen: set[str] = set()
        for model in (resp.json().get("models") or []):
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
        if not _HAS_GENAI_SDK and self._client is None:
            return self._list_models_rest()

        client = self._get_client() if self._client is None else self._client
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
    "GeminiEngine",
    "PRESET_MODELS",
    "_strip_outer_code_fence",
    "_strip_wrapper_tags",
    "build_thinking_config",
    "format_gemini_error",
    "preserve_surrounding_whitespace",
    "should_skip_text",
]
