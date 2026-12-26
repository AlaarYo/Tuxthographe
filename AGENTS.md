# AGENTS.md — Guide d'architecture et conventions pour IA & contributeurs

Ce fichier permet à n'importe quelle IA (Claude Code, Gemini, Codex, Cursor, etc.) ou développeur de comprendre et modifier **Tuxthographe** proprement sans casser Windows 11 ni Linux / NixOS.

## Vue d'ensemble

**Tuxthographe** (`v0.4.0`) est un assistant de correction et de reformulation IA discret, sobre, accessible (WCAG AA/AAA) et sensible au contexte applicatif, avec un **mode diagnostic / retour rapide** activable à la demande (export Markdown/JSON sanitisé).

Configurations principales ciblées :
- **Windows 11 + Google Gemini** (`win32_ops.py` + `gemini_client.py`)
- **Linux / NixOS + Anthropic Claude** (`linux_ops.py` + `claude_client.py`)
- **Bonus** : OpenAI-compatible (OpenAI, Mistral, Groq, OpenRouter, Ollama local) via `openai_compat_client.py`

Identité visuelle : **Tux Professeur** minimaliste (lunettes + bras tendu avec baguette), généré en Python dans `tuxthographe/icon_art.py` et exporté dans `assets/`.

## Plan directeur vivant de la v0.5 (`ROADMAP_V05.md`)

Le fichier `ROADMAP_V05.md` à la racine du dépôt est la **source de vérité partagée entre toutes les discussions** pour la refonte **v0.5.0**.
- **Avant toute action sur la v0.5** : lire `ROADMAP_V05.md` pour connaître l'état exact des paliers, les décisions déjà verrouillées, ce qui est volontairement écarté et les questions ouvertes.
- **Protocole en 3 prompts par gros palier** :
  1. **Prompt 1 (`go` / `go palier N`)** : réaliser le **maximum en autonomie** sur tout le palier (code + tests autonomes 100 % verts), mettre à jour `ROADMAP_V05.md`, et **stocker un maximum de questions rapides** (QCM / Oui-Non / choix courts) pour affiner.
  2. **Prompt 2 (Réponses rapides)** : consigner toutes les réponses dans `ROADMAP_V05.md` (et ajuster les autres paliers si nécessaire).
  3. **Prompt 3 (`go` / `go affinage`)** : affiner tout le code du palier grâce aux réponses, relancer tous les tests, marquer le palier `[x] Validé & affiné` et journaliser dans `ROADMAP_V05.md`.
- **Édition vivante** : toute discussion peut ajouter, modifier ou retirer des éléments dans `ROADMAP_V05.md` en expliquant pourquoi dans son **Journal vivant des modifications**.

## Carte des fichiers

```text
main.py                         Point d'entrée CLI (--minimized, --provider, --trigger, --feedback, --open, --diagnose)
flake.nix                       Packaging NixOS (packages.default, apps.default, devShells.default, homeManagerModules.default, nixosModules.default)
shell.nix                       Environnement nix-shell classique (sans Flakes)
run_tuxthographe.bat            Lanceur Windows avec console
run_tuxthographe_silent.vbs     Lanceur Windows silencieux
run_tuxthographe.sh             Lanceur Linux
requirements.txt                Dépendances pip (comtypes limité à win32)

assets/
  tux_professor.{svg,png,ico}   Logo vectoriel, PNG 256×256 et ICO multi-tailles
  tux_professor_tray64.png      Aperçu icône tray 64×64 avec pastille d'état

tuxthographe/
  __init__.py                   Version (__version__)
  config.py                     AppConfig, ModeConfig, ContextProfile, DPAPI Windows, autostart multi-OS
  context.py                    WindowContext, navigateurs Windows/Linux, résolution de profil + matched_keyword
  platform_ops.py               Sélecteur OS (exporte win32_ops ou linux_ops)
  win32_ops.py                  Implémentation Win32 (RegisterHotKey, SendInput, UIA, DPAPI, diagnostics)
  linux_ops.py                  Implémentation Linux/NixOS (Hyprland/Sway/Niri/i3/KDE/GNOME/X11, IPC Unix, wl-copy/xclip, wtype/xdotool, XGrabKey)
  llm_common.py                 CorrectionResult, métadonnées fournisseurs, filtres et nettoyage des sorties
  llm_factory.py                LLMEngineRegistry (dispatch Gemini / Claude / OpenAI-compat)
  gemini_client.py              Google Gemini (SDK google-genai + fallback REST si SDK absent)
  claude_client.py              Anthropic Messages API (Adaptive Thinking + effort + retry + fallback 529)
  openai_compat_client.py       Client générique /chat/completions et /models
  controller.py                 Orchestrateur STA worker, paste_on_return, tracking dernière fenêtre, télémétrie
  telemetry.py                  Sanitisation des secrets, OperationTrace, FeedbackReport, export .md & .json
  icon_art.py                   Génération Pillow/SVG/ICO du logo Tux Professeur
  tray_icon.py                  System tray pystray (clic gauche = Retour test en mode test)
  theme.py                        Système de thèmes WCAG 2.1 (Système, Clair, Sombre, Contraste élevé) & contraste mathématique
  audio.py                        Signaux sonores discrets d'accessibilité (multi-OS, non-bloquant)
  toast.py                        Bulle d'état accessible sans vol de focus (Windows & Linux)
  feedback_ui.py                  FeedbackDialog + DebugReportsTab (vue Diagnostic & Rapports)
  ui.py                           Fenêtre principale CustomTkinter (navigation latérale sobre, 6 vues)
  updater.py                    Détection d'installation/version locale et lancement de mise à jour
  logging_setup.py              Logs rotatifs tuxthographe.log

installers/
  windows/                      install_windows.ps1 (UTF-8 BOM) + 3 lanceurs .bat (Installer / Mettre à jour / Désinstaller)
  nixos/                        install_nixos.sh, update_nixos.sh, uninstall_nixos.sh (LF strict, +x)

tests/
  test_core.py                  Tests cœur (config, contexte, win32, Gemini, flux contrôleur)
  test_v03.py                   Tests v0.3 (Claude, OpenAI-compat, multi-provider, Linux ops, télémétrie, icône, updater)
  test_v04.py                   Tests v0.4 (WCAG AA/AAA, portabilité JSON, isolation moteurs LLM, parité OS, Undo, audio)
```

