# Tuxthographe v0.4.0 — Multi-OS & Multi-LLM

Assistant de correction et de reformulation IA discret, rapide, sécurisé, sensible au contexte et conçu pour l'**accessibilité**.
Identité visuelle : **Tux Professeur** (SVG/PNG/ICO dans `assets/`).

## Plateformes & fournisseurs

| Plateforme | OS | Fournisseur par défaut | Raccourcis globaux |
| :--- | :--- | :--- | :--- |
| **Desktop** | **Windows 11** | **Google Gemini** (`gemini-3.5-flash-lite` / `gemini-3.6-flash`) | `RegisterHotKey` Win32 natif |
| **Desktop** | **Linux / NixOS** | **Anthropic Claude** (`claude-haiku-5-5` / `claude-sonnet-5-6`) | X11 `XGrabKey` · Wayland IPC (`--trigger` / `--feedback`) |
| **Desktop / Mobile** | Windows / Linux / Android | **OpenAI-compatible** (OpenAI, Mistral, Groq, OpenRouter, Ollama local) | Selon l'OS |
| **Mobile** | **Android** (`v0.4.1-android`, #13) | Gemini / Claude / OpenAI-compat | Mini-barre clavier compagnon (Gboard), bulle flottante USB, menu Sélection |

## Nouveautés majeures v0.4.0

- **Interface sobre et professionnelle** : barre latérale épurée (`Accueil`, `Modes & Prompts`, `Contextes`, `Historique`, `Diagnostic`, `Paramètres`) sans emojis superflus.
- **Accessibilité WCAG 2.1** :
  - 4 thèmes (`Système`, `Clair`, `Sombre` ≥ AA 4,5:1, et `Contraste élevé` ≥ AAA 7:1).
  - Mise à l'échelle de l'interface (90 %, 100 %, 115 %, 130 %).
  - Notifications avec symbole distinct par état + durée réglable (Standard / 1,75× / 2,5×).
  - Signaux sonores discrets optionnels et marqueurs textuels dans les diffs (`[-supprimé-] / [+ajouté+]`).
  - Navigation clavier complète (`Ctrl+1` à `Ctrl+6`, `Ctrl+S`, `Ctrl+P`, `Ctrl+Entrée`, `Échap`, `F1`).
- **Portabilité Desktop ↔ Android** : import/export JSON de configuration sans clés API.
- **Historique filtrable & recherche** + annulation rapide (« Copier le dernier original »).
- **Mode diagnostic / retour rapide** : activable à la demande dans `Paramètres` (rapports `.md` et `.json` sanitisés).

Voir [CHANGELOG.md](CHANGELOG.md) pour la liste complète des changements et correctifs.

## Installation & Mises à jour

### Windows 11 (+ Gemini)

1. **Installer en 1 double-clic** (sans droits administrateur) :
   - Lance **`installers\windows\Installer_Tuxthographe.bat`**.
   - L'application est installée dans `%LOCALAPPDATA%\Tuxthographe\` avec son environnement Python dédié, le démarrage automatique Windows et les raccourcis du Menu Démarrer.
2. **Mettre à jour** (clés API, réglages et historique conservés dans `%APPDATA%\Tuxthographe\`) :
   - Depuis l'app : `Paramètres` → **`Mettre à jour`**
   - Depuis le Menu Démarrer : **`Mettre à jour Tuxthographe`**
   - Depuis un nouveau dossier : glisse-dépose le dossier sur **`installers\windows\Mettre_a_jour_Tuxthographe.bat`**
3. **Désinstaller** : **`installers\windows\Desinstaller_Tuxthographe.bat`**.

### Linux / NixOS (+ Claude)

#### Script rapide
```bash
chmod +x installers/nixos/*.sh
./installers/nixos/install_nixos.sh --provider claude
```
Mise à jour : `tuxthographe-update` · Désinstallation : `./installers/nixos/uninstall_nixos.sh` (ajouter `--purge` pour supprimer la config).

#### Module Flakes (Home Manager / NixOS)
```nix
inputs.tuxthographe.url = "github:AlaarYo/Tuxthographe";

# Home Manager :
imports = [ inputs.tuxthographe.homeManagerModules.default ];
services.tuxthographe = {
  enable = true;
  provider = "claude";
  autoStart = true;
};

# Ou module NixOS système :
imports = [ inputs.tuxthographe.nixosModules.default ];
programs.tuxthographe = {
  enable = true;
  provider = "claude";
  autoStart = true;
};
```

### Wayland (Hyprland, Sway, Niri, GNOME, KDE)

Associe ces 3 commandes aux raccourcis de ton compositeur (des snippets prêts à copier sont disponibles dans la vue `Diagnostic`) :

```text
tuxthographe --trigger fast
tuxthographe --trigger reformulate
tuxthographe --feedback
```

## Lancement manuel & Diagnostic

```powershell
# Windows 11 (PowerShell)
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe main.py --version
.\.venv\Scripts\python.exe main.py --diagnose
```

```bash
# Linux / NixOS
nix develop
python3 main.py --provider claude
python3 main.py --diagnose
```

## Tests automatisés

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## À propos & Crédits

Pour découvrir la démarche derrière Tuxthographe (critique sociale de l'orthographe, genèse du projet assistée par IA, appel aux contributions et note personnelle de l'autrice), consulte [CREDITS.md](CREDITS.md) — également accessible directement dans l'application via **À propos & Crédits**.
