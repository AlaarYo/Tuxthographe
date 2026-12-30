# Journal des modifications (Changelog)

## v0.5.0 — Refonte Solidité, Accessibilité, IA Locale & Style Naturel (2026-12-27)

### Packaging & Distribution légère (Multi-OS)
- **Windows** : build `PyInstaller --onedir` empaqueté en installateur **Inno Setup** sans droits administrateur (`Tuxthographe-Setup-0.5.0.exe`, mise à jour en place conservant clés et réglages) **+** archive portable (`Tuxthographe-0.5.0-windows-portable.zip`).
- **Linux / NixOS** : mise à jour de `flake.nix`, `shell.nix` et `install_nixos.sh` (copie `models_manifest.json`, `CREDITS.md`, `docs/`) **+** archive portable (`Tuxthographe-0.5.0-linux-portable.tar.gz`).
- **Android** : APK Release signés `Tuxthographe-0.5.0-standard.apk` et `Tuxthographe-0.5.0-bulle.apk` (`versionCode: 17`, < 35 Mo hors modèles), correction de la normalisation du suffixe `-bulle` dans `AppUpdater`.
- **CI GitHub Releases** : nouveau workflow unifié `.github/workflows/release.yml` (Windows + Linux + Android + `SHA256SUMS.txt`).
- **Compatibilité binaire gelé** : `get_bundle_root()`, `resolve_resource_path()`, démarrage auto `--minimized` sur `sys.executable`, et téléchargement/lancement vérifié SHA-256 des mises à jour GitHub `.exe`.
- **Documentation** : nouveau guide 1 page [`docs/GUIDE_PROCHES.md`](docs/GUIDE_PROCHES.md), mise à jour `docs/AIDE_IA.md` (tutoiement), `README.md` et `AGENTS.md`.

### Cœur réseau, Multi-Clés & Routage hybride
- Transport `httpx[http2]` unifié avec streaming SSE et délai premier token (`TTFT = 4,0 s`) : bascule quasi instantanée sur `503`/`504`.
- Pool multi-clés chiffrées (DPAPI Windows / Android Keystore) avec rotation automatique sur `429` (cooldown `60 s` RPM / `3 600 s` journalier).
- Routeur hybride et **liste noire Confidentialité** (vide par défaut + suggestions opt-in) garantissant 0 requête réseau.
- Catalogue d'erreurs `TUX-*` (16 codes clairs en français simple).
- Correctifs issus des traces PC : profil `Mail / Pro` (`webmail`, `roundcube`, `zimbra`, `sogo`…), règle chirurgicale UIA `50033` pour apps Electron.

### Style naturel & Anti-tics IA
- Socle **Style naturel** activé par défaut (conservant le rythme des phrases et les apostrophes typographiques `’`) + post-nettoyage typographique déterministe.
- **Voie A — Correction chirurgicale** par patch JSON minimal en mode Rapide (≥ 200 car., repli transparent).
- **Voie B — Empreinte de mon style** (*Few-Shot* 3–5 exemples par profil).

### IA locale & Hors-ligne (PC + Android)
- **Palier 0 (sans IA)** : **Grammalecte FR 2.3.0** (in-process Python sur PC / QuickJS sur Android).
- **Paliers 1 & 2** : SLM/LLM 1.7B–8B Q4 téléchargeables à la demande avec reprise `Range` et vérification SHA-256 (`llama-server` isolé avec Job Object Win32 sur PC ; `LiteRT-LM` isolé dans `android:process=":llm"` sur Android).
- Sondes matériel et réseau (alerte/blocage 4G, stockage Interne/SD sur Android, économie batterie OS).

