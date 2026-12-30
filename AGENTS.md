# AGENTS.md — Guide d'architecture et conventions pour IA & contributeurs

Ce fichier permet à n'importe quelle IA (Claude Code, Gemini, Codex, Cursor, etc.) ou développeur de comprendre et modifier **Tuxthographe** proprement sans casser Windows 11, Linux / NixOS ni Android.

## Vue d'ensemble

**Tuxthographe** (`v0.5.0`) est un assistant de correction et de reformulation IA discret, sobre, accessible (WCAG AA/AAA), compatible hors-ligne/IA locale, avec Mode Simple (4 vues) / Mode Avancé (7 vues), tutoriel en 4 étapes, et diagnostic/bug report anonyme.

Configurations principales ciblées :
- **Windows 11 + Google Gemini** (`win32_ops.py` + `engines/gemini.py`)
- **Linux / NixOS + Anthropic Claude** (`linux_ops.py` + `engines/claude.py`)
- **Android** (`android/`, `v0.5.0`, `versionCode: 17`) : éditions `standard` (sans accessibilité) et `bulle` (USB)
- **Hors-ligne / IA locale** : Grammalecte FR 2.3.0 (PC Python / Android QuickJS) + SLM/LLM Q4 (`llama-server` isolé PC / `LiteRT-LM` `:llm` Android)
- **Bonus** : OpenAI-compatible (OpenAI, Mistral, Groq, OpenRouter, Ollama local) via `engines/openai_compat.py`

Identité visuelle : **Tux Professeur** (`tuxthographe/icon_art.py` → `assets/` et mipmaps Android).

## Plan directeur de la v0.5 (`ROADMAP_V05.md`)

Le fichier `ROADMAP_V05.md` à la racine du dépôt est la **source de vérité partagée entre toutes les discussions** pour la refonte **v0.5.0**.
- Lire `ROADMAP_V05.md` pour connaître l'état exact des paliers, les décisions verrouillées et les questions ouvertes.
- Protocole en 3 prompts par gros palier : `go palier N` → réponses rapides → `go affinage`.

## Carte des fichiers

```text
main.py                         Point d'entrée CLI (--version, --minimized, --provider, --trigger, --feedback, --open, --diagnose)
flake.nix                       Packaging NixOS v0.5.0 (packages, apps, devShells, homeManagerModules, nixosModules)
shell.nix                       Environnement nix-shell classique (sans Flakes)
requirements.txt                Dépendances runtime pip (comtypes limité à win32)
requirements-build.txt          Dépendances build packaging (pyinstaller)
models_manifest.json            Catalogue versionné des modèles hors-ligne (PC & Android)

docs/
  GUIDE_PROCHES.md              Guide d'installation 1 page ultra-simple pour les proches
  AIDE_IA.md                    Guide sans jargon destiné aux assistants IA (tutoiement)
  GUIDE_KEYSTORE_ANDROID.md     Guide keystore persistant Android Release
  GUIDE_WORKER_REPORTS.md       Guide déploiement Cloudflare Worker (AlaarYo/Tuxthographe-reports)

packaging/
  tuxthographe.spec             Spec PyInstaller --onedir Windows (versionné via exception .gitignore)
  windows/
    tuxthographe.iss            Installateur Inno Setup 6 (sans droits admin, PrivilegesRequired=lowest)
    build_windows_release.ps1   Build PyInstaller + ZIP portable + Inno Setup + SHA256SUMS (UTF-8 BOM)
  linux/
    build_linux_portable.sh     Archive portable Linux/NixOS (LF strict, +x)

.github/workflows/
  python-tests.yml              CI tests Python (Windows + Ubuntu)
  android-apk.yml               CI builds/tests Android (branches + android-v*)
  release.yml                   CI GitHub Release unifiée multi-OS (tags v*)

tuxthographe/
  __init__.py                   Version (__version__ = "0.5.0")
  config.py                     AppConfig, DPAPI, get_bundle_root, resolve_resource_path, autostart multi-OS
  context.py                    WindowContext, résolution de profil (PROFILES_SCHEMA_VERSION = 3)
  platform_ops.py               Sélecteur OS (exporte win32_ops ou linux_ops)
  win32_ops.py                  Implémentation Win32 (RegisterHotKey, SendInput, UIA, DPAPI, diagnostics)
  linux_ops.py                  Implémentation Linux/NixOS (Hyprland/Sway/Niri/i3/KDE/GNOME/X11, IPC, wl-copy/xclip)
  llm_common.py                 CorrectionResult, métadonnées fournisseurs, nettoyage des sorties
  llm_factory.py                Façade rétrocompatible vers engines/registry.py
  controller.py                 Orchestrateur STA, routage hybride, Undo, télémétrie, IA locale
  telemetry.py                  Sanitisation des secrets, OperationTrace, FeedbackReport
  updater.py                    SemVer 2.0.0, GitHubUpdateChecker (ETag/304, SHA-256), download_and_launch_github_update
  theme.py / audio.py / toast.py / tray_icon.py / icon_art.py / logging_setup.py / feedback_ui.py
  core/
    error_catalog.py            16 codes TUX-* en français simple
    http_transport.py           Transport httpx[http2] SSE + TTFT 4,0 s
    key_pool.py                 Pool multi-clés avec rotation 429 RPM/PerDay
    privacy.py                  Liste noire Confidentialité (apps & mots-clés)
    uia_rules.py                Règle chirurgicale UIA 50033 Electron
    routing.py                  HybridRouter (Confidentialité > Politique > Réseau > Batterie > Cascade)
    natural_style.py            Style naturel anti-tics IA + post-nettoyage typographique
    surgical_patch.py           Voie A Correction chirurgicale JSON
    hardware_probe.py           Sonde matériel (RAM, CPU, AVX2, GPU/VRAM, batterie)
    network_probe.py            Sonde réseau (hors-ligne, 4G/limitée Windows COM / Linux NetworkManager)
    model_downloader.py         Téléchargeur résilient Range/SHA-256/alerte 4G
    local_runtime.py            Gestionnaire llama-server isolé (Job Object Win32, idle unload)
    bug_reporter.py             Client anonyme schéma v2 (Worker Cloudflare + secours hors-ligne)
    crash_guard.py              Hooks crash + breadcrumbs + last_crash.json sanitisé
    qr_transfer.py              Chiffrement QR AES-256-GCM + PBKDF2 300k + LAN sync
    ai_help.py                  Générateur prompt Aide (mon IA) sanitisé
  engines/
    base.py / gemini.py / claude.py / openai_compat.py / grammalecte_engine.py / registry.py
  ui/
    app.py / wizard.py / helpers.py / modals.py
    views/                      home, engines_keys, history, settings, modes_advanced, contexts_advanced, diagnostics, local_ai

android/
  version.properties            VERSION_CODE=17, VERSION_NAME=0.5.0
  app/src/main/java/fr/tuxthographe/android/
    core/                       AppConfig, ErrorCatalog, KeyPoolManager, PrivacyBlacklist, NaturalStyle, QrCrypto, BugReporter, CrashGuard, AiHelpPromptBuilder
    ime/                        TuxQuickImeService, TuxKeyboardLayout (AZERTY/QWERTY), ImeSafetyGuard, DefaultImeDetector
    llm/                        LlmRouter, GeminiClient, ClaudeClient, OpenAICompatClient
    local/                      HardwareProbe, NetworkProbe, ModelStorageManager, ModelDownloadWorker, GrammalecteEngine (QuickJS), LocalLlmService (:llm)
    ui/                         MainActivity, OnboardingActivity, QrScannerActivity, QrImportHelper, UiHelpers
    updater/                    SemVer, AppUpdater

installers/
  windows/                      install_windows.ps1 (UTF-8 BOM) + 3 lanceurs .bat
  nixos/                        install_nixos.sh, update_nixos.sh, uninstall_nixos.sh (LF strict, +x)
  android/                      build_android.ps1 (-Release supporté), serve_apk_wifi.ps1, setup_release_keystore.ps1
  reports/                      deploy_worker.ps1 (UTF-8 BOM)

tests/
  test_core.py / test_v03.py / test_v04.py / test_v05.py / benchmark_natural_style.py
```

