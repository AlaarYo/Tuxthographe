# -*- mode: python ; coding: utf-8 -*-
"""Spec PyInstaller (--onedir) pour Tuxthographe Desktop (Windows)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "models_manifest.json"), "."),
    (str(ROOT / "CREDITS.md"), "."),
    (str(ROOT / "docs"), "docs"),
]
datas += collect_data_files("customtkinter")
datas += collect_data_files("segno")

hiddenimports = [
    "pystray._win32",
    "PIL._tkinter_finder",
    "comtypes.stream",
    "h2",
    "httpx",
    "segno",
    "cryptography",
    "tuxthographe.win32_ops",
    "tuxthographe.engines.gemini",
    "tuxthographe.engines.claude",
    "tuxthographe.engines.openai_compat",
    "tuxthographe.engines.grammalecte_engine",
    "tuxthographe.engines.registry",
]

excludes = [
    "matplotlib",
    "numpy",
    "scipy",
    "pandas",
    "torch",
    "IPython",
    "jupyter",
    "pytest",
    "tuxthographe.linux_ops",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Tuxthographe",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "tux_professor.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Tuxthographe",
)
