# Politique de sécurité

La sécurité et la confidentialité des textes et clés API des personnes qui utilisent **Tuxthographe** sont une priorité absolue.

## Versions prises en charge

| Version | Support de sécurité |
| :--- | :---: |
| **v0.5.x** | ✅ Oui |
| **< 0.5.0** | ❌ Non (mettre à jour vers v0.5.0) |

## Garanties de sécurité intégrées

- **Stockage chiffré des clés API** : DPAPI sous Windows 11, Android Keystore (`EncryptedSharedPreferences`) sous Android, et permissions strictes `0600` (ou trousseau système) sous Linux / NixOS.
- **Liste noire Confidentialité** : toute application, fenêtre ou mot-clé inscrit dans la liste noire déclenche **0 octet envoyé sur le réseau** (blocage strict `TUX-PRIV-BLOCK` si aucun moteur hors-ligne n'est installé).
- **IA locale isolée** : le serveur local `llama-server` écoute exclusivement sur `127.0.0.1` avec un jeton Bearer éphémère par session et est arrêté automatiquement à la fermeture (Job Object Win32 / groupe POSIX). Sous Android, l'inférence est isolée dans le processus dédié `android:process=":llm"`.
- **Transfert QR chiffré** : chiffrement AES-256-GCM avec dérivation PBKDF2-HMAC-SHA256 (300 000 itérations) et PIN à 6 chiffres.
- **Intégrité vérifiée** : les modèles hors-ligne et les mises à jour GitHub sont vérifiés par empreinte **SHA-256** avant installation ou lancement.
- **Zéro fuite dans les rapports** : tous les journaux, prompts d'aide IA (`Aide (mon IA)`), exports de diagnostic (`--diagnose`) et rapports de bug anonymes passent par `telemetry.sanitize_secrets()` et `sanitize_crash_text()`.

## Signaler une vulnérabilité

**Merci de ne pas ouvrir d'Issue publique pour une faille de sécurité critique.**

Pour signaler une vulnérabilité de façon responsable :

1. Rends-toi sur l'onglet **Security** du dépôt GitHub :
   https://github.com/AlaarYo/Tuxthographe/security/advisories/new
2. Décris le problème, les étapes pour le reproduire, l'impact estimé et la plateforme concernée (Windows, Linux/NixOS, Android).
3. **Ne joins jamais de vraie clé API ni de texte privé.**

Nous nous engageons à accuser réception sous **72 heures** et à publier un correctif dès qu'il est validé.

## Vérification des téléchargements

Chaque Release GitHub inclut un fichier `SHA256SUMS.txt` permettant de vérifier l'intégrité des binaires :

```powershell
# Windows (PowerShell)
Get-FileHash .\Tuxthographe-Setup-0.5.0.exe -Algorithm SHA256
```

```bash
# Linux / NixOS
sha256sum -c SHA256SUMS.txt --ignore-missing
```
