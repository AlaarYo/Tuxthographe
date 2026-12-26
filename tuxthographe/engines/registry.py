"""Registre multi-fournisseurs LLM v0.5 (Gemini, Claude, OpenAI-compatible)."""

from __future__ import annotations

from typing import Optional

from tuxthographe.config import AppConfig
from tuxthographe.core.error_catalog import TuxCatalogError, format_catalog_error
from tuxthographe.engines.claude import ClaudeEngine, format_claude_error
from tuxthographe.engines.gemini import GeminiEngine, format_gemini_error
from tuxthographe.engines.openai_compat import (
    DEFAULT_OPENAI_BASE_URL,
    OpenAICompatibleEngine,
    format_openai_compat_error,
)
from tuxthographe.llm_common import normalize_provider_id


def create_ephemeral_engine(
    provider: str,
    api_key: str = "",
    base_url: str = DEFAULT_OPENAI_BASE_URL,
):
    """Crée une instance isolée d'un moteur LLM sans muter les singletons actifs."""
    pid = normalize_provider_id(provider)
    if pid == "claude":
        return ClaudeEngine(api_key)
    if pid == "openai_compatible":
        return OpenAICompatibleEngine(
            api_key=api_key,
            base_url=base_url or DEFAULT_OPENAI_BASE_URL,
        )
    return GeminiEngine(api_key)


def format_provider_error(provider: str, exc: Exception) -> str:
    if isinstance(exc, TuxCatalogError):
        return format_catalog_error(exc, provider=provider, include_code=True)
    pid = normalize_provider_id(provider)
    if pid == "claude":
        return format_claude_error(exc)
    if pid == "openai_compatible":
        return format_openai_compat_error(exc)
    return format_gemini_error(exc)


class LLMEngineRegistry:
    """Instancie et réutilise un moteur persistant par fournisseur LLM."""

    def __init__(
        self,
        config: AppConfig,
        gemini_engine: Optional[GeminiEngine] = None,
        claude_engine: Optional[ClaudeEngine] = None,
        openai_engine: Optional[OpenAICompatibleEngine] = None,
    ) -> None:
        self.gemini: GeminiEngine = gemini_engine or GeminiEngine(config.get_effective_api_key("gemini"))
        self.claude: ClaudeEngine = claude_engine or ClaudeEngine(config.get_effective_api_key("claude"))
        self.openai_compatible: OpenAICompatibleEngine = openai_engine or OpenAICompatibleEngine(
            api_key=config.get_effective_api_key("openai_compatible"),
            base_url=config.openai_base_url,
        )

    def sync_from_config(self, config: AppConfig) -> None:
        self.gemini.set_api_key(config.get_effective_api_key("gemini"))
        self.claude.set_api_key(config.get_effective_api_key("claude"))
        self.openai_compatible.set_api_key(config.get_effective_api_key("openai_compatible"))
        self.openai_compatible.set_base_url(config.openai_base_url)

    def get_engine(
        self,
        provider: str,
        config: Optional[AppConfig] = None,
        api_key_override: Optional[str] = None,
        base_url_override: Optional[str] = None,
    ):
        pid = normalize_provider_id(provider)
        if config is not None:
            self.sync_from_config(config)

        active_key = config.get_effective_api_key(pid) if config is not None else None
        active_base = (config.openai_base_url or DEFAULT_OPENAI_BASE_URL).strip().rstrip("/") if config is not None else None

        key_differs = (
            api_key_override is not None
            and active_key is not None
            and api_key_override.strip() != active_key.strip()
        )
        base_differs = (
            pid == "openai_compatible"
            and base_url_override is not None
            and active_base is not None
            and (base_url_override.strip().rstrip("/") or DEFAULT_OPENAI_BASE_URL) != active_base
        )

        # Évite de muter le moteur singleton (ou d'invalider ses caches) lors d'un test/essai.
        if key_differs or base_differs:
            eff_key = api_key_override if api_key_override is not None else (active_key or "")
            eff_base = (
                base_url_override
                if base_url_override is not None
                else (active_base or DEFAULT_OPENAI_BASE_URL)
            )
            return create_ephemeral_engine(pid, api_key=eff_key, base_url=eff_base)

        if pid == "claude":
            engine = self.claude
        elif pid == "openai_compatible":
            engine = self.openai_compatible
            if base_url_override is not None and config is None:
                return create_ephemeral_engine(
                    pid,
                    api_key=api_key_override if api_key_override is not None else "",
                    base_url=base_url_override,
                )
        else:
            engine = self.gemini

        if api_key_override is not None and config is None:
            return create_ephemeral_engine(pid, api_key=api_key_override)
        return engine

    def format_error(self, provider: str, exc: Exception) -> str:
        return format_provider_error(provider, exc)
