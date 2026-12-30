"""Package moteurs LLM modulaires (Gemini, Claude, OpenAI-compatible) pour Tuxthographe v0.5."""

from __future__ import annotations

from tuxthographe.engines.claude import (
    ANTHROPIC_API_BASE,
    ANTHROPIC_VERSION,
    ClaudeAPIError,
    ClaudeEngine,
    build_claude_request_payload,
    format_claude_error,
)
from tuxthographe.engines.gemini import (
    GEMINI_REST_BASE,
    GeminiEngine,
    build_thinking_config,
    format_gemini_error,
)
from tuxthographe.engines.openai_compat import (
    DEFAULT_OPENAI_BASE_URL,
    OpenAICompatibleEngine,
    format_openai_compat_error,
)
from tuxthographe.engines.registry import (
    LLMEngineRegistry,
    create_ephemeral_engine,
    format_provider_error,
)

__all__ = [
    "ANTHROPIC_API_BASE",
    "ANTHROPIC_VERSION",
    "ClaudeAPIError",
    "ClaudeEngine",
    "DEFAULT_OPENAI_BASE_URL",
    "GEMINI_REST_BASE",
    "GeminiEngine",
    "LLMEngineRegistry",
    "OpenAICompatibleEngine",
    "build_claude_request_payload",
    "build_thinking_config",
    "create_ephemeral_engine",
    "format_claude_error",
    "format_gemini_error",
    "format_openai_compat_error",
    "format_provider_error",
]
