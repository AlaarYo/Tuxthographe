"""Résolution du contexte applicatif (application active, titre de fenêtre, URL, WM_CLASS)."""

from __future__ import annotations

from dataclasses import dataclass

from tuxthographe.config import ContextProfile, default_profiles

BROWSER_EXECUTABLES = frozenset(
    {
        # Windows
        "chrome.exe",
        "msedge.exe",
        "brave.exe",
        "opera.exe",
        "opera_gx.exe",
        "vivaldi.exe",
        "firefox.exe",
        "zen.exe",
        "arc.exe",
        "waterfox.exe",
        "librewolf.exe",
        # Linux / NixOS
        "chrome",
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "firefox",
        "firefox-esr",
        "brave",
        "brave-browser",
        "vivaldi",
        "vivaldi-bin",
        "opera",
        "zen",
        "zen-browser",
        "librewolf",
        "waterfox",
        "floorp",
        "qutebrowser",
        "epiphany",
        "microsoft-edge",
        "msedge",
    }
)


@dataclass
class WindowContext:
    """Métadonnées collectées sur la fenêtre active."""

    hwnd: int = 0
    exe_name: str = ""
    window_title: str = ""
    url: str = ""
    profile_id: str = "default"
    profile_label: str = "Général"
    profile_instruction: str = ""
    matched_keyword: str = ""
    wm_class: str = ""
    pid: int = 0

    @property
    def display_source(self) -> str:
        """Nom lisible de la source pour l'UI/toast."""
        exe = self.exe_name.strip()
        if self.url.strip():
            host = self.url.strip().split("://")[-1].split("/")[0]
            if host:
                return host
        if is_browser_exe(exe) and self.profile_id != "default":
            return self.profile_label
        if exe:
            return exe.removesuffix(".exe").removesuffix(".EXE")
        if self.wm_class.strip():
            return self.wm_class.strip()
        return self.profile_label


def is_browser_exe(exe_name: str) -> bool:
    """Retourne True si l'exécutable correspond à un navigateur connu (Windows ou Linux)."""
    return (exe_name or "").strip().lower() in BROWSER_EXECUTABLES


def resolve_profile_with_match(
    exe_name: str,
    window_title: str,
    url: str,
    profiles: list[ContextProfile],
    wm_class: str = "",
) -> tuple[ContextProfile, str]:
    """Trouve le meilleur profil de contexte et retourne aussi le mot-clé correspondant."""
    if not profiles:
        return (default_profiles()[-1], "")

    haystack = f"{exe_name or ''} {wm_class or ''} {window_title or ''} {url or ''}".lower()

    default_profile: ContextProfile | None = None
    for profile in profiles:
        if profile.id == "default":
            default_profile = profile
            continue
        for kw in profile.keywords:
            token = kw.strip().lower()
            if token and token in haystack:
                return (profile, token)

    if default_profile is not None:
        return (default_profile, "")
    return (profiles[-1], "")


def resolve_profile(
    exe_name: str,
    window_title: str,
    url: str,
    profiles: list[ContextProfile],
) -> ContextProfile:
    """Trouve le meilleur profil de contexte à partir des métadonnées de la fenêtre."""
    prof, _ = resolve_profile_with_match(exe_name, window_title, url, profiles)
    return prof


def build_window_context(
    hwnd: int,
    exe_name: str,
    window_title: str,
    url: str,
    profiles: list[ContextProfile],
    wm_class: str = "",
    pid: int = 0,
) -> WindowContext:
    """Construit un WindowContext complet avec profil résolu et mot-clé déclencheur."""
    profile, matched_kw = resolve_profile_with_match(
        exe_name,
        window_title,
        url,
        profiles,
        wm_class=wm_class,
    )
    return WindowContext(
        hwnd=hwnd,
        exe_name=exe_name or "",
        window_title=window_title or "",
        url=url or "",
        profile_id=profile.id,
        profile_label=profile.label,
        profile_instruction=profile.instruction,
        matched_keyword=matched_kw,
        wm_class=wm_class or "",
        pid=pid,
    )
