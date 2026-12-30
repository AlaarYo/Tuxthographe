"""Signaux sonores discrets d'accessibilité (multi-OS, non-bloquants, zéro dépendance)."""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading

_VALID_KINDS = frozenset({"success", "warning", "error", "info"})

_LINUX_SOUND_IDS = {
    "success": "message-new-instant",
    "warning": "dialog-warning",
    "error": "dialog-error",
    "info": "dialog-information",
}


def _play_sync(kind: str) -> None:
    if sys.platform == "win32":
        try:
            import winsound

            if kind == "success":
                winsound.MessageBeep(winsound.MB_OK)
            elif kind == "warning":
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            elif kind == "error":
                winsound.MessageBeep(winsound.MB_ICONHAND)
            else:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass
        return

    if sys.platform.startswith("linux"):
        player = shutil.which("canberra-gtk-play")
        if not player:
            return
        sound_id = _LINUX_SOUND_IDS.get(kind, "dialog-information")
        try:
            subprocess.run(
                [player, "-i", sound_id],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except Exception:
            pass


def play_feedback_sound(kind: str, enabled: bool = True) -> None:
    """Émet un signal sonore discret en arrière-plan sans jamais bloquer ni lever d'erreur."""
    if not enabled:
        return
    clean_kind = (kind or "").strip().lower()
    if clean_kind not in _VALID_KINDS:
        return
    try:
        t = threading.Thread(
            target=_play_sync,
            args=(clean_kind,),
            name="TuxAudioFeedback",
            daemon=True,
        )
        t.start()
    except Exception:
        pass
