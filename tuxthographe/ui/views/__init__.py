"""Vues modulaires de l'interface Desktop Tuxthographe v0.5."""

from __future__ import annotations

from tuxthographe.ui.views.contexts_advanced import ContextsAdvancedView
from tuxthographe.ui.views.diagnostics import DiagnosticsView
from tuxthographe.ui.views.engines_keys import EnginesKeysView
from tuxthographe.ui.views.history import HistoryView
from tuxthographe.ui.views.home import HomeView
from tuxthographe.ui.views.local_ai import LocalAIPanel
from tuxthographe.ui.views.modes_advanced import ModesAdvancedView
from tuxthographe.ui.views.settings import SettingsView

__all__ = [
    "ContextsAdvancedView",
    "DiagnosticsView",
    "EnginesKeysView",
    "HistoryView",
    "HomeView",
    "LocalAIPanel",
    "ModesAdvancedView",
    "SettingsView",
]
