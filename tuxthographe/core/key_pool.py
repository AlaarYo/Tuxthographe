"""Pool multi-clés API avec rotation automatique et distinction RPM vs limite journalière."""

from __future__ import annotations

import hashlib
import re
import threading
import time
from typing import Any, Callable, Optional

_DAILY_QUOTA_TOKENS = (
    "perday",
    "per_day",
    "per day",
    "daily",
    "rpd",
    "tpd",
    "generate_requests_per_model_per_day",
    "insufficient_quota",
    "credit balance",
    "billing",
    "exceeded your current quota",
    "quota exceeded for the day",
)

_AUTH_ERROR_TOKENS = (
    "api_key_invalid",
    "api key not valid",
    "authentication_error",
    "invalid x-api-key",
    "invalid api key",
    "permission_error",
    "unauthenticated",
    "unauthorized",
)


def key_fingerprint(key: str) -> str:
    """Empreinte SHA-256 tronquée (ne stocke jamais la clé en clair en mémoire de santé)."""
    clean = (key or "").strip()
    if not clean:
        return "empty"
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:16]


def classify_quota_kind(
    status_code: int,
    message: str,
    retry_after_s: Optional[float] = None,
    *,
    rpm_cooldown_s: float = 60.0,
    daily_cooldown_s: float = 3600.0,
    auth_cooldown_s: float = 1800.0,
) -> tuple[str, float]:
    """Classifie une erreur de clé en ('rpm'|'daily'|'auth'|'', cooldown_s)."""
    low = (message or "").lower()
    status = int(status_code or 0)

    if status in (401, 403) or any(tok in low for tok in _AUTH_ERROR_TOKENS):
        return ("auth", float(auth_cooldown_s))

    if status == 402 or "credit balance" in low or "billing" in low:
        return ("daily", max(float(retry_after_s or 0.0), float(daily_cooldown_s)))

    is_quota = status == 429 or bool(re.search(r"\b429\b", low)) or any(
        tok in low for tok in ("resource_exhausted", "rate_limit", "rate limit", "insufficient_quota", "quota")
    )
    if not is_quota:
        return ("", 0.0)

    if any(tok in low for tok in _DAILY_QUOTA_TOKENS):
        return ("daily", max(float(retry_after_s or 0.0), float(daily_cooldown_s)))

    return ("rpm", max(float(retry_after_s or 0.0), float(rpm_cooldown_s)))


class KeyPoolManager:
    """Gère la santé et la rotation des clés API par fournisseur (thread-safe)."""

    def __init__(
        self,
        *,
        rpm_cooldown_s: float = 60.0,
        daily_cooldown_s: float = 3600.0,
        auth_cooldown_s: float = 1800.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lock = threading.Lock()
        self._rpm_cooldown_s = float(rpm_cooldown_s)
        self._daily_cooldown_s = float(daily_cooldown_s)
        self._auth_cooldown_s = float(auth_cooldown_s)
        self._clock = clock
        # (provider, key_fp) -> (expires_at, kind)
        self._cooldowns: dict[tuple[str, str], tuple[float, str]] = {}

    def get_available_keys(self, provider: str, keys: list[str]) -> list[tuple[int, str]]:
        """Retourne les (index, clé) disponibles dans l'ordre défini par l'utilisateur."""
        pid = (provider or "").strip().lower()
        now = self._clock()
        available: list[tuple[int, str]] = []
        with self._lock:
            for idx, raw_key in enumerate(keys):
                clean = (raw_key or "").strip()
                if not clean:
                    continue
                fp = key_fingerprint(clean)
                entry = self._cooldowns.get((pid, fp))
                if entry is not None:
                    expires, _kind = entry
                    if now < expires:
                        continue
                    self._cooldowns.pop((pid, fp), None)
                available.append((idx, clean))
        return available

    def mark_quota_error(
        self,
        provider: str,
        key: str,
        status_code: int,
        message: str,
        retry_after_s: Optional[float] = None,
    ) -> tuple[str, float]:
        """Enregistre un cooldown adapté (RPM court vs journalier long vs auth)."""
        kind, ttl_s = classify_quota_kind(
            status_code,
            message,
            retry_after_s=retry_after_s,
            rpm_cooldown_s=self._rpm_cooldown_s,
            daily_cooldown_s=self._daily_cooldown_s,
            auth_cooldown_s=self._auth_cooldown_s,
        )
        if not kind or ttl_s <= 0:
            return ("", 0.0)
        pid = (provider or "").strip().lower()
        fp = key_fingerprint(key)
        expires = self._clock() + ttl_s
        with self._lock:
            self._cooldowns[(pid, fp)] = (expires, kind)
        return (kind, ttl_s)

    def mark_success(self, provider: str, key: str) -> None:
        """Efface un éventuel cooldown résiduel pour cette clé."""
        pid = (provider or "").strip().lower()
        fp = key_fingerprint(key)
        with self._lock:
            self._cooldowns.pop((pid, fp), None)

    def get_key_status(self, provider: str, key: str) -> dict[str, Any]:
        """Retourne l'état lisible d'une clé ('healthy', 'cooldown_rpm', 'cooldown_daily', 'auth_invalid')."""
        pid = (provider or "").strip().lower()
        fp = key_fingerprint(key)
        now = self._clock()
        with self._lock:
            entry = self._cooldowns.get((pid, fp))
            if entry is None:
                return {"status": "healthy", "remaining_s": 0.0, "kind": ""}
            expires, kind = entry
            remaining = expires - now
            if remaining <= 0:
                self._cooldowns.pop((pid, fp), None)
                return {"status": "healthy", "remaining_s": 0.0, "kind": ""}
            status_map = {
                "rpm": "cooldown_rpm",
                "daily": "cooldown_daily",
                "auth": "auth_invalid",
            }
            return {
                "status": status_map.get(kind, "cooldown_rpm"),
                "remaining_s": round(remaining, 1),
                "kind": kind,
            }

    def reset_provider(self, provider: Optional[str] = None) -> None:
        """Réinitialise la mémoire de cooldown (d'un fournisseur ou de tous)."""
        with self._lock:
            if provider is None:
                self._cooldowns.clear()
                return
            pid = provider.strip().lower()
            to_del = [k for k in self._cooldowns if k[0] == pid]
            for k in to_del:
                self._cooldowns.pop(k, None)

    def reset_auth_errors(self) -> None:
        """Efface les marquages auth_invalid (ex. après mise à jour de config)."""
        with self._lock:
            to_del = [k for k, (_exp, kind) in self._cooldowns.items() if kind == "auth"]
            for k in to_del:
                self._cooldowns.pop(k, None)
