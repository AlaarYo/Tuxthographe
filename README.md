# Tuxthographe v0.3.0-test — Multi-OS & Multi-LLM

Assistant de correction et de reformulation IA discret, rapide, sécurisé et sensible au contexte.
Identité visuelle : **Tux Professeur** minimaliste (lunettes + bras tendu avec baguette), disponible en SVG/PNG/ICO dans `assets/`.

## Configurations supportées

| Configuration | OS | Fournisseur IA par défaut | Raccourcis globaux |
| :--- | :--- | :--- | :--- |
| **Principale #1** | **Windows 11** | **Google Gemini** (`gemini-3.5-flash-lite` / `gemini-helium`) | `RegisterHotKey` Win32 natif |
| **Principale #2** | **Linux / NixOS** | **Anthropic Claude** (`claude-haiku-5-5` / `claude-sonnet-5-6`) | X11 `XGrabKey` auto · Wayland IPC (`--trigger` / `--feedback`) |
| **Également prêt** | Windows / Linux | **OpenAI-compatible** (OpenAI, Mistral, Groq, OpenRouter, Ollama local) | Selon l'OS |

## Mode Test & Fenêtre Retour (1 clic)

Cette version `v0.3.0-test` est entièrement exploitable au quotidien **et** intègre un système complet de remontée de bugs/retours :

- **Ouvrir la fenêtre Retour en 1 geste** :
  - **Clic gauche** sur l'icône Tux Professeur dans la zone de notification *(mode test actif)*
  - Raccourci global **`Ctrl + Shift + F9`** *(configurable)*
  - Bouton **`🐛 Retour test`** dans l'en-tête
  - Bouton **`🐛 Signaler`** sur chaque carte d'Historique, dans le Bac à sable et dans l'onglet `🧪 Retours & Debug`
  - Sous Linux/Wayland : `tuxthographe --feedback`
- **Télémétrie riche et sanitisée** :
  - Chaque tentative (succès, refus, abort, timeout, erreur) enregistre l'application, la fenêtre, l'URL (si lue), le profil résolu + mot-clé, l'état du focus/UIA, les backends clavier/presse-papier, les timings (ms), le modèle/fournisseur, le prompt système et les textes.
  - **Aucune clé API** n'est jamais écrite dans les traces ni dans les rapports exportés (sanitisation automatique + masquage des motifs `sk-ant-...`, `AIza...`, `AQ....`, `dpapi:...`).
- **Fichiers générés automatiquement** à chaque retour (et à tout moment via `Exporter rapport`) dans :
  - Windows : `%APPDATA%\Tuxthographe\test_reports\`
  - Linux / NixOS : `~/.config/tuxthographe/test_reports/`
  - Fichiers : `tuxthographe_rapport_test_<os>_<provider>.md` (**beau rapport Markdown lisible**) et `tuxthographe_debug_<os>_<provider>.json` (bundle complet).

## Installation, Démarrage automatique & Mises à jour

### Windows 11 (+ Gemini)

1. **Installer en 1 double-clic** (sans droits administrateur) :
   - Double-clique sur **`installers\windows\Installer_Tuxthographe.bat`**
   - L'app est installée dans `%LOCALAPPDATA%\Tuxthographe\`, un environnement Python dédié est créé, le **démarrage automatique** au login Windows est activé et les raccourcis (avec l'icône **Tux Professeur**) sont ajoutés au **Menu Démarrer → Tuxthographe**.
2. **Mettre à jour facilement** (tes clés API, réglages, historique et rapports dans `%APPDATA%\Tuxthographe\` sont toujours conservés) :
   - **Depuis l'app** : onglet `⚙️ Général & API` → **`🔄 Mettre à jour`**
   - **Depuis le Menu Démarrer** : **`Mettre à jour Tuxthographe`**
   - **Depuis un nouveau dossier téléchargé** : glisse-dépose le nouveau dossier sur **`installers\windows\Mettre_a_jour_Tuxthographe.bat`**
   - *(Si `requirements.txt` n'a pas changé, la mise à jour est instantanée sans relancer `pip`.)*
3. **Désinstaller** : **`installers\windows\Desinstaller_Tuxthographe.bat`** (ou via le Menu Démarrer).

### Linux / NixOS (+ Claude)

#### Option 1 — Installation rapide par script (1 commande)
```bash
chmod +x installers/nixos/*.sh
./installers/nixos/install_nixos.sh --provider claude
```
Ce script :
- Installe le paquet via **`nix profile install`** (ou un wrapper `nix-shell` si les Flakes ne sont pas activés).
- Configure le **démarrage automatique** (`systemd --user` + `~/.config/autostart/tuxthographe.desktop`) en pointant vers le binaire stable (`~/.nix-profile/bin/tuxthographe`).
- Crée la commande globale **`tuxthographe-update`** pour mettre à jour en une ligne :
  ```bash
  tuxthographe-update                                # met à jour depuis le même dossier (git pull + reinstall)
  tuxthographe-update /chemin/nouvelle-version       # remplace depuis un nouveau dossier
  ```
- Désinstallation : `./installers/nixos/uninstall_nixos.sh` (tes réglages dans `~/.config/tuxthographe/` sont conservés sauf `--purge`).

#### Option 2 — Intégration déclarative NixOS / Home Manager (`flake.nix`)
```nix
# flake.nix
inputs.tuxthographe.url = "path:/chemin/vers/Tuxthographe"; # ou github:...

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
Mise à jour : `nix flake update tuxthographe` puis `home-manager switch` (ou `sudo nixos-rebuild switch`).

## Lancement manuel — Windows 11 + Gemini

Double-clique sur :
- **`run_tuxthographe_silent.vbs`** (discret, sans console)
- **`run_tuxthographe.bat`** (avec console de diagnostic)

Ou en PowerShell :
```powershell
cd "c:\Users\yoala\Documents\TRAVAIL\Tuxthographe"
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe main.py --diagnose
```

## Lancement — Linux / NixOS + Claude

Avec Flakes (recommandé) :
```bash
export ANTHROPIC_API_KEY="sk-ant-..."
nix run . -- --provider claude
```
Ou en environnement de développement :
```bash
nix develop
python3 main.py --diagnose
python3 main.py --provider claude
```
Sans Flakes :
```bash
nix-shell
./run_tuxthographe.sh --provider claude
```

### Raccourcis globaux sous Wayland (Hyprland, Sway, Niri, GNOME, KDE)

Wayland bloque l'écoute clavier globale par les apps clientes. Associe simplement ces 3 commandes aux raccourcis de ton compositeur (des **snippets prêts à copier** apparaissent automatiquement dans l'onglet `🧪 Retours & Debug`) :

```text
tuxthographe --trigger fast
tuxthographe --trigger reformulate
tuxthographe --feedback
```

> Astuce : sous Wayland (AppIndicator), le clic gauche ouvre le menu dont le 1er item est **`🐛 Retour test / Signaler un bug`**.

## Tests automatisés

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
