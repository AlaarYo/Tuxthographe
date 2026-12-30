"""Façade rétrocompatible vers `tuxthographe.engines.registry`."""

from __future__ import annotations

from tuxthographe.engines.registry import (
    LLMEngineRegistry,
    create_ephemeral_engine,
    format_provider_error,
)

__all__ = [
    "LLMEngineRegistry",
    "create_ephemeral_engine",
    "format_provider_error",
]
