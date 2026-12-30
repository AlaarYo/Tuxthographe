"""Téléchargeur résilient de modèles locaux (.part, reprise Range, SHA-256, 4G, disque) & gestion stockage."""

from __future__ import annotations

import ctypes
import hashlib
import logging
import shutil
import sys
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import httpx

from tuxthographe.core.network_probe import NetworkProbe, NetworkStatus

log = logging.getLogger("tuxthographe.model_downloader")

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


def _set_prevent_sleep(prevent: bool) -> None:
    """Empêche la mise en veille système sous Windows pendant un téléchargement lourd."""
    if sys.platform != "win32":
        return
    try:
        flags = (_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED) if prevent else _ES_CONTINUOUS
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


class ModelDownloadError(RuntimeError):
    """Erreur générique de téléchargement ou de stockage local."""


class MeteredConnectionBlockedError(ModelDownloadError):
    """Levée lorsque le téléchargement est bloqué sur une connexion 4G/limitée/payante."""

    def __init__(self, size_bytes: int, network_status: Optional[NetworkStatus] = None) -> None:
        self.size_bytes = int(size_bytes or 0)
        self.network_status = network_status
        size_label = format_bytes_fr(self.size_bytes)
        reason = (
            network_status.summary_fr
            if (network_status and network_status.summary_fr)
            else "Connexion limitée / forfait mobile détecté."
        )
        super().__init__(
            f"{reason} Téléchargement de {size_label} mis en pause pour éviter une consommation de forfait. "
            "Autorise explicitement ce téléchargement pour continuer."
        )


class InsufficientDiskSpaceError(ModelDownloadError):
    """Levée lorsque l'espace disque disponible est insuffisant."""

    def __init__(self, required_bytes: int, available_bytes: int) -> None:
        self.required_bytes = int(required_bytes)
        self.available_bytes = int(available_bytes)
        super().__init__(
            f"Espace disque insuffisant : {format_bytes_fr(self.required_bytes)} requis, "
            f"{format_bytes_fr(self.available_bytes)} disponibles."
        )


class ChecksumMismatchError(ModelDownloadError):
    """Levée lorsque l'empreinte SHA-256 du fichier téléchargé ne correspond pas."""

    def __init__(self, expected: str, actual: str) -> None:
        self.expected = expected
        self.actual = actual
        super().__init__(
            "Le fichier téléchargé semble corrompu (empreinte de vérification incorrecte). "
            "Il a été supprimé par sécurité : relance le téléchargement."
        )


class DownloadPausedError(ModelDownloadError):
    """Signal de pause propre (le fichier `.part` est conservé pour reprise)."""


class DownloadCancelledError(ModelDownloadError):
    """Signal d'annulation propre (le fichier `.part` est supprimé)."""


@dataclass
class DownloadProgress:
    """Instantane de progression d'un téléchargement."""

    item_id: str = ""
    downloaded_bytes: int = 0
    total_bytes: int = 0
    percent: float = 0.0
    speed_mb_s: float = 0.0
    eta_seconds: Optional[float] = None
    status: str = "downloading"  # "downloading" | "verifying" | "paused" | "cancelled" | "completed"
    resumed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DownloadHandle:
    """Contrôle thread-safe (Pause / Annuler) d'un téléchargement actif."""

    def __init__(self) -> None:
        self._pause = threading.Event()
        self._cancel = threading.Event()

    def pause(self) -> None:
        self._pause.set()

    def cancel(self) -> None:
        self._cancel.set()

    def reset_pause(self) -> None:
        self._pause.clear()

    @property
    def is_paused(self) -> bool:
        return self._pause.is_set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel.is_set()


def format_bytes_fr(size_bytes: int) -> str:
    """Formate une taille en octets en chaîne lisible française (Mo / Go)."""
    val = max(0, int(size_bytes or 0))
    if val >= 1024 ** 3:
        return f"{val / (1024 ** 3):.2f} Go".replace(".", ",")
    if val >= 1024 ** 2:
        return f"{val / (1024 ** 2):.1f} Mo".replace(".", ",")
    if val >= 1024:
        return f"{val / 1024:.0f} Ko"
    return f"{val} o"


