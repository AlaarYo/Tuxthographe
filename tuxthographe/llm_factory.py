"""Registre multi-fournisseurs LLM (Gemini, Claude, OpenAI-compatible)."""

from __future__ import annotations

from typing import Optional

from tuxthographe.claude_client import ClaudeEngine, format_claude_error
from tuxthographe.config import AppConfig
from tuxthographe.gemini_client import GeminiEngine, format_gemini_error
from tuxthographe.llm_common import normalize_provider_id
from tuxthographe.openai_compat_client import (
    OpenAICompatibleEngine,
    format_openai_compat_error,
)


def format_provider_error(provider: str, exc: Exception) -> str:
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

        if pid == "claude":
            engine = self.claude
        elif pid == "openai_compatible":
            engine = self.openai_compatible
            if base_url_override is not None:
                engine.set_base_url(base_url_override)
        else:
            engine = self.gemini

        if api_key_override is not None:
            engine.set_api_key(api_key_override)
        return engine

    def format_error(self, provider: str, exc: Exception) -> str:
        return format_provider_error(provider, exc)
