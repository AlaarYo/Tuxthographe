"""Icône de la barre des tâches (System Tray) avec Tux Professeur et clic gauche Retour Test."""

from __future__ import annotations

import queue
from typing import Callable, Optional

from PIL import Image

from tuxthographe.icon_art import create_tux_icon

try:
    import pystray
except Exception:  # pragma: no cover - dépend du système Linux / headless
    pystray = None  # type: ignore[assignment]


class TrayManager:
    """Gère l'icône Tuxthographe dans la zone de notification (Windows / Linux)."""

    def __init__(
        self,
        ui_queue: "queue.Queue[tuple[str, object]]",
        is_paused: Callable[[], bool],
        test_mode: bool = True,
        on_before_feedback: Optional[Callable[[], object]] = None,
    ) -> None:
        self._ui_queue = ui_queue
        self._is_paused = is_paused
        self._test_mode = bool(test_mode)
        self._on_before_feedback = on_before_feedback
        self._state = "paused" if is_paused() else "ready"
        self._engine_label = ""
        self._icon = None
        self.started = False
        self.start_error = ""
        self._icons_cache: dict[str, Image.Image] = {
            "ready": create_tux_icon("ready", size=64, show_status_dot=True),
            "busy": create_tux_icon("busy", size=64, show_status_dot=True),
            "paused": create_tux_icon("paused", size=64, show_status_dot=True),
            "error": create_tux_icon("error", size=64, show_status_dot=True),
        }

    def _default_tooltip(self, state: str) -> str:
        mode_tag = " [TEST]" if self._test_mode else ""
        hint = " — Clic gauche : retour" if self._test_mode else ""
        eng_suffix = f" · {self._engine_label}" if self._engine_label and state != "paused" else ""
        labels = {
            "ready": f"Tuxthographe{mode_tag} — ✓ Prêt{eng_suffix}{hint}",
            "busy": f"Tuxthographe{mode_tag} — … Traitement en cours…{eng_suffix}",
            "paused": f"Tuxthographe{mode_tag} — ⏸ En pause{hint}",
            "error": f"Tuxthographe{mode_tag} — ✕ Erreur{eng_suffix}{hint}",
        }
        return labels.get(state, f"Tuxthographe{mode_tag}")

    def set_engine_label(self, label: str) -> None:
        self._engine_label = (label or "").strip()
        if self._icon is None:
            return
        try:
            self._icon.title = self._default_tooltip(self._state)
        except Exception:
            pass

    def _build_menu(self):
        if pystray is None:
            return None

        def on_feedback(icon, item) -> None:
            snapshot = None
            if callable(self._on_before_feedback):
                try:
                    snapshot = self._on_before_feedback()
                except Exception:
                    snapshot = None
            self._ui_queue.put(("open_feedback", snapshot))

        def on_open(icon, item) -> None:
            self._ui_queue.put(("open_window", None))

        def on_export(icon, item) -> None:
            self._ui_queue.put(("export_report", None))

        def on_toggle_pause(icon, item) -> None:
            self._ui_queue.put(("toggle_pause", None))

        def on_quit(icon, item) -> None:
            self._ui_queue.put(("quit_app", None))

        def pause_label(item) -> str:
            return "Reprendre" if self._is_paused() else "Mettre en pause"

        return pystray.Menu(
            pystray.MenuItem(
                "Retour test / Signaler un bug",
                on_feedback,
                default=self._test_mode,
            ),
            pystray.MenuItem(
                "Ouvrir Tuxthographe",
                on_open,
                default=not self._test_mode,
            ),
            pystray.MenuItem("Exporter le rapport de diagnostic", on_export),
            pystray.MenuItem(pause_label, on_toggle_pause),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quitter", on_quit),
        )

    def start(self) -> bool:
        if self._icon is not None:
            return True
        if pystray is None:
            self.started = False
            self.start_error = "pystray indisponible sur cet environnement."
            return False

        try:
            menu = self._build_menu()
            self._icon = pystray.Icon(
                "tuxthographe",
                self._icons_cache[self._state],
                self._default_tooltip(self._state),
                menu,
            )
            self._icon.run_detached()
            self.started = True
            self.start_error = ""
            return True
        except Exception as exc:
            self._icon = None
            self.started = False
            self.start_error = str(exc)
            return False

    def set_test_mode(self, enabled: bool) -> None:
        self._test_mode = bool(enabled)
        if self._icon is None:
            return
        try:
            self._icon.menu = self._build_menu()
            self._icon.title = self._default_tooltip(self._state)
            self._icon.update_menu()
        except Exception:
            pass

    def set_state(self, state: str, tooltip: str = "") -> None:
        if state not in self._icons_cache:
            state = "ready"
        self._state = state
        if self._icon is None:
            return
        try:
            self._icon.icon = self._icons_cache[state]
            self._icon.title = tooltip or self._default_tooltip(state)
            self._icon.update_menu()
        except Exception:
            pass

    def stop(self) -> None:
        icon = self._icon
        self._icon = None
        self.started = False
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass


__all__ = ["TrayManager", "create_tux_icon"]
