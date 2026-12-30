"""Routeur hybride v0.5 : Liste noire > Politique > Réseau > Batterie > Cascade Clés/Modèles/Fournisseurs."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, Callable, Optional

from tuxthographe.core.error_catalog import (
    TuxCatalogError,
    classify_exception,
)
from tuxthographe.core.http_transport import HTTPTransportError, TTFTTimeoutError, TransportNetworkError
from tuxthographe.core.key_pool import KeyPoolManager, classify_quota_kind
from tuxthographe.core.privacy import (
    PrivacyCheckResult,
    evaluate_privacy_blacklist,
    is_local_openai_url,
)
from tuxthographe.core.surgical_patch import (
    SURGICAL_PATCH_MIN_CHARS_DEFAULT,
    apply_surgical_patches,
    build_surgical_patch_prompt,
    parse_surgical_patches,
)
from tuxthographe.llm_common import CorrectionResult, normalize_provider_id, preserve_surrounding_whitespace

ROUTING_POLICIES: tuple[str, ...] = ("auto", "private_strict", "local_first", "cloud_first")
FAST_CHUNK_THRESHOLD_CHARS = 6000

_PARAGRAPH_SPLIT_RE = re.compile(r"(\r?\n[ \t]*\r?\n+)")
_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?…])\s+")


@dataclass
class AttemptMetric:
    """Métrique unitaire d'une tentative d'appel moteur/clé/modèle."""

    provider: str = ""
    model: str = ""
    key_index: int = 0
    http_status: int = 0
    ttft_ms: int = 0
    latency_ms: int = 0
    outcome: str = ""  # "success" | "error" | "skipped"
    error_code: str = ""
    error_detail: str = ""
    streamed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _split_long_paragraph(paragraph: str, max_chars: int) -> list[tuple[str, str]]:
    """Découpe un très long paragraphe sur fins de phrases / retours ligne / espaces sans couper un mot."""
    if len(paragraph) <= max_chars:
        return [(paragraph, "")]

    parts: list[tuple[str, str]] = []
    remaining = paragraph
    while len(remaining) > max_chars:
        window = remaining[:max_chars]
        split_at = -1
        # 1. Fin de phrase
        for m in _SENTENCE_BOUNDARY_RE.finditer(window):
            if m.end() > max_chars // 3:
                split_at = m.end()
        # 2. Saut de ligne simple
        if split_at == -1:
            nl = window.rfind("\n")
            if nl > max_chars // 3:
                split_at = nl + 1
        # 3. Espace
        if split_at == -1:
            sp = window.rfind(" ")
            if sp > max_chars // 3:
                split_at = sp + 1
        # 4. Coupe dure (mot unique > max_chars)
        if split_at == -1:
            split_at = max_chars

        piece = remaining[:split_at]
        # Sépare le séparateur final de whitespace s'il existe
        stripped_end = piece.rstrip(" \t\r\n")
        sep = piece[len(stripped_end) :]
        if stripped_end:
            parts.append((stripped_end, sep))
        else:
            parts.append((piece, ""))
        remaining = remaining[split_at:]

    if remaining:
        parts.append((remaining, ""))
    return parts


def split_text_into_paragraph_chunks(text: str, max_chars: int = FAST_CHUNK_THRESHOLD_CHARS) -> list[tuple[str, str]]:
    """Découpe un texte long par paragraphes entiers en préservant exactement les séparateurs.

    Garantit `"".join(chunk + sep for chunk, sep in result) == text`.
    """
    if not text:
        return []
    limit = max(100, int(max_chars))
    if len(text) <= limit:
        return [(text, "")]

    tokens = _PARAGRAPH_SPLIT_RE.split(text)
    segments: list[tuple[str, str]] = []
    i = 0
    while i < len(tokens):
        body = tokens[i]
        sep = tokens[i + 1] if i + 1 < len(tokens) else ""
        i += 2
        if not body and not sep:
            continue
        if len(body) > limit:
            sub_chunks = _split_long_paragraph(body, limit)
            last_text, last_sep = sub_chunks[-1]
            sub_chunks[-1] = (last_text, last_sep + sep)
            segments.extend(sub_chunks)
        else:
            segments.append((body, sep))

    # Fusionne les paragraphes adjacents tant qu'ils restent sous `limit`
    merged: list[tuple[str, str]] = []
    cur_text = ""
    cur_sep = ""
    for body, sep in segments:
        if not cur_text and not cur_sep:
            cur_text = body
            cur_sep = sep
            continue
        candidate_len = len(cur_text) + len(cur_sep) + len(body)
        if candidate_len <= limit:
            cur_text = cur_text + cur_sep + body
            cur_sep = sep
        else:
            merged.append((cur_text, cur_sep))
            cur_text = body
            cur_sep = sep
    if cur_text or cur_sep:
        merged.append((cur_text, cur_sep))
    return merged


def _build_mode_for_provider(mode_cfg, provider_id: str, config):
    """Adapte le modèle au fournisseur cible lors d'une bascule inter-fournisseurs."""
    from tuxthographe.config import ModeConfig
    from tuxthographe.llm_common import default_models_for_provider, model_looks_like_provider

    pid = normalize_provider_id(provider_id)
    fast_def, ref_def = default_models_for_provider(pid)
    default_model = ref_def if mode_cfg.name == "reformulate" else fast_def
    guessed = model_looks_like_provider(mode_cfg.model)
    target_model = mode_cfg.model
    if not target_model.strip() or (guessed and guessed != pid):
        target_model = default_model
    elif pid != normalize_provider_id(config.get_mode_provider(mode_cfg.name)) and guessed != pid:
        target_model = default_model
    return ModeConfig(
        name=mode_cfg.name,
        label=mode_cfg.label,
        hotkey=mode_cfg.hotkey,
        model=target_model,
        power_level=mode_cfg.power_level,
        temperature=mode_cfg.temperature,
        system_prompt=mode_cfg.system_prompt,
        max_output_tokens=mode_cfg.max_output_tokens,
        provider=pid,
    )