## Règles critiques à ne JAMAIS casser

1. **Isolation multi-OS** :
   - Toute API spécifique Windows (`winreg`, `comtypes`, `ctypes.windll`, `WinDLL`) doit rester confinée à `win32_ops.py` ou protégée par `if sys.platform == "win32":`.
   - `win32_ops.py` et `linux_ops.py` doivent exposer la même interface :
     `IS_PLATFORM_MODULE = True`, `VK_RIGHT`, `parse_hotkey`, `format_hotkey`, `get_live_modifiers`, `GlobalHotkeyManager`, `SingleInstanceMutex`, `get_foreground_window`, `get_window_title`, `get_active_window_info`, `get_active_window_details`, `try_focus_window`, `is_focused_element_editable`, `get_focused_element_diagnostics`, `save_clipboard`, `restore_clipboard`, `restore_clipboard_if_unchanged`, `get_clipboard_sequence`, `get_clipboard_text`, `set_clipboard_text`, `wait_for_clipboard_change`, `wait_modifiers_released`, `send_ctrl_key`, `send_key`, `get_platform_diagnostics`, `get_last_io_diagnostics`, `get_wayland_hotkey_snippets`.

2. **Rétrocompatibilité tests & configs** :
   - `AppConfig.api_key` et `AppConfig.provider_api_keys["gemini"]` doivent rester synchronisés.
   - `TuxthographeController` doit conserver les paramètres optionnels `gemini_engine` et `ops_module`.
   - La persistance automatique de la télémétrie est activée uniquement quand `getattr(self._ops, "IS_PLATFORM_MODULE", False) is True` (comparaison stricte `is True` pour ne pas écrire sur disque avec un `MagicMock`).

3. **Anthropic Claude Messages API (Adaptive Thinking)** :
   - Quand `thinking: {"type": "adaptive"}` et `output_config: {"effort": ...}` sont envoyés, **ne jamais inclure `temperature`** (erreur HTTP 400).
   - Toujours garantir `max_tokens >= 4096` quand `thinking` est actif.
   - Conserver le retry sans thinking sur HTTP 400 et la bascule de modèle de secours sur `529`/`503`/timeout.

4. **Presse-papier Linux (`wl-copy` / `xclip -i`)** :
   - Ces outils forkent en arrière-plan pour servir la sélection : **ne jamais** utiliser `subprocess.run(..., capture_output=True)`. Toujours utiliser `stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL`.

5. **Sécurité / Zéro fuite de secrets** :
   - Toute trace, retour utilisateur, export `.md` / `.json` ou extrait de log doit passer par `telemetry.sanitize_secrets()` / `sanitize_string()`.
   - Ne jamais commiter `config.json`, `history.json`, `test_reports/`, `.env` ni de clé API.

6. **Encodages & fins de ligne (vérifiés par les tests)** :
   - Tous les scripts `.sh`, `flake.nix`, `shell.nix` : **LF (`\n`) strict** et bit exécutable `100755` pour les `.sh`.
   - `installers/windows/install_windows.ps1` : **UTF-8 avec BOM** (compatibilité PowerShell 5.1).
   - `.gitattributes` force déjà ces conventions.

7. **Interface CustomTkinter sous Windows** :
   - CustomTkinter réinitialise l'icône de fenêtre ~200 ms après ouverture ; toujours ré-appliquer `.ico` via `win.after(250, ...)` (helper `_apply_window_icon` dans `feedback_ui.py`).

8. **Démarrage automatique Linux / NixOS** :
   - Toujours pointer vers un chemin stable (`~/.nix-profile/bin/tuxthographe`, `/run/current-system/sw/bin/tuxthographe` ou `~/.local/bin/tuxthographe`), **jamais** vers `/nix/store/...` qui devient obsolète après mise à jour.

## Commandes utiles

### Windows 11 (PowerShell)
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe main.py --diagnose
.\.venv\Scripts\python.exe main.py
```

### Linux / NixOS
```bash
nix develop
python3 -m unittest discover -s tests -v
python3 main.py --diagnose
python3 main.py --provider claude
```

## Conventions Git

- Branche principale : `main`.
- Créer une branche dédiée pour les changements (`feat/...`, `fix/...`, `ui/...`, `nixos/...`).
- Commits atomiques et explicites (`feat:`, `fix:`, `docs:`, `chore:`).
- Lancer toute la suite de tests avant chaque commit.
