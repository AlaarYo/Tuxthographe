<div align="center">

<img src=".github/assets/hero-banner.png" alt="Tuxthographe v0.5 — Correcteur et reformulateur IA libre, privé et hors-ligne" width="100%">

<br>

**L'alternative libre, privée et hors-ligne à Grammarly et Antidote.**
Corrige et reformule tes textes directement dans n'importe quelle application, sans abonnement et sans style robotique — sur **Windows 11**, **Linux / NixOS** et **Android**.

<br>

[![Version](https://img.shields.io/badge/version-0.5.0-2563EB?style=for-the-badge)](https://github.com/AlaarYo/Tuxthographe/releases)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-10B981?style=for-the-badge)](LICENSE)
[![Tests Python](https://img.shields.io/github/actions/workflow/status/AlaarYo/Tuxthographe/python-tests.yml?branch=main&style=for-the-badge&label=Tests%20PC)](https://github.com/AlaarYo/Tuxthographe/actions/workflows/python-tests.yml)
[![Build Android](https://img.shields.io/github/actions/workflow/status/AlaarYo/Tuxthographe/android-apk.yml?branch=main&style=for-the-badge&label=Android%20APK)](https://github.com/AlaarYo/Tuxthographe/actions/workflows/android-apk.yml)
[![GitHub Stars](https://img.shields.io/github/stars/AlaarYo/Tuxthographe?style=for-the-badge&color=F59E0B)](https://github.com/AlaarYo/Tuxthographe/stargazers)

![Windows 11](https://img.shields.io/badge/Windows%2011-0078D6?style=flat-square&logo=windows11&logoColor=white)
![Linux / NixOS](https://img.shields.io/badge/Linux%20%2F%20NixOS-5277C3?style=flat-square&logo=nixos&logoColor=white)
![Android](https://img.shields.io/badge/Android-3DDC84?style=flat-square&logo=android&logoColor=black)
![Wayland](https://img.shields.io/badge/Wayland-Hyprland%20%7C%20Sway%20%7C%20Niri-6366F1?style=flat-square)
![IA Locale](https://img.shields.io/badge/Hors--ligne-Grammalecte%20%2B%20LLM%20local-F59E0B?style=flat-square)
![WCAG AA/AAA](https://img.shields.io/badge/Accessibilit%C3%A9-WCAG%20AA%2FAAA-0EA5E9?style=flat-square)

<br>

[Démo](#-démo-en-action) · [Pourquoi ?](#-pourquoi-tuxthographe-existe) · [Comparatif](#-comparatif) · [Captures](#-aperçu-de-linterface-v05) · [Télécharger](#-téléchargement--démarrage-rapide) · [Fonctionnalités](#-ce-qui-rend-la-v05-unique) · [FAQ](#-questions-fréquentes) · [Contribuer](#-contribuer)

</div>

---

## Démo en action

<div align="center">

<img src=".github/assets/demo-tuxthographe.gif" alt="Démonstration de Tuxthographe : correction chirurgicale avant et après en un raccourci clavier" width="820">

<br>

Place ton curseur dans une phrase (ou surligne-la) dans n'importe quelle app — navigateur, mail, Discord, LibreOffice :
**`Ctrl` + `Maj` + `Espace`** corrige les fautes sans changer ton style · **`Ctrl` + `Alt` + `Espace`** reformule naturellement.

</div>

---

## Pourquoi Tuxthographe existe

> En France, l'orthographe ne sert pas seulement à se comprendre : elle fonctionne trop souvent comme un marqueur social qui trie, pénalise et stigmatise.
>
> **Tuxthographe** est né pour aider un maximum de personnes face à cette discrimination, sans les enfermer dans un abonnement à 100 €/an ni livrer leurs textes privés à une plateforme opaque.

Pensé à la fois pour **des proches non techniques** (installation sans droits admin, tutoriel en 4 étapes, zéro jargon, mode d'emploi d'une page) et pour **les utilisateurs exigeants** (Linux/NixOS, Wayland, IA locale Q4 isolée, multi-clés, routeur hybride, accessibilité WCAG AA/AAA).

> Lire l'histoire complète et la note de l'autrice : [**`CREDITS.md`**](CREDITS.md)

---

## Comparatif

| Critère | **Tuxthographe v0.5** | Grammarly | LanguageTool | Antidote |
| :--- | :---: | :---: | :---: | :---: |
| **Prix** | **Gratuit & libre** *(hors-ligne ou clé gratuite)* | Abonnement (~144 $/an) | Freemium (~60 €/an) | Payant (~120 € ou abo) |
| **Code source ouvert** | ✅ **MIT** | ❌ | ⚠️ Partiel | ❌ |
| **100 % hors-ligne** | ✅ **Grammalecte + IA locale Q4** | ❌ | ⚠️ Serveur dédié | ✅ |
| **Choix du moteur IA** | ✅ **Gemini, Claude, OpenAI, Mistral, Groq, Ollama, Local** | ❌ Imposé | ❌ Imposé | ❌ Imposé |
| **Style naturel / anti-tics IA** | ✅ **Patch chirurgical + post-nettoyage** | ❌ | ❌ | ⚠️ Classique |
| **Windows + Linux/NixOS (Wayland)** | ✅ **Natif (Hyprland, Sway, Niri, KDE, GNOME, X11)** | ❌ Pas de Linux | ⚠️ Extensions | ⚠️ Linux limité |
| **Android avec clavier AZERTY intégré** | ✅ **3 modes au choix (dont clavier complet)** | ✅ | ⚠️ Limité | ❌ |
| **Liste noire Confidentialité (0 octet)** | ✅ **Intégrée** | ❌ | ❌ | ✅ (local) |
| **Accessibilité WCAG AA/AAA** | ✅ **Clair, Sombre, Contraste élevé AAA, 90–130 %** | ⚠️ | ⚠️ | ⚠️ |

---

## Aperçu de l'interface (v0.5)

| Mode Simple — Thème Sombre (WCAG AA) | Mode Simple — Thème Clair (WCAG AA) |
| :---: | :---: |
| <img src=".github/assets/screenshot-home-dark.png" alt="Écran d'accueil Tuxthographe v0.5 en thème sombre" width="100%"> | <img src=".github/assets/screenshot-home-light.png" alt="Écran d'accueil Tuxthographe v0.5 en thème clair" width="100%"> |
| **Moteur, Pool multi-clés, QR & IA Locale** | **Tutoriel guidé en 4 étapes (zéro jargon)** |
| <img src=".github/assets/screenshot-engines-dark.png" alt="Écran Moteur et Clés avec Grammalecte et IA locale Qwen3" width="100%"> | <img src=".github/assets/screenshot-wizard-dark.png" alt="Tutoriel de configuration rapide en 4 étapes" width="100%"> |

---

## Téléchargement & démarrage rapide

> **Tu installes Tuxthographe pour toi ou un proche ?**
> Lis le **[Guide rapide en 1 page (`docs/GUIDE_PROCHES.md`)](docs/GUIDE_PROCHES.md)** — installation simple sur Windows et Android, sans aucun jargon.

Tous les installeurs sont **légers (< 35 Mo)** : aucun gros modèle IA n'est embarqué. Les modèles hors-ligne se téléchargent uniquement à la demande.

| Plateforme | Fichier recommandé | Notes |
| :--- | :--- | :--- |
| **Windows 11** | `Tuxthographe-Setup-0.5.0.exe` | Installateur **sans droits administrateur** (mise à jour en place, clés conservées) |
| **Windows portable** | `Tuxthographe-0.5.0-windows-portable.zip` | Sans installation (clé USB / dossier libre) |
| **Linux / NixOS** | `Tuxthographe-0.5.0-linux-portable.tar.gz` ou `flake.nix` | Archive portable sans root ou module Flake / Home Manager |
| **Android (standard)** | `Tuxthographe-0.5.0-standard.apk` | Sans permission d'accessibilité, installable directement |
| **Android (bulle USB)** | `Tuxthographe-0.5.0-bulle.apk` | Avec bulle flottante (installation via `adb install`) |

Toutes les archives sont accompagnées de leur empreinte `SHA256SUMS.txt`.

[**→ Télécharger la dernière version sur GitHub Releases**](https://github.com/AlaarYo/Tuxthographe/releases)

### Installation rapide en ligne de commande

**NixOS / Home Manager (`flake.nix`)** :
```nix
inputs.tuxthographe.url = "github:AlaarYo/Tuxthographe";
```

**Linux / NixOS (script d'installation)** :
```bash
git clone https://github.com/AlaarYo/Tuxthographe.git && cd Tuxthographe
chmod +x installers/nixos/*.sh
./installers/nixos/install_nixos.sh --provider claude
```

**Windows 11 (depuis les sources)** :
```powershell
git clone https://github.com/AlaarYo/Tuxthographe.git
cd Tuxthographe
.\installers\windows\Installer_Tuxthographe.bat
```

---

## Ce qui rend la v0.5 unique

### Simple pour tout le monde, puissant pour les pros
- **Mode Simple par défaut** : 4 écrans limpides (`Accueil`, `Moteur & Clés`, `Historique`, `Réglages`), tutoiement chaleureux et **tutoriel en 4 étapes**.
- Interrupteur **`Afficher les options avancées`** pour débloquer prompts, températures, modèles par mode, profils de contexte, bêtas et Diagnostic.
- **Accessibilité WCAG 2.1** : thèmes `Système`, `Clair`, `Sombre` (AA) et `Contraste élevé` (AAA), échelles `90 %–130 %`, double encodage couleur + symbole, focus clavier et TalkBack.

### Style naturel & anti-tics IA
- **Socle activé par défaut** : évite automatiquement les clichés IA français (*« il convient de… », « en outre », « incontournable »*…) et préserve le rythme naturel des phrases.
- **Post-nettoyage typographique déterministe** : retire les `—`, `**gras**`, `###` et puces ajoutés à tort, tout en conservant tes apostrophes `’`, ton code et tes URLs.
- **Correction chirurgicale** (Voie A) par patch JSON minimal dès 200 caractères en mode Rapide + **Empreinte de mon style** (*Few-Shot* 3–5 exemples par profil).
- Mesuré sur corpus français (`tests/benchmark_natural_style.py`) : **score de préservation 97,3/100**, **0 cliché IA ajouté**, **100 % de repli sûr** en cas de JSON invalide.

### Hors-ligne, IA locale 1-clic & vie privée réelle
- **Palier 0 (sans IA)** : **Grammalecte FR 2.3.0** embarquable en 1 clic (~6–15 Mo, in-process Python sur PC / QuickJS sur Android).
- **Paliers 1 & 2 (SLM/LLM Q4 1.7B–8B)** : `Qwen3`, `SmolLM3`, `Ministral`, `Gemma 3` téléchargeables à la demande avec reprise `Range`, alerte 4G et vérification **SHA-256**.
- Exécution strictement isolée : `llama-server` sur `127.0.0.1` avec jeton Bearer éphémère (Job Object Win32 / groupe POSIX) sur PC ; processus isolé `android:process=":llm"` (`LiteRT-LM`) sur Android.
- **Liste noire Confidentialité** (0 octet envoyé sur le réseau), clés chiffrées (**DPAPI** / **Keystore Android** / `0600`) et **transfert QR code chiffré AES-256-GCM + PIN 6 chiffres** PC ↔ Android.

### Ultra-rapide & résilient
- Transport unifié **`httpx[http2]` SSE** avec délai premier token (`TTFT = 4,0 s`) : bascule quasi instantanée sur `503`/`504`.
- **Pool multi-clés** par fournisseur avec rotation automatique sur quota (`429` RPM `60 s` / journalier `1 h`).
- Sondes matériel (RAM, CPU, AVX2, GPU/VRAM, batterie OS) et réseau (hors-ligne, 4G/limitée).

### Android refondu sans compromis
- Anti-crash au redémarrage (*lazy* + Direct Boot).
- **3 modes au premier lancement** : **Barre d'aide** (`companion_ime` avec retour auto immédiat + `↩ Annuler`), **Clavier complet AZERTY/QWERTY intégré** (accents français en appui long, `?123`, barre Tux), ou **Version minimaliste**.
- **Auto-MAJ silencieuse** (SemVer 2.0.0, `ETag`/`304`, SHA-256), **`Signaler un bug`** 100 % anonyme et **`Aide (mon IA)`** sanitisé.

<details>
<summary><b>Sous le capot — Architecture, routage hybride & tests</b></summary>

<br>

Priorité de routage inviolable dans `tuxthographe/core/routing.py` et `LlmRouter.kt` :

```mermaid
flowchart LR
    A["Raccourci / Texte"] --> B{"Liste noire Confidentialité ?"}
    B -->|Oui| C["Moteur hors-ligne uniquement"]
    C -->|Absent| D["Blocage TUX-PRIV-BLOCK (0 octet réseau)"]
    B -->|Non| E{"Politique + Réseau / Batterie"}
    E -->|Hors-ligne / Privé strict| C
    E -->|Auto / Cloud| F["Pool multi-clés → Cascade modèles → Fallback fournisseur"]
    F -->|Succès SSE TTFT ≤ 4 s| G["Post-nettoyage style naturel"]
    F -->|Échec total| C
    C -->|Succès| G
    G --> H["Remplacement discret + Undo"]
```

**Exécuter les tests automatisés** :

```powershell
# Windows 11
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe main.py --version
.\.venv\Scripts\python.exe main.py --diagnose
```

```bash
# Android
cd android
./gradlew testStandardDebugUnitTest testBulleDebugUnitTest --no-daemon
```

</details>

---

## Questions fréquentes

<details>
<summary><b>Combien coûte Tuxthographe ? Ai-je besoin d'un abonnement ?</b></summary>
<br>
Tuxthographe est <b>100 % gratuit et open source (MIT)</b>. Tu peux l'utiliser sans aucun compte avec <b>Grammalecte</b> ou une <b>IA locale hors-ligne</b>, ou bien coller ta propre clé API (par exemple une clé gratuite <b>Mistral</b>, <b>Google Gemini</b> ou <b>Groq</b>), ou ton instance locale <b>Ollama</b>.
</details>

<details>
<summary><b>Est-ce que mes textes ou mes mots de passe partent sur internet ?</b></summary>
<br>
En mode <b>Hors-ligne</b> (Grammalecte ou IA locale), rien ne quitte ton appareil. En mode en ligne, toute application ou mot-clé ajouté à ta <b>liste noire Confidentialité</b> est bloqué localement avec <b>0 octet envoyé</b>. Tes clés API sont chiffrées localement (DPAPI Windows / Keystore Android / <code>0600</code> Linux) et les rapports de bug sont 100 % anonymes et sanitisés.
</details>

<details>
<summary><b>Ça fonctionne vraiment sous Linux, NixOS et Wayland (Hyprland, Sway, Niri) ?</b></summary>
<br>
Oui ! Le dépôt fournit un <code>flake.nix</code> complet (paquet, <code>devShell</code>, modules <b>Home Manager</b> et <b>NixOS</b>), une archive portable sans root, et une implémentation native <code>linux_ops.py</code> compatible Hyprland, Sway, Niri, i3, KDE, GNOME et X11.
</details>

<details>
<summary><b>Quelle est la différence entre Android « standard » et « bulle » ?</b></summary>
<br>
L'édition <b><code>standard</code></b> n'utilise aucune permission d'accessibilité (plus simple à installer directement sur téléphone) et propose le clavier complet AZERTY/QWERTY intégré ou la barre d'aide. L'édition <b><code>bulle</code></b> ajoute une bulle flottante par-dessus les applications et s'installe par câble USB (<code>adb install</code>).
</details>

<details>
<summary><b>Pourquoi un pingouin avec un béret ?</b></summary>
<br>
Parce que <b>Tux Professeur</b> est sympathique, lisible même en tout petit dans la barre des tâches — et qu'honnêtement, Tux est trop classe.
</details>

---

## Documentation

- [Guide rapide pour les proches (1 page)](docs/GUIDE_PROCHES.md)
- [Guide d'aide pour assistants IA](docs/AIDE_IA.md)
- [Journal des modifications (`CHANGELOG.md`)](CHANGELOG.md)
- [Feuille de route v0.5 (`ROADMAP_V05.md`)](ROADMAP_V05.md)
- [Guide Keystore Release Android](docs/GUIDE_KEYSTORE_ANDROID.md)
- [Guide déploiement Worker de rapports](docs/GUIDE_WORKER_REPORTS.md)
- [À propos, mission & crédits (`CREDITS.md`)](CREDITS.md)
- [Politique de sécurité (`SECURITY.md`)](SECURITY.md)

---

## Contribuer

Les contributions sont chaleureusement bienvenues — **code** (Python, Kotlin, Nix), **accessibilité**, **linguistique française**, **tests terrain** ou **documentation**, quel que soit ton niveau.

- [Guide de contribution (`CONTRIBUTING.md`)](CONTRIBUTING.md)
- [Code de conduite (`CODE_OF_CONDUCT.md`)](CODE_OF_CONDUCT.md)
- [Ouvrir une Issue](https://github.com/AlaarYo/Tuxthographe/issues) · [Rejoindre les Discussions](https://github.com/AlaarYo/Tuxthographe/discussions)

<div align="center">

<br>

**Ce projet te parle ou t'aide au quotidien ?**
Laisse une **⭐ Star** en haut de la page — ça donne énormément de visibilité au projet et ça aide d'autres personnes à découvrir une alternative libre et bienveillante.

Fait avec conviction et sous licence [MIT](LICENSE) par [@AlaarYo](https://github.com/AlaarYo) et la communauté.

</div>
