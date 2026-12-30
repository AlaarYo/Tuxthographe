<div align="center">

<img src=".github/assets/hero-banner.png" alt="Tuxthographe 0.5.0 — Correcteur et reformulateur libre" width="100%">

<br>

**Tuxthographe** (`v0.5.0`, licence MIT) est un correcteur et reformulateur de texte libre pour **Windows**, **Linux** et **Android**.
Il fonctionne hors-ligne (Grammalecte ou IA locale) ou avec ta propre clé API, sans abonnement.

<br>

[![Version 0.5.0](https://img.shields.io/badge/version-0.5.0-1F4E9E?style=flat-square)](https://github.com/AlaarYo/Tuxthographe/releases)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-166534?style=flat-square)](LICENSE)
[![Tests PC](https://img.shields.io/github/actions/workflow/status/AlaarYo/Tuxthographe/python-tests.yml?branch=main&style=flat-square&label=Tests%20PC)](https://github.com/AlaarYo/Tuxthographe/actions/workflows/python-tests.yml)

</div>

---

## Ce que fait Tuxthographe

- **Deux raccourcis globaux** dans n'importe quelle application : `Ctrl` + `Maj` + `Espace` (corrige les fautes sans changer ton style) et `Ctrl` + `Alt` + `Espace` (reformule naturellement).
- **Hors-ligne au choix** : **Grammalecte FR 2.3** (orthographe et grammaire sans IA, ~15 Mo) ou modèle IA local téléchargé à la demande (`Qwen3.5 2B`, `Qwen3 4B`, etc.).
- **En ligne au choix** : clé gratuite **Mistral**, **Google Gemini** ou **Groq** ; prise en charge aussi de **Claude**, **OpenAI** et d'un serveur local (**Ollama**).
- **Confidentialité** : liste noire d'applications et de sites toujours hors-ligne (0 octet envoyé), clés chiffrées localement, transfert PC → Android par QR code chiffré.
- **Accessibilité** : Mode Simple en 4 écrans, tutoriel en 4 étapes, thèmes `Clair (2000s)`, `Sombre` et `Contraste élevé` (WCAG AA/AAA), tailles 90–130 %.
- **Android** : 3 modes au premier lancement (barre d'aide, clavier complet AZERTY/QWERTY intégré ou mode minimaliste).

---

## Aperçu

| Accueil — Clair (2000s) | Accueil — Sombre |
| :---: | :---: |
| <img src=".github/assets/screenshot-home-light.png" alt="Écran d'accueil Tuxthographe 0.5.0 en thème Clair 2000s" width="100%"> | <img src=".github/assets/screenshot-home-dark.png" alt="Écran d'accueil Tuxthographe 0.5.0 en thème Sombre" width="100%"> |
| **Moteur & Clés (Mistral, Gemini, Groq, IA locale)** | **Tutoriel guidé (étape 2)** |
| <img src=".github/assets/screenshot-engines-dark.png" alt="Écran Moteur et Clés avec Mistral, Gemini, Groq, Grammalecte et Qwen3.5 2B" width="100%"> | <img src=".github/assets/screenshot-wizard-dark.png" alt="Tutoriel étape 2 présentant Mistral, Google Gemini et Groq" width="100%"> |

---

## Téléchargement et installation

Tous les téléchargements légers (< 40 Mo, sans gros modèle IA embarqué) sont sur la page **[Releases](https://github.com/AlaarYo/Tuxthographe/releases)**, accompagnés de `SHA256SUMS.txt`.
Pour une installation guidée en 1 page sans jargon : **[docs/GUIDE_PROCHES.md](docs/GUIDE_PROCHES.md)**.

| Plateforme | Fichier | Notes |
| :--- | :--- | :--- |
| **Windows** | `Tuxthographe-Setup-0.5.0.exe` | Installateur sans droits administrateur |
| **Windows (portable)** | `Tuxthographe-0.5.0-windows-portable.zip` | Sans installation |
| **Linux** | `Tuxthographe-0.5.0-linux-portable.tar.gz` | Archive portable sans root (Wayland & X11). Aussi disponible via `flake.nix` sous NixOS |
| **Android (standard)** | `Tuxthographe-0.5.0-standard.apk` | Sans permission d'accessibilité |
| **Android (bulle)** | `Tuxthographe-0.5.0-bulle.apk` | Avec bulle flottante (installation via `adb install`) |

---

## Liens utiles

- [Guide rapide pour les proches](docs/GUIDE_PROCHES.md)
- [Journal des modifications](CHANGELOG.md)
- [À propos et crédits](CREDITS.md)
- [Sécurité](SECURITY.md)
- [Contribuer](CONTRIBUTING.md)
- [Licence MIT](LICENSE)
