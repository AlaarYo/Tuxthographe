"""Journalisation rotative discrète (sans jamais stocker de clé API ni de message complet)."""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_NAME = "Tuxthographe"
_LOGGER_NAME = "tuxthographe"
_CONFIGURED = False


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
    """Configure une seule fois le logger rotatif (512 Ko, 2 sauvegardes)."""
    global _CONFIGURED
    logger = logging.getLogger(_LOGGER_NAME)
    if _CONFIGURED:
        return logger

    logger.setLevel(logging.INFO)
    try:
        log_path = get_log_path()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_path,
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
    except Exception:
        logger.addHandler(logging.NullHandler())

    logger.propagate = False
    _CONFIGURED = True
    return logger


def get_logger(name: str = "") -> logging.Logger:
    """Retourne un sous-logger configuré."""
    base = configure_logging()
    if not name:
        return base
    return base.getChild(name)