def compute_file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Calcule l'empreinte SHA-256 hexadécimale en minuscules d'un fichier."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest().lower()


def _existing_ancestor(path: Path) -> Path:
    cur = path
    try:
        cur = path.expanduser().resolve()
    except OSError:
        cur = path.expanduser()
    while not cur.exists():
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    return cur


class ModelDownloader:
    """Téléchargeur HTTP streaming résilient avec reprise `.part`, SHA-256, garde 4G et disque."""

    def __init__(
        self,
        *,
        network_probe: Optional[NetworkProbe] = None,
        disk_usage_fn: Optional[Callable[[Any], Any]] = None,
        chunk_size: int = 262144,
        safety_margin_bytes: int = 32 * 1024 * 1024,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self.network_probe = network_probe
        self._disk_usage_fn = disk_usage_fn or shutil.disk_usage
        self._chunk_size = max(4096, int(chunk_size))
        self._safety_margin_bytes = max(0, int(safety_margin_bytes))
        self._transport = transport

    def _check_metered(self, size_bytes: int, allow_metered: bool) -> None:
        if allow_metered or self.network_probe is None:
            return
        status = self.network_probe.get_status(force_refresh=True)
        if status.metered:
            raise MeteredConnectionBlockedError(size_bytes=size_bytes, network_status=status)

    def _check_disk_space(self, dest_path: Path, remaining_bytes: int) -> None:
        if remaining_bytes <= 0:
            return
        target_dir = _existing_ancestor(dest_path.parent)
        try:
            usage = self._disk_usage_fn(target_dir)
            free_bytes = int(usage.free)
        except OSError:
            return
        margin = min(self._safety_margin_bytes, max(1024 * 1024, remaining_bytes // 10))
        required = remaining_bytes + margin
        if free_bytes < required:
            raise InsufficientDiskSpaceError(required_bytes=required, available_bytes=free_bytes)

    def download(
        self,
        url: str,
        dest_path: Path,
        *,
        item_id: str = "",
        expected_size_bytes: int = 0,
        expected_sha256: str = "",
        allow_metered: bool = False,
        handle: Optional[DownloadHandle] = None,
        on_progress: Optional[Callable[[DownloadProgress], None]] = None,
        timeout_s: float = 60.0,
        max_retries: int = 4,
    ) -> Path:
        """Télécharge `url` vers `dest_path` de façon atomique, résiliente (reprise auto Range) et vérifiée."""
        dest = Path(dest_path)
        expected_hash = (expected_sha256 or "").strip().lower()
        item_label = item_id or dest.name
        log.info("Début téléchargement %s (%s octets attendus)", item_label, expected_size_bytes)

        _set_prevent_sleep(True)
        try:
            attempts = max(1, int(max_retries) + 1)
            last_exc: Optional[Exception] = None
            for attempt in range(attempts):
                if attempt > 0 and handle is not None:
                    if handle.is_cancelled:
                        raise DownloadCancelledError("Téléchargement annulé.")
                    if handle.is_paused:
                        raise DownloadPausedError("Téléchargement mis en pause.")
                try:
                    return self._download_once(
                        url,
                        dest,
                        item_label=item_label,
                        expected_size_bytes=expected_size_bytes,
                        expected_hash=expected_hash,
                        allow_metered=allow_metered,
                        handle=handle,
                        on_progress=on_progress,
                        timeout_s=timeout_s,
                    )
                except (
                    DownloadPausedError,
                    DownloadCancelledError,
                    MeteredConnectionBlockedError,
                    InsufficientDiskSpaceError,
                    ChecksumMismatchError,
                ):
                    raise
                except ModelDownloadError as exc:
                    last_exc = exc
                    status_code = int(getattr(exc, "status_code", 0) or 0)
                    if status_code in (400, 401, 403, 404, 410):
                        log.error("Échec définitif téléchargement %s (HTTP %s): %s", item_label, status_code, exc)
                        raise
                    if attempt + 1 >= attempts:
                        log.error("Échec téléchargement %s après %d tentatives: %s", item_label, attempts, exc)
                        raise
                    delay = min(8.0, 1.5 * (attempt + 1))
                    log.warning(
                        "Coupure téléchargement %s (tentative %d/%d), reprise Range dans %.1fs: %s",
                        item_label,
                        attempt + 1,
                        attempts,
                        delay,
                        exc,
                    )
                    time.sleep(delay)
            assert last_exc is not None
            raise last_exc
        finally:
            _set_prevent_sleep(False)

    def _download_once(
        self,
        url: str,
        dest: Path,
        *,
        item_label: str,
        expected_size_bytes: int,
        expected_hash: str,
        allow_metered: bool,
        handle: Optional[DownloadHandle],
        on_progress: Optional[Callable[[DownloadProgress], None]],
        timeout_s: float,
    ) -> Path:

        # 1. Déjà présent et intègre
        if dest.exists() and dest.is_file():
            if not expected_hash:
                return dest
            try:
                if compute_file_sha256(dest) == expected_hash:
                    if on_progress:
                        sz = dest.stat().st_size
                        on_progress(
                            DownloadProgress(
                                item_id=item_label,
                                downloaded_bytes=sz,
                                total_bytes=sz,
                                percent=100.0,
                                status="completed",
                            )
                        )
                    return dest
            except OSError:
                pass

        # 2. Garde connexion 4G / limitée / payante
        part_path = dest.with_name(dest.name + ".part")
        existing_offset = part_path.stat().st_size if part_path.exists() else 0
        est_remaining = max(0, int(expected_size_bytes or 0) - existing_offset) if expected_size_bytes else 0
        self._check_metered(est_remaining or int(expected_size_bytes or 0), allow_metered)

        # 3. Garde espace disque
        self._check_disk_space(dest, est_remaining or int(expected_size_bytes or 0))
        dest.parent.mkdir(parents=True, exist_ok=True)

        headers: dict[str, str] = {"User-Agent": "Tuxthographe/0.5"}
        resumed = False
        if existing_offset > 0:
            headers["Range"] = f"bytes={existing_offset}-"

        def _emit(
            downloaded: int,
            total: int,
            status: str,
            speed: float = 0.0,
            eta: Optional[float] = None,
            is_resumed: bool = False,
        ) -> None:
            if not on_progress:
                return
            pct = (downloaded / total * 100.0) if total > 0 else 0.0
            on_progress(
                DownloadProgress(
                    item_id=item_label,
                    downloaded_bytes=downloaded,
                    total_bytes=total,
                    percent=round(min(100.0, pct), 1),
                    speed_mb_s=round(speed, 2),
                    eta_seconds=(round(eta, 1) if eta is not None else None),
                    status=status,
                    resumed=is_resumed,
                )
            )

        client_kwargs: dict[str, Any] = {
            "follow_redirects": True,
            "timeout": httpx.Timeout(timeout_s, connect=15.0, read=timeout_s),
        }
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        total_bytes = int(expected_size_bytes or 0)
        downloaded = existing_offset
        session_start_bytes = 0
        t_start = time.monotonic()

        try:
            with httpx.Client(**client_kwargs) as client:
                with client.stream("GET", url, headers=headers) as resp:
                    if resp.status_code == 416 and existing_offset > 0:
                        # Le `.part` est déjà complet ou plus grand que le fichier distant
                        if expected_hash and compute_file_sha256(part_path) == expected_hash:
                            part_path.replace(dest)
                            _emit(existing_offset, existing_offset, "completed", is_resumed=True)
                            return dest
                        part_path.unlink(missing_ok=True)
                        return self._download_once(
                            url,
                            dest,
                            item_label=item_label,
                            expected_size_bytes=expected_size_bytes,
                            expected_hash=expected_hash,
                            allow_metered=allow_metered,
                            handle=handle,
                            on_progress=on_progress,
                            timeout_s=timeout_s,
                        )

                    if resp.status_code >= 400:
                        err = ModelDownloadError(f"Erreur serveur HTTP {resp.status_code} lors du téléchargement.")
                        setattr(err, "status_code", resp.status_code)
                        raise err

                    if resp.status_code == 206 and existing_offset > 0:
                        content_range = resp.headers.get("content-range", "")
                        range_start: Optional[int] = None
                        if content_range.lower().startswith("bytes ") and "-" in content_range:
                            start_tok = content_range[6:].split("-", 1)[0].strip()
                            if start_tok.isdigit():
                                range_start = int(start_tok)
                        if range_start is not None and range_start != existing_offset:
                            if range_start == 0:
                                mode = "wb"
                                downloaded = 0
                                resumed = False
                            else:
                                raise ModelDownloadError(
                                    f"Offset de reprise incohérent renvoyé par le serveur ({range_start} != {existing_offset})."
                                )
                        else:
                            resumed = True
                            mode = "ab"
                        if "/" in content_range:
                            tail = content_range.rsplit("/", 1)[-1].strip()
                            if tail.isdigit():
                                total_bytes = int(tail)
                        elif not total_bytes:
                            cl = resp.headers.get("content-length", "")
                            if cl.isdigit():
                                total_bytes = (existing_offset if resumed else 0) + int(cl)
                    else:
                        # Serveur ne supporte pas Range -> repart proprement de 0
                        mode = "wb"
                        downloaded = 0
                        resumed = False
                        cl = resp.headers.get("content-length", "")
                        if cl.isdigit():
                            total_bytes = int(cl)
                        if total_bytes > 0:
                            self._check_disk_space(dest, total_bytes)

                    last_emit = 0.0
                    with part_path.open(mode) as fh:
                        for chunk in resp.iter_bytes(chunk_size=self._chunk_size):
                            if handle is not None:
                                if handle.is_cancelled:
                                    fh.close()
                                    part_path.unlink(missing_ok=True)
                                    _emit(downloaded, total_bytes, "cancelled", is_resumed=resumed)
                                    raise DownloadCancelledError("Téléchargement annulé.")
                                if handle.is_paused:
                                    fh.flush()
                                    _emit(downloaded, total_bytes, "paused", is_resumed=resumed)
                                    raise DownloadPausedError("Téléchargement mis en pause.")
                            if not chunk:
                                continue
                            fh.write(chunk)
                            downloaded += len(chunk)
                            session_start_bytes += len(chunk)
                            now = time.monotonic()
                            if now - last_emit >= 0.08 or (total_bytes and downloaded >= total_bytes):
                                elapsed = max(0.001, now - t_start)
                                speed_bps = session_start_bytes / elapsed
                                speed_mb_s = speed_bps / (1024 * 1024)
                                eta = ((total_bytes - downloaded) / speed_bps) if (total_bytes > downloaded and speed_bps > 0) else None
                                _emit(downloaded, total_bytes, "downloading", speed_mb_s, eta, resumed)
                                last_emit = now
        except (DownloadPausedError, DownloadCancelledError, ModelDownloadError):
            raise
        except httpx.HTTPError as exc:
            raise ModelDownloadError(f"Coupure réseau pendant le téléchargement : {exc}") from exc

        if total_bytes > 0 and downloaded < total_bytes:
            raise ModelDownloadError(
                f"Téléchargement incomplet ({downloaded}/{total_bytes} octets) — relance pour reprendre."
            )

        # 4. Vérification SHA-256 obligatoire si fournie
        if expected_hash:
            _emit(downloaded, total_bytes or downloaded, "verifying", is_resumed=resumed)
            actual_hash = compute_file_sha256(part_path)
            if actual_hash != expected_hash:
                part_path.unlink(missing_ok=True)
                raise ChecksumMismatchError(expected=expected_hash, actual=actual_hash)

        # 5. Remplacement atomique
        part_path.replace(dest)
        _emit(downloaded, total_bytes or downloaded, "completed", is_resumed=resumed)
        return dest


# ─── Helpers de gestion du dossier de stockage ──────────────────────────────

def get_storage_usage(models_dir: Path) -> dict[str, Any]:
    """Retourne l'usage disque du dossier modèles et l'espace libre du volume."""
    target = Path(models_dir).expanduser()
    files: list[dict[str, Any]] = []
    total_bytes = 0
    if target.exists():
        for entry in sorted(target.rglob("*")):
            if entry.is_file():
                try:
                    sz = entry.stat().st_size
                except OSError:
                    continue
                total_bytes += sz
                files.append({"relpath": str(entry.relative_to(target)), "size_bytes": sz})
    try:
        free_bytes = int(shutil.disk_usage(_existing_ancestor(target)).free)
    except OSError:
        free_bytes = 0
    return {
        "models_dir": str(target),
        "total_bytes": total_bytes,
        "total_label": format_bytes_fr(total_bytes),
        "free_bytes": free_bytes,
        "free_label": format_bytes_fr(free_bytes),
        "file_count": len(files),
        "files": files,
    }


def move_models_directory(
    src_dir: Path,
    dst_dir: Path,
    *,
    disk_usage_fn: Optional[Callable[[Any], Any]] = None,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> dict[str, Any]:
    """Déplace proprement tous les modèles d'un dossier vers un autre (inter-volumes supporté)."""
    src = Path(src_dir).expanduser().resolve()
    dst = Path(dst_dir).expanduser().resolve()
    if src == dst:
        return {"moved_files": 0, "moved_bytes": 0, "src": str(src), "dst": str(dst)}
    try:
        dst.relative_to(src)
        raise ModelDownloadError("Le dossier de destination ne peut pas être à l'intérieur du dossier source.")
    except ValueError:
        pass
    if not src.exists():
        dst.mkdir(parents=True, exist_ok=True)
        return {"moved_files": 0, "moved_bytes": 0, "src": str(src), "dst": str(dst)}

    items = [p for p in src.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in items)
    usage_fn = disk_usage_fn or shutil.disk_usage
    try:
        free_bytes = int(usage_fn(_existing_ancestor(dst)).free)
        if total_bytes > 0 and free_bytes < total_bytes + 16 * 1024 * 1024:
            raise InsufficientDiskSpaceError(required_bytes=total_bytes + 16 * 1024 * 1024, available_bytes=free_bytes)
    except InsufficientDiskSpaceError:
        raise
    except OSError:
        pass

    dst.mkdir(parents=True, exist_ok=True)
    moved_bytes = 0
    for item in items:
        rel = item.relative_to(src)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)
        moved_bytes += item.stat().st_size
        if on_progress:
            on_progress(moved_bytes, total_bytes)

    # Supprime les fichiers source uniquement après copie intégrale réussie
    shutil.rmtree(src)
    return {"moved_files": len(items), "moved_bytes": moved_bytes, "src": str(src), "dst": str(dst)}


def delete_local_models(models_dir: Path, target_relpath: Optional[str] = None) -> int:
    """Supprime tous les modèles locaux ou une cible relative précise. Retourne les octets libérés."""
    base = Path(models_dir).expanduser().resolve()
    if not base.exists():
        return 0
    if target_relpath:
        target = (base / target_relpath).resolve()
        if target == base:
            raise ModelDownloadError("Chemin de suppression invalide (cible égale au dossier racine).")
        try:
            target.relative_to(base)
        except ValueError as exc:
            raise ModelDownloadError("Chemin de suppression invalide (hors du dossier modèles).") from exc
        if not target.exists():
            return 0
        if target.is_file():
            freed = target.stat().st_size
            target.unlink()
            return freed
        freed = sum(p.stat().st_size for p in target.rglob("*") if p.is_file())
        shutil.rmtree(target)
        return freed

    freed = sum(p.stat().st_size for p in base.rglob("*") if p.is_file())
    shutil.rmtree(base)
    return freed
