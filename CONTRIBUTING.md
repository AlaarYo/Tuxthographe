# Contribuer à Tuxthographe (Windows 11 ↔ Linux NixOS)

Ce dépôt est conçu pour être facilement partagé entre plusieurs machines (Windows 11 et Linux/NixOS) et plusieurs contributeurs humains ou IA.

## 1. Récupérer le projet

```bash
git clone <url-du-depot> Tuxthographe
cd Tuxthographe
```

*(Pour envoyer les modifications sur GitHub / GitLab plus tard :)*
```bash
git remote add origin <url-du-depot>
git push -u origin main
```

## 2. Travailler proprement sur une branche

```bash
git checkout -b fix/mon-amelioration-nixos
# ... faire les modifications ...
```

Pense à lire [AGENTS.md](AGENTS.md) (et [CLAUDE.md](CLAUDE.md) si tu utilises Claude Code).

## 3. Tester avant de commiter

- **Windows 11 (PowerShell)** :
  ```powershell
  .\.venv\Scripts\python.exe -m unittest discover -s tests -v
  .\.venv\Scripts\python.exe main.py --diagnose
  ```
- **Linux / NixOS** :
  ```bash
  nix develop
  python3 -m unittest discover -s tests -v
  python3 main.py --diagnose
  ```

## 4. Envoyer & mettre à jour les machines

```bash
git add -p
git commit -m "fix(linux): description courte"
git push -u origin fix/mon-amelioration-nixos
```

Une fois fusionné dans `main` :
- **Sur Windows 11** : clique `🔄 Mettre à jour` dans l'application (ou lance `installers\windows\Mettre_a_jour_Tuxthographe.bat`).
- **Sur Linux / NixOS** : lance `tuxthographe-update` (ou `nix flake update tuxthographe` si installé via Home Manager / NixOS module).