def _is_retryable_cross_provider(exc: Exception, status_code: int) -> bool:
    if status_code in (401, 402, 403, 404, 429, 500, 502, 503, 504, 529):
        return True
    if isinstance(exc, (TTFTTimeoutError, TimeoutError, HTTPTransportError, TransportNetworkError)):
        return True
    low = str(exc or "").lower()
    return bool(re.search(r"\b(?:429|503|504|529|401|403|402)\b", low)) or any(
        tok in low
        for tok in (
            "quota",
            "resource_exhausted",
            "overloaded",
            "unavailable",
            "rate_limit",
            "timeout",
            "timed out",
            "credit balance",
            "insufficient_quota",
        )
    )


def _is_auth_or_quota_error(exc: Exception, status_code: int) -> bool:
    if status_code in (401, 402, 403, 429):
        return True
    low = str(exc or "").lower()
    return bool(re.search(r"\b(?:429|401|403|402)\b", low)) or any(
        tok in low
        for tok in (
            "resource_exhausted",
            "quota",
            "rate_limit",
            "rate limit",
            "insufficient_quota",
            "credit balance",
            "api_key_invalid",
            "authentication_error",
        )
    )


def _is_model_switch_error(exc: Exception, status_code: int) -> bool:
    if status_code in (404, 500, 502, 503, 504, 529):
        return True
    if isinstance(exc, (TTFTTimeoutError, TimeoutError)):
        return True
    low = str(exc or "").lower()
    return bool(re.search(r"\b(?:404|503|504|529|500)\b", low)) or any(
        tok in low
        for tok in (
            "not found",
            "unavailable",
            "overloaded",
            "deadline",
            "timeout",
            "timed out",
            "ttft",
        )
    )


def _is_engine_available(engine: Any) -> bool:
    fn = getattr(engine, "is_available", None)
    if callable(fn):
        try:
            return bool(fn())
        except Exception:
            return False
    return True


def _is_classic_no_ai_engine(name: str, engine: Any) -> bool:
    return (
        str(getattr(engine, "engine_kind", "") or "").strip().lower() == "classic_no_ai"
        or name.strip().lower() == "grammalecte"
    )


def should_use_surgical_patch(
    text: str,
    mode_cfg,
    config,
    *,
    direct_mock: bool = False,
) -> bool:
    """Indique si la Voie A (patch JSON minimal) doit être tentée pour cette requête."""
    if direct_mock:
        return False
    if getattr(mode_cfg, "name", "") != "fast":
        return False
    if not bool(getattr(config, "surgical_patch_enabled", True)):
        return False
    min_chars = int(getattr(config, "surgical_patch_min_chars", SURGICAL_PATCH_MIN_CHARS_DEFAULT) or SURGICAL_PATCH_MIN_CHARS_DEFAULT)
    text_len = len((text or "").strip())
    return min_chars <= text_len <= FAST_CHUNK_THRESHOLD_CHARS


