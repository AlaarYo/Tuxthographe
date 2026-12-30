# Contribuer à Tuxthographe

Merci de t'intéresser au projet ! **Tuxthographe** est ouvert à toutes les contributions, quel que soit ton niveau en programmation — code, accessibilité, linguistique, tests ou documentation.

> **Tu débutes ou tu as des difficultés avec l'orthographe ?** Aucun souci, c'est exactement pour ça que ce projet existe. Écris tes Issues et PR comme tu peux, avec bienveillance.

---

## Comment aider ?

- **Code** : Python (Windows 11, Linux/NixOS, CustomTkinter), Kotlin (Android, QuickJS, LiteRT-LM), Nix (`flake.nix`).
- **Accessibilité (WCAG)** : contrastes AA/AAA, navigation clavier, lecteurs d'écran / TalkBack, clarté des libellés sans jargon.
- **Linguistique & français** : phrases de test pour le [benchmark de style naturel](tests/benchmark_natural_style.py), améliorations des profils de contexte et du post-nettoyage typographique.
- **Tests terrain & retours** : essais sur différents compositeurs Wayland (Hyprland, Sway, Niri, GNOME, KDE), versions Windows ou téléphones Android.
- **Documentation & packaging** : tutoriels, guides, paquets Linux (Flatpak, AUR, etc.).

---

## 1. Récupérer le dépôt

```bash
git clone https://github.com/AlaarYo/Tuxthographe.git
cd Tuxthographe
```

Crée ensuite une branche dédiée pour ta modification :

```bash
git checkout -b feat/ma-contribution
```

Pense à parcourir [**`AGENTS.md`**](AGENTS.md) (carte du code et règles critiques) et [**`ROADMAP_V05.md`**](ROADMAP_V05.md) (vision produit v0.5).

---

## 2. Environnement de développement & tests

### Windows 11 (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe main.py --version
.\.venv\Scripts\python.exe main.py --diagnose
```

### Linux / NixOS

```bash
nix develop
python3 -m unittest discover -s tests -v
python3 main.py --version
python3 main.py --diagnose
```

### Android (`android/`)

```bash
cd android
./gradlew testStandardDebugUnitTest testBulleDebugUnitTest --no-daemon
```

---

## 3. Règles essentielles à respecter

1. **Isolation multi-OS** : toute API spécifique Windows (`winreg`, `comtypes`, `ctypes.windll`) reste dans `win32_ops.py` ou protégée par `if sys.platform == "win32":`.
2. **Zéro fuite de secret** : ne commite jamais `config.json`, `history.json`, `*.keystore`, `keystore.properties`, `release-dist/` ni de vraie clé API. Tout export ou log passe par `telemetry.sanitize_secrets()`.
3. **Anthropic Claude (Adaptive Thinking)** : ne jamais envoyer `temperature` quand `thinking` est actif, et conserver `max_tokens >= 4096`.
4. **Encodages & fins de ligne** (vérifiés automatiquement par `tests/test_v05.py`) :
   - **LF (`\n`) strict** pour tous les `.sh`, `.nix`, `.yml`, `android/version.properties` et fichiers Markdown.
   - **UTF-8 avec BOM** pour `installers/windows/install_windows.ps1`, `installers/reports/deploy_worker.ps1` et `packaging/windows/build_windows_release.ps1`.
5. **Édition Android `standard`** : ne doit jamais déclarer `BIND_ACCESSIBILITY_SERVICE`.

---

## 4. Commits & Pull Request

Utilise des messages de commit courts et clairs (style Conventional Commits) :

```text
feat(ui): ajoute un raccourci pour copier le dernier original
fix(linux): corrige le presse-papier sur Sway
docs(readme): ajoute une capture Android
test(style): enrichit le corpus de style naturel
```

Puis pousse ta branche et ouvre une Pull Request vers `main` (ou `v0.5` si le travail concerne la branche d'intégration en cours).

En contribuant, tu acceptes de respecter notre [Code de conduite](CODE_OF_CONDUCT.md) et la licence [MIT](LICENSE).