## Règles critiques à ne JAMAIS casser

1. **Isolation multi-OS** : toute API spécifique Windows (`winreg`, `comtypes`, `ctypes.windll`, `WinDLL`) doit rester confinée à `win32_ops.py` ou protégée par `if sys.platform == "win32":`. Parité stricte entre `win32_ops.py` et `linux_ops.py`.
2. **Rétrocompatibilité tests & configs** : `AppConfig.api_key`, `provider_api_keys["gemini"]` et `provider_api_key_pools["gemini"]` synchronisés ; `TuxthographeController(gemini_engine=..., ops_module=...)` ; persistance télémétrie uniquement quand `getattr(self._ops, "IS_PLATFORM_MODULE", False) is True`.
3. **Anthropic Claude Messages API (Adaptive Thinking)** : jamais de `temperature` quand `thinking` est actif ; `max_tokens >= 4096` ; retry sans thinking sur 400 et fallback modèle sur `529`/`503`/timeout.
4. **Presse-papier Linux (`wl-copy` / `xclip -i`)** : toujours `stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL`.
5. **Sécurité / Zéro fuite de secrets** : tout export/rapport/log/prompt passe par `telemetry.sanitize_secrets()` / `sanitize_crash_text()`. Ne jamais commiter `config.json`, `history.json`, `*.keystore`, `keystore.properties`, `release-dist/`, ni de clé API.
6. **Encodages & fins de ligne (vérifiés par les tests)** :
   - Tous les scripts `.sh`, `flake.nix`, `shell.nix`, `.github/workflows/*.yml`, `android/version.properties` : **LF (`\n`) strict** (+ bit exécutable `100755` pour les `.sh`).
   - `installers/windows/install_windows.ps1`, `installers/reports/deploy_worker.ps1`, `packaging/windows/build_windows_release.ps1` : **UTF-8 avec BOM** + CRLF.
7. **Packaging Windows & Linux** :
   - Toujours séparer les dépendances de build (`requirements-build.txt`) de `requirements.txt`.
   - `packaging/tuxthographe.spec` reste suivi via l'exception `!packaging/**/*.spec` dans `.gitignore`.
   - `packaging/windows/tuxthographe.iss` conserve `PrivilegesRequired=lowest` et `AppMutex=Tuxthographe_SingleInstance_Mutex`.
   - Ne jamais inclure de gros modèles `.gguf` dans les archives/installeurs.
   - Seul `.github/workflows/release.yml` se déclenche sur les tags `v*` (pas `android-apk.yml`) pour éviter toute collision de Release.
8. **Démarrage automatique Linux / NixOS** : toujours pointer vers un chemin stable (`~/.nix-profile/bin/tuxthographe`, `/run/current-system/sw/bin/tuxthographe` ou `~/.local/bin/tuxthographe`), **jamais** `/nix/store/...`.
9. **CustomTkinter sous Windows** : ré-appliquer `.ico` via `win.after(250, ...)` (`_apply_window_icon`).
