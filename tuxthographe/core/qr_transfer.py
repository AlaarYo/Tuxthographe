"""Transfert QR compact chiffré (AES-256-GCM + PBKDF2 300k + PIN 6 chiffres) & Synchro Wi-Fi locale éphémère."""

from __future__ import annotations

import base64
import hmac
import http.server
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import threading
import time
import urllib.parse
import zlib
from pathlib import Path
from typing import Any, Optional, Union

import httpx
import segno
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from PIL import Image

from tuxthographe.config import AppConfig, export_portable_config, import_portable_config
from tuxthographe.llm_common import normalize_provider_id

QR_PREFIX = "TUX1:"
BUNDLE_PREFIX = "TUXBUNDLE1:"
LAN_QR_PREFIX = "TUXLAN1:"

PBKDF2_ITERATIONS = 300_000
SALT_LEN = 16
NONCE_LEN = 12
KEY_LEN = 32
TAG_LEN = 16

FLAG_RAW = 0x00
FLAG_ZLIB = 0x01
MAX_QR_BYTES = 600
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_LAN_TTL_S = 120.0
MAX_LAN_INVALID_ATTEMPTS = 5

_PROV_TO_SHORT = {
    "gemini": "g",
    "claude": "c",
    "openai_compatible": "o",
}
_SHORT_TO_PROV = {v: k for k, v in _PROV_TO_SHORT.items()}
_PIN_RE = re.compile(r"^\d{6}$")


class QRTransferError(ValueError):
    """Erreur de base du transfert QR / synchro locale."""


class QRFormatError(QRTransferError):
    """Format QR ou enveloppe binaire invalide."""


class QRAuthError(QRTransferError):
    """Échec de déchiffrement : PIN incorrect ou données altérées."""


def generate_pin() -> str:
    """Génère un code PIN cryptographique de 6 chiffres."""
    return f"{secrets.randbelow(1_000_000):06d}"


def validate_pin(pin: str) -> str:
    """Valide qu'un PIN contient exactement 6 chiffres ASCII."""
    clean = (pin or "").strip()
    if not _PIN_RE.match(clean):
        raise QRFormatError("Le code PIN doit contenir exactement 6 chiffres.")
    return clean


def _derive_key(pin: str, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=KEY_LEN,
        salt=salt,
        iterations=int(iterations),
    )
    return kdf.derive(pin.encode("utf-8"))


def _encrypt_envelope(
    payload_bytes: bytes,
    pin: str,
    *,
    prefix: str,
    aad_tag: bytes,
    salt: Optional[bytes] = None,
    nonce: Optional[bytes] = None,
    iterations: int = PBKDF2_ITERATIONS,
) -> str:
    clean_pin = validate_pin(pin)
    salt_bytes = salt if salt is not None else os.urandom(SALT_LEN)
    nonce_bytes = nonce if nonce is not None else os.urandom(NONCE_LEN)
    if len(salt_bytes) != SALT_LEN:
        raise QRFormatError(f"Taille de sel invalide ({len(salt_bytes)} != {SALT_LEN}).")
    if len(nonce_bytes) != NONCE_LEN:
        raise QRFormatError(f"Taille de nonce invalide ({len(nonce_bytes)} != {NONCE_LEN}).")

    compressed = zlib.compress(payload_bytes, level=9)
    if len(compressed) < len(payload_bytes):
        flags = FLAG_ZLIB
        body = compressed
    else:
        flags = FLAG_RAW
        body = payload_bytes

    key = _derive_key(clean_pin, salt_bytes, iterations=iterations)
    aad = aad_tag + bytes([flags])
    ct_and_tag = AESGCM(key).encrypt(nonce_bytes, body, aad)
    frame = bytes([flags]) + salt_bytes + nonce_bytes + ct_and_tag
    encoded = base64.urlsafe_b64encode(frame).rstrip(b"=").decode("ascii")
    return prefix + encoded


