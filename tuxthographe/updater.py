"""Détection d'installation, vérification GitHub SemVer silencieuse et mise à jour sécurisée."""

from __future__ import annotations

import functools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import httpx

from tuxthographe import __version__
from tuxthographe.config import APP_NAME, AppConfig, get_config_path, save_config
from tuxthographe.core.model_downloader import (
    ChecksumMismatchError,
    DownloadHandle,
    DownloadProgress,
    ModelDownloader,
    ModelDownloadError,
)
from tuxthographe.core.network_probe import NetworkProbe

DEFAULT_GITHUB_REPO = "AlaarYo/Tuxthographe"
DEFAULT_GITHUB_API_BASE = "https://api.github.com"

_VERSION_RE = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")
_SEMVER_RE = re.compile(
    r"^[vV]?(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<pre>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+(?P<build>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)
_SHA256_LINE_RE = re.compile(r"^\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_CACHE_WRITE_LOCK = threading.Lock()


# ─── Parseur SemVer 2.0.0 strict ─────────────────────────────────────────────

@functools.total_ordering
@dataclass(frozen=True)
class SemVer:
    """Version sémantique conforme à SemVer 2.0.0."""

    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()
    build: str = ""

    def _compare_prerelease(self, other_pre: tuple[str, ...]) -> int:
        if self.prerelease == other_pre:
            return 0
        # Une version stable (sans prerelease) est toujours > toute prerelease
        if not self.prerelease:
            return 1
        if not other_pre:
            return -1
        for a, b in zip(self.prerelease, other_pre):
            if a == b:
                continue
            a_num = a.isdigit()
            b_num = b.isdigit()
            if a_num and b_num:
                ia, ib = int(a), int(b)
                return -1 if ia < ib else 1
            if a_num != b_num:
                # SemVer §11 : identifiant numérique < identifiant alphanumérique
                return -1 if a_num else 1
            return -1 if a < b else 1
        if len(self.prerelease) < len(other_pre):
            return -1
        if len(self.prerelease) > len(other_pre):
            return 1
        return 0

    def _cmp(self, other: "SemVer") -> int:
        lhs = (self.major, self.minor, self.patch)
        rhs = (other.major, other.minor, other.patch)
        if lhs != rhs:
            return -1 if lhs < rhs else 1
        return self._compare_prerelease(other.prerelease)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        return self._cmp(other) == 0

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        return self._cmp(other) < 0

    def __str__(self) -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            base += "-" + ".".join(self.prerelease)
        if self.build:
            base += "+" + self.build
        return base


def parse_semver(raw: str) -> Optional[SemVer]:
    """Parse une version SemVer 2.0.0 (préfixe `v` optionnel). Retourne `None` si invalide."""
    text = (raw or "").strip()
    if not text:
        return None
    match = _SEMVER_RE.match(text)
    if not match:
        return None
    pre_raw = match.group("pre")
    pre_parts = tuple(pre_raw.split(".")) if pre_raw else ()
    for part in pre_parts:
        if part.isdigit() and len(part) > 1 and part.startswith("0"):
            return None
    return SemVer(
        major=int(match.group("major")),
        minor=int(match.group("minor")),
        patch=int(match.group("patch")),
        prerelease=pre_parts,
        build=match.group("build") or "",
    )


def compare_semver(a: str, b: str) -> Optional[int]:
    """Compare deux chaînes SemVer. Retourne -1, 0, 1 ou None si l'une est invalide."""
    va = parse_semver(a)
    vb = parse_semver(b)
    if va is None or vb is None:
        return None
    if va < vb:
        return -1
    if va > vb:
        return 1
    return 0


def is_newer_version(candidate: str, current: str) -> bool:
    """Retourne True uniquement si `candidate` est strictement plus récent que `current` (zéro downgrade)."""
    cmp_val = compare_semver(candidate, current)
    return cmp_val is not None and cmp_val > 0


# ─── Modèles de vérification GitHub Releases ─────────────────────────────────

@dataclass(frozen=True)
class UpdateAsset:
    """Fichier téléchargeable attaché à une release GitHub."""

    name: str
    download_url: str
    size_bytes: int = 0
    sha256: str = ""


@dataclass(frozen=True)
class UpdateCheckResult:
    """Résultat non bloquant d'une vérification de mise à jour GitHub."""

    status: str  # "update_available" | "up_to_date" | "ignored" | "silent_error"
    current_version: str
    latest_version: str = ""
    update_available: bool = False
    from_cache: bool = False
    release_url: str = ""
    release_notes: str = ""
    published_at: str = ""
    asset: Optional[UpdateAsset] = None
    checksums_url: str = ""
    error_detail: str = ""


def get_update_cache_path() -> Path:
    """Retourne le chemin du cache local ETag / dernière vérification GitHub."""
    return get_config_path().parent / "update_check_cache.json"


def parse_sha256sums(text: str) -> dict[str, str]:
    """Parse un fichier `SHA256SUMS.txt` (`<hex>  <nom>` ou `<hex> *<nom>`)."""
    out: dict[str, str] = {}
    for line in (text or "").splitlines():
        match = _SHA256_LINE_RE.match(line)
        if not match:
            continue
        digest = match.group(1).lower()
        filename = match.group(2).strip()
        if filename.startswith("./"):
            filename = filename[2:]
        out[filename] = digest
        base = os.path.basename(filename)
        out.setdefault(base, digest)
    return out


def _select_platform_asset(
    assets: list[dict[str, Any]],
    platform_name: Optional[str] = None,
) -> tuple[Optional[UpdateAsset], str]:
    """Choisit l'asset adapté à la plateforme et l'URL de `SHA256SUMS.txt` si présent."""
    plat = (platform_name or sys.platform).lower()
    checksums_url = ""
    candidates: list[UpdateAsset] = []
    for raw in assets:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        url = str(raw.get("browser_download_url") or "").strip()
        if not name or not url:
            continue
        low = name.lower()
        if low in ("sha256sums.txt", "sha256sums", "checksums.txt"):
            checksums_url = url
            continue
        if low.endswith(".apk"):
            continue
        size = int(raw.get("size") or 0)
        digest_raw = str(raw.get("digest") or "").strip()
        sha = digest_raw[7:].lower() if digest_raw.lower().startswith("sha256:") else ""
        candidates.append(UpdateAsset(name=name, download_url=url, size_bytes=size, sha256=sha))

    def _pick(predicate: Callable[[str], bool]) -> Optional[UpdateAsset]:
        for asset in candidates:
            if predicate(asset.name.lower()):
                return asset
        return None

    chosen: Optional[UpdateAsset] = None
    if plat == "win32":
        chosen = (
            _pick(lambda n: n.endswith(".exe") and "setup" in n)
            or _pick(lambda n: n.endswith(".exe"))
            or _pick(lambda n: "windows" in n and n.endswith(".zip"))
            or _pick(lambda n: n.endswith(".zip"))
        )
    elif plat.startswith("linux"):
        chosen = (
            _pick(lambda n: "linux" in n and (n.endswith(".tar.gz") or n.endswith(".tgz") or n.endswith(".zip")))
            or _pick(lambda n: n.endswith(".tar.gz") or n.endswith(".tgz"))
        )
    elif plat == "darwin":
        chosen = _pick(lambda n: "mac" in n or "darwin" in n or n.endswith(".dmg"))
    return (chosen, checksums_url)


def _read_cache_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _write_cache_file(path: Path, payload: dict[str, Any]) -> None:
    try:
        with _CACHE_WRITE_LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            if sys.platform != "win32":
                try:
                    os.chmod(tmp, 0o600)
                except OSError:
                    pass
            tmp.replace(path)
    except OSError:
        pass


class GitHubUpdateChecker:
    """Vérificateur silencieux de releases GitHub (SemVer, cache ETag 12h, SHA-256, alerte 4G)."""

    def __init__(
        self,
        *,
        repo: str = DEFAULT_GITHUB_REPO,
        api_base_url: str = DEFAULT_GITHUB_API_BASE,
        cache_path: Optional[Path] = None,
        interval_hours: int = 0,
        min_recheck_seconds: float = 300.0,
        timeout_s: float = 4.0,
        transport: Optional[httpx.BaseTransport] = None,
        network_probe: Optional[NetworkProbe] = None,
    ) -> None:
        self.repo = repo.strip().strip("/")
        self.api_base_url = api_base_url.rstrip("/")
        self.cache_path = cache_path or get_update_cache_path()
        self.interval_hours = max(0, min(168, int(interval_hours)))
        self.min_recheck_seconds = max(0.0, float(min_recheck_seconds))
        self.timeout_s = max(1.0, float(timeout_s))
        self._transport = transport
        self._network_probe = network_probe

    def _build_result_from_release(
        self,
        release_data: dict[str, Any],
        *,
        current_version: str,
        ignored_version: str,
        from_cache: bool,
        force: bool,
    ) -> UpdateCheckResult:
        raw_tag = str(release_data.get("tag_name") or "").strip()
        latest_sv = parse_semver(raw_tag)
        if latest_sv is None:
            return UpdateCheckResult(
                status="silent_error",
                current_version=current_version,
                from_cache=from_cache,
                error_detail=f"Tag non SemVer ignoré : {raw_tag!r}",
            )
        latest_str = str(latest_sv)
        assets = release_data.get("assets") if isinstance(release_data.get("assets"), list) else []
        chosen_asset, checksums_url = _select_platform_asset(assets)
        release_url = str(release_data.get("html_url") or "")
        release_notes = str(release_data.get("body") or "")[:4000]
        published_at = str(release_data.get("published_at") or "")

        if not is_newer_version(latest_str, current_version):
            return UpdateCheckResult(
                status="up_to_date",
                current_version=current_version,
                latest_version=latest_str,
                update_available=False,
                from_cache=from_cache,
                release_url=release_url,
                release_notes=release_notes,
                published_at=published_at,
                asset=chosen_asset,
                checksums_url=checksums_url,
            )

        if not force and ignored_version:
            cmp_ignored = compare_semver(latest_str, ignored_version)
            if cmp_ignored == 0 or latest_str == ignored_version.lstrip("vV").strip():
                return UpdateCheckResult(
                    status="ignored",
                    current_version=current_version,
                    latest_version=latest_str,
                    update_available=False,
                    from_cache=from_cache,
                    release_url=release_url,
                    release_notes=release_notes,
                    published_at=published_at,
                    asset=chosen_asset,
                    checksums_url=checksums_url,
                )

        return UpdateCheckResult(
            status="update_available",
            current_version=current_version,
            latest_version=latest_str,
            update_available=True,
            from_cache=from_cache,
            release_url=release_url,
            release_notes=release_notes,
            published_at=published_at,
            asset=chosen_asset,
            checksums_url=checksums_url,
        )

    def check_for_update(
        self,
        *,
        current_version: str = __version__,
        ignored_version: str = "",
        force: bool = False,
        allow_prerelease: bool = False,
        now_ts: Optional[float] = None,
    ) -> UpdateCheckResult:
        """Vérifie la dernière release GitHub. Ne lève jamais d'exception."""
        now = float(now_ts if now_ts is not None else time.time())
        cache = _read_cache_file(self.cache_path)
        cache_matches = (
            cache.get("repo") == self.repo
            and bool(cache.get("allow_prerelease", False)) == bool(allow_prerelease)
        )
        cached_release = (
            cache.get("release") if (cache_matches and isinstance(cache.get("release"), dict)) else None
        )
        last_checked = float(cache.get("last_checked_ts") or 0.0) if cache_matches else 0.0
        cached_etag = str(cache.get("etag") or "").strip() if cache_matches else ""

        # 1. Cache frais (< interval_hours, ou garde anti-rafale min_recheck_seconds si 0)
        effective_cooldown_s = (
            self.interval_hours * 3600.0 if self.interval_hours > 0 else self.min_recheck_seconds
        )
        if not force and cached_release and last_checked > 0:
            if (now - last_checked) < effective_cooldown_s:
                return self._build_result_from_release(
                    cached_release,
                    current_version=current_version,
                    ignored_version=ignored_version,
                    from_cache=True,
                    force=False,
                )

        # 2. Hors-ligne détecté -> 100 % silencieux
        if self._network_probe is not None:
            try:
                if not self._network_probe.is_online():
                    return UpdateCheckResult(
                        status="silent_error",
                        current_version=current_version,
                        error_detail="offline",
                    )
            except Exception:
                pass

        # 3. Appel HTTP court avec ETag
        endpoint = (
            f"{self.api_base_url}/repos/{self.repo}/releases"
            if allow_prerelease
            else f"{self.api_base_url}/repos/{self.repo}/releases/latest"
        )
        headers: dict[str, str] = {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Tuxthographe/{current_version}",
        }
        if cached_etag:
            headers["If-None-Match"] = cached_etag

        client_kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(self.timeout_s, connect=self.timeout_s, read=self.timeout_s),
            "follow_redirects": True,
        }
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        try:
            with httpx.Client(**client_kwargs) as client:
                resp = client.get(endpoint, headers=headers)
        except Exception as exc:
            return UpdateCheckResult(
                status="silent_error",
                current_version=current_version,
                error_detail=type(exc).__name__,
            )

        if resp.status_code == 304 and cached_release:
            cache["repo"] = self.repo
            cache["allow_prerelease"] = bool(allow_prerelease)
            cache["last_checked_ts"] = now
            _write_cache_file(self.cache_path, cache)
            return self._build_result_from_release(
                cached_release,
                current_version=current_version,
                ignored_version=ignored_version,
                from_cache=True,
                force=force,
            )

        if resp.status_code != 200:
            return UpdateCheckResult(
                status="silent_error",
                current_version=current_version,
                error_detail=f"http_{resp.status_code}",
            )

        try:
            payload = resp.json()
        except Exception:
            return UpdateCheckResult(
                status="silent_error",
                current_version=current_version,
                error_detail="invalid_json",
            )

        release_obj: Optional[dict[str, Any]] = None
        if isinstance(payload, dict):
            release_obj = payload
        elif isinstance(payload, list):
            best_sv: Optional[SemVer] = None
            for entry in payload:
                if not isinstance(entry, dict) or entry.get("draft"):
                    continue
                if not allow_prerelease and entry.get("prerelease"):
                    continue
                entry_sv = parse_semver(str(entry.get("tag_name") or ""))
                if entry_sv is None:
                    continue
                if best_sv is None or entry_sv > best_sv:
                    best_sv = entry_sv
                    release_obj = entry
        if release_obj is None:
            return UpdateCheckResult(
                status="silent_error",
                current_version=current_version,
                error_detail="no_release",
            )

        new_etag = resp.headers.get("etag", "").strip() or cached_etag
        _write_cache_file(
            self.cache_path,
            {
                "repo": self.repo,
                "allow_prerelease": bool(allow_prerelease),
                "last_checked_ts": now,
                "etag": new_etag,
                "release": release_obj,
            },
        )
        return self._build_result_from_release(
            release_obj,
            current_version=current_version,
            ignored_version=ignored_version,
            from_cache=False,
            force=force,
        )

    def schedule_startup_check(
        self,
        *,
        delay_s: float = 5.0,
        current_version: str = __version__,
        ignored_version: str = "",
        allow_prerelease: bool = False,
        on_result: Optional[Callable[[UpdateCheckResult], None]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> threading.Thread:
        """Programme une vérification asynchrone différée (~5 s après ouverture)."""

        def _worker() -> None:
            if cancel_event is not None:
                if cancel_event.wait(timeout=max(0.0, float(delay_s))):
                    return
            elif delay_s > 0:
                time.sleep(delay_s)
            res = self.check_for_update(
                current_version=current_version,
                ignored_version=ignored_version,
                allow_prerelease=allow_prerelease,
            )
            if on_result is not None:
                try:
                    on_result(res)
                except Exception:
                    pass

        thread = threading.Thread(target=_worker, name="tux-update-check", daemon=True)
        thread.start()
        return thread

    def _fetch_checksum_for_asset(self, checksums_url: str, asset_name: str) -> str:
        if not checksums_url:
            return ""
        client_kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(self.timeout_s, connect=self.timeout_s, read=self.timeout_s),
            "follow_redirects": True,
        }
        if self._transport is not None:
            client_kwargs["transport"] = self._transport
        try:
            with httpx.Client(**client_kwargs) as client:
                resp = client.get(checksums_url, headers={"User-Agent": f"Tuxthographe/{__version__}"})
            if resp.status_code != 200:
                return ""
            sums = parse_sha256sums(resp.text)
            return sums.get(asset_name) or sums.get(os.path.basename(asset_name)) or ""
        except Exception:
            return ""

    def download_verified_update(
        self,
        result: UpdateCheckResult,
        dest_dir: Path,
        *,
        allow_metered: bool = False,
        require_sha256: bool = True,
        expected_sha256: str = "",
        on_progress: Optional[Callable[[DownloadProgress], None]] = None,
        handle: Optional[DownloadHandle] = None,
    ) -> Path:
        """Télécharge l'asset de mise à jour avec garde 4G/limitée et vérification SHA-256 obligatoire."""
        if result.asset is None:
            raise ModelDownloadError("Aucun installateur compatible n'a été trouvé pour cette mise à jour.")
        asset = result.asset
        safe_name = Path(asset.name).name
        if (
            not safe_name
            or safe_name in (".", "..")
            or safe_name != asset.name
            or "/" in asset.name
            or "\\" in asset.name
        ):
            raise ModelDownloadError("Nom de fichier de mise à jour invalide.")
        sha = (expected_sha256 or asset.sha256 or "").strip().lower()
        if not sha and result.checksums_url:
            sha = self._fetch_checksum_for_asset(result.checksums_url, safe_name)
        if require_sha256 and not _SHA256_HEX_RE.fullmatch(sha):
            raise ChecksumMismatchError(expected="sha256_invalide_ou_manquant", actual="")

        downloader = ModelDownloader(
            network_probe=self._network_probe,
            transport=self._transport,
        )
        dest_path = Path(dest_dir) / safe_name
        return downloader.download(
            asset.download_url,
            dest_path,
            item_id=safe_name,
            expected_size_bytes=asset.size_bytes,
            expected_sha256=sha,
            allow_metered=allow_metered,
            handle=handle,
            on_progress=on_progress,
        )


def ignore_update_version(
    config: AppConfig,
    version: str,
    config_path: Optional[Path] = None,
) -> None:
    """Enregistre une version ignorée afin de ne plus la reproposer au démarrage."""
    clean = (version or "").strip()
    sv = parse_semver(clean)
    config.ignored_update_version = str(sv) if sv is not None else clean
    save_config(config, config_path)


# ─── Fonctions historiques de détection / lancement local (rétrocompat) ──────

def get_install_metadata_path() -> Path:
    """Retourne le chemin du fichier de métadonnées d'installation (`source.json` / `install_source.json`)."""
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
        return base / APP_NAME / "source.json"
    return get_config_path().parent / "install_source.json"


def load_install_metadata(path: Optional[Path] = None) -> dict[str, Any]:
    """Charge les métadonnées d'installation si elles existent."""
    meta_path = path or get_install_metadata_path()
    if not meta_path.exists():
        return {}
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8-sig"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def read_version_from_dir(source_dir: Path) -> Optional[str]:
    """Extrait `__version__` depuis `<source_dir>/tuxthographe/__init__.py` sans importer le module."""
    init_file = source_dir / "tuxthographe" / "__init__.py"
    if not init_file.exists():
        return None
    try:
        content = init_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    match = _VERSION_RE.search(content)
    return match.group(1).strip() if match else None


def get_install_status(metadata_path: Optional[Path] = None) -> dict[str, Any]:
    """Retourne l'état courant de l'installation et si une mise à jour locale est disponible."""
    meta = load_install_metadata(metadata_path)
    frozen = bool(getattr(sys, "frozen", False))
    current_root = Path(sys.executable).resolve().parent if frozen else Path(__file__).resolve().parent.parent
    install_dir_raw = str(meta.get("install_dir") or "").strip()
    source_dir_raw = str(meta.get("source_dir") or "").strip()
    mode = str(meta.get("mode") or "")

    is_installed = False
    if install_dir_raw:
        try:
            install_root = Path(install_dir_raw).resolve()
            is_installed = current_root == install_root or install_root in current_root.parents
        except OSError:
            is_installed = False
    elif frozen:
        is_installed = True
        install_dir_raw = str(current_root)
        mode = "windows_frozen" if sys.platform == "win32" else ("linux_frozen" if sys.platform.startswith("linux") else "frozen")

    source_version: Optional[str] = None
    if source_dir_raw:
        src_path = Path(source_dir_raw)
        if src_path.exists() and src_path.is_dir():
            source_version = read_version_from_dir(src_path)

    update_available = bool(source_version and is_newer_version(source_version, __version__))
    return {
        "is_installed": is_installed,
        "current_version": __version__,
        "install_dir": install_dir_raw,
        "source_dir": source_dir_raw,
        "source_version": source_version or "",
        "installed_at": str(meta.get("installed_at") or ""),
        "mode": mode,
        "frozen": frozen,
        "update_available": update_available,
    }


def download_and_launch_github_update(
    update_info: UpdateCheckResult,
    *,
    dest_dir: Optional[Path] = None,
    allow_metered: bool = False,
    network_probe: Optional[NetworkProbe] = None,
    transport: Optional[httpx.BaseTransport] = None,
    on_progress: Optional[Callable[[DownloadProgress], None]] = None,
    handle: Optional[DownloadHandle] = None,
    launch: bool = True,
) -> tuple[bool, str, Optional[Path]]:
    """Télécharge une mise à jour GitHub vérifiée SHA-256 et lance l'installateur `.exe` sous Windows."""
    import tempfile

    target_dir = Path(dest_dir) if dest_dir is not None else (Path(tempfile.gettempdir()) / "Tuxthographe-updates")
    checker = GitHubUpdateChecker(
        transport=transport,
        network_probe=network_probe,
    )
    try:
        downloaded = checker.download_verified_update(
            update_info,
            target_dir,
            allow_metered=allow_metered,
            require_sha256=True,
            on_progress=on_progress,
            handle=handle,
        )
    except ChecksumMismatchError:
        return (False, "Vérification SHA-256 échouée : fichier rejeté par sécurité.", None)
    except ModelDownloadError as exc:
        return (False, str(exc), None)
    except Exception as exc:
        return (False, f"Téléchargement impossible : {str(exc)[:120]}", None)

    if launch and sys.platform == "win32" and downloaded.suffix.lower() == ".exe":
        try:
            subprocess.Popen([str(downloaded)], close_fds=True)
            return (True, f"Installateur vérifié et lancé ({downloaded.name}).", downloaded)
        except Exception as exc:
            return (False, f"Fichier téléchargé mais impossible de le lancer : {str(exc)[:120]}", downloaded)

    return (True, f"Mise à jour vérifiée et enregistrée : {downloaded}", downloaded)


def _find_linux_terminal() -> Optional[list[str]]:
    for term, flag in (
        ("kitty", "-e"),
        ("alacritty", "-e"),
        ("wezterm", "start"),
        ("foot", "-e"),
        ("konsole", "-e"),
        ("gnome-terminal", "--"),
        ("xfce4-terminal", "-x"),
        ("xterm", "-e"),
    ):
        if shutil.which(term):
            return [term, flag]
    return None


def launch_updater(source_dir: Optional[Path] = None) -> tuple[bool, str]:
    """Lance le script de mise à jour adapté à la plateforme courante.

    - Windows 11 : ouvre une console PowerShell lançant `install_windows.ps1 -Mode Update`.
    - Linux / NixOS : exécute `~/.local/bin/tuxthographe-update` (ou `install_nixos.sh --update`).
    """
    status = get_install_status()
    project_root = Path(__file__).resolve().parent.parent

    if sys.platform == "win32":
        candidates: list[Path] = []
        if status.get("install_dir"):
            candidates.append(Path(str(status["install_dir"])) / "install_windows.ps1")
        candidates.append(project_root / "installers" / "windows" / "install_windows.ps1")
        script_path = next((p for p in candidates if p.exists()), None)
        if script_path is None:
            return (False, "Script install_windows.ps1 introuvable.")

        mode = "Update" if status.get("is_installed") or (
            status.get("install_dir") and Path(str(status["install_dir"])).exists()
        ) else "Install"
        cmd = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-Mode",
            mode,
        ]
        if source_dir is not None:
            cmd += ["-SourceDir", str(source_dir)]
        elif mode == "Install":
            cmd += ["-SourceDir", str(project_root)]

        try:
            creation_flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            subprocess.Popen(cmd, creationflags=creation_flags)
            verb = "Mise à jour" if mode == "Update" else "Installation"
            return (True, f"{verb} lancée dans une fenêtre PowerShell…")
        except Exception as exc:
            return (False, f"Impossible de lancer le script PowerShell : {exc}")

    if sys.platform.startswith("linux"):
        update_bin = Path.home() / ".local" / "bin" / "tuxthographe-update"
        fallback_script = project_root / "installers" / "nixos" / "install_nixos.sh"
        if update_bin.exists() and os.access(update_bin, os.X_OK):
            cmd = [str(update_bin)]
        elif fallback_script.exists():
            cmd = ["bash", str(fallback_script), "--update"]
        else:
            return (False, "Script de mise à jour NixOS introuvable.")

        if source_dir is not None:
            cmd.append(str(source_dir))

        term = _find_linux_terminal()
        try:
            if term is not None:
                shell_cmd = " ".join(shlex.quote(c) for c in cmd)
                if term[0] in ("gnome-terminal", "wezterm"):
                    subprocess.Popen([*term, *cmd])
                else:
                    subprocess.Popen([*term, "bash", "-c", f"{shell_cmd}; echo; read -rp 'Appuie sur Entrée pour fermer...' _"])
                return (True, "Mise à jour NixOS lancée dans un terminal…")
            log_path = get_config_path().parent / "update.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("ab") as lf:
                subprocess.Popen(cmd, stdout=lf, stderr=lf, start_new_session=True)
            return (True, f"Mise à jour lancée en arrière-plan (log : {log_path}).")
        except Exception as exc:
            return (False, f"Impossible de lancer la mise à jour NixOS : {exc}")

    return (False, "Mise à jour automatique non supportée sur cet OS.")