### Expérience utilisateur, Tutoriel & Accessibilité (Desktop + Android)
- **Architecture UI Desktop modulaire** (`tuxthographe/ui/`) avec **Mode Simple** (4 vues) / **Mode Avancé** (7 vues) et **Tutoriel 4 étapes** (Gemini & Claude côte à côte, QR code, hors-ligne, zone d'essai).
- **Android refondu** : anti-crash au redémarrage (*lazy* + Direct Boot), 3 modes au premier lancement (Barre d'aide `companion_ime`, **Clavier complet AZERTY/QWERTY intégré**, Minimaliste), scanner QR hors-ligne (AES-256-GCM + PIN 6 chiffres), thème par défaut `Système` (DayNight).
- **Tutoiement chaleureux unifié** et **phrase d'essai unifiée** sur Desktop et Android ; audit automatisé **Zéro Jargon**, focus rings clavier, contrastes AA/AAA et TalkBack.
- **Auto-MAJ silencieuse** (SemVer 2.0.0 strict, `ETag`/`304`, SHA-256), **Crash Guard v2**, **Signaler un bug** 100 % anonyme (client Worker Cloudflare + secours copier/fichier), **Aide (mon IA)**.

---

## v0.4.0 — Version stable, interface sobre & accessibilité (2026-12-25)

### Interface & Accessibilité (Desktop)
- Refonte complète de la fenêtre principale avec une **navigation latérale sobre** (`Accueil`, `Modes & Prompts`, `Contextes`, `Historique`, `Diagnostic`, `Paramètres`) sans emojis superflus.
- **Thèmes professionnels conformes WCAG 2.1** (`tuxthographe/theme.py`) :
  - **Système (auto)**, **Clair**, **Sombre** (ratio AA ≥ 4,5:1 vérifié automatiquement sur chaque paire de couleurs).
  - **Contraste élevé** (ratio AAA ≥ 7:1, bordures renforcées 2 px).
- **Mise à l'échelle de l'interface** : 90 %, 100 %, 115 %, 130 % avec vues entièrement défilantes.
- **Notifications d'état accessibles** : symbole distinct par état (`✓`, `…`, `i`, `!`, `✕`) en plus de la couleur, et durée réglable (Standard / 1,75× / 2,5×).
- **Signaux sonores discrets optionnels** (`tuxthographe/audio.py`) pour succès, avertissement et erreur (multi-OS, non-bloquant).
- **Diffs accessibles** avec marqueurs textuels optionnels (`[-supprimé-] / [+ajouté+]`, activés automatiquement en Contraste élevé).
- **Navigation clavier complète** : `Ctrl+1` à `Ctrl+6`, `Ctrl+S` (enregistrer), `Ctrl+P` (pause), `Ctrl+Entrée` (zone d'essai / retour rapide), `Échap`, `F1` (aide raccourcis).
- **Barre inférieure unique** avec indicateur « Modifications non enregistrées », bouton `Annuler` et confirmation avant fermeture si modifié.
- **Historique** avec recherche en direct, filtre par mode (`Tous` / `Rapide` / `Reformulation`), bouton « Tester dans l'essai » et confirmations avant suppression.
- **Diagnostic Wayland** amélioré : sélecteur de compositeur (`Hyprland`, `Sway`, `Niri`, `GNOME / KDE`) et bouton « Copier la configuration ».
- **Bandeau d'accueil** guidant l'utilisateur si aucune clé API n'est encore configurée.

### Nouveautés fonctionnelles & Robustesse
- **Import / Export portable de configuration JSON** compatible Desktop ↔ Android (aucune clé API exportée ; les clés Windows `dpapi:` étrangères sont ignorées proprement).
- **Suivi d'annulation (Undo)** côté contrôleur : bouton rapide « Copier le dernier original » sur l'Accueil.
- **Réglages exposés dans l'UI** : délais maximaux (`request_timeout_fast_s` / `request_timeout_reformulate_s`) et limite de lignes Zéro Sélection (`zero_selection_max_lines`).
- **Flag CLI `--version`** sur `main.py`.
- **Mode diagnostic / retour rapide** désormais désactivé par défaut (`test_mode = False`) pour une expérience logicielle stable au quotidien (réactivable en 1 clic dans `Paramètres`).

### Corrections de bugs
- **Isolation des moteurs LLM** (`llm_factory.py`, `controller.py`, Android `LlmRouter.kt`) : tester une clé API, lister les modèles ou lancer la zone d'essai avec une autre configuration ne mute plus les singletons actifs et n'invalide plus leurs caches.
- **Zone d'essai** : affiche le vrai fournisseur actif (au lieu de « Gemini » en dur), ajoute le faux contexte `ai_prompt` (`chatgpt.com`) et renvoie directement `result.trace_id` pour éviter toute condition de course.
- **Anthropic Claude** : mémorisation des modèles sans *Adaptive Thinking* (`_no_thinking_models`) et protection du chemin de secours `529/503` contre les erreurs HTTP 400.
- **Linux (`linux_ops.py`)** : parité `format_hotkey(parse_hotkey(...))` pour les touches nommées (`Space`, `Enter`, `Tab`, `Esc`, `Pause`, etc.).
- **Journalisation (`logging_setup.py`)** : respect de `XDG_CONFIG_HOME` sous Linux.
- **Validation des raccourcis** : détection des doublons avant enregistrement et vérification du retour de `set_autostart()`.
- **Ouverture de fichiers** sécurisée (`safe_open_path`) sans crash si l'OS échoue.

### Android (v0.4.1-android, build 13)
- Correction de la mutation de singletons dans `LlmRouter.kt`.
- Libellés UI sobres sans emojis sur les vues principales, la bulle flottante et la mini-barre clavier.
- Amélioration de l'accessibilité TalkBack (`contentDescription`) et cibles tactiles ≥ 48 dp sur les boutons d'action.
- Dialogues de confirmation avant suppression d'historique ou de profil.

### CI / Qualité
- Nouveau workflow GitHub Actions `.github/workflows/python-tests.yml` (Windows + Ubuntu, Python 3.12).
- Nouvelle suite de tests `tests/test_v04.py` (audit WCAG AA/AAA, parité OS, portabilité config, isolation des moteurs LLM, Undo, audio, diffs accessibles).