def _decrypt_envelope(
    encoded_text: str,
    pin: str,
    *,
    prefix: str,
    aad_tag: bytes,
    iterations: int = PBKDF2_ITERATIONS,
) -> bytes:
    clean_pin = validate_pin(pin)
    raw_text = (encoded_text or "").strip()
    if not raw_text.startswith(prefix):
        raise QRFormatError(f"Préfixe QR invalide (attendu {prefix!r}).")
    b64_body = raw_text[len(prefix) :].strip()
    if not b64_body:
        raise QRFormatError("Contenu QR vide.")
    pad_len = (-len(b64_body)) % 4
    try:
        frame = base64.urlsafe_b64decode((b64_body + ("=" * pad_len)).encode("ascii"))
    except Exception as exc:
        raise QRFormatError("Encodage base64url invalide.") from exc

    min_len = 1 + SALT_LEN + NONCE_LEN + TAG_LEN
    if len(frame) < min_len:
        raise QRFormatError("Charge QR tronquée ou invalide.")

    flags = frame[0]
    if flags not in (FLAG_RAW, FLAG_ZLIB):
        raise QRFormatError(f"Indicateur de compression inconnu ({flags}).")

    salt = frame[1 : 1 + SALT_LEN]
    nonce = frame[1 + SALT_LEN : 1 + SALT_LEN + NONCE_LEN]
    ct_and_tag = frame[1 + SALT_LEN + NONCE_LEN :]

    key = _derive_key(clean_pin, salt, iterations=iterations)
    aad = aad_tag + bytes([flags])
    try:
        plaintext = AESGCM(key).decrypt(nonce, ct_and_tag, aad)
    except InvalidTag as exc:
        raise QRAuthError("Code PIN incorrect ou QR code altéré.") from exc

    if flags == FLAG_ZLIB:
        try:
            # Protection anti bombe zlib (max 2 Mo)
            decomp = zlib.decompressobj()
            out = decomp.decompress(plaintext, max_length=2 * 1024 * 1024)
            if not decomp.eof:
                raise QRFormatError("Charge compressée trop volumineuse.")
            return out
        except zlib.error as exc:
            raise QRFormatError("Décompression zlib impossible.") from exc
    return plaintext


def build_compact_keys_dict(
    config_or_keys: Union[AppConfig, dict[str, Any]],
    *,
    active_provider: Optional[str] = None,
    openai_base_url: Optional[str] = None,
) -> dict[str, Any]:
    """Construit le dictionnaire JSON minimal contenant uniquement les clés API."""
    pools: dict[str, list[str]] = {}
    act_prov = "gemini"
    base_url = DEFAULT_OPENAI_BASE_URL

    if isinstance(config_or_keys, AppConfig):
        act_prov = normalize_provider_id(active_provider or config_or_keys.active_provider)
        base_url = (openai_base_url if openai_base_url is not None else config_or_keys.openai_base_url).strip()
        for pid in ("gemini", "claude", "openai_compatible"):
            keys = [k.strip() for k in config_or_keys.get_stored_api_keys(pid) if k.strip()]
            if keys:
                pools[_PROV_TO_SHORT[pid]] = keys
    elif isinstance(config_or_keys, dict):
        act_prov = normalize_provider_id(
            active_provider or str(config_or_keys.get("active_provider") or "gemini")
        )
        raw_url = openai_base_url if openai_base_url is not None else config_or_keys.get("openai_base_url", "")
        base_url = str(raw_url or DEFAULT_OPENAI_BASE_URL).strip()
        # Accepte {"gemini": ["..."]} ou {"provider_api_key_pools": {...}}
        source_map = (
            config_or_keys.get("provider_api_key_pools")
            if isinstance(config_or_keys.get("provider_api_key_pools"), dict)
            else config_or_keys
        )
        for raw_pid, raw_val in source_map.items():
            if raw_pid in ("active_provider", "openai_base_url"):
                continue
            pid = _SHORT_TO_PROV.get(str(raw_pid), normalize_provider_id(str(raw_pid)))
            short_pid = _PROV_TO_SHORT.get(pid)
            if not short_pid:
                continue
            if isinstance(raw_val, str):
                items = [raw_val.strip()] if raw_val.strip() else []
            elif isinstance(raw_val, (list, tuple)):
                items = [str(x).strip() for x in raw_val if str(x or "").strip()]
            else:
                items = []
            if items:
                pools[short_pid] = items
    else:
        raise QRFormatError("Source de clés invalide (AppConfig ou dict attendu).")

    compact: dict[str, Any] = {
        "v": 1,
        "p": _PROV_TO_SHORT.get(act_prov, "g"),
        "k": pools,
    }
    if base_url and base_url.rstrip("/") != DEFAULT_OPENAI_BASE_URL.rstrip("/"):
        compact["u"] = base_url
    return compact


