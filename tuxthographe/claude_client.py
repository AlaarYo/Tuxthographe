"""Façade rétrocompatible vers `tuxthographe.engines.claude`."""

from __future__ import annotations

from tuxthographe.engines.claude import (
    ANTHROPIC_API_BASE,
    ANTHROPIC_VERSION,
    ClaudeAPIError,
    ClaudeEngine,
    PRESET_CLAUDE_MODELS,
    build_claude_request_payload,
    format_claude_error,
)

__all__ = [
    "ANTHROPIC_API_BASE",
    "ANTHROPIC_VERSION",
    "ClaudeAPIError",
    "ClaudeEngine",
    "PRESET_CLAUDE_MODELS",
    "build_claude_request_payload",
    "format_claude_error",
]
