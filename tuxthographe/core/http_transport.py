"""Transport HTTP/2 persistant avec streaming SSE, timeout TTFT et zéro retry caché."""

from __future__ import annotations

import importlib.util
import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional
from urllib.parse import urlparse

import httpx  # type: ignore

_HAS_H2 = importlib.util.find_spec("h2") is not None


class HTTPTransportError(RuntimeError):
    """Erreur HTTP (>= 400) levée immédiatement sans retry caché."""

    def __init__(
        self,
        status_code: int,
        body: str,
        *,
        retry_after_s: Optional[float] = None,
        latency_ms: int = 0,
        url: str = "",
    ) -> None:
        self.status_code = int(status_code)
        self.body = (body or "")[:4096]
        self.retry_after_s = retry_after_s
        self.latency_ms = int(latency_ms)
        self.url = url
        super().__init__(f"{self.status_code} {self.body[:240]}".strip())


class TTFTTimeoutError(TimeoutError):
    """Aucun token/événement reçu avant l'expiration du délai TTFT."""

    def __init__(self, ttft_timeout_s: float, elapsed_ms: int) -> None:
        self.ttft_timeout_s = float(ttft_timeout_s)
        self.elapsed_ms = int(elapsed_ms)
        super().__init__(
            f"TTFT timeout: aucune donnée reçue après {self.elapsed_ms} ms (seuil {self.ttft_timeout_s:.1f}s)"
        )


class TransportNetworkError(ConnectionError):
    """Erreur réseau (DNS, connexion refusée, TLS ou coupure hors-ligne)."""

    def __init__(self, message: str, *, latency_ms: int = 0, url: str = "") -> None:
        self.latency_ms = int(latency_ms)
        self.url = url
        super().__init__(message)


@dataclass
class SSEEvent:
    """Événement Server-Sent Events parsé."""

    event: str = ""
    data: str = ""


@dataclass
class StreamResponse:
    """Réponse unifiée d'un appel streaming SSE ou JSON direct."""

    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    ttft_ms: int = 0
    latency_ms: int = 0
    is_sse: bool = False
    events: list[SSEEvent] = field(default_factory=list)
    json_body: Optional[dict[str, Any]] = None
    text_body: str = ""