def _expand_compact_keys_dict(compact: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(compact, dict) or compact.get("v") != 1:
        raise QRFormatError("Version de schéma QR non prise en charge.")
    raw_pools = compact.get("k")
    if not isinstance(raw_pools, dict):
        raise QRFormatError("Section clés absente du QR code.")
    expanded_pools: dict[str, list[str]] = {}
    for short_pid, raw_list in raw_pools.items():
        pid = _SHORT_TO_PROV.get(str(short_pid), "")
        if not pid or not isinstance(raw_list, list):
            continue
        cleaned = [str(k).strip() for k in raw_list if str(k or "").strip()]
        if cleaned:
            expanded_pools[pid] = cleaned

    active_short = str(compact.get("p") or "g")
    active_provider = _SHORT_TO_PROV.get(active_short, "gemini")
    openai_url = str(compact.get("u") or "").strip()
    return {
        "version": 1,
        "active_provider": active_provider,
        "provider_api_key_pools": expanded_pools,
        "openai_base_url": openai_url,
    }


def encrypt_keys_payload(
    config_or_keys: Union[AppConfig, dict[str, Any]],
    pin: str,
    *,
    salt: Optional[bytes] = None,
    nonce: Optional[bytes] = None,
    iterations: int = PBKDF2_ITERATIONS,
) -> str:
    """Chiffre les clés API en chaîne compacte `TUX1:...` (< 600 octets pour 5 clés)."""
    compact = build_compact_keys_dict(config_or_keys)
    raw = json.dumps(compact, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return _encrypt_envelope(
        raw,
        pin,
        prefix=QR_PREFIX,
        aad_tag=b"TUX1",
        salt=salt,
        nonce=nonce,
        iterations=iterations,
    )


def decrypt_keys_payload(
    qr_text: str,
    pin: str,
    *,
    iterations: int = PBKDF2_ITERATIONS,
) -> dict[str, Any]:
    """Déchiffre un QR code `TUX1:...` avec son PIN 6 chiffres et retourne les clés normalisées."""
    plaintext = _decrypt_envelope(
        qr_text,
        pin,
        prefix=QR_PREFIX,
        aad_tag=b"TUX1",
        iterations=iterations,
    )
    try:
        compact = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:
        raise QRFormatError("Contenu JSON invalide après déchiffrement.") from exc
    return _expand_compact_keys_dict(compact)


def apply_imported_keys(
    config: AppConfig,
    imported: dict[str, Any],
    *,
    merge: bool = True,
) -> tuple[AppConfig, int]:
    """Applique les clés importées sur une configuration existante. Retourne `(config, nb_ajouts)`."""
    pools = imported.get("provider_api_key_pools") or {}
    added = 0
    for pid, incoming_keys in pools.items():
        norm_pid = normalize_provider_id(str(pid))
        if not isinstance(incoming_keys, list):
            continue
        if not merge:
            clean_new = [str(k).strip() for k in incoming_keys if str(k or "").strip()]
            config.set_provider_api_keys(norm_pid, clean_new)
            added += len(clean_new)
        else:
            existing = config.get_stored_api_keys(norm_pid)
            for key in incoming_keys:
                clean = str(key or "").strip()
                if clean and clean not in existing:
                    config.add_provider_api_key(norm_pid, clean)
                    existing.append(clean)
                    added += 1

    incoming_url = str(imported.get("openai_base_url") or "").strip()
    if incoming_url:
        config.openai_base_url = incoming_url

    incoming_prov = str(imported.get("active_provider") or "").strip()
    if incoming_prov:
        config.active_provider = normalize_provider_id(incoming_prov)
    return (config, added)


def render_qr_image(
    qr_text: str,
    *,
    scale: int = 8,
    border: int = 4,
    dark: str = "#000000",
    light: str = "#FFFFFF",
) -> Image.Image:
    """Génère une image Pillow RGB du QR code prête pour CustomTkinter."""
    error_level = "l" if len(qr_text) > 250 else "m"
    qr = segno.make(qr_text, error=error_level)
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=max(2, int(scale)), border=max(1, int(border)), dark=dark, light=light)
    buf.seek(0)
    with Image.open(buf) as img:
        return img.convert("RGB")


def render_qr_png_bytes(
    qr_text: str,
    *,
    scale: int = 8,
    border: int = 4,
    dark: str = "#000000",
    light: str = "#FFFFFF",
) -> bytes:
    """Génère les octets PNG bruts d'un QR code."""
    error_level = "l" if len(qr_text) > 250 else "m"
    qr = segno.make(qr_text, error=error_level)
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=max(2, int(scale)), border=max(1, int(border)), dark=dark, light=light)
    return buf.getvalue()