class HybridRouter:
    """Orchestre le routage multi-clés, multi-modèles, multi-fournisseurs et hors-ligne strict."""

    def __init__(
        self,
        registry,
        key_pool: Optional[KeyPoolManager] = None,
        *,
        local_engines: Optional[dict[str, Any]] = None,
        network_probe: Optional[Callable[[], bool]] = None,
        battery_probe: Optional[Callable[[], dict[str, Any]]] = None,
    ) -> None:
        self.registry = registry
        self.key_pool = key_pool or KeyPoolManager()
        self.local_engines: dict[str, Any] = dict(local_engines or {})
        self.network_probe = network_probe
        self.battery_probe = battery_probe

    def check_privacy(
        self,
        config,
        *,
        exe_name: str = "",
        window_title: str = "",
        url: str = "",
        wm_class: str = "",
    ) -> PrivacyCheckResult:
        return evaluate_privacy_blacklist(
            exe_name=exe_name,
            window_title=window_title,
            url=url,
            wm_class=wm_class,
            blacklist_apps=getattr(config, "privacy_blacklist_apps", None),
            blacklist_keywords=getattr(config, "privacy_blacklist_keywords", None),
            enabled=bool(getattr(config, "privacy_blacklist_enabled", True)),
        )

    def _available_local_engines(self) -> list[tuple[str, Any]]:
        return [
            (name, eng)
            for name, eng in self.local_engines.items()
            if _is_engine_available(eng)
        ]

    def has_local_engine(self, config=None) -> bool:
        if self._available_local_engines():
            return True
        if config is not None and is_local_openai_url(getattr(config, "openai_base_url", "")):
            return True
        return False

    def _is_network_online(self) -> bool:
        if callable(self.network_probe):
            try:
                return bool(self.network_probe())
            except Exception:
                return True
        return True

    def _is_battery_saving(self, config=None) -> bool:
        if config is not None and not bool(getattr(config, "battery_saver_enabled", True)):
            return False
        os_only = bool(getattr(config, "battery_saver_os_only", True)) if config is not None else True
        threshold = int(getattr(config, "battery_saver_threshold_pct", 20) if config is not None else 20)
        if callable(self.battery_probe):
            try:
                info = self.battery_probe() or {}
                if bool(info.get("power_saver")):
                    return True
                if os_only:
                    return False
                pct = info.get("percent")
                plugged = info.get("plugged")
                if pct is not None and plugged is False and int(pct) <= threshold:
                    return True
            except Exception:
                return False
        return False

    def _provider_has_credentials(self, provider_id: str, config) -> bool:
        pid = normalize_provider_id(provider_id)
        if self._get_keys_for_provider(pid, config):
            return True
        if pid == "openai_compatible":
            return is_local_openai_url(getattr(config, "openai_base_url", ""))
        return False

    def _get_keys_for_provider(self, provider_id: str, config) -> list[str]:
        pid = normalize_provider_id(provider_id)
        getter = getattr(config, "get_effective_api_keys", None)
        if callable(getter):
            return [k for k in getter(pid) if str(k).strip()]
        single = config.get_effective_api_key(pid)
        return [single] if single else []

    def has_any_available_provider(self, mode_name: str, config) -> bool:
        if self.has_local_engine(config):
            return True
        primary = config.get_mode_provider(mode_name)
        if self._provider_has_credentials(primary, config):
            return True
        if bool(getattr(config, "auto_provider_fallback", True)):
            for pid in getattr(config, "provider_fallback_order", ()):
                if self._provider_has_credentials(pid, config):
                    return True
        return False

    def _build_candidate_providers(self, primary_provider: str, config, cloud_allowed: bool) -> list[str]:
        primary = normalize_provider_id(primary_provider)
        if not cloud_allowed:
            if is_local_openai_url(getattr(config, "openai_base_url", "")):
                return ["openai_compatible"]
            return []

        candidates: list[str] = []
        if self._provider_has_credentials(primary, config):
            candidates.append(primary)
        if bool(getattr(config, "auto_provider_fallback", True)):
            order = list(getattr(config, "provider_fallback_order", ("gemini", "claude", "openai_compatible")))
            for pid_raw in order:
                pid = normalize_provider_id(pid_raw)
                if pid in candidates:
                    continue
                # N'ajoute pas openai_compatible en secours implicite s'il n'a ni clé ni URL locale
                if pid == "openai_compatible":
                    has_key = bool(self._get_keys_for_provider(pid, config))
                    has_local = is_local_openai_url(getattr(config, "openai_base_url", ""))
                    if not (has_key or has_local):
                        continue
                if self._provider_has_credentials(pid, config):
                    candidates.append(pid)
        return candidates

    def _try_local_engines(
        self,
        text: str,
        mode_cfg,
        system_prompt: str,
        timeout_s: float,
        attempts: list[AttemptMetric],
        decision_prefix: str,
        *,
        classic_only: bool = False,
        prefer_classic_first: bool = False,
        fallback_note_prefix: str = "",
        natural_style_cleanup: bool = True,
    ) -> Optional[CorrectionResult]:
        available = self._available_local_engines()
        if not available:
            return None
        classic = [(n, e) for n, e in available if _is_classic_no_ai_engine(n, e)]
        heavy = [(n, e) for n, e in available if not _is_classic_no_ai_engine(n, e)]
        if classic_only:
            ordered = classic
        elif prefer_classic_first:
            ordered = classic + heavy
        else:
            ordered = heavy + classic

        for local_name, local_engine in ordered:
            try:
                try:
                    res = local_engine.process_text(
                        text,
                        mode_cfg,
                        system_prompt,
                        timeout_s=timeout_s,
                        natural_style_cleanup=natural_style_cleanup,
                    )
                except TypeError:
                    res = local_engine.process_text(text, mode_cfg, system_prompt, timeout_s=timeout_s)
                if not getattr(res, "engine_kind", ""):
                    res.engine_kind = "classic_no_ai" if _is_classic_no_ai_engine(local_name, local_engine) else "local_llm"
                if fallback_note_prefix:
                    res.fallback_note = (
                        f"{fallback_note_prefix} — {res.fallback_note}"
                        if res.fallback_note
                        else fallback_note_prefix
                    )
                metric = AttemptMetric(
                    provider=local_name,
                    model=res.model,
                    key_index=0,
                    http_status=200,
                    ttft_ms=int(getattr(res, "ttft_ms", 0) or res.latency_ms),
                    latency_ms=int(res.latency_ms or 0),
                    outcome="success",
                    streamed=False,
                )
                attempts.append(metric)
                res.attempts = [a.to_dict() for a in attempts]
                res.routing_decision = f"{decision_prefix} -> local:{local_name}"
                return res
            except Exception as exc:
                desc = classify_exception(exc, provider=local_name)
                attempts.append(
                    AttemptMetric(
                        provider=local_name,
                        model=mode_cfg.model,
                        key_index=0,
                        http_status=int(getattr(exc, "status_code", 0) or 0),
                        outcome="error",
                        error_code=desc.code,
                        error_detail=str(exc)[:200],
                    )
                )
        return None

    def _run_chunked_fast_fallback(
        self,
        provider_id: str,
        engine,
        text: str,
        mode_cfg,
        system_prompt: str,
        api_key: str,
        key_index: int,
        timeout_s: float,
        ttft_timeout_s: float,
        attempts: list[AttemptMetric],
        natural_style_cleanup: bool = True,
    ) -> CorrectionResult:
        chunks = split_text_into_paragraph_chunks(text, FAST_CHUNK_THRESHOLD_CHARS)
        out_parts: list[str] = []
        total_in = 0
        total_out = 0
        total_thought = 0
        total_lat = 0
        first_ttft = 0
        used_model = mode_cfg.model
        for idx, (chunk_body, sep) in enumerate(chunks):
            if not chunk_body.strip():
                out_parts.append(chunk_body + sep)
                continue
            try:
                chunk_res, chunk_metric = engine.process_single_attempt(
                    chunk_body,
                    mode_cfg,
                    system_prompt,
                    api_key=api_key,
                    key_index=key_index,
                    timeout_s=timeout_s,
                    ttft_timeout_s=ttft_timeout_s,
                    natural_style_cleanup=natural_style_cleanup,
                )
            except TypeError:
                chunk_res, chunk_metric = engine.process_single_attempt(
                    chunk_body,
                    mode_cfg,
                    system_prompt,
                    api_key=api_key,
                    key_index=key_index,
                    timeout_s=timeout_s,
                    ttft_timeout_s=ttft_timeout_s,
                )
            attempts.append(chunk_metric)
            if idx == 0:
                first_ttft = chunk_metric.ttft_ms
            total_in += chunk_res.input_tokens
            total_out += chunk_res.output_tokens
            total_thought += chunk_res.thought_tokens
            total_lat += chunk_res.latency_ms
            used_model = chunk_res.model or used_model
            out_parts.append(chunk_res.text + sep)

        combined = preserve_surrounding_whitespace(text, "".join(out_parts))
        return CorrectionResult(
            text=combined,
            model=used_model,
            latency_ms=total_lat,
            input_tokens=total_in,
            output_tokens=total_out,
            thought_tokens=total_thought,
            final_system_prompt=system_prompt,
            fallback_note=f"Découpé en {len(chunks)} paragraphes (texte très long)",
            provider=provider_id,
            raw_output=combined,
            ttft_ms=first_ttft,
            key_index=key_index,
        )

    def _run_provider_cascade(
        self,
        provider_id: str,
        engine,
        text: str,
        mode_cfg,
        system_prompt: str,
        keys: list[str],
        *,
        timeout_s: float,
        ttft_timeout_s: float,
        attempts: list[AttemptMetric],
        direct_mock: bool = False,
        natural_style_cleanup: bool = True,
    ) -> tuple[Optional[CorrectionResult], Optional[Exception]]:
        # Compatibilité stricte avec un moteur mocké (ex. MagicMock(spec=GeminiEngine) en tests)
        if direct_mock or not hasattr(engine, "process_single_attempt"):
            try:
                try:
                    res = engine.process_text(text, mode_cfg, system_prompt, timeout_s=timeout_s)
                except TypeError:
                    res = engine.process_text(text, mode_cfg, system_prompt)
                attempts.append(
                    AttemptMetric(
                        provider=getattr(res, "provider", "") or provider_id,
                        model=res.model,
                        key_index=0,
                        http_status=200,
                        ttft_ms=int(getattr(res, "ttft_ms", 0) or res.latency_ms),
                        latency_ms=int(res.latency_ms or 0),
                        outcome="success",
                    )
                )
                return (res, None)
            except Exception as exc:
                desc = classify_exception(exc, provider=provider_id)
                attempts.append(
                    AttemptMetric(
                        provider=provider_id,
                        model=mode_cfg.model,
                        key_index=0,
                        http_status=int(getattr(exc, "status_code", 0) or 0),
                        outcome="error",
                        error_code=desc.code,
                        error_detail=str(exc)[:200],
                    )
                )
                return (None, exc)

        # Clés disponibles via KeyPool (si openai_compatible sans clé, une entrée vide autorisée)
        if not keys and provider_id == "openai_compatible":
            available_keys: list[tuple[int, str]] = [(0, "")]
        else:
            available_keys = self.key_pool.get_available_keys(provider_id, keys)
            if not available_keys:
                # Toutes les clés de ce fournisseur sont en cooldown
                attempts.append(
                    AttemptMetric(
                        provider=provider_id,
                        model=mode_cfg.model,
                        key_index=-1,
                        http_status=429,
                        outcome="skipped",
                        error_code="TUX-API-429",
                        error_detail="Toutes les clés en cooldown",
                    )
                )
                return (
                    None,
                    TuxCatalogError(
                        "TUX-API-429",
                        f"Toutes les clés {provider_id} sont temporairement en pause (quota).",
                        provider=provider_id,
                        status_code=429,
                    ),
                )

        # Liste ordonnée des modèles (primaire + secours)
        get_models_fn = getattr(engine, "get_attempt_models", None)
        if callable(get_models_fn):
            attempt_models, direct_note = get_models_fn(mode_cfg.model, mode_cfg.name)
        else:
            attempt_models, direct_note = ([mode_cfg.model], "")

        cap_power_fn = getattr(engine, "build_attempt_mode_config", None)
        primary_model = mode_cfg.model
        last_exc: Optional[Exception] = None
        first_fail_reason = ""

        for key_idx, api_key in available_keys:
            should_try_next_key = False
            for m_pos, model_name in enumerate(attempt_models):
                if callable(cap_power_fn):
                    eff_mode_cfg = cap_power_fn(mode_cfg, model_name, is_fallback=(m_pos > 0 or bool(direct_note)))
                else:
                    eff_mode_cfg = mode_cfg

                try:
                    try:
                        res, metric = engine.process_single_attempt(
                            text,
                            eff_mode_cfg,
                            system_prompt,
                            api_key=api_key,
                            key_index=key_idx,
                            timeout_s=timeout_s,
                            ttft_timeout_s=ttft_timeout_s,
                            natural_style_cleanup=natural_style_cleanup,
                        )
                    except TypeError:
                        res, metric = engine.process_single_attempt(
                            text,
                            eff_mode_cfg,
                            system_prompt,
                            api_key=api_key,
                            key_index=key_idx,
                            timeout_s=timeout_s,
                            ttft_timeout_s=ttft_timeout_s,
                        )
                    attempts.append(metric)
                    if api_key:
                        self.key_pool.mark_success(provider_id, api_key)
                    if m_pos > 0 or key_idx > available_keys[0][0] or direct_note:
                        notes: list[str] = []
                        if direct_note and m_pos == 0:
                            notes.append(direct_note)
                        elif model_name != primary_model:
                            reason_txt = f" ({first_fail_reason} {primary_model})" if first_fail_reason else ""
                            notes.append(f"Bascule auto vers {model_name}{reason_txt}")
                        if key_idx > 0:
                            notes.append(f"clé #{key_idx + 1}")
                        if res.fallback_note:
                            notes.append(res.fallback_note)
                        res.fallback_note = " — ".join(notes)
                    return (res, None)
                except Exception as exc:
                    last_exc = exc
                    status_code = int(getattr(exc, "status_code", 0) or 0)
                    retry_after = getattr(exc, "retry_after_s", None)
                    latency_ms = int(getattr(exc, "latency_ms", getattr(exc, "elapsed_ms", 0)) or 0)
                    desc = classify_exception(exc, provider=provider_id)
                    attempts.append(
                        AttemptMetric(
                            provider=provider_id,
                            model=model_name,
                            key_index=key_idx,
                            http_status=status_code,
                            latency_ms=latency_ms,
                            outcome="error",
                            error_code=desc.code,
                            error_detail=str(exc)[:200],
                            streamed=False,
                        )
                    )
                    if not first_fail_reason:
                        first_fail_reason = desc.title.lower()

                    if isinstance(exc, TransportNetworkError):
                        return (None, exc)

                    if api_key and _is_auth_or_quota_error(exc, status_code):
                        kind, _ttl = classify_quota_kind(
                            status_code,
                            str(exc),
                            retry_after_s=retry_after,
                        )
                        has_next_key = key_idx != available_keys[-1][0]
                        has_next_model = (m_pos + 1) < len(attempt_models)
                        if kind == "rpm" and not has_next_key and has_next_model:
                            if hasattr(engine, "record_model_error"):
                                engine.record_model_error(model_name, exc, status_code)
                            continue
                        if kind in ("auth", "rpm", "daily"):
                            self.key_pool.mark_quota_error(
                                provider_id,
                                api_key,
                                status_code,
                                str(exc),
                                retry_after_s=retry_after,
                            )
                            if has_next_key:
                                should_try_next_key = True
                            break

                    if _is_model_switch_error(exc, status_code):
                        if hasattr(engine, "record_model_error"):
                            engine.record_model_error(model_name, exc, status_code)
                        # Ultime secours chunking uniquement en mode rapide > 6000 car.
                        if (
                            mode_cfg.name == "fast"
                            and len(text) > FAST_CHUNK_THRESHOLD_CHARS
                            and isinstance(exc, (TTFTTimeoutError, TimeoutError))
                        ):
                            try:
                                chunked = self._run_chunked_fast_fallback(
                                    provider_id,
                                    engine,
                                    text,
                                    eff_mode_cfg,
                                    system_prompt,
                                    api_key=api_key,
                                    key_index=key_idx,
                                    timeout_s=timeout_s,
                                    ttft_timeout_s=ttft_timeout_s,
                                    attempts=attempts,
                                    natural_style_cleanup=natural_style_cleanup,
                                )
                                if api_key:
                                    self.key_pool.mark_success(provider_id, api_key)
                                return (chunked, None)
                            except Exception as chunk_exc:
                                last_exc = chunk_exc
                        continue

                    # Erreur non récupérable (ex. 400 générique)
                    return (None, exc)

            if not should_try_next_key:
                break

        return (None, last_exc)

    def _will_route_to_local_first(
        self,
        config,
        *,
        exe_name: str = "",
        window_title: str = "",
        url: str = "",
        wm_class: str = "",
        provider_override: Optional[str] = None,
    ) -> bool:
        """Retourne True si la requête sera routée vers un moteur local avant le Cloud."""
        avail_locals = self._available_local_engines()
        if not avail_locals:
            return False
        priv = self.check_privacy(
            config,
            exe_name=exe_name,
            window_title=window_title,
            url=url,
            wm_class=wm_class,
        )
        policy = str(getattr(config, "routing_policy", "auto") or "auto").strip().lower()
        if policy not in ROUTING_POLICIES:
            policy = "auto"
        cloud_allowed = (not priv.blocked) and (policy != "private_strict") and self._is_network_online()
        if not cloud_allowed:
            return True
        has_heavy_local = any(not _is_classic_no_ai_engine(n, e) for n, e in avail_locals)
        battery_saving = self._is_battery_saving(config)
        if policy == "local_first":
            bat_fallback = str(getattr(config, "battery_saver_fallback", "cloud") or "cloud").strip().lower()
            if battery_saving and has_heavy_local and bat_fallback != "grammalecte":
                return False
            return True
        primary_provider = normalize_provider_id(
            provider_override or config.get_mode_provider("fast")
        )
        if not self._build_candidate_providers(primary_provider, config, cloud_allowed=True):
            return True
        return False

    def _execute_pipeline(
        self,
        text: str,
        mode_cfg,
        system_prompt: str,
        config,
        *,
        exe_name: str = "",
        window_title: str = "",
        url: str = "",
        wm_class: str = "",
        timeout_s: Optional[float] = None,
        engine_override: Any = None,
        provider_override: Optional[str] = None,
        direct_mock: bool = False,
        isolate_engines: bool = False,
        natural_style_cleanup: bool = True,
        attempts: Optional[list[AttemptMetric]] = None,
        fallback_system_prompt: Optional[str] = None,
        fallback_natural_style_cleanup: Optional[bool] = None,
    ) -> CorrectionResult:
        """Exécute la requête en appliquant l'ordre de priorité inviolable v0.5."""
        eff_timeout = float(timeout_s if timeout_s is not None else config.get_timeout_s(mode_cfg.name))
        ttft_timeout = float(getattr(config, "ttft_timeout_s", 4.0))
        policy = str(getattr(config, "routing_policy", "auto") or "auto").strip().lower()
        if policy not in ROUTING_POLICIES:
            policy = "auto"

        if attempts is None:
            attempts = []

        # 1. Liste noire Confidentialité (priorité absolue : 0 requête réseau garantie même batterie faible)
        priv = self.check_privacy(
            config,
            exe_name=exe_name,
            window_title=window_title,
            url=url,
            wm_class=wm_class,
        )
        avail_locals = self._available_local_engines()
        has_heavy_local = any(not _is_classic_no_ai_engine(n, e) for n, e in avail_locals)
        battery_saving = self._is_battery_saving(config) if avail_locals else False
        cloud_allowed = True
        decision = f"policy:{policy}"
        battery_cloud_note = ""

        if priv.blocked:
            cloud_allowed = False
            decision = f"privacy_blacklist:{priv.matched_rule}"
            if avail_locals:
                local_res = self._try_local_engines(
                    text,
                    mode_cfg,
                    system_prompt,
                    eff_timeout,
                    attempts,
                    decision,
                    prefer_classic_first=battery_saving,
                    fallback_note_prefix=("Économie batterie" if battery_saving else ""),
                    natural_style_cleanup=natural_style_cleanup,
                )
                if local_res is not None:
                    return local_res
            if not is_local_openai_url(getattr(config, "openai_base_url", "")):
                raise TuxCatalogError(
                    "TUX-PRIV-BLOCK",
                    f"{priv.reason} — aucun moteur hors-ligne installé.",
                    attempts=[a.to_dict() for a in attempts],
                )

        # 2. Politique utilisateur
        if policy == "private_strict":
            cloud_allowed = False
            decision = "policy:private_strict"

        # 3. État réseau
        if cloud_allowed and not self._is_network_online():
            cloud_allowed = False
            decision = "network:offline"
            if avail_locals:
                local_res = self._try_local_engines(
                    text,
                    mode_cfg,
                    system_prompt,
                    eff_timeout,
                    attempts,
                    decision,
                    prefer_classic_first=battery_saving,
                    natural_style_cleanup=natural_style_cleanup,
                )
                if local_res is not None:
                    return local_res
            if not is_local_openai_url(getattr(config, "openai_base_url", "")):
                raise TuxCatalogError(
                    "TUX-NET-OFF",
                    "Hors-ligne et aucun moteur local disponible.",
                    attempts=[a.to_dict() for a in attempts],
                )

        # 4. État batterie simplifié (jamais de jonglage LLM lourd → petit LLM)
        bat_fallback = str(getattr(config, "battery_saver_fallback", "cloud") or "cloud").strip().lower()
        if battery_saving and policy == "local_first" and cloud_allowed and has_heavy_local:
            decision = "policy:local_first:battery_saver"
            if bat_fallback == "grammalecte":
                classic_res = self._try_local_engines(
                    text,
                    mode_cfg,
                    system_prompt,
                    eff_timeout,
                    attempts,
                    decision,
                    classic_only=True,
                    fallback_note_prefix="Mode économie batterie → correction classique (sans IA)",
                    natural_style_cleanup=natural_style_cleanup,
                )
                if classic_res is not None:
                    return classic_res
            battery_cloud_note = "Mode économie batterie → bascule Cloud (IA locale mise en pause)"

        try_local_first = (
            (policy == "local_first" and not (battery_saving and has_heavy_local))
            or (not cloud_allowed and bool(avail_locals))
        )
        if try_local_first and avail_locals:
            local_res = self._try_local_engines(
                text,
                mode_cfg,
                system_prompt,
                eff_timeout,
                attempts,
                decision,
                prefer_classic_first=battery_saving,
                fallback_note_prefix=("Économie batterie" if (battery_saving and not cloud_allowed) else ""),
                natural_style_cleanup=natural_style_cleanup,
            )
            if local_res is not None:
                return local_res
            if not cloud_allowed:
                raise TuxCatalogError(
                    "TUX-LOC-UNAVAIL",
                    "Moteur hors-ligne indisponible.",
                    attempts=[a.to_dict() for a in attempts],
                )

        # 5. Cascade Cloud (Clés → Modèles → Fournisseurs)
        primary_provider = normalize_provider_id(
            provider_override or config.get_mode_provider(mode_cfg.name)
        )

        # Cas test/override avec moteur explicite injecté
        if engine_override is not None and direct_mock:
            res, err = self._run_provider_cascade(
                primary_provider,
                engine_override,
                text,
                mode_cfg,
                system_prompt,
                self._get_keys_for_provider(primary_provider, config),
                timeout_s=eff_timeout,
                ttft_timeout_s=ttft_timeout,
                attempts=attempts,
                direct_mock=True,
                natural_style_cleanup=natural_style_cleanup,
            )
            if res is not None:
                res.attempts = [a.to_dict() for a in attempts]
                res.routing_decision = f"{decision} -> {primary_provider}"
                return res
            raise err or TuxCatalogError("TUX-UNKNOWN", provider=primary_provider)

        candidates = self._build_candidate_providers(primary_provider, config, cloud_allowed=cloud_allowed)
        if not candidates:
            if not cloud_allowed:
                code = "TUX-PRIV-BLOCK" if priv.blocked else ("TUX-NET-OFF" if decision == "network:offline" else "TUX-LOC-UNAVAIL")
                raise TuxCatalogError(code, attempts=[a.to_dict() for a in attempts])
            if avail_locals:
                local_res = self._try_local_engines(
                    text,
                    mode_cfg,
                    system_prompt,
                    eff_timeout,
                    attempts,
                    f"{decision}:no_cloud_keys",
                    prefer_classic_first=battery_saving,
                    natural_style_cleanup=natural_style_cleanup,
                )
                if local_res is not None:
                    return local_res
            raise TuxCatalogError(
                "TUX-API-KEY-MISSING",
                f"Aucune clé API configurée pour {primary_provider}.",
                provider=primary_provider,
                attempts=[a.to_dict() for a in attempts],
            )

        last_exc: Optional[Exception] = None
        for p_idx, pid in enumerate(candidates):
            is_primary = pid == primary_provider
            keys = self._get_keys_for_provider(pid, config)
            if is_primary and engine_override is not None:
                eff_engine = engine_override
            elif isolate_engines:
                from tuxthographe.engines.registry import create_ephemeral_engine

                eff_engine = create_ephemeral_engine(
                    pid,
                    api_key=keys[0] if keys else "",
                    base_url=getattr(config, "openai_base_url", ""),
                )
            else:
                eff_engine = self.registry.get_engine(pid, config=config)
            eff_mode_cfg = mode_cfg if is_primary else _build_mode_for_provider(mode_cfg, pid, config)
            use_direct_mock = (
                is_primary
                and engine_override is not None
                and direct_mock
            )

            res, err = self._run_provider_cascade(
                pid,
                eff_engine,
                text,
                eff_mode_cfg,
                system_prompt,
                keys,
                timeout_s=eff_timeout,
                ttft_timeout_s=ttft_timeout,
                attempts=attempts,
                direct_mock=use_direct_mock,
                natural_style_cleanup=natural_style_cleanup,
            )
            if res is not None:
                notes: list[str] = []
                if battery_cloud_note:
                    notes.append(battery_cloud_note)
                if p_idx > 0:
                    notes.append(f"Bascule fournisseur {primary_provider} → {pid}")
                if res.fallback_note:
                    notes.append(res.fallback_note)
                res.fallback_note = " — ".join(notes)
                res.attempts = [a.to_dict() for a in attempts]
                res.routing_decision = f"{decision} -> {pid}"
                return res

            last_exc = err
            if err is not None:
                status_code = int(getattr(err, "status_code", 0) or 0)
                if not _is_retryable_cross_provider(err, status_code):
                    break

        # Ultime repli local si cloud a échoué (mode auto / local_first)
        if avail_locals and not try_local_first and policy in ("auto", "local_first"):
            eff_local_prompt = fallback_system_prompt if fallback_system_prompt is not None else system_prompt
            eff_local_cleanup = (
                fallback_natural_style_cleanup
                if fallback_natural_style_cleanup is not None
                else natural_style_cleanup
            )
            local_res = self._try_local_engines(
                text,
                mode_cfg,
                eff_local_prompt,
                eff_timeout,
                attempts,
                f"{decision}:cloud_failed",
                prefer_classic_first=battery_saving,
                natural_style_cleanup=eff_local_cleanup,
            )
            if local_res is not None:
                return local_res

        if isinstance(last_exc, TuxCatalogError):
            last_exc.attempts = [a.to_dict() for a in attempts]
            raise last_exc
        if last_exc is not None:
            if direct_mock:
                raise last_exc
            desc = classify_exception(last_exc, provider=primary_provider)
            raise TuxCatalogError(
                desc.code,
                str(last_exc)[:300],
                provider=primary_provider,
                status_code=int(getattr(last_exc, "status_code", 0) or 0),
                attempts=[a.to_dict() for a in attempts],
            ) from last_exc
        raise TuxCatalogError("TUX-UNKNOWN", attempts=[a.to_dict() for a in attempts])

    def process_text(
        self,
        text: str,
        mode_cfg,
        system_prompt: str,
        config,
        *,
        exe_name: str = "",
        window_title: str = "",
        url: str = "",
        wm_class: str = "",
        timeout_s: Optional[float] = None,
        engine_override: Any = None,
        provider_override: Optional[str] = None,
        direct_mock: bool = False,
        isolate_engines: bool = False,
    ) -> CorrectionResult:
        """Exécute la requête (avec Voie A Patch JSON chirurgical + repli transparent si applicable)."""
        natural_cleanup = bool(getattr(config, "natural_style_enabled", True))
        common_kwargs = {
            "exe_name": exe_name,
            "window_title": window_title,
            "url": url,
            "wm_class": wm_class,
            "timeout_s": timeout_s,
            "engine_override": engine_override,
            "provider_override": provider_override,
            "direct_mock": direct_mock,
            "isolate_engines": isolate_engines,
        }

        use_surgical = should_use_surgical_patch(
            text, mode_cfg, config, direct_mock=direct_mock
        ) and not self._will_route_to_local_first(
            config,
            exe_name=exe_name,
            window_title=window_title,
            url=url,
            wm_class=wm_class,
            provider_override=provider_override,
        )
        if use_surgical:
            attempts: list[AttemptMetric] = []
            patch_prompt = build_surgical_patch_prompt(system_prompt)
            patch_res = self._execute_pipeline(
                text,
                mode_cfg,
                patch_prompt,
                config,
                natural_style_cleanup=False,
                attempts=attempts,
                fallback_system_prompt=system_prompt,
                fallback_natural_style_cleanup=natural_cleanup,
                **common_kwargs,
            )
            if getattr(patch_res, "engine_kind", "") in ("classic_no_ai", "local_llm"):
                patch_res.attempts = [a.to_dict() for a in attempts]
                return patch_res
            raw_candidate = patch_res.raw_output or patch_res.text
            patches, parse_err = parse_surgical_patches(raw_candidate)
            if patches is not None:
                apply_res = apply_surgical_patches(text, patches)
                if apply_res.ok:
                    patch_res.text = apply_res.text
                    patch_res.used_surgical_patch = True
                    patch_res.surgical_patch_count = apply_res.applied_count
                    patch_res.routing_decision = f"{patch_res.routing_decision} [surgical_patch:{apply_res.applied_count}]"
                    patch_res.attempts = [a.to_dict() for a in attempts]
                    return patch_res
                fallback_reason = apply_res.reason
            else:
                fallback_reason = parse_err

            # Repli 100 % transparent vers la sortie texte complète (zéro fuite JSON)
            attempts.append(
                AttemptMetric(
                    provider=patch_res.provider,
                    model=patch_res.model,
                    key_index=int(getattr(patch_res, "key_index", 0) or 0),
                    http_status=200,
                    outcome="skipped",
                    error_code="SURGICAL_FALLBACK",
                    error_detail=fallback_reason,
                )
            )
            full_res = self._execute_pipeline(
                text,
                mode_cfg,
                system_prompt,
                config,
                natural_style_cleanup=natural_cleanup,
                attempts=attempts,
                **common_kwargs,
            )
            full_res.attempts = [a.to_dict() for a in attempts]
            full_res.routing_decision = f"{full_res.routing_decision} [surgical_fallback->full_text]"
            return full_res

        return self._execute_pipeline(
            text,
            mode_cfg,
            system_prompt,
            config,
            natural_style_cleanup=natural_cleanup,
            **common_kwargs,
        )
