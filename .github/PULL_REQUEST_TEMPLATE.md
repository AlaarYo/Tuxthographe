## Résumé

<!-- Décris brièvement ce que change cette Pull Request et pourquoi. -->

## Plateformes touchées

- [ ] Windows 11 (`win32_ops.py` / packaging / installateurs)
- [ ] Linux / NixOS (`linux_ops.py` / `flake.nix` / scripts)
- [ ] Android (`android/`)
- [ ] Cœur commun (`tuxthographe/core/`, `engines/`, `ui/`)
- [ ] Documentation / GitHub / Visuels

## Checklist avant fusion

- [ ] J'ai lu [`AGENTS.md`](AGENTS.md) et respecté les règles critiques d'architecture.
- [ ] **Tests Python** verts : `python -m unittest discover -s tests -v` *(si code Python/docs/workflows modifiés)*
- [ ] **Tests Android** verts : `./gradlew testStandardDebugUnitTest testBulleDebugUnitTest` *(si code Android modifié)*
- [ ] **Isolation multi-OS** respectée (`winreg`, `comtypes`, `ctypes.windll` confinés à `win32_ops.py` ou gardés par `sys.platform == "win32"`).
- [ ] **Zéro secret** : aucune clé API, aucun `config.json`, `history.json`, `*.keystore` ni fichier `release-dist/`.
- [ ] **Encodages respectés** : LF strict pour `.sh`, `.nix`, `.yml`, `android/version.properties`, docs ; UTF-8 BOM pour les `.ps1` de déploiement/packaging.
