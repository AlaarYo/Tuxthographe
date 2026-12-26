"""Règles chirurgicales d'éligibilité Zéro Sélection (fix UIA Pane 50033 Electron)."""

from __future__ import annotations

ELECTRON_PANE_ALLOWED_EXES: frozenset[str] = frozenset(
    {
        # Windows
        "discord.exe",
        "discordptb.exe",
        "discordcanary.exe",
        "vesktop.exe",
        "antigravity.exe",
        "claude.exe",
        "slack.exe",
        "teams.exe",
        "ms-teams.exe",
        "element.exe",
        "whatsapp.exe",
        "telegram.exe",
        # Linux / WM_CLASS
        "discord",
        "discordptb",
        "discordcanary",
        "vesktop",
        "antigravity",
        "claude",
        "slack",
        "teams",
        "teams-for-linux",
        "element",
        "whatsapp",
        "whatsapp-for-linux",
        "telegram",
        "telegram-desktop",
    }
)

NEVER_ALLOW_PANE_EXES: frozenset[str] = frozenset(
    {
        "explorer.exe",
        "shellexperiencehost.exe",
        "searchhost.exe",
        "startmenuexperiencehost.exe",
    }
)


def should_allow_zero_selection_fallback(
    reason: str,
    exe_name: str,
    wm_class: str,
    profile_id: str,
    *,
    is_ide: bool = False,
) -> tuple[bool, str]:
    """Décide de manière chirurgicale si un fallback Zéro Sélection est sûr.

    Corrige le blocage `uia_type_50033` (Pane) sur Discord.exe / Antigravity.exe
    sans jamais autoriser `Ctrl+A` sur explorer.exe ni sur un navigateur hors
    profil `chat` ou `ai_prompt`.
    """
    reason_norm = (reason or "").strip().lower()
    exe_low = (exe_name or "").strip().lower()
    wm_low = (wm_class or "").strip().lower()
    prof_low = (profile_id or "").strip().lower()

    if reason_norm == "unknown" and prof_low == "chat":
        return (True, "unknown_chat_fallback")

    if reason_norm == "uia_type_50033":
        from tuxthographe.context import is_browser_exe

        if is_ide:
            return (False, "")
        if exe_low in NEVER_ALLOW_PANE_EXES or wm_low in NEVER_ALLOW_PANE_EXES:
            return (False, "")
        if is_browser_exe(exe_low) or is_browser_exe(wm_low):
            if prof_low in ("chat", "ai_prompt"):
                return (True, "uia_50033_browser_profile")
            return (False, "")
        if (
            exe_low in ELECTRON_PANE_ALLOWED_EXES
            or wm_low in ELECTRON_PANE_ALLOWED_EXES
            or prof_low in ("chat", "ai_prompt")
        ):
            return (True, "uia_50033_electron_fallback")
        return (False, "")

    return (False, "")
