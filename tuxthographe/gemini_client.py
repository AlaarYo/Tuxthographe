"""Façade rétrocompatible vers `tuxthographe.engines.gemini`."""

from __future__ import annotations

from tuxthographe.engines.gemini import (
    GEMINI_REST_BASE,
    GeminiEngine,
    PRESET_MODELS,
    _cap_fallback_power,
    _compute_fallback_timeout,
    _compute_primary_timeout,
    _is_model_not_found_error,
    _is_quota_error,
    _is_thinking_config_error,
    _is_timeout_error,
    _is_transient_overload_error,
    _pick_fallback_model,
    _pick_fallback_models,
    _strip_outer_code_fence,
    _strip_wrapper_tags,
    build_thinking_config,
    format_gemini_error,
)
from tuxthographe.llm_common import (
    CorrectionResult,
    preserve_surrounding_whitespace,
    should_skip_text,
)

__all__ = [
    "CorrectionResult",
    "GEMINI_REST_BASE",
    "GeminiEngine",
    "PRESET_MODELS",
    "_strip_outer_code_fence",
    "_strip_wrapper_tags",
    "build_thinking_config",
    "format_gemini_error",
    "preserve_surrounding_whitespace",
    "should_skip_text",
]