def _parse_retry_after(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        secs = float(raw)
        return max(0.0, secs)
    except ValueError:
        return None


def _is_httpx_timeout(exc: Exception) -> bool:
    return isinstance(exc, (httpx.TimeoutException, TimeoutError))


def _is_httpx_network(exc: Exception) -> bool:
    return isinstance(
        exc,
        (
            httpx.ConnectError,
            httpx.NetworkError,
            httpx.ProxyError,
            httpx.ProtocolError,
            ConnectionError,
        ),
    )


class HTTPTransport:
    """Client HTTP/2 keep-alive partagé, thread-safe, streaming SSE et TTFT strict."""

    def __init__(
        self,
        *,
        http2: Optional[bool] = None,
        max_keepalive_connections: int = 12,
        max_connections: int = 24,
        keepalive_expiry: float = 60.0,
        trust_env: bool = True,
    ) -> None:
        self._lock = threading.Lock()
        self._http2 = _HAS_H2 if http2 is None else (bool(http2) and _HAS_H2)
        self._trust_env = bool(trust_env)
        self._limits = httpx.Limits(
            max_keepalive_connections=max_keepalive_connections,
            max_connections=max_connections,
            keepalive_expiry=keepalive_expiry,
        )
        self._client: Optional[httpx.Client] = None
        self._warmed_origins: set[str] = set()

    @property
    def http2_enabled(self) -> bool:
        return self._http2

    def _get_client(self) -> httpx.Client:
        with self._lock:
            if self._client is None or self._client.is_closed:
                transport = httpx.HTTPTransport(
                    http2=self._http2,
                    retries=0,  # Zéro retry caché : le routeur contrôle la bascule !
                    limits=self._limits,
                )
                self._client = httpx.Client(
                    http2=self._http2,
                    transport=transport,
                    follow_redirects=True,
                    trust_env=self._trust_env,
                )
            return self._client

    def close(self) -> None:
        with self._lock:
            if self._client is not None and not self._client.is_closed:
                try:
                    self._client.close()
                except Exception:
                    pass
            self._client = None
            self._warmed_origins.clear()

    def stream_post_sse(
        self,
        url: str,
        headers: dict[str, str],
        json_payload: dict[str, Any],
        *,
        ttft_timeout_s: float = 4.0,
        total_timeout_s: float = 60.0,
        on_event: Optional[Callable[[SSEEvent], None]] = None,
        is_token_event: Optional[Callable[[SSEEvent], bool]] = None,
        is_activity_event: Optional[Callable[[SSEEvent], bool]] = None,
    ) -> StreamResponse:
        """Exécute un POST streaming SSE (ou JSON) avec timeout TTFT strict et 0 retry caché."""
        ttft_s = max(0.2, float(ttft_timeout_s))
        total_s = max(ttft_s, float(total_timeout_s))
        connect_s = min(3.5, ttft_s)
        timeout = httpx.Timeout(
            connect=connect_s,
            read=ttft_s,
            write=min(5.0, max(1.0, total_s)),
            pool=connect_s,
        )

        client = self._get_client()
        t_start = time.monotonic()
        got_first_token = False
        got_first_activity = False
        ttft_ms = 0
        events: list[SSEEvent] = []

        try:
            with client.stream("POST", url, headers=headers, json=json_payload, timeout=timeout) as resp:
                resp_headers = {str(k).lower(): str(v) for k, v in resp.headers.items()}
                if resp.status_code >= 400:
                    raw_chunks: list[bytes] = []
                    total_bytes = 0
                    for chunk in resp.iter_bytes():
                        if not chunk:
                            continue
                        remaining = 4096 - total_bytes
                        if remaining <= 0:
                            break
                        raw_chunks.append(chunk[:remaining])
                        total_bytes += len(chunk[:remaining])
                    body_text = b"".join(raw_chunks).decode("utf-8", errors="replace")
                    latency_ms = int((time.monotonic() - t_start) * 1000)
                    retry_after = _parse_retry_after(resp_headers.get("retry-after"))
                    raise HTTPTransportError(
                        resp.status_code,
                        body_text,
                        retry_after_s=retry_after,
                        latency_ms=latency_ms,
                        url=url,
                    )

                ctype = resp_headers.get("content-type", "").lower()
                is_sse = "text/event-stream" in ctype

                if not is_sse:
                    body_bytes = resp.read()
                    latency_ms = int((time.monotonic() - t_start) * 1000)
                    body_text = body_bytes.decode("utf-8", errors="replace")
                    parsed_json: Optional[dict[str, Any]] = None
                    try:
                        maybe = json.loads(body_text)
                        if isinstance(maybe, dict):
                            parsed_json = maybe
                    except Exception:
                        parsed_json = None
                    return StreamResponse(
                        status_code=resp.status_code,
                        headers=resp_headers,
                        ttft_ms=latency_ms,
                        latency_ms=latency_ms,
                        is_sse=False,
                        json_body=parsed_json,
                        text_body=body_text,
                    )

                # Parsing SSE incrémental ligne par ligne
                cur_event = ""
                cur_data_lines: list[str] = []

                def _flush_event() -> None:
                    nonlocal cur_event, cur_data_lines, got_first_token, got_first_activity, ttft_ms
                    if not cur_data_lines and not cur_event:
                        return
                    ev = SSEEvent(event=cur_event, data="\n".join(cur_data_lines))
                    cur_event = ""
                    cur_data_lines = []
                    if ev.data.strip() == "[DONE]":
                        return
                    if not got_first_token:
                        counts_as_token = True
                        if is_token_event is not None:
                            try:
                                counts_as_token = bool(is_token_event(ev))
                            except Exception:
                                counts_as_token = bool(ev.data.strip())
                        else:
                            counts_as_token = bool(ev.data.strip())
                        if counts_as_token:
                            got_first_token = True
                            got_first_activity = True
                            ttft_ms = int((time.monotonic() - t_start) * 1000)
                        elif not got_first_activity:
                            counts_as_activity = False
                            if is_activity_event is not None:
                                try:
                                    counts_as_activity = bool(is_activity_event(ev))
                                except Exception:
                                    counts_as_activity = False
                            if counts_as_activity:
                                got_first_activity = True
                    events.append(ev)
                    if on_event is not None:
                        on_event(ev)

                for line in resp.iter_lines():
                    elapsed_s = time.monotonic() - t_start
                    if not got_first_activity and elapsed_s > ttft_s:
                        raise TTFTTimeoutError(ttft_s, int(elapsed_s * 1000))
                    if elapsed_s > total_s:
                        raise TimeoutError(f"Délai total dépassé ({total_s:.1f}s)")

                    if line == "":
                        _flush_event()
                        continue
                    if line.startswith(":"):
                        continue
                    if line.startswith("event:"):
                        cur_event = line[6:].strip()
                    elif line.startswith("data:"):
                        part = line[5:]
                        if part.startswith(" "):
                            part = part[1:]
                        cur_data_lines.append(part)

                _flush_event()
                latency_ms = int((time.monotonic() - t_start) * 1000)
                if not got_first_token:
                    ttft_ms = latency_ms
                return StreamResponse(
                    status_code=resp.status_code,
                    headers=resp_headers,
                    ttft_ms=ttft_ms,
                    latency_ms=latency_ms,
                    is_sse=True,
                    events=events,
                )
        except (HTTPTransportError, TTFTTimeoutError):
            raise
        except httpx.ReadTimeout as exc:
            elapsed_ms = int((time.monotonic() - t_start) * 1000)
            if not got_first_activity:
                raise TTFTTimeoutError(ttft_s, elapsed_ms) from exc
            raise TimeoutError(f"Flux interrompu après {elapsed_ms} ms") from exc
        except httpx.ConnectTimeout as exc:
            latency_ms = int((time.monotonic() - t_start) * 1000)
            raise TransportNetworkError(f"Connexion impossible (timeout): {exc}", latency_ms=latency_ms, url=url) from exc
        except httpx.PoolTimeout as exc:
            elapsed_ms = int((time.monotonic() - t_start) * 1000)
            raise TTFTTimeoutError(ttft_s, elapsed_ms) from exc
        except Exception as exc:
            if _is_httpx_network(exc):
                latency_ms = int((time.monotonic() - t_start) * 1000)
                raise TransportNetworkError(str(exc), latency_ms=latency_ms, url=url) from exc
            if _is_httpx_timeout(exc):
                elapsed_ms = int((time.monotonic() - t_start) * 1000)
                if not got_first_activity:
                    raise TTFTTimeoutError(ttft_s, elapsed_ms) from exc
                raise TimeoutError(str(exc)) from exc
            raise

    def request_json(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[dict[str, str]] = None,
        json_payload: Optional[dict[str, Any]] = None,
        timeout_s: float = 15.0,
    ) -> dict[str, Any]:
        """Effectue une requête HTTP JSON simple sans retry caché."""
        t_start = time.monotonic()
        eff_timeout = max(0.5, float(timeout_s))
        timeout = httpx.Timeout(
            connect=min(4.0, eff_timeout),
            read=eff_timeout,
            write=min(5.0, eff_timeout),
            pool=min(4.0, eff_timeout),
        )
        client = self._get_client()
        try:
            resp = client.request(
                method.upper(),
                url,
                headers=headers,
                json=json_payload,
                timeout=timeout,
            )
            latency_ms = int((time.monotonic() - t_start) * 1000)
            if resp.status_code >= 400:
                retry_after = _parse_retry_after(resp.headers.get("retry-after"))
                raise HTTPTransportError(
                    resp.status_code,
                    resp.text[:4096],
                    retry_after_s=retry_after,
                    latency_ms=latency_ms,
                    url=url,
                )
            data = resp.json()
            return data if isinstance(data, dict) else {"data": data}
        except HTTPTransportError:
            raise
        except httpx.ConnectTimeout as exc:
            latency_ms = int((time.monotonic() - t_start) * 1000)
            raise TransportNetworkError(str(exc), latency_ms=latency_ms, url=url) from exc
        except httpx.TimeoutException as exc:
            raise TimeoutError(str(exc)) from exc
        except Exception as exc:
            if _is_httpx_network(exc):
                latency_ms = int((time.monotonic() - t_start) * 1000)
                raise TransportNetworkError(str(exc), latency_ms=latency_ms, url=url) from exc
            raise

    def warmup_origin(self, url: str, timeout_s: float = 3.0) -> bool:
        """Pré-chauffe une origine HTTPS (handshake TCP + TLS + ALPN HTTP/2)."""
        parsed = urlparse((url or "").strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False
        origin = f"{parsed.scheme}://{parsed.netloc}"
        with self._lock:
            if origin in self._warmed_origins:
                return True
        try:
            client = self._get_client()
            timeout = httpx.Timeout(connect=timeout_s, read=timeout_s, write=timeout_s, pool=timeout_s)
            resp = client.head(origin, timeout=timeout)
            _ = resp.status_code
            with self._lock:
                self._warmed_origins.add(origin)
            return True
        except Exception:
            return False

    def warmup_endpoints_async(self, urls: Iterable[str]) -> None:
        """Lance la pré-chauffe TLS/HTTP2 en tâche de fond silencieuse."""
        unique_urls = [u for u in dict.fromkeys(urls) if u]
        if not unique_urls:
            return

        def _run() -> None:
            for u in unique_urls:
                self.warmup_origin(u, timeout_s=3.0)

        t = threading.Thread(target=_run, name="TuxTLSWarmup", daemon=True)
        t.start()


_SHARED_LOCK = threading.Lock()
_SHARED_TRANSPORT: Optional[HTTPTransport] = None


def get_shared_transport() -> HTTPTransport:
    """Retourne le singleton HTTPTransport partagé par tous les moteurs."""
    global _SHARED_TRANSPORT
    with _SHARED_LOCK:
        if _SHARED_TRANSPORT is None:
            _SHARED_TRANSPORT = HTTPTransport()
        return _SHARED_TRANSPORT
