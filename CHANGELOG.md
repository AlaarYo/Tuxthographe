# Journal des modifications (Changelog)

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
