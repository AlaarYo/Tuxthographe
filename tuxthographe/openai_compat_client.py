"""Façade rétrocompatible vers `tuxthographe.engines.openai_compat`."""

from __future__ import annotations

from tuxthographe.engines.openai_compat import (
    DEFAULT_OPENAI_BASE_URL,
    OpenAICompatibleEngine,
    format_openai_compat_error,
)

__all__ = [
    "DEFAULT_OPENAI_BASE_URL",
    "OpenAICompatibleEngine",
    "format_openai_compat_error",
]
