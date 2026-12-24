# CLAUDE.md

Pour l'architecture complète, la carte des fichiers et toutes les règles critiques à respecter, **lis d'abord [AGENTS.md](AGENTS.md)**.

## Rappel rapide pour travailler sur NixOS

1. Environnement de travail :
   ```bash
   nix develop
   python3 main.py --diagnose
   ```
2. Tests obligatoires avant commit :
   ```bash
   python3 -m unittest discover -s tests -v
   ```
3. Points d'attention essentiels :
   - **Ne casse jamais Windows 11 + Gemini** : garde toute logique OS isolée dans `tuxthographe/linux_ops.py` et `tuxthographe/win32_ops.py` derrière `tuxthographe/platform_ops.py`.
   - **Presse-papier Wayland/X11** : jamais `capture_output=True` sur `wl-copy` ou `xclip -i` (deadlock sur processus forké).
   - **Anthropic Claude Messages API** : ne jamais envoyer `temperature` quand `thinking` est actif ; garder `max_tokens >= 4096`.
   - **Fins de ligne** : `.sh`, `.nix`, `.py`, `.md` doivent rester en **LF (`\n`)**, et `installers/windows/install_windows.ps1` doit garder son **BOM UTF-8**.
   - **Secrets** : toute télémétrie/log passe par `tuxthographe/telemetry.py` (`sanitize_secrets`).
