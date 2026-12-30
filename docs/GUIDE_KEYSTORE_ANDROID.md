# Guide rapide — Signature Android Release (3 étapes)

Ce petit réglage est à faire **une seule fois**. Il sert à donner à Tuxthographe Android un **tampon numérique fixe** pour que tes proches puissent installer chaque nouvelle mise à jour **en 1 clic**, sans jamais devoir désinstaller l'application ni perdre leurs clés API.

---

## Étape 1 — Créer ta clé de signature sur ton PC (30 secondes)

Ouvre PowerShell dans le dossier `Tuxthographe` et lance :

```powershell
powershell -ExecutionPolicy Bypass -File .\installers\android\setup_release_keystore.ps1
```

- Appuie simplement sur **Entrée** si tu veux que le script génère un mot de passe solide automatiquement (ou tape le tien).
- Le script crée deux fichiers **strictement privés** (ignorés par Git) :
  - `android\tux-release.jks`
  - `android\keystore.properties`
- Il copie automatiquement la version encodée (`ANDROID_KEYSTORE_BASE64`) dans ton presse-papier (et affiche aussi les 3 autres valeurs).

---

## Étape 2 — Coller les 4 secrets sur GitHub (2 minutes)

Sur GitHub, ouvre ton dépôt **`AlaarYo/Tuxthographe`**, puis :

**`Settings` → `Secrets and variables` → `Actions` → `New repository secret`**

Crée ces **4 secrets** avec les valeurs affichées par le script :

1. **`ANDROID_KEYSTORE_BASE64`** → colle directement (`Ctrl+V`)
2. **`ANDROID_KEYSTORE_PASSWORD`** → mot de passe affiché
3. **`ANDROID_KEY_ALIAS`** → `tuxthographe`
4. **`ANDROID_KEY_PASSWORD`** → même mot de passe

---

## Étape 3 — Mettre ta sauvegarde en lieu sûr

- **Sauvegarde** `android\tux-release.jks` et son mot de passe dans ton gestionnaire de mots de passe (ex. Bitwarden, KeePassXC) ou une clé USB personnelle.
- **Supprime** le fichier temporaire `%TEMP%\tux_keystore_b64.txt` une fois collé sur GitHub.
- Ne partage et ne commite jamais ces fichiers.

C'est tout ! Désormais, chaque build Android de GitHub Actions sera signé avec ce même tampon officiel et produira automatiquement `SHA256SUMS.txt`.
