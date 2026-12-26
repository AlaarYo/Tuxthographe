"""Noyau modulaire Tuxthographe v0.5 (transport HTTP/2, multi-clés, routage, confidentialité, erreurs)."""

from __future__ import annotations

from tuxthographe.core.error_catalog import (
    ERROR_CATALOG,
    ErrorDescriptor,
    TuxCatalogError,
    classify_exception,
    format_catalog_error,
    get_error_descriptor,
)
from tuxthographe.core.http_transport import (
    HTTPTransport,
    HTTPTransportError,
    SSEEvent,
    StreamResponse,
    TTFTTimeoutError,
    TransportNetworkError,
    get_shared_transport,
)
from tuxthographe.core.key_pool import KeyPoolManager, classify_quota_kind, key_fingerprint
from tuxthographe.core.privacy import (
    DEFAULT_PRIVACY_BLACKLIST_APPS,
    DEFAULT_PRIVACY_BLACKLIST_KEYWORDS,
    SUGGESTED_PRIVACY_BLACKLIST_APPS,
    SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS,
    PrivacyCheckResult,
    evaluate_privacy_blacklist,
    is_local_openai_url,
)
from tuxthographe.core.routing import (
    FAST_CHUNK_THRESHOLD_CHARS,
    ROUTING_POLICIES,
    AttemptMetric,
    HybridRouter,
    split_text_into_paragraph_chunks,
)
from tuxthographe.core.uia_rules import (
    ELECTRON_PANE_ALLOWED_EXES,
    NEVER_ALLOW_PANE_EXES,
    should_allow_zero_selection_fallback,
)

__all__ = [
    "AttemptMetric",
    "DEFAULT_PRIVACY_BLACKLIST_APPS",
    "DEFAULT_PRIVACY_BLACKLIST_KEYWORDS",
    "ELECTRON_PANE_ALLOWED_EXES",
    "ERROR_CATALOG",
    "ErrorDescriptor",
    "FAST_CHUNK_THRESHOLD_CHARS",
    "HTTPTransport",
    "HTTPTransportError",
    "HybridRouter",
    "KeyPoolManager",
    "NEVER_ALLOW_PANE_EXES",
    "PrivacyCheckResult",
    "ROUTING_POLICIES",
    "SSEEvent",
    "SUGGESTED_PRIVACY_BLACKLIST_APPS",
    "SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS",
    "StreamResponse",
    "TTFTTimeoutError",
    "TransportNetworkError",
    "TuxCatalogError",
    "classify_exception",
    "classify_quota_kind",
    "evaluate_privacy_blacklist",
    "format_catalog_error",
    "get_error_descriptor",
    "get_shared_transport",
    "is_local_openai_url",
    "key_fingerprint",
    "should_allow_zero_selection_fallback",
    "split_text_into_paragraph_chunks",
]
