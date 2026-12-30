"""Journalisation rotative discrète (sans jamais stocker de clé API ni de message complet)."""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_NAME = "Tuxthographe"
_LOGGER_NAME = "tuxthographe"
_CONFIGURED = False
_CONFIGURED_LOG_PATH: Path | None = None


def _is_test_run_without_env_override() -> bool:
    """Évite que les tests unitaires écrivent dans le vrai journal utilisateur (%APPDATA%)."""
    if os.environ.get("TUXTHOGRAPHE_CONFIG_PATH", "").strip():
        return False
    import sys

    return "unittest" in sys.modules or "pytest" in sys.modules


def get_log_path() -> Path:
    """Retourne le chemin du fichier de log rotatif."""
    env_cfg = os.environ.get("TUXTHOGRAPHE_CONFIG_PATH", "").strip()
    if env_cfg:
        return Path(env_cfg).parent / "tuxthographe.log"
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        return Path(appdata) / APP_NAME / "tuxthographe.log"
    xdg_cfg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if xdg_cfg:
        return Path(xdg_cfg) / APP_NAME.lower() / "tuxthographe.log"
    return Path.home() / ".config" / APP_NAME.lower() / "tuxthographe.log"


def configure_logging() -> logging.Logger:
    """Configure une seule fois le logger rotatif (512 Ko, 2 sauvegardes) et s'adapte à TUXTHOGRAPHE_CONFIG_PATH."""
    global _CONFIGURED, _CONFIGURED_LOG_PATH
    logger = logging.getLogger(_LOGGER_NAME)
    if _is_test_run_without_env_override():
        if not _CONFIGURED:
            logger.setLevel(logging.INFO)
            logger.addHandler(logging.NullHandler())
            logger.propagate = False
            _CONFIGURED = True
            _CONFIGURED_LOG_PATH = None
        return logger

    desired_path = get_log_path()
    if _CONFIGURED and _CONFIGURED_LOG_PATH == desired_path:
        return logger

    # Remplace proprement les anciens handlers si la cible a changé (ex. isolation tests)
    for h in list(logger.handlers):
        logger.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass

    logger.setLevel(logging.INFO)
    try:
        desired_path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            desired_path,
            maxBytes=512 * 1024,
            backupCount=2,
            encoding="utf-8",
        )
        fmt = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(fmt)
        logger.addHandler(handler)
        _CONFIGURED_LOG_PATH = desired_path
    except Exception:
        logger.addHandler(logging.NullHandler())
        _CONFIGURED_LOG_PATH = None

    logger.propagate = False
    _CONFIGURED = True
    return logger


def get_logger(name: str = "") -> logging.Logger:
    """Retourne un sous-logger configuré."""
    base = configure_logging()
    if not name:
        return base
    return base.getChild(name)
