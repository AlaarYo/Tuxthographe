"""Utilitaires partagés entre moteurs LLM (protocole de base et parsing JSON SSE)."""

from __future__ import annotations

import json
from typing import Any, Optional, Protocol

from tuxthographe.core.routing import AttemptMetric
from tuxthographe.llm_common import CorrectionResult


class LLMEngineProtocol(Protocol):
    """Interface minimale d'un moteur LLM Tuxthographe."""

    provider_id: str

    def process_text(
        self,
        text: str,
        mode_cfg: Any,
        system_prompt: str,
        timeout_s: Optional[float] = None,
    ) -> CorrectionResult:
        ...

    def process_single_attempt(
        self,
        text: str,
        mode_cfg: Any,
        system_prompt: str,
        *,
        api_key: str = "",
        key_index: int = 0,
        timeout_s: float = 35.0,
        ttft_timeout_s: float = 4.5,
    ) -> tuple[CorrectionResult, AttemptMetric]:
        ...


def parse_sse_json(data: str) -> Optional[dict[str, Any]]:
    """Parse prudemment la charge JSON d'un événement SSE."""
    raw = (data or "").strip()
    if not raw or raw == "[DONE]":
        return None
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def compute_effective_ttft_timeout(mode_cfg: Any, base_ttft_s: float, total_timeout_s: float) -> float:
    """Calcule le délai TTFT effectif (un peu plus souple en reformulation avec réflexion)."""
    base = max(0.2, float(base_ttft_s))
    total = max(base, float(total_timeout_s))
    name = str(getattr(mode_cfg, "name", "fast") or "fast").lower()
    power = str(getattr(mode_cfg, "power_level", "minimal") or "minimal").lower()
    if name == "reformulate" and power in ("medium", "high", "xhigh"):
        return min(total, max(base, base * 1.6))
    return min(total, base)