def generate_interop_test_vector(output_path: Optional[Path] = None) -> dict[str, Any]:
    """Génère un vecteur de test déterministe (fausses clés) pour validation Kotlin Palier 6."""
    pin = "482915"
    salt = bytes.fromhex("00112233445566778899aabbccddeeff")
    nonce = bytes.fromhex("102030405060708090a0b0c0")
    fake_keys = {
        "active_provider": "gemini",
        "provider_api_key_pools": {
            "gemini": ["FAKE_GEMINI_INTEROP_KEY_01"],
            "claude": ["FAKE_CLAUDE_INTEROP_KEY_02"],
            "openai_compatible": ["FAKE_OPENAI_INTEROP_KEY_03"],
        },
        "openai_base_url": "https://api.openai.com/v1",
    }
    qr_string = encrypt_keys_payload(
        fake_keys,
        pin,
        salt=salt,
        nonce=nonce,
        iterations=PBKDF2_ITERATIONS,
    )
    vector: dict[str, Any] = {
        "description": "Vecteur de test interopérable Python <-> Kotlin pour QR Tuxthographe v0.5 (fausses clés uniquement).",
        "scheme": "TUX1",
        "cipher": "AES-256-GCM",
        "kdf": "PBKDF2-HMAC-SHA256",
        "iterations": PBKDF2_ITERATIONS,
        "salt_len": SALT_LEN,
        "nonce_len": NONCE_LEN,
        "tag_len": TAG_LEN,
        "aad_prefix": "TUX1",
        "flags": {"0": "raw_utf8_json", "1": "zlib_compressed_utf8_json"},
        "frame_layout": "base64url_nopad(flags[1] || salt[16] || nonce[12] || ciphertext || gcm_tag[16])",
        "pin": pin,
        "salt_hex": salt.hex(),
        "nonce_hex": nonce.hex(),
        "qr_string": qr_string,
        "expected": fake_keys,
    }
    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(vector, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return vector


# ─── Synchronisation complète Wi-Fi locale éphémère (usage unique, 2 min) ────

def _detect_lan_ip() -> str:
    """Détecte l'adresse IPv4 locale sans envoyer de trafic réseau."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    return "127.0.0.1"


def encrypt_full_bundle(
    config: AppConfig,
    pin: str,
    *,
    iterations: int = PBKDF2_ITERATIONS,
) -> str:
    """Chiffre un bundle complet (clés + profils + dictionnaire + réglages portables)."""
    bundle = {
        "schema_version": 1,
        "keys": build_compact_keys_dict(config),
        "portable_config": export_portable_config(config),
    }
    raw = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return _encrypt_envelope(
        raw,
        pin,
        prefix=BUNDLE_PREFIX,
        aad_tag=b"TUXBUNDLE1",
        iterations=iterations,
    )


def decrypt_full_bundle(
    encrypted_bundle: str,
    pin: str,
    *,
    iterations: int = PBKDF2_ITERATIONS,
) -> dict[str, Any]:
    """Déchiffre un bundle LAN complet `TUXBUNDLE1:...`."""
    plaintext = _decrypt_envelope(
        encrypted_bundle,
        pin,
        prefix=BUNDLE_PREFIX,
        aad_tag=b"TUXBUNDLE1",
        iterations=iterations,
    )
    try:
        data = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:
        raise QRFormatError("Bundle JSON invalide après déchiffrement.") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise QRFormatError("Version de bundle LAN non prise en charge.")
    keys_expanded = _expand_compact_keys_dict(data.get("keys") or {})
    portable = data.get("portable_config") if isinstance(data.get("portable_config"), dict) else {}
    return {
        "keys": keys_expanded,
        "portable_config": portable,
    }


def apply_imported_bundle(config: AppConfig, bundle: dict[str, Any]) -> tuple[AppConfig, int]:
    """Applique un bundle complet (réglages portables + clés) sur la configuration courante."""
    portable = bundle.get("portable_config") or {}
    updated, _ = import_portable_config(config, portable)
    updated, added = apply_imported_keys(updated, bundle.get("keys") or {}, merge=True)
    return (updated, added)


class LanSyncServer:
    """Serveur HTTP local éphémère à usage unique (jeton 128-bit, TTL 2 min, payload chiffré)."""

    def __init__(
        self,
        config: AppConfig,
        *,
        pin: Optional[str] = None,
        bind_host: str = "0.0.0.0",
        advertised_host: Optional[str] = None,
        ttl_s: float = DEFAULT_LAN_TTL_S,
        iterations: int = PBKDF2_ITERATIONS,
    ) -> None:
        self.pin = validate_pin(pin) if pin is not None else generate_pin()
        self.token = secrets.token_urlsafe(16)  # 128 bits d'entropie
        self.ttl_s = max(1.0, float(ttl_s))
        self._bind_host = bind_host
        self._advertised_host = advertised_host or ("127.0.0.1" if bind_host == "127.0.0.1" else _detect_lan_ip())
        self._encrypted_bundle = encrypt_full_bundle(config, self.pin, iterations=iterations)

        self._lock = threading.Lock()
        self._consumed = False
        self._locked_out = False
        self._invalid_attempts = 0
        self._expires_at = 0.0
        self._server: Optional[http.server.ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._ttl_timer: Optional[threading.Timer] = None
        self.port: int = 0

    @property
    def pairing_url(self) -> str:
        return f"http://{self._advertised_host}:{self.port}/sync?token={urllib.parse.quote(self.token)}"

    @property
    def pairing_qr_text(self) -> str:
        return LAN_QR_PREFIX + self.pairing_url

    @property
    def consumed(self) -> bool:
        with self._lock:
            return self._consumed

    def remaining_seconds(self) -> float:
        if self._expires_at <= 0:
            return 0.0
        return max(0.0, self._expires_at - time.monotonic())

    def start(self) -> "LanSyncServer":
        parent = self
        self._expires_at = time.monotonic() + self.ttl_s

        class _Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, status: int, obj: dict[str, Any]) -> None:
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path != "/sync":
                    self._send_json(404, {"error": "not_found"})
                    return

                qs = urllib.parse.parse_qs(parsed.query)
                candidate = (qs.get("token") or [""])[0]

                should_stop = False
                resp_status = 200
                resp_payload: dict[str, Any] = {}
                bundle = ""
                with parent._lock:
                    if parent._locked_out:
                        resp_status = 403
                        resp_payload = {"error": "locked"}
                    elif time.monotonic() > parent._expires_at:
                        resp_status = 410
                        resp_payload = {"error": "expired"}
                    elif parent._consumed:
                        resp_status = 410
                        resp_payload = {"error": "already_used"}
                    elif not hmac.compare_digest(candidate, parent.token):
                        parent._invalid_attempts += 1
                        if parent._invalid_attempts >= MAX_LAN_INVALID_ATTEMPTS:
                            parent._locked_out = True
                            should_stop = True
                        resp_status = 403
                        resp_payload = {"error": "invalid_token"}
                    else:
                        parent._consumed = True
                        bundle = parent._encrypted_bundle

                if resp_status != 200:
                    self._send_json(resp_status, resp_payload)
                    if should_stop:
                        threading.Thread(target=parent.stop, daemon=True).start()
                    return

                self._send_json(
                    200,
                    {
                        "ok": True,
                        "schema": "TUXBUNDLE1",
                        "encrypted_bundle": bundle,
                    },
                )
                # Arrêt immédiat après consommation unique
                threading.Thread(target=parent.stop, daemon=True).start()

        self._server = http.server.ThreadingHTTPServer((self._bind_host, 0), _Handler)
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, name="tux-lan-sync", daemon=True)
        self._thread.start()
        self._ttl_timer = threading.Timer(self.ttl_s + 1.0, self.stop)
        self._ttl_timer.daemon = True
        self._ttl_timer.start()
        return self

    def stop(self) -> None:
        with self._lock:
            timer = self._ttl_timer
            self._ttl_timer = None
            srv = self._server
            self._server = None
            thr = self._thread
            self._thread = None
        if timer is not None:
            timer.cancel()
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass
        if thr is not None and thr is not threading.current_thread():
            thr.join(timeout=2.0)

    def __enter__(self) -> "LanSyncServer":
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()


def fetch_and_decrypt_lan_sync(
    pairing_url_or_qr: str,
    pin: str,
    *,
    timeout_s: float = 5.0,
    transport: Optional[httpx.BaseTransport] = None,
    iterations: int = PBKDF2_ITERATIONS,
) -> dict[str, Any]:
    """Télécharge et déchiffre un bundle depuis un `LanSyncServer` éphémère."""
    raw = (pairing_url_or_qr or "").strip()
    if raw.startswith(LAN_QR_PREFIX):
        url = raw[len(LAN_QR_PREFIX) :].strip()
    else:
        url = raw
    if not url.startswith(("http://", "https://")):
        raise QRFormatError("URL de synchronisation Wi-Fi invalide.")

    if transport is None:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").strip().lower()
        is_lan_host = host == "localhost"
        if not is_lan_host and host:
            try:
                ip = ipaddress.ip_address(host)
                is_lan_host = ip.is_private or ip.is_loopback or ip.is_link_local
            except ValueError:
                is_lan_host = host.endswith(".local")
        if not is_lan_host:
            raise QRFormatError("Synchronisation Wi-Fi refusée : l'adresse doit être sur le réseau local.")

    kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(timeout_s, connect=timeout_s, read=timeout_s),
        "follow_redirects": False,
        "trust_env": False,
    }
    if transport is not None:
        kwargs["transport"] = transport

    with httpx.Client(**kwargs) as client:
        resp = client.get(url)
    if resp.status_code == 410:
        raise QRTransferError("Ce lien de synchronisation a expiré ou a déjà été utilisé.")
    if resp.status_code == 403:
        raise QRAuthError("Jeton de synchronisation invalide ou verrouillé.")
    if resp.status_code != 200:
        raise QRTransferError(f"Échec de synchronisation locale (HTTP {resp.status_code}).")

    try:
        data = resp.json()
    except Exception as exc:
        raise QRFormatError("Réponse JSON de synchronisation locale invalide.") from exc
    if not isinstance(data, dict):
        raise QRFormatError("Réponse JSON de synchronisation locale invalide.")
    enc = str(data.get("encrypted_bundle") or "")
    return decrypt_full_bundle(enc, pin, iterations=iterations)
