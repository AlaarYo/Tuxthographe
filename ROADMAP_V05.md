# ROADMAP_V05.md — Plan Directeur Vivant de Tuxthographe v0.5.0

> **Fichier mémoire partagé entre TOUTES les discussions IA (Antigravity, Claude Code, Gemini, Codex, etc.).**
> Ce document rassemble **100 % des idées, décisions, audits, techniques, tests et questions** issus de toutes les discussions préparatoires pour la grosse refonte **v0.5.0** (destinée à être ouverte aux proches).
>
> **Deux mots d'ordre absolus :** **SOLIDITÉ** et **ACCESSIBILITÉ**.

---

## 1. Mode d'emploi pour les discussions IA (LIRE EN PREMIER)

### Règles de lecture et d'écriture (fichier vivant)
- **Toute discussion qui travaille sur Tuxthographe v0.5 doit lire ce fichier en premier.**
- **Toute discussion peut modifier ce fichier** pour :
  - ajouter une nouvelle idée ou sous-tâche (avec une explication courte du *pourquoi*),
  - retirer ou déplacer un point (ne pas effacer silencieusement : barrer ou noter le retrait + la raison dans le **Journal des modifications** en fin de fichier),
  - cocher les cases `[ ]` → `[-]` (en cours) → `[x]` (terminé),
  - ajouter des **questions rapides** dans la section du palier concerné,
  - consigner les réponses de l'utilisatrice et les choix d'affinage.
- **Toujours respecter les règles critiques de `AGENTS.md`** (isolation multi-OS `win32_ops`/`linux_ops`, rétrocompatibilité `AppConfig.api_key`, Adaptive Thinking Claude sans `temperature`, `DEVNULL` sur `wl-copy`/`xclip`, zéro fuite de secrets, encodages LF / UTF-8 BOM, autostart NixOS sans `/nix/store`).
- **Esprit critique obligatoire** : ne jamais appliquer aveuglément une ancienne méthode si une technique plus solide, plus légère ou moins sujette aux bugs existe. Expliquer le changement dans la section du palier.

### Protocole de travail en 3 prompts par gros palier

Chaque gros palier (Palier 0 à Palier 9) suit strictement ce rythme :

1. **Prompt 1 — Utilisatrice : `go` (ou `go palier N`)**
   - L'IA lit `ROADMAP_V05.md` et vérifie les dépendances du palier.
   - L'IA fait le **MAXIMUM en autonomie** sur tout le palier : architecture, code complet, gestion d'erreurs, documentation locale, et **exécution de 100 % des tests autonomes** jusqu'à ce qu'ils soient verts.
   - L'IA met à jour les cases `[x]` dans `ROADMAP_V05.md` et passe le statut du palier à `[~] Codé — en attente de réponses`.
   - **L'IA stocke un maximum de questions courtes et rapides** (format QCM `A/B/C`, `Oui/Non`, choix numérotés très faciles à répondre en 30 secondes) dans le bloc **« Questions rapides à poser »** du palier ET les pose via l'interface dédiée `ask_question` d'Antigravity (préférée par l'utilisatrice). Plus il y a de questions précises et rapides sur les comportements, libellés, seuils, ergonomie et cas limites, mieux l'IA comprend l'intention exacte.
2. **Prompt 2 — Utilisatrice : réponses rapides aux questions**
   - L'utilisatrice répond rapidement (ex. `1A, 2 oui, 3B, 4 non…`), peut ajouter/enlever des éléments ou donner des précisions.
   - L'IA enregistre toutes les réponses dans le bloc **« Réponses & décisions d'affinage »** de `ROADMAP_V05.md` (et ajuste les autres paliers si une réponse les impacte). Si un détail critique reste ambigu, elle pose 1 ou 2 micro-questions complémentaires, sinon elle confirme que le plan d'affinage est prêt.
3. **Prompt 3 — Utilisatrice : `go` (ou `go affinage`)**
   - L'IA lance l'**affinement complet** de tout ce qui a été codé au palier grâce aux réponses reçues.
   - L'IA relance **tous les tests autonomes** (unitaires, intégration, smoke GUI / Gradle, non-régression).
   - L'IA marque le palier `[x] Validé & affiné` dans `ROADMAP_V05.md`, renseigne le **Journal des modifications**, et indique que le palier suivant est prêt pour le prochain `go`.

*(Si l'utilisatrice souhaite combiner Prompt 2 + lancement immédiat de l'affinage en disant « voici mes réponses, go affinage », l'IA peut enchaîner directement les étapes 2 et 3.)*

---

## 2. Décisions déjà verrouillées & Périmètre global

### Décisions actées par l'utilisatrice
1. **Dépôt principal GitHub (`AlaarYo/Tuxthographe`)** : **public** (déjà basculé en public ; un audit complet de l'historique Git est prévu au Palier 0 pour être 100 % serein).
2. **Centralisation des bugs/crashs des proches (sans compte GitHub)** :
   - Dépôt privé dédié **`AlaarYo/Tuxthographe-reports` DÉJÀ CRÉÉ et configuré** (25 labels sémantiques IA, `ISSUE_SCHEMA.md` v2 jusqu'à 128 Ko ultra-riche pour attraper même les bugs imprévus, template d'Issue, et relais `worker/worker.js` Cloudflare Worker gratuit prêt à déployer).
   - Secours hors-ligne obligatoire dans l'app : bouton *« Copier le rapport »* + export `.md`/`.json`.
3. **IA locale Android** : **complète dès la v0.5.0** (Palier 0 Grammalecte QuickJS + Paliers 1–2 SLM téléchargeables à la demande, obligatoirement isolés dans `android:process=":llm"`, choix stockage Interne vs Carte SD, `WorkManager` + alerte 4G).
4. **Distribution légère sur GitHub Releases** *(aucun gros modèle IA inclus dans les installeurs — téléchargement à la demande uniquement)* :
   - **Windows** : Installateur `.exe` sans droits admin (`PyInstaller --onedir` + Inno Setup) **+** archive `.zip` portable.
   - **Linux / NixOS** : `flake.nix` / `shell.nix` / `install_nixos.sh` **+** archive portable Linux.
   - **Android** : APK Release signés avec keystore persistant (`Standard` + `Bulle`, < 35 Mo hors modèles).
5. **Style humain & anti-détection IA** :
   - **Socle automatique activé par défaut** (*Style naturel anti-tics IA* + post-nettoyage typographique), désactivable dans `Paramètres` **avec explication pédagogique claire dans l'interface**.
   - **Batterie de tests sur corpus français** avant d'arbitrer/figer la **Voie A** (*Correction Chirurgicale* par patch JSON minimal en mode Rapide) et proposer la **Voie B** (*Empreinte de mon style* en 3–5 exemples Few-Shot) en option avancée, toutes deux expliquées simplement dans l'UI.
6. **Paliers hors-ligne simplifiés (3 paliers nets + override manuel)** :
   - **Palier 0 — Classique (Sans IA)** : **Grammalecte** (~15 Mo, Algoo v2.3+ Python sur PC / QuickJS sur Android), **signalé explicitement comme sans IA et moins avancé** (orthographe/grammaire uniquement).
   - **Palier 1 — IA Locale Équilibrée** : SLM **1.7B–3B Q4** (`Qwen3 1.7B`, `SmolLM3 3B`, `Ministral 3B`, ~1,2–2,0 Go).
   - **Palier 2 — IA Locale Puissante** : LLM **4B–8B Q4** (`Qwen3 4B`, `Gemma 3 4B`, jusqu'à 8B sur GPU, ~2,6–5,0 Go).
   - *(Palier « mini LLM < 1,5B » volontairement supprimé car trop peu fiable en français.)*
7. **Batterie simplifiée** : pas de bascule dynamique d'un gros LLM local vers un petit LLM local (cold start coûteux). Uniquement bascule optionnelle vers Cloud (si autorisé + avertissement) ou Grammalecte sous 20–25 % / mode économie OS — **jamais** si l'app est en liste noire Confidentialité.
8. **Philosophie UX** : **Mode Simple par défaut** (utilisable par un proche non technique comme « ma mère ») + interrupteur **`Afficher les options avancées`** qui range tout le technique/bidouilleur (Ollama/LAN, prompts bruts, températures, Bulle/Menu sélection Android, Diagnostic).
9. **Clavier Android** : au premier lancement, proposer à l'utilisateur de choisir son mode d'intégration : **(a)** un clavier minimaliste qui ne peut pas écrire (le **deuxième clavier utilitaire `TuxQuickImeService`**, méthode principale actuelle : 2 gros boutons + `↩ Annuler` + `⌨ Clavier` + badge moteur dans un coin), **(b)** un **remplacement total du clavier de base** (clavier complet à développer plus tard sur la base d'un clavier open source existant), ou **(c)** une **version minimaliste** similaire aux autres plateformes (desktop). Par défaut, Tuxthographe **ne doit JAMAIS remplacer silencieusement** le clavier par défaut au démarrage sans choix explicite de l'utilisateur.
10. **Stratégie Git v0.5** : travail sur une branche d'intégration **`v0.5`** (et sous-branches `v0.5/*`) jusqu'au Palier 9 ; `main` reste propre et stable sur `v0.4.0`. CI Python et Android actives sur `v0.5` et `v0.5/*`. Version en cours : **`0.5.0-dev`** (Desktop) et **`0.5.0-android-dev`** (Android).

### Ce qui est volontairement ÉCARTÉ pour la v0.5
- ❌ **Pas de détecteur d'IA local PyTorch / Transformers** embarqué (trop lourd en RAM/disque sur Windows, NixOS et Android).
- ❌ **Pas de double passe systématique** « réécrire puis ré-humaniser » (latence et coût API doublés).
- ❌ **Pas d'injection de fautes artificielles ni de caractères invisibles / homoglyphes** (nuit à la crédibilité humaine et à la fiabilité grammaticale).
- ⏳ **Clavier AZERTY complet basé sur un clavier open source existant** (ex. HeliBoard/FlorisBoard) : reporté à une étape ultérieure (voir Palier 6, point `6.6`), mais le **choix de mode au premier lancement** doit être prévu dès la v0.5 Android.
- ❌ **Pas de gros modèles `.gguf` hébergés sur GitHub Releases** (limite stricte 2 GiB) → `models_manifest.json` sur GitHub + modèles sur Hugging Face Hub.
- ❌ **Pas de compilation `llama-cpp-python` dans le venv** (fragile sous Python 3.14 / Windows) → sous-processus `llama-server` officiel isolé.
- ❌ **Pas de SAF (`content://`) pour la carte SD Android** (empêche `mmap`) → `getExternalFilesDirs(null)` uniquement.

### Configuration Antigravity recommandée (modèle & contexte)
- **Modèle conseillé** : **`Orchestrator`** avec **`Gemini Neon (High)`** en Planner et **`Gemini Helium (High)`** en Executor (passer ponctuellement le Planner en `Gemini Carbon (High)` ou `Gemini Neon (Extra)` uniquement sur les paliers critiques : **Palier 1**, **Palier 6** et **Palier 7**).
- **Hygiène de session** : **1 conversation dédiée par palier** (elle lit `ROADMAP_V05.md` au début et écrit dedans à la fin). Utiliser `/goal` pour l'autonomie complète sur un palier et `/compact` si une session s'allonge.

---

## 3. Tableau de bord global des 10 Paliers

| Palier | Titre | Statut | Internet estimé* | Modèle conseillé |
| :---: | :--- | :---: | :---: | :--- |
| **0** | Base propre, Logo Tux Professeur, Audit GitHub & CI Release | `[x] Validé & affiné` | ~10–30 Mo | Helium (High) / Orchestrator |
| **1** | Cœur Réseau Ultra-Rapide, Multi-Clés, Routage & Correctifs Traces PC | `[x] Validé & affiné` | ~30–100 Mo | Orchestrator (Neon High) |
| **2** | Style Humain Naturel & Anti-Détection IA (Socle + Tests + 2 Voies) | `[x] Validé & affiné` | ~15–40 Mo | Orchestrator (Neon High) |
| **3** | Sonde Matériel/Réseau (4G/Payant), IA Locale 1-Clic & Grammalecte (PC) | `[x] Validé & affiné` | ~60–150 Mo *(+1,2–2,5 Go si test réel GGUF)* | Orchestrator (Neon High) |
| **4** | Auto-MAJ GitHub, Crash Guard, Worker Bug Report, QR Crypto & Aide IA (PC) | `[x] Validé & affiné` | ~30–80 Mo | Orchestrator (Neon High) |
| **5** | Refonte UI Desktop Modulaire, Mode Simple/Avancé & Tutoriel 4 Étapes | `[x] Validé & affiné` | ~10–30 Mo | Orchestrator (Neon High) |
| **6** | Refonte Android : Clavier Anti-Reboot, Multi-Clés, QR, MAJ, Bug Report & Tuto | `[ ] À faire` | ~50–250 Mo | Orchestrator (Neon High / Carbon) |
| **7** | IA Locale Android Complète (Grammalecte QuickJS, SD, `WorkManager`, `:llm`) | `[ ] À faire` | ~100–400 Mo *(+1,2 Go si test réel SLM)* | Orchestrator (Neon High / Carbon) |
| **8** | Passe Finale UX, Tutoriel & « Test Yeux Neufs » (Desktop + Android) | `[ ] À faire` | ~10–30 Mo | Orchestrator (Neon High) |
| **9** | Packaging Multi-OS Léger, Recette Finale & Publication v0.5.0 | `[ ] À faire` | ~50–200 Mo *(+0,5–2,5 Go si NixOS update)* | Orchestrator (Neon High) |

*\*Estimations de bande passante internet en gardant les caches locaux `.venv`, `.gradle` et Android SDK intacts (hors téléchargement optionnel d'un modèle IA local 1,2–2,5 Go pour tests live).*

---

## 4. Détail complet par Palier (Listing, Techniques, Tests & Questions)

---

### PALIER 0 — Base propre, Logo Tux Professeur, Audit GitHub & CI Release
- **Statut :** `[x] Validé & affiné`
- **Branche cible :** `v0.5/p0-foundation-logo-ci` → intégrée dans **`v0.5`**

#### Ce qui est à faire
- [x] **0.1** Vérifier et commiter proprement le travail local déjà présent sur le nouveau logo **Tux Professeur** (inspiration TuxGuitar kitsch/glossy, béret ajusté, stylo-plume symétrique, livre ouvert, pieds affinés, lisible en petit) : `tuxthographe/icon_art.py`, `assets/tux_professor.*`, `android/app/src/main/res/drawable/ic_tux_professor.xml`, mipmaps Android et `android/version.properties`.
- [x] **0.2** **Audit sécurité complet du dépôt et de l'historique Git** (`AlaarYo/Tuxthographe` étant public) : vérifier l'absence totale de clés API, tokens, chemins privés gênants, fichiers `config.json`, `history.json`, `test_reports/` ou données personnelles dans tous les commits. *(Résultat : 0 vraie clé/token, 0 fichier privé ; seules des clés fictives de tests unitaires et l'e-mail auteur Git dans les métadonnées de commits. `.gitignore` durci avec `*.keystore`, `*.jks`, `android/keystore.properties`.)*
- [x] **0.3** **Keystore Release Android persistant en CI** : mettre à jour `.github/workflows/android-apk.yml` et `android/app/build.gradle.kts` pour signer les builds Release (`assembleStandardRelease` & `assembleBulleRelease`) avec un keystore fixe stocké en secrets GitHub Actions (plus jamais de `debug.keystore` éphémère qui empêche les proches de mettre à jour sans désinstaller !), avec fallback propre en build local (`keystore.properties` gitignoré ou `debug`). *(Supporte `ANDROID_KEYSTORE_BASE64` et `ANDROID_KEYSTORE_B64`, vérif `apksigner`, `SHA256SUMS.txt` et tags `v*`.)*
- [x] **0.4** Créer la structure d'accueil de la v0.5 (dossiers/tests `tests/test_v05.py` prêts) sans casser aucun des 86 tests existants.

#### Techniques sûres vs Pièges évités
- **Piège évité :** Un APK signé avec un `debug.keystore` éphémère de GitHub Actions force les proches à désinstaller l'app à chaque mise à jour (perte de leurs clés et réglages). → **Solution :** Keystore Release unique + guide clair pour stocker les 4 secrets GitHub (`ANDROID_KEYSTORE_B64` / `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`).
- **Note build hors ligne Android :** `lintVitalAnalyzeStandardRelease` requiert `com.android.tools.lint:lint-gradle:31.9.1` absent du cache `--offline` local ; en mode hors ligne strict, passer `-x lintVitalStandardRelease -x lintVitalBulleRelease -x lintVitalAnalyzeStandardRelease -x lintVitalAnalyzeBulleRelease -x lintVitalReportStandardRelease -x lintVitalReportBulleRelease`.

#### Tests autonomes à exécuter avant de rendre la main
- [x] `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` (**93/93 OK** : 86 existants + 7 nouveaux `test_v05.py`, + CLI `main.py --version` & `--diagnose` OK).
- [x] Validation XML de `assets/tux_professor.svg` et `ic_tux_professor.xml` + vérification dimensions/transparence PNG/ICO et 10 mipmaps Android RGBA.
- [x] Scan automatisé de l'historique Git (patterns `AIza`, `sk-ant-`, `sk-`, `gsk_`, `ghp_`, `github_pat_`, chemins perso, fichiers interdits).
- [x] Build & tests Android hors ligne avec JDK 21 (`testStandardDebugUnitTest`, `testBulleDebugUnitTest`, `assembleStandardRelease`, `assembleBulleRelease` sans `lintVital` non caché : **BUILD SUCCESSFUL**).

#### Questions rapides à poser (Prompt 1 → Prompt 2)
- **Q0.1** — Le rendu actuel du logo Tux Professeur (béret, stylo symétrique, pieds affinés) te convient-il définitivement pour la v0.5, ou veux-tu encore une petite retouche ? (`A: Validé tel quel` / `B: Petite retouche à préciser`)
- **Q0.2** — Pour le keystore Android Release : préfères-tu que je génère la commande locale pour créer ton keystore et te guide en 3 lignes pour le mettre dans les Secrets GitHub Actions ? (`Oui` / `Non, j'ai déjà un keystore`)
- **Q0.3** — Souhaites-tu incrémenter la version dès maintenant en `0.5.0-dev` pendant tout le chantier, ou garder `0.4.0` jusqu'au Palier 9 ? (`A: 0.5.0-dev` / `B: Garder 0.4.0 jusqu'au Palier 9`)
- **Q0.4** — L'audit Git a confirmé **0 secret et 0 fichier privé** dans l'historique ; seule ton adresse e-mail apparaît dans les métadonnées d'auteur des commits Git (normal sur GitHub). Veux-tu garder ça tel quel ou utiliser ton e-mail `@users.noreply.github.com` pour les prochains commits ? (`A: Garder tel quel` / `B: Passer en noreply pour les prochains commits`)
- **Q0.5** — Veux-tu que la CI Android se lance aussi automatiquement sur les branches `v0.5/*` (pratique pour vérifier en CI avant fusion) ou uniquement sur `main` et les tags ? (`A: Oui, aussi sur v0.5/*` / `B: Uniquement main et tags`)
- **Q0.6** — Quand le Palier 0 sera affiné au Prompt 3, veux-tu qu'on fusionne et pousse directement sur `main` à la fin de chaque palier, ou qu'on garde une branche d'intégration `v0.5` jusqu'à la fin ? (`A: Branche d'intégration v0.5` / `B: Fusion sur main à chaque palier`)

#### Réponses & décisions d'affinage (Prompt 2 → Prompt 3)
- **Q0.1 (Logo Tux Professeur)** : **Validé tel quel** pour la v0.5 (aucune retouche à faire).
- **Q0.2 (Keystore Android Release)** : **Confiance à l'IA (recommandé)** → créer un petit script/commande clé-en-main + mini-guide ultra-simple en 3 étapes (sans jargon) pour générer son keystore et le copier dans les Secrets GitHub.
- **Q0.3 (Version pendant le chantier)** : Passer dès maintenant en **`0.5.0-dev`** (`tuxthographe/__init__.py` et `android/version.properties`).
- **Q0.4 (E-mail commits Git)** : **Garder l'adresse e-mail actuelle** dans les métadonnées Git.
- **Q0.5 (CI Android sur `v0.5/*`)** : **Confiance à l'IA (recommandé)** → activer aussi la CI Android (`.github/workflows/android-apk.yml`) et Python (`.github/workflows/python-tests.yml`) sur les branches `v0.5` et `v0.5/*` pour vérifier automatiquement chaque palier avant la sortie finale.
- **Q0.6 (Stratégie de branches Git)** : **Branche d'intégration `v0.5`** jusqu'au Palier 9 (`main` reste propre et stable sur `v0.4.0` pendant toute la refonte).

---

### PALIER 1 — Cœur Réseau Ultra-Rapide, Pool Multi-Clés, Routage & Correctifs Traces PC
- **Statut :** `[x] Validé & affiné`
- **Branche cible :** `v05/p1-core-routing-latency` → intégrée dans **`v0.5`** *(Git interdit `v0.5/*` car la branche `v0.5` existe déjà)*

#### Ce qui est à faire
- [x] **1.1** **Découpage modulaire du cœur Desktop** (`tuxthographe/core/` et `tuxthographe/engines/`), tout en gardant des ré-exports/façades rétrocompatibles pour `controller.py`, `TuxthographeController(gemini_engine=..., ops_module=...)` et tous les tests v0.3/v0.4.
- [x] **1.2** **Transport HTTP/2 unifié ultra-rapide (`http_transport.py`)** :
  - Utiliser `httpx[http2]` (`httpx 0.29.0` + `h2 4.4.1`) avec pool keep-alive persistant + pré-chauffe TLS asynchrone au démarrage.
  - **Streaming SSE + timeout sur le premier token (TTFT = 4,0 s par défaut)** et **0 retry caché** (abandon de l'appel bloquant du SDK `google-genai` qui faisait grimper les `503`/`504` à 22–65 s !).
  - Si un serveur sature (`503`/`504` ou 0 octet reçu avant le TTFT) → bascule **quasi instantanée** (< 500 ms sur `503`), alors qu'un texte long qui streame normalement va jusqu'au bout sans couper.
- [x] **1.3** **Pool multi-clés API (`key_pool.py`)** :
  - Support d'une **liste ordonnée de plusieurs clés par fournisseur** (chiffrées DPAPI Windows / Keyring ou `0600` Linux), 100 % rétrocompatible avec `AppConfig.api_key` ↔ `provider_api_keys["gemini"]` ↔ `provider_api_key_pools["gemini"]`.
  - Migration transparente des configs `v0.4`.
  - **Rotation automatique sur quota (`429` / `resource_exhausted` / `insufficient_quota`)** : distinction entre cooldown court (`60 s` pour limite/minute RPM) et cooldown long (`3 600 s` pour limite journalière `PerDay`), passage immédiat à la clé suivante, puis au modèle de secours, puis au fournisseur de secours (ou moteur local).
- [x] **1.4** **Moteur de routage hybride unifié (`routing.py`) & Liste noire Confidentialité** :
  - Ordre de priorité inviolable : **Liste noire Confidentialité** > Politique utilisateur (*Automatique / Privé strict / Local prioritaire / Cloud prioritaire*) > État réseau > Batterie > Cascade (Clés → Modèles → Fournisseurs → Repli).
  - **Liste noire « Hors-ligne strict »** (apps + mots-clés de titres/URLs de fenêtres, **vide par défaut** selon `Q1.3` — l'utilisateur remplit ou active les suggestions `SUGGESTED_PRIVACY_BLACKLIST_*` en opt-in : `keepassxc`, `bitwarden`, `1password`, `signal`, `impots.gouv`, `ameli`, `banque`, `doctolib`, etc., **coffres web inclus**) : **0 requête réseau garantie** ; si aucun moteur local dispo, blocage propre avec message clair `TUX-PRIV-BLOCK` proposant l'installation de la correction hors-ligne (15 Mo).
  - Enregistrement des métriques détaillées par tentative (modèle, index clé, HTTP, TTFT, latence) pour le schéma bug report v2.
- [x] **1.5** **Catalogue d'erreurs clair (`error_catalog.py`)** :
  - Codes stables (`TUX-API-401`, `TUX-API-402`, `TUX-API-404`, `TUX-API-429`, `TUX-API-503`, `TUX-API-TIMEOUT`, `TUX-API-KEY-MISSING`, `TUX-API-EMPTY`, `TUX-NET-OFF`, `TUX-NET-DNS`, `TUX-PRIV-BLOCK`, `TUX-OS-ADMIN`, `TUX-UIA-BLOCK`, `TUX-LOC-OOM`, `TUX-LOC-UNAVAIL`, `TUX-UNKNOWN`) traduits en français simple sans jargon + 1 à 2 actions directes recommandées.
- [x] **1.6** **Correctifs directs issus de tes traces réelles PC (`tuxthographe_rapport_test_windows_gemini.md`)** :
  - Ajouter `messagerie`, `webmail`, `courriel`, `roundcube`, `zimbra`, `sogo` au profil `Mail / Pro` (Retour #3, `PROFILES_SCHEMA_VERSION = 3` avec migration douce).
  - **Fix chirurgical UIA `uia_type_50033`** (`tuxthographe/core/uia_rules.py`) sur `Discord.exe` et `Antigravity.exe` : n'autorise le repli `Pane (50033)` que si l'app correspond à un profil `chat` / `ai_prompt` ou une liste d'apps Electron connues, protégé par `zero_selection_max_chars` / `zero_selection_max_lines` + désélection immédiate (`VK_RIGHT`) en cas d'anomalie.
  - Prompts système par défaut compactés (`V03_DEFAULT_*` conservés pour migration sans écraser les prompts perso) et sécurisation des textes très longs (streaming SSE en priorité ; chunking par paragraphes entiers `\n\n` uniquement en ultime secours sur la *correction rapide* > 6 000 caractères).

#### Techniques sûres vs Pièges évités
- **Piège évité #1 (Latence 65 s) :** Garder le SDK `google-genai` avec ses retries `tenacity` cachés. → **Meilleure technique :** `httpx[http2]` + SSE + timeout TTFT 4,0 s + `retries=0`.
- **Piège évité #2 (Chunking systématique) :** Couper les textes longs en morceaux pour la reformulation casse les pronoms, les accords et le fil logique. → **Meilleure technique :** Streaming SSE (pas de coupure) + chunking uniquement en dernier recours sur la correction rapide très longue (> 6 000 car.) par paragraphes complets.
- **Piège évité #3 (UIA `50033` global) :** Autoriser `Pane (50033)` partout déclencherait `Ctrl+A` sur l'explorateur Windows ou une page web entière. → **Meilleure technique :** Règle chirurgicale par profil `chat`/`ai_prompt` + garde-fous taille.
- **Piège évité #4 (Coffres de mots de passe dans le navigateur) :** Test automatisé a attrapé `https://vault.bitwarden.com` dans `chrome.exe` qui passait si `bitwarden` n'était que dans `blacklist_apps`. → **Corrigé :** noms/domaines de gestionnaires de mots de passe ajoutés aussi à `DEFAULT_PRIVACY_BLACKLIST_KEYWORDS`.
- **Règle Claude (`AGENTS.md`) :** Ne jamais envoyer `temperature` quand `Adaptive Thinking` est actif et garantir `max_tokens >= 4096`.

#### Tests autonomes à exécuter avant de rendre la main
- [x] Serveur HTTP mock local (`_MockHTTPServer`) simulant :
  - `503` immédiat → bascule en **< 500 ms** (vs 22–65 s avant).
  - Serveur lent muet (0 octet) → coupure TTFT + bascule réussie.
  - Streaming SSE normal d'un texte long → complété sans timeout abusif sur **Gemini, Claude et OpenAI-compat**.
  - Clé #1 `429 RPM` vs Clé #2 `429 PerDay` → bascule immédiate Clé #3 + mémorisation du bon cooldown ; épuisement total Gemini → bascule fournisseur de secours Claude.
  - App/site/coffre web en **liste noire** + `private_strict` + hors-ligne → compteur d'appels réseau sortants strictement égal à `0`.
- [x] Non-régression UIA `50033` : autorisé sur `Discord.exe` / `Antigravity.exe` (garde-fou `too_long` + `VK_RIGHT`), **toujours refusé** sur `explorer.exe` / navigateur hors profil autorisé (`TUX-UIA-BLOCK`).
- [x] Tests DPAPI round-trip sur listes multi-clés + migration transparente d'un `config.json` v0.4 + export/import portable sans fuite + sanitisation `telemetry.sanitize_secrets`.
- [x] Suite complète `test_core.py`, `test_v03.py`, `test_v04.py` + nouveaux tests `test_v05.py` : **103/103 OK** + CLI `main.py --version` (`0.5.0-dev`) & `--diagnose` OK.

#### Questions rapides à poser (Prompt 1 → Prompt 2)
- **Q1.1** — Délai maximum avant bascule sur le modèle/fournisseur de secours si le serveur principal ne répond pas (TTFT) : `A: 4 secondes (très réactif, recommandé)` / `B: 6 secondes` / `C: 8 secondes` ?
- **Q1.2** — Si toutes tes clés Gemini sont saturées, veux-tu que Tuxthographe bascule automatiquement vers un autre fournisseur configuré (ex. Claude ou OpenAI) par défaut ? (`A: Oui par défaut` / `B: Oui seulement si activé dans Réglages`)
- **Q1.3** — Pour la liste noire Confidentialité pré-remplie : veux-tu inclure aussi les sites de santé (`doctolib`, `ameli`), impôts (`impots.gouv`), banques (`banque`, `credit`, `bnp`, `boursorama`…) et gestionnaires de mots de passe (`keepass`, `bitwarden`, `1password`…) dès le départ ? (`A: Oui, toute la liste` / `B: Seulement mots de passe & banques` / `C: Vide par défaut, l'utilisateur remplit`)
- **Q1.4** — Si une app est en liste noire et qu'aucun moteur hors-ligne n'est encore installé : veux-tu proposer un bouton direct *« Installer la correction hors-ligne (15 Mo) »* dans la notification/fenêtre d'alerte ? (`Oui` / `Non, juste bloquer`)
- **Q1.5** — Pour le cooldown des clés saturées (`429`) : `A: 60 s pour RPM et 1 h pour limite journalière (actuel, recommandé)` / `B: 30 s pour RPM et 6 h pour limite journalière` ?
- **Q1.6** — Pour la règle chirurgicale `uia_type_50033` (apps Electron sans champ Edit UIA) : la liste actuelle (`Discord`, `Vesktop`, `Antigravity`, `Claude`, `Slack`, `Teams`, `Element`, `WhatsApp`, `Telegram`) te convient-elle ou veux-tu ajouter d'autres apps ? (`A: Validé tel quel` / `B: Ajouter une app à préciser`)

#### Réponses & décisions d'affinage (Prompt 2 → Prompt 3)
- **Q1.1 (TTFT)** : **`4,0 secondes`** (très réactif) — passer `AppConfig.ttft_timeout_s` par défaut de `4.5` à `4.0`.
- **Q1.2 (Bascule auto inter-fournisseurs)** : **Oui par défaut** (`auto_provider_fallback = True`).
- **Q1.3 (Liste noire Confidentialité par défaut)** : **Vide par défaut** — l'utilisateur remplit lui-même (`DEFAULT_PRIVACY_BLACKLIST_APPS = []` et `DEFAULT_PRIVACY_BLACKLIST_KEYWORDS = []` ; garder la liste pré-établie en constante de *suggestions* opt-in pour l'UI au Palier 5).
- **Q1.4 (Alerte hors-ligne sur liste noire)** : **Oui** — proposer *« Installer la correction hors-ligne (15 Mo) »* dans le message/alerte `TUX-PRIV-BLOCK`.
- **Q1.5 (Cooldowns quota `429`)** : **60 s pour RPM et 1 h (3 600 s) pour limite journalière** (déjà en place).
- **Q1.6 (Liste chirurgicale UIA `50033`)** : **Validée telle quelle** (`Discord`, `Vesktop`, `Antigravity`, `Claude`, `Slack`, `Teams`, `Element`, `WhatsApp`, `Telegram`).

---

### PALIER 2 — Style Humain Naturel & Anti-Détection IA (Socle + Batterie de Tests + 2 Voies)
- **Statut :** `[x] Validé & affiné`
- **Branche cible :** `v05/p2-natural-style-antislop` → intégrée dans **`v0.5`**

#### Ce qui est à faire
- [x] **2.1** **Socle automatique par défaut : « Style naturel (éviter les tournures IA) »** *(0 ms de latence, 0 token en plus, compatible 100 % fournisseurs & Android)* :
  - Option `natural_style_enabled: bool = True` dans `AppConfig` (désactivable dans `Paramètres` pour retrouver `CLASSIC_REFORMULATE_PROMPT` soutenu/classique sans toucher aux prompts personnalisés).
  - Refonte de `DEFAULT_REFORMULATE_PROMPT` (ancien archivé sous `V05_P1_DEFAULT_REFORMULATE_PROMPT` pour migration douce) et des profils (`default`, `mail_pro`, `forum`) : remplacer *« sublime / enrichis »* (qui fabriquait le style administratif/ChatGPT du Retour #3) par des consignes positives de sobriété directe, conservation du rythme naturel des phrases (*burstiness* / alternance phrases courtes et longues), évitement des clichés IA français (*« il convient de… », « il est essentiel… », « en somme », « en outre », « de surcroît », « dans le paysage de… », « crucial », « incontournable »*, règle de trois systématique).
- [x] **2.2** **Post-nettoyage typographique déterministe (`tuxthographe/core/natural_style.py` + `llm_common.py`)** :
  - Supprimer automatiquement les tics typographiques ajoutés par les LLMs (`—` tiret cadratin, ` – ` espacé, `###` titres, `**gras**`, `__gras avec espace__`, guillemets enveloppants ou listes à puces non demandées) **uniquement lorsqu'ils étaient absents du texte d'origine**, avec protection stricte du code (blocs/inline), URLs, `#hashtags`, `__init__` et plages numériques `2020–2025`.
  - Apostrophes typographiques `’` **conservées par défaut** selon `Q2.6` (paramètre optionnel `normalize_apostrophes=False`).
- [x] **2.3** **Batterie de tests automatisée sur corpus français (`tests/benchmark_natural_style.py`)** :
  - Corpus varié (10 textes Style Naturel + 9 scénarios Patch JSON : chat/Discord, mails pro Retour #3, paragraphes longs avec vraies fautes, garde-fous typographie volontaire).
  - Résultats mesurés hors-ligne (**22,8 ms total**, soit **1,2 ms / texte** < 5 ms) :
    - Distance d'édition moyenne : `v0.4 = 44,2 %` vs `v0.5 = 4,1 %`
    - Clichés IA ajoutés : `v0.4 = 28` vs `v0.5 = 0`
    - Tics typographiques retirés : `9` (`—`, `**gras**`, `###`, puces)
    - *Burstiness* préservée : `v0.4 = 8/10` vs `v0.5 = 10/10`
    - Score préservation moyen : `v0.4 = 44,0/100` vs `v0.5 = 97,3/100`
    - Voie A (Patch JSON) : succès chirurgical **`100,0 %` (5/5)**, exactitude grammaticale **`100,0 %`**, sécurité repli transparent **`100,0 %` (4/4)**, corruptions **`0`**, fuites JSON **`0`**, modification moyenne **`3,7 %`** → **verdict : activer par défaut** (dès 200 car. en Correction Rapide).
- [x] **2.4** **Voie A — « Correction Chirurgicale » (`tuxthographe/core/surgical_patch.py`) pour le mode Rapide** :
  - Sur textes moyens/longs (≥ 200 caractères, ≤ 6 000 car.), demander au LLM uniquement les micro-corrections locales (`[{"find": "...", "replace": "..."}]`), appliquées atomiquement et déterministement sur le texte exact de l'utilisateur (désambiguïsation `occurrence` / contexte + vérification anti-chevauchement & anti-fuite JSON).
  - **Repli 100 % transparent** vers le mode texte complet si le JSON est invalide, ambigu ou incomplet (`SURGICAL_FALLBACK` dans `attempts`).
  - Activée par défaut (`surgical_patch_enabled = True`, `surgical_patch_min_chars = 200`) suite au verdict du benchmark.
- [x] **2.5** **Voie B — « Empreinte de mon style » (*Few-Shot* personnel 3–5 exemples)** :
  - Champs `style_footprint_enabled`, `style_footprint_scope` (**`"per_profile"` par défaut** selon `Q2.3`, `"global"` disponible), `style_footprint_examples` et `style_footprint_by_profile` (plafond strict 5 exemples × 500 car., sanitisation secrets & balises `<texte>`, helper 1-clic `add_style_footprint_example` depuis `HistoryEntry`, export/import portable, compteur seul exposé en télémétrie).
  - Injection propre en *Few-Shot* uniquement en mode `reformulate` (jamais en `fast`).
- [x] **2.6** **Textes pédagogiques prêts pour l'UI (`STYLE_UI_COPY` / `get_style_ui_copy()`) & bouton prompt naturel** :
  - Descriptions courtes, claires et sans jargon développeur (test automatisé anti-jargon sur `DPAPI`, `SSE`, `TTFT`, `regex`, `JSON`, `mmap`, `payload`).
  - Helpers `has_custom_reformulate_prompt()` / `apply_natural_reformulate_prompt()` et bouton `« Appliquer le nouveau prompt naturel »` câblé dans `tuxthographe/ui.py` (`Q2.2`).

#### Techniques sûres vs Pièges évités
- **Technique sûre :** Socle anti-tics + post-nettoyage typographique (0 coût, 0 latence, 100 % réversible).
- **Piège évité :** Activer le Patch JSON aveuglément sans vérifier les cas d'occurrences multiples (`find` qui apparaît 2 fois dans le texte) ou les échecs des petits modèles. → **Meilleure technique :** Application sécurisée avec contexte/index + validation stricte + repli silencieux vers la sortie texte classique.

#### Tests autonomes à exécuter avant de rendre la main
- [x] Tests unitaires post-nettoyage typographique (vérifie que `—` et `**gras**` sont retirés si absents de l'original, mais **conservés** si l'utilisateur en avait mis volontairement, tout comme code, URLs, `__init__`, `2020–2025` et `#hashtags`).
- [x] Tests unitaires Patch JSON + serveur HTTP mock local : patch valide, occurrences multiples désambiguïsées vs ambiguës, JSON tronqué/invalide/chevauchant → repli transparent, zéro corruption de texte, zéro fuite de balises JSON, texte court (< 200 car.) en mode direct.
- [x] Tests unitaires *Few-Shot* Empreinte : 0 exemple, 3 exemples (`reformulate` seul), > 5 exemples (plafond respecté), sanitisation secrets & `<texte>`, `global` vs `per_profile`, extraction depuis `HistoryEntry`, télémétrie sans fuite.
- [x] Exécution de la batterie de tests corpus français (`tests/benchmark_natural_style.py`) + suite complète `unittest` (**115/115 OK** en 19,2 s) + CLI `main.py --version` (`0.5.0-dev`) & `--diagnose` OK.

#### Questions rapides à poser (Prompt 1 → Prompt 2)
- **Q2.1** — Pour le profil `Mail / Pro`, préfères-tu que le ton par défaut soit : `A: Naturel et professionnel (direct, humain, poli — recommandé)` ou `B: Soutenu / classique (formules plus formelles)` ?
- **Q2.2** — Si un utilisateur avait déjà personnalisé son prompt de reformulation en v0.4, on conserve son prompt intact sans l'écraser ? (`A: Oui, ne jamais écraser un prompt perso (recommandé)` / `B: Proposer un bouton "Appliquer le nouveau prompt naturel"`)
- **Q2.3** — Pour la Voie B (*Empreinte de mon style*), veux-tu qu'elle soit : `A: Globale (3–5 exemples pour tout Tuxthographe — recommandé)` / `B: Par profil (ex. un style Chat + un style Mail Pro)` ?
- **Q2.4** — Veux-tu afficher un petit indicateur discret « Style préservé / % modifié » dans la **Zone d'essai** (en Mode Avancé uniquement ou aussi en Mode Simple) ? (`A: Mode Avancé seulement (recommandé)` / `B: Partout dans la Zone d'essai` / `C: Non, inutile`)
- **Q2.5** — La Voie A (*Correction chirurgicale* par patch minimal dès 200 car. en Correction Rapide) a obtenu **100 % de succès, 100 % de sécurité repli et 0 corruption** au benchmark. Confirmes-tu son activation par défaut ? (`A: Oui, activée par défaut dès 200 car. (recommandé)` / `B: Optionnelle en Mode Avancé uniquement`)
- **Q2.6** — Lors du post-nettoyage typographique, veux-tu normaliser les apostrophes typographiques (`’` → `'`) quand le texte d'origine n'utilisait que des apostrophes droites `'` ? (`A: Oui, pour cohérence et discrétion (recommandé)` / `B: Non, laisser les apostrophes typographiques`)

#### Réponses & décisions d'affinage (Prompt 2 → Prompt 3)
- **Q2.1 (Ton profil `Mail / Pro`)** : **Naturel et professionnel** (direct, humain, poli) — déjà en place.
- **Q2.2 (Prompt de reformulation personnalisé v0.4)** : **Conserver le prompt perso intact à la migration + proposer un bouton explicite « Appliquer le nouveau prompt naturel »** (à exposer dans `ui.py` / `modes_advanced.py` au Palier 5, et helper prêt dès l'affinage).
- **Q2.3 (Portée Voie B *Empreinte de mon style*)** : **Par profil** (`style_footprint_scope = "per_profile"` par défaut — ex. un style Chat + un style Mail Pro ; garder `"global"` en option avancée si souhaité).
- **Q2.4 (Indicateur « Style préservé / % modifié » dans la Zone d'essai)** : **Mode Avancé seulement** (`show_style_metrics_in_sandbox = False` par défaut, affiché lorsque les options avancées sont actives au Palier 5).
- **Q2.5 (Voie A *Correction chirurgicale* par patch minimal JSON)** : **Validée et activée par défaut** dès 200 caractères en Correction Rapide (`surgical_patch_enabled = True`, `surgical_patch_min_chars = 200`).
- **Q2.6 (Apostrophes typographiques `’` → `'`)** : **Non, laisser les apostrophes typographiques** (ne pas convertir `’` en `'` lors du post-nettoyage par défaut ; mettre à jour test & benchmark).

---

### PALIER 3 — Sonde Matériel/Réseau (4G/Payant), IA Locale 1-Clic & Grammalecte (Desktop)
- **Statut :** `[x] Validé & affiné`
- **Branche cible :** `v05/p3-local-ai-desktop` → intégrée dans **`v0.5`**

#### Ce qui est à faire
- [x] **3.1** **Sonde matériel (`tuxthographe/core/hardware_probe.py`)** :
  - Détection RAM totale **et libre**, cœurs CPU physiques, AVX2, GPU/VRAM (Windows DXGI `CreateDXGIFactory1` / repli `nvidia-smi`, Linux `sysfs`/`nvidia-smi`, macOS unified memory), état batterie (% + secteur + mode économie OS), espace disque libre.
  - Recommandation automatique sur **3 paliers nets** + résumé lisible en français simple (*« PC détecté : 32 Go RAM (22 Go libre), 12 cœurs, GPU NVIDIA 7,8 Go → IA locale puissante recommandée. »*) + override manuel.
- [x] **3.2** **Sonde réseau (`tuxthographe/core/network_probe.py`)** :
  - Détection hors-ligne + **connexions 4G / limitées / forfaits payants** :
    - Windows 11 : COM `NetworkListManager` / `INetworkCostManager` (`FIXED`, `VARIABLE`, `OVERDATALIMIT`, `APPROACHINGDATALIMIT`, `ROAMING`) + repli `wininet`.
    - Linux / NixOS : D-Bus `org.freedesktop.NetworkManager` (**enum officiel `NMMetered` : `1` = `YES` ou `3` = `GUESS_YES`** ; `4` = `GUESS_NO` non limité — coquille corrigée !), repli `nmcli` + `sysfs`.
- [x] **3.3** **Palier 0 hors-ligne sans IA — Grammalecte (`tuxthographe/engines/grammalecte_engine.py`)** :
  - Intégration **in-process sans `pip`** de **Grammalecte FR v2.3.0** (compatible Python 3.14 / PyInstaller / NixOS, zip vérifié SHA-256 `aaa42197…`, extraction anti Zip Slip, patch `echo.py`).
  - Correction orthographe/grammaire/typographie instantanée (2–21 ms/phrase après chargement initial), 100 % hors-ligne, protection URLs/code/dictionnaire perso et abréviations courtes (`svp`, `stp`, `tkt`, etc.).
  - Marquage explicite `engine_kind="classic_no_ai"` pour afficher clairement à l'utilisateur que c'est une **correction classique sans IA (moins avancée, sans reformulation)**.
- [x] **3.4** **Gestionnaire IA locale 1-clic (`tuxthographe/core/local_runtime.py`), Téléchargeur (`model_downloader.py`) & Manifeste (`models_manifest.json`)** :
  - Manifeste versionné `models_manifest.json` (`manifest_version: 1`) copié aussi dans `flake.nix` : paliers `classique` (`grammalecte-fr-2.3`), `equilibre` (`qwen3-1.7b-q4km`, `smollm3-3b-q4km`, `ministral-3b-q4km`), `puissant` (`qwen3-4b-q4km`, `gemma3-4b-qat-q4km`, `qwen3-8b-q4km`), URLs Hugging Face / GitHub `ggml-org/llama.cpp` `b13725`, tailles exactes en octets, empreintes SHA-256 réelles, prérequis RAM/VRAM/AVX2, licences.
  - Téléchargeur résilient 100 % intégré : streaming HTTP `httpx`, fichier `.part`, reprise sur coupure `Range` (`206`/`416`), vérification **SHA-256** obligatoire, Pause / Reprendre / Annuler, vitesse Mo/s & temps restant, vérification espace libre (`shutil.disk_usage`), **blocage avec avertissement explicite si connexion 4G/limitée/payante**.
  - **Choix du dossier de stockage** (`local_models_dir` machine-spécifique, exclu de l'export/import portable ; défaut `%LOCALAPPDATA%\Tuxthographe\models` / `~/.local/share/tuxthographe/models`) + helpers **« Déplacer les modèles »** (`move_models_directory`) + **« Supprimer les modèles »** (`delete_local_models`).
  - Pilotage en sous-processus isolé du binaire officiel **`llama-server`** : écoute stricte `127.0.0.1:<port_aléatoire>`, token Bearer aléatoire par session, **`--spec-type ngram-mod`** (avec repli auto si argument absent), `--cache-reuse 256`, `-c 2048`, `-t` = cœurs physiques, `-ngl 99` sur Vulkan/Metal (**repli automatique vers CPU `-ngl 0`** si le démarrage GPU échoue, `Q3.6`), `no_think` (`enable_thinking: False`) en correction rapide, **déchargement auto après inactivité (*idle unload* 300 s par défaut)**, Job Object Win32 (`KILL_ON_JOB_CLOSE`) / groupe POSIX + `atexit` (zéro zombie).
  - Timeouts adaptatifs dans `engines/openai_compat.py` (TTFT local ≥ 20 s, total ≥ 60 s, retrait `<think>…</think>` résiduel) + toast *« Démarrage du moteur local… (3–5 s) »*.
- [x] **3.5** **Gestion batterie simplifiée (`routing.py`, `controller.py`, `config.py`)** :
  - Option désactivable (`battery_saver_enabled = True`, **`battery_saver_os_only = True` par défaut** selon `Q3.2` : déclenchée **uniquement** quand le mode économie de Windows/Linux est activé ; seuil `battery_saver_threshold_pct = 20` conservé si l'option avancée `battery_saver_os_only = False` est choisie, `battery_saver_fallback = "cloud"` ou `"grammalecte"`). Bascule vers Cloud (avec avertissement, **strictement interdite sur liste noire / `private_strict` / hors-ligne**) ou vers Grammalecte. Jamais de jonglage entre deux gros LLM locaux.
  - Enrichissement `--diagnose` / `telemetry.py` avec les blocs sanitisés `hardware`, `network` et `local_ai`.

#### Techniques sûres vs Pièges évités
- **Piège évité #1 :** Compiler `llama-cpp-python` dans le venv (casse sous Python 3.14 / Windows sans Visual Studio). → **Meilleure technique :** Binaire précompilé officiel `llama-server` isolé en sous-processus.
- **Piège évité #2 :** Héberger les `.gguf` sur GitHub Releases (plafond 2 GiB). → **Meilleure technique :** `models_manifest.json` sur GitHub + fichiers `.gguf` sur Hugging Face Hub.
- **Piège évité #3 :** Ne pas tuer `llama-server` à la fermeture ou le laisser écouter sur `0.0.0.0`. → **Meilleure technique :** `127.0.0.1` + Bearer token éphémère + Job Object Win32 / groupe POSIX + `atexit`.
- **Piège évité #4 (enum `NMMetered` Linux) :** `4` = `NM_METERED_GUESS_NO` (NON limitée) alors que `3` = `NM_METERED_GUESS_YES` (limitée). → **Corrigé :** `1` et `3` marqués `metered=True`, `2` et `4` marqués `False`.
- **Piège évité #5 (Grammalecte réel) :** `oSpellChecker.suggest('reunion')` renvoie des listes imbriquées avec `'Réunion'` avant `'réunion'`, et `'svp'` proposait `'sep'`. → **Corrigé :** aplatissement des suggestions + préférence minuscule + liste d'abréviations courtes protégées (`svp`, `stp`, `tkt`, `dsl`, tokens sans voyelle ≤ 4 car.).
- **Piège évité #6 (Patch JSON vs Grammalecte) :** Un texte ≥ 200 car. en `private_strict` avec Grammalecte seul ne doit jamais déclencher de `SURGICAL_FALLBACK`. → **Corrigé :** bypass immédiat dans `HybridRouter` dès `engine_kind == "classic_no_ai"`.

#### Tests autonomes à exécuter avant de rendre la main
- [x] Matrice de tests `hardware_probe` (PC 4 Go, PC 8 Go CPU, PC 16 Go GPU, sans AVX2, macOS arm64, override, batterie) + sonde live sur le PC (`32 Go RAM`, `RTX 4060 7,8 Go` → `puissant` / `vulkan`).
- [x] Tests `network_probe` (flags Windows `NLM_CONNECTION_COST` + enum officiel Linux `NMMetered` `0/1/2/3/4` + `nmcli` + cache TTL + test réel COM `win_com` sur le PC détectant `metered: true` sans téléchargement).
- [x] Test **Grammalecte réel v2.3.0** sur **15 phrases françaises** + mock CI hors-ligne : **15/15 exacts** (dont `reunion` → `réunion`, accords, homophones, `svp` et `https://example.com` et `Tuxthographe` intacts) + vérification `engine_kind="classic_no_ai"`.
- [x] Tests téléchargeur sur serveur HTTP mock local : coupure à 50 % + reprise `Range` (`206`), pause (garde `.part`) / annulation (supprime `.part`), rejet SHA-256 corrompu, refus espace disque insuffisant, alerte connexion limitée + `allow_metered=True`, déplacement de dossier & suppression.
- [x] Tests cycle de vie `local_runtime` (faux `llama-server` réel sur port libre + auth Bearer 401 + `no_think` + `--spec-type ngram-mod` + fallback sans `ngram-mod` + arrêt auto après timeout *idle* + zéro processus zombie + `TUX-LOC-OOM`).
- [x] Tests batterie + confidentialité + manifeste SHA-256 + config portable + `flake.nix` LF.
- [x] Suite complète `unittest` (**121/121 OK** en **19,88 s**) + CLI `main.py --version` (`0.5.0-dev`) & `--diagnose` OK (`hardware`, `network`, `local_ai`, 0 secret).

#### Questions rapides à poser (Prompt 1 → Prompt 2)
- **Q3.1** — Délai d'inactivité avant de décharger automatiquement le modèle local de la RAM (*idle unload*) : `A: 3 minutes` / `B: 5 minutes (actuel, recommandé)` / `C: 10 minutes` ?
- **Q3.2** — Seuil de batterie déclenchant le mode économie (bascule hors LLM local) : `A: 20 % (actuel, recommandé)` / `B: 25 %` / `C: Uniquement quand le mode économie de Windows/Linux est activé` ?
- **Q3.3** — Pour le Palier 1 (*IA Locale Équilibrée*), veux-tu proposer **1 seul modèle recommandé par défaut** (plus simple pour les proches, `Qwen3 1.7B` ~1,1 Go) avec les autres (`SmolLM3 3B`, `Ministral 3B`) en Mode Avancé ? (`A: Oui, 1 seul modèle simple par palier (actuel)` / `B: Afficher 2–3 choix dès le Mode Simple`)
- **Q3.4** — Veux-tu que le Palier 0 (*Grammalecte ~6,4 Mo à télécharger, ~15 Mo installé*) puisse être pré-installé automatiquement ou toujours sur clic explicite de l'utilisateur ? (`A: Sur clic explicite dans le tuto/réglages` / `B: Coché par défaut dans le tuto`)
- **Q3.5** — En mode économie batterie (sous 20–25 % non branché) quand le mode `Local prioritaire` est actif et que l'app n'est PAS sur liste noire : quelle bascule préfères-tu par défaut ? (`A: Bascule Cloud avec avertissement (actuel)` / `B: Bascule Grammalecte hors-ligne sans IA`)
- **Q3.6** — Sur les PC avec carte graphique dédiée (≥ 3 Go VRAM, ex. RTX 4060 / Radeon), activer automatiquement le moteur accéléré **Vulkan** par défaut (`-ngl 99`) avec repli CPU si problème ? (`A: Oui, Vulkan auto (actuel, recommandé)` / `B: CPU par défaut, Vulkan en Mode Avancé`)
- **Q3.7** — Si l'utilisateur lance **Reformulation** alors que seul **Grammalecte (sans IA)** est installé : `A: Corriger les fautes + afficher clairement "sans IA, pas de reformulation" (actuel)` / `B: Refuser et proposer d'installer une IA locale` ?
- **Q3.8** — Lorsqu'un utilisateur est en **4G / connexion limitée** et clique sur installer **Grammalecte (~6,4 Mo)** (très léger), on bloque aussi avec avertissement ou on autorise seulement les < 20 Mo ? (`A: Bloquer tout téléchargement avec confirmation (actuel, plus transparent)` / `B: Autoriser < 20 Mo sans blocage, bloquer les gros modèles`)

#### Réponses & décisions d'affinage (Prompt 2 → Prompt 3)
- **Q3.1 (Délai *idle unload*)** : **`5 minutes`** (`local_idle_unload_s = 300`, déjà en place).
- **Q3.2 (Seuil batterie)** : **Uniquement quand le mode économie de Windows/Linux est activé** (`battery_saver_os_only = True` par défaut ; seuil `20 %` disponible en mode avancé si `battery_saver_os_only = False`).
- **Q3.3 (Modèles affichés en Mode Simple)** : **1 seul modèle recommandé par palier** (`advanced_only` pour les autres, déjà en place).
- **Q3.4 (Installation Grammalecte)** : **Sur clic explicite dans le tuto / réglages** (pas de pré-installation forcée).
- **Q3.5 (Bascule économie batterie hors liste noire)** : **Bascule Cloud avec avertissement** (`battery_saver_fallback = "cloud"`, jamais sur liste noire, déjà en place).
- **Q3.6 (Vulkan auto sur GPU dédié ≥ 3 Go VRAM)** : **Oui, Vulkan auto (`-ngl 99`) avec repli CPU si problème** (déjà en place).
- **Q3.7 (Reformulation avec Grammalecte seul)** : **Corriger les fautes + afficher clairement « sans IA, pas de reformulation »** (déjà en place).
- **Q3.8 (4G / connexion limitée sur Grammalecte ~6,4 Mo)** : **Bloquer tout téléchargement avec confirmation explicite** (déjà en place).

---

### PALIER 4 — Auto-Mise à Jour GitHub, Crash Guard, Worker Bug Report, QR Crypto & Aide IA (Desktop)
- **Statut :** `[x] Validé & affiné`
- **Branche cible :** `v05/p4-updater-crash-qr-help` → intégrée dans **`v0.5`**

#### Ce qui est à faire
- [x] **4.1** **Refonte `updater.py` (Vérification silencieuse au démarrage)** :
  - Parseur **SemVer** strict (`SemVer`, `parse_semver`, `compare_semver`, `is_newer_version` — plus de risque de downgrade, compatible `9.9.9-test` > `0.5.0-dev`).
  - Appel asynchrone différé (~5 s après ouverture, uniquement hors mocks), timeout court (4 s), max 1× / 12 h avec cache `ETag` (`update_check_cache.json`), **100 % silencieux hors-ligne ou erreur réseau**.
  - Respect de `ignored_update_version`, vérification **SHA-256** obligatoire avant installation (`SHA256SUMS.txt` + `ModelDownloader`), respect alerte connexion 4G/limitée.
  - Proposition toujours optionnelle : `Mettre à jour` / `Plus tard` / `Ignorer cette version`.
- [x] **4.2** **Crash Guard global (`crash_guard.py`) & Envoi bugs schéma v2 (`bug_reporter.py`)** :
  - Hooks globaux : `sys.excepthook`, `threading.excepthook`, `Tk.report_callback_exception` + `BreadcrumbRecorder` thread-safe (max 40).
  - Écriture atomique de `last_crash.json` **100 % sanitisé** (secrets + motifs `gsk_`/`ghp_`/`github_pat_`/`Bearer` + chemins `<USER_HOME>`) conforme au schéma v2 de `AlaarYo/Tuxthographe-reports` (cap strict **`<= 128 Ko`**, `system`, `network`, `config_snapshot`, `incident`, `routing`, `timings_ms`, `breadcrumbs`, `stacktrace`, `log_tail` jusqu'à 50 lignes — **zéro texte personnel ni clé API par défaut**).
  - Client `BugReportClient` vers le Cloudflare Worker avec aperçu lisible avant envoi (`format_readable_preview`) + secours hors-ligne (`format_offline_markdown`, `export_v2_report_files`, lien GitHub Issues).
- [x] **4.3** **Préparation du relais Cloudflare Worker (`AlaarYo/Tuxthographe-reports`)** :
  - Guide clé-en-main rédigé (`docs/GUIDE_WORKER_REPORTS.md`) et script interactif PowerShell UTF-8 BOM prêt (`installers/reports/deploy_worker.ps1`).
  - *(Déploiement live Cloudflare & branchement de l'URL `/report` reportés au **Palier 9 — point `9.6`** à la demande de l'utilisatrice pour ne pas l'oublier avant la sortie v0.5.0.)*
- [x] **4.4** **Transfert QR chiffré (`qr_transfer.py`)** :
  - **QR Code compact « Clés API »** (marche même sans Wi-Fi commun) : JSON minifié des clés seules compressé `zlib` si gain, chiffré **AES-256-GCM** (`AAD = "TUX1" + flags`) avec **PIN 6 chiffres + PBKDF2-HMAC-SHA256 (300 000 itérations)** → QR léger (< 600 octets même pour 5 clés) scannable instantanément.
  - Génération d'image QR prête pour l'UI via `segno` (`render_qr_image`, `render_qr_png_bytes`) + vecteur de test interopérable `tests/fixtures/qr_crypto_test_vector.json` (fausses clés, 188 octets) pour Kotlin au Palier 6.
  - Option **Synchronisation complète Wi-Fi local** (`LanSyncServer`, jeton 128-bit temps constant, expiration 2 min, usage unique, verrouillage après 5 essais invalides, `TUXBUNDLE1:` chiffré).
- [x] **4.5** **Bouton « Aide (mon IA) » & Documentation IA (`docs/AIDE_IA.md` + `ai_help.py`)** :
  - `docs/AIDE_IA.md` rédigé et court (carte des écrans, paliers matériels, **les 16 codes `TUX-*` d'`ERROR_CATALOG`**, dépannage Windows / Linux-NixOS / Android, consigne *« français simple sans jargon »*).
  - Générateur de prompt d'aide contextuel « Ceinture + Bretelles » (`build_ai_help_context`, `build_ai_help_prompt`, `build_ai_launch_action`) : micro-diagnostic sanitisé uniquement (zéro texte rédigé, clé API, nom d'utilisateur ou liste noire), pré-remplissage `?q=` plafonné à 1 800 car. pour ChatGPT/Perplexity + copie presse-papier guidée pour Gemini/Claude/autre IA.

#### Techniques sûres vs Pièges évités
- **Piège évité #1 (QR illisible + PIN faible) :** Mettre toutes les clés + prompts + profils dans un seul QR avec PIN 4 chiffres (QR version 38 illisible, bruteforce facile). → **Meilleure technique :** QR compact clés seules + AES-256-GCM + PIN 6 chiffres + PBKDF2 300k itérations ; synchro complète par LAN éphémère.
- **Piège évité #2 (`mailto:` / GitHub Issues direct pour les proches) :** Les proches n'ont pas de compte GitHub et `mailto:` tronque/échoue. → **Meilleure technique :** Cloudflare Worker sans compte vers `AlaarYo/Tuxthographe-reports` + copier-coller secours.
- **Piège évité #3 (Deep-links IA cassés) :** Gemini/Claude web ignorent souvent `?q=`. → **Meilleure technique :** Toujours copier dans le presse-papier + pré-remplir ChatGPT/Perplexity + dialogue ultra-clair *« Collé dans le presse-papier, faites Coller + Envoyer »* pour Gemini/Claude.

#### Tests autonomes à exécuter avant de rendre la main
- [x] Tests SemVer exhaustifs (`0.4.0 < 0.5.0`, `0.5.0-beta.1 < 0.5.0`, zéro downgrade, `ignored_update_version`, `304 Not Modified`, silencieux hors-ligne, rejet SHA-256 invalide, blocage 4G).
- [x] Tests crypto QR : round-trip complet, mauvais PIN rejeté, payload altéré rejeté (tag GCM), taille < 600 octets pour 5 clés, **zéro secret en clair**, rendu PNG/RGB (`segno`), vecteur de test JSON interopérable (`tests/fixtures/qr_crypto_test_vector.json`, 188 octets), et `LanSyncServer` E2E (`403`, `200`, usage unique, TTL `410`).
- [x] Tests Crash Guard : exception artificielle contenant fausses clés (`AIza...`, `sk-ant-...`, `sk-...`, `gsk_...`, `Bearer ...`, `dpapi:...`) + chemin utilisateur → vérification 100 % sanitisé dans `last_crash.json` (`<USER_HOME>`, schéma v2, cap strict `<= 128 Ko`, zéro texte privé).
- [x] Tests envoi bug report (mock HTTP `/health`, `201`, `500`, timeout, URL vide → secours hors-ligne Markdown/JSON ; *test réel Worker en attente du déploiement `4.3`*).
- [x] Tests générateur d'aide IA (`docs/AIDE_IA.md` couvre les 16 codes `TUX-*`, 0 secret / 0 texte rédigé / 0 liste noire / 0 nom d'utilisateur, encodages LF & UTF-8 BOM vérifiés).
- [x] Suite complète `unittest` (**134/134 OK** en 23,75 s) + CLI `main.py --version` (`0.5.0-dev`) & `--diagnose` JSON valide (`auto_check_updates: true`, `update_check_interval_hours: 12`, `bug_report_worker_configured: false`, 0 secret).

#### Questions rapides à poser (Prompt 1 → Prompt 2)
- **Q4.1** — Lors d'un rapport de bug envoyé par un proche, veux-tu proposer un champ facultatif *« Votre prénom ou moyen de vous recontacter (optionnel) »* pour savoir quel proche a eu le bug ? (`A: Oui, optionnel et clairement indiqué` / `B: Non, 100 % anonyme`)
- **Q4.2** — Pour le bouton **« Aide (mon IA) »**, quelle IA veux-tu afficher en premier choix par défaut dans la petite fenêtre ? (`A: Laisser 4 boutons égaux : ChatGPT, Gemini, Claude, Copier pour une autre IA (recommandé)` / `B: ChatGPT mis en avant (pré-rempli auto)`)
- **Q4.3** — Pour la vérification des mises à jour au démarrage : fréquence maximale ? (`A: 1 fois toutes les 12 h (recommandé)` / `B: 1 fois par jour` / `C: À chaque ouverture`)
- **Q4.4** — As-tu déjà un compte Cloudflare prêt pour déployer le Worker (gratuit, ~2 minutes) ? (`A: Oui, prêt à déployer maintenant` / `B: Pas encore, guide-moi à l'affinage` / `C: Plus tard au Palier 9`)
- **Q4.5** — Pour la vérification des mises à jour GitHub : faut-il proposer aussi les pré-releases (bêtas proches) en option avancée ou uniquement les versions stables ? (`A: Stables par défaut + case "Inclure les bêtas" en mode avancé (recommandé)` / `B: Stables uniquement`)
- **Q4.6** — Lors d'un transfert **QR Code (clés seules)** ou **Synchro Wi-Fi** vers un appareil qui a déjà des clés : comportement par défaut ? (`A: Fusionner sans écraser les clés existantes (actuel, recommandé)` / `B: Demander à chaque fois : Fusionner ou Remplacer`)
- **Q4.7** — Après un crash capturé par le Crash Guard (`last_crash.json`), comment avertir l'utilisateur au prochain démarrage ? (`A: Fenêtre simple proposant "Envoyer le rapport / Voir ce qui part / Ignorer" (recommandé)` / `B: Petite notification discrète sans bloquer l'accueil`)

#### Réponses & décisions d'affinage (Prompt 2 → Prompt 3)
- **Q4.1 (Anonymat des rapports de bug)** : **100 % anonyme** (pas de champ prénom / contact dans les rapports ; retirer l'option `reporter_contact` du flux par défaut).
- **Q4.2 (Bouton « Aide (mon IA) »)** :
  - **PC (Desktop)** : **aucun site d'IA ouvert / aucun bouton ChatGPT-Gemini-Claude** — uniquement **copier le prompt d'aide** dans le presse-papier avec un message clair (l'utilisateur le colle dans l'IA de son choix).
  - **Android (Palier 6)** : **un seul bouton** qui ouvre le sélecteur système pour choisir parmi **toutes les IA installées sur le téléphone** (`Intent.ACTION_SEND` / chooser).
- **Q4.3 (Fréquence vérif mises à jour GitHub)** : **À chaque ouverture** (très léger : asynchrone différé 5 s, timeout 4 s, cache `ETag` / `304 Not Modified` ≈ 1 Ko, zéro blocage ; garde anti-spam courte recommandée pour éviter la limite GitHub 60 req/h en cas de redémarrages en rafale). *Alternative si préféré : 1×/48 h.*
- **Q4.4 (Déploiement Cloudflare Worker)** : **Pas encore de compte Cloudflare — guider pas à pas lors de l'affinage (Prompt 3)**.
- **Q4.5 (Pré-releases / bêtas)** : **Stables par défaut + case « Inclure les bêtas » en mode avancé** (`include_prerelease_updates: bool = False`).
- **Q4.6 (Import QR / Synchro Wi-Fi avec clés existantes)** : **Fusionner sans écraser les clés existantes** (`merge=True`, déjà en place).
- **Q4.7 (Notification après crash `last_crash.json`)** : **Petite notification / bannière discrète sans bloquer l'accueil** (pas de fenêtre modale bloquante au démarrage).

---

### PALIER 5 — Refonte Complète de l'UI Desktop (Modulaire, Mode Simple/Avancé & Tutoriel 4 Étapes)
- **Statut :** `[x] Validé & affiné`
- **Branche cible :** `v05/p5-desktop-ui-wizard` → intégrée dans **`v0.5`**

#### Ce qui est à faire
- [x] **5.1** **Éclatement complet du monolithe `ui.py` (2 704 lignes) en package `tuxthographe/ui/`** :
  - `app.py` (shell principal, barre latérale, badge moteur permanent, vérif MAJ non bloquante).
  - `wizard.py` (Tutoriel interactif 4 étapes).
  - `views/` (`home.py`, `engines_keys.py`, `local_ai.py`, `history.py`, `settings.py`, `modes_advanced.py`, `contexts_advanced.py`, `diagnostics.py`).
  - `modals.py` (Erreur riche `TUX-*`, Crash report au redémarrage, Transfert QR + PIN, Aide IA, Mise à jour disponible, Alerte 4G).
  - Conservation du helper `_apply_window_icon` (`win.after(250, ...)`) pour Windows CustomTkinter.
- [x] **5.2** **Mode Simple par défaut (4 vues propres, zéro jargon) vs `Afficher les options avancées`** :
  - **1. Accueil** : badge d'état moteur permanent (`✓ Prêt · Cloud Gemini`, `Local · Qwen3`, `Classique · Grammalecte`, `Hors-ligne`), 2 cartes raccourcis avec touches visuelles FR (`Ctrl` + `Maj` + `Espace` / `Ctrl` + `Alt` + `Espace`), Zone d'essai simplifiée (`Corriger`, `Reformuler`, `Voir les changements / Texte final`, `Copier`, `Annuler le dernier`), bouton `Transférer vers mon téléphone (QR)`, lien `Revoir le tutoriel`.
  - **2. Moteur & Clés** : choix simple (*Automatique / En ligne / Hors-ligne*), gestionnaire multi-clés (+ guide 1-clic Google AI Studio/Anthropic + collage intelligent auto-détectant `AIza…`, `sk-ant-…`, `gsk_…`, `sk-…` + QR Code), panneau Hors-ligne (palier recommandé, choix dossier stockage + espace libre, téléchargement intégré avec barre de progression/Pause/Annuler + alerte 4G/limitée + notif système).
  - **3. Historique** : recherche, filtre (`Tout` / `Corrections` / `Reformulations`), diff lisible sans jetons techniques, `Copier l'original` / `Copier le corrigé` (+ bouton 1-clic *« Ajouter à mon empreinte de style »* si activé ; bouton `Effacer` rangé en Mode Avancé uniquement, `Q5.6`).
  - **4. Réglages** : Confort & Accessibilité (4 thèmes WCAG, taille 90–130 %, sons discrets, durée bulles), **Style naturel anti-tics IA** avec explication pédagogique claire (+ Voie A/B), Mots intouchables, Liste noire Confidentialité (*« Applications toujours hors-ligne »*), Démarrage auto, Mises à jour (1 bouton), **Aide (mon IA)** (*copie du prompt seul sur PC, sans liens vers des sites d'IA*, `Q4.2`), **Signaler un bug** (*100 % anonyme*, `Q4.1`), notification discrète si crash récent (`Q4.7`), et interrupteur **`Afficher les options avancées`** (révélant LLM externe/Ollama/LAN, prompts bruts, températures, profils/regex, Zéro Sélection, case *Inclure les bêtas*, Diagnostic & traces).
- [x] **5.3** **Tutoriel interactif 4 étapes au premier lancement** :
  - Barre d'étape (`1 / 4`), bouton `Précédent`, lien discret `Passer pour l'instant`, bouton accessibilité **`A+` / Contraste élevé** dès l'écran 1, bouton **`Aide (mon IA)`** sur les étapes sensibles, relançable à tout moment.
  - **Étape 1** : Bienvenue + choix *IA en ligne (recommandé)* vs *Hors-ligne sans compte* (résultat sonde matériel en français simple).
  - **Étape 2** : Clé API (**Google Gemini (gratuit) et Anthropic Claude côte à côte**, `Q5.3`, + lien discret replié OpenAI/Mistral/Groq + collage auto-détectant + **sauvegarde immédiate** + `apply_provider_defaults`) OU Modèle hors-ligne (choix stockage + alerte 4G + téléchargement intégré non bloquant).
  - **Étape 3** : Découverte des 2 raccourcis clavier en touches visuelles FR (modifiables sur place + assistant Wayland si Linux) + case démarrage auto.
  - **Étape 4** : Essai en vrai sur une phrase pré-remplie (`Ctrl+Maj+Espace` en direct) + encart repère barre des tâches + bouton `Commencer` + raccourci `Configurer aussi mon téléphone (QR)`.
- [x] **5.4** **Corrections UX critiques identifiées à l'audit** :
  - **Sauvegarde automatique immédiate** pour toute clé validée, le tutoriel et les réglages simples (`Enregistré ✓`) — fini la perte de clé si on ferme sans cliquer `Enregistrer` !
  - **Notification unique à la 1re fermeture (`✕`) vers le tray** (`tray_hint_shown=True`) expliquant que Tuxthographe continue près de l'horloge.
  - Pastille & tooltip du tray (`tray_icon.py`) et toast (`toast.py`) reflétant toujours le moteur actif (couleur + symbole/texte distinct pour daltonisme).
  - Audit focus clavier visible (`Tab`/`Shift+Tab`) et WCAG AA/AAA sur toutes les nouvelles couleurs/badges.

#### Techniques sûres vs Pièges évités
- **Piège évité :** Laisser `ui.py` grossir au-delà de 3 000 lignes rendrait chaque retouche fragile. → **Meilleure technique :** Architecture modulaire `tuxthographe/ui/` avec contrôleur d'état propre.
- **Piège évité :** Cacher la sauvegarde derrière un bouton en bas à droite après `Tester la connexion ✓`. → **Meilleure technique :** Auto-save immédiat avec indicateur `Enregistré ✓`.

#### Tests autonomes à exécuter avant de rendre la main
- [x] Audit mathématique WCAG AA (≥ 4,5:1) et AAA Contraste élevé (≥ 7:1) sur 100 % des paires de couleurs (y compris nouveaux badges moteur et alertes).
- [x] **Smoke test GUI CustomTkinter réel automatisé** :
  - Lancement config vierge → ouverture auto Tutoriel 4 étapes, test parcours En ligne + Hors-ligne + auto-détection clé + sauvegarde immédiate.
  - Vérification Mode Simple (4 vues uniquement, 0 widget avancé visible) puis bascule Mode Avancé (toutes vues visibles).
  - Test 1re fermeture vers tray (`tray_hint_shown` passe à `True`).
  - Test 4 thèmes + échelles `0.9` / `1.0` / `1.15` / `1.3` + modales QR, Erreur `TUX-*`, Crash, MAJ, Aide IA.
- [x] Vérification `main.py --version` (`0.5.0-dev`) et `main.py --diagnose` (JSON valide, 0 secret) + suite complète **`138/138 OK`** (37,69 s).

#### Questions rapides à poser (Prompt 1 → Prompt 2)
- **Q5.1** — Préfères-tu que le badge moteur actif dans la barre latérale/Accueil affiche : `A: Le nom simple ("Cloud · Gemini", "Hors-ligne · Classique")` ou `B: Le nom du modèle exact aussi ("Cloud · Gemini Flash")` ?
- **Q5.2** — Quand l'utilisatrice ou un proche appuie sur `✕` (fermer la fenêtre) : `A: Réduire dans le tray (avec bulle explicative la 1re fois, recommandé)` ou `B: Demander au 1er clic s'il préfère réduire ou quitter` ?
- **Q5.3** — Dans le Tutoriel Étape 2 (En ligne), veux-tu afficher uniquement **Google Gemini (gratuit)** par défaut avec un lien discret *« J'ai une clé Claude / OpenAI / Mistral »* pour ne pas perdre les proches ? (`A: Oui, Gemini en avant + lien replié (recommandé)` / `B: Afficher Gemini et Claude côte à côte`)
- **Q5.4** — Pour les sons discrets d'accessibilité : `A: Désactivés par défaut (activables en 1 clic)` / `B: Activés par défaut` ?
- **Q5.5** — Dans la **Zone d'essai** de l'Accueil, quel affichage préfères-tu par défaut après une correction ? (`A: Voir les changements (diff surligné, recommandé)` / `B: Texte final directement`)
- **Q5.6** — Dans l'**Historique**, veux-tu garder le bouton **`Effacer`** visible dès le Mode Simple ou le ranger uniquement dans le Mode Avancé pour éviter un clic accidentel ? (`A: Visible dès le Mode Simple avec confirmation (actuel)` / `B: Mode Avancé uniquement`)

#### Réponses & décisions d'affinage (Prompt 2 → Prompt 3)
- **Q5.1 (Libellé du badge moteur actif)** : **Nom simple** (`« Prêt · Cloud Gemini »`, `« Classique · Grammalecte »`) — déjà en place.
- **Q5.2 (Fermeture fenêtre `✕`)** : **Réduire dans le tray avec bulle explicative la 1re fois** (`tray_hint_shown`) — déjà en place.
- **Q5.3 (Tutoriel Étape 2 — En ligne)** : **Afficher Google Gemini et Anthropic Claude côte à côte** *(appliqué dans `tuxthographe/ui/wizard.py`, avec lien discret replié OpenAI/Mistral/Groq et `apply_provider_defaults`)*.
- **Q5.4 (Sons discrets d'accessibilité)** : **Désactivés par défaut** (activables en 1 clic dans Réglages) — déjà en place.
- **Q5.5 (Affichage par défaut de la Zone d'essai)** : **Voir les changements (diff surligné)** — déjà en place.
- **Q5.6 (Bouton `Effacer` dans l'Historique)** : **Rangé uniquement dans le Mode Avancé** *(appliqué dans `tuxthographe/ui/views/history.py` pour éviter un clic accidentel en Mode Simple)*.

---

### PALIER 6 — Refonte Android : Clavier Anti-Reboot, Multi-Clés, QR Scanner, MAJ, Bug Report, Mode Simple & Tutoriel
- **Statut :** `[ ] À faire`
- **Branche cible :** `v05/p6-android-core-ime-ux`

#### Ce qui est à faire
- [ ] **6.1** **Correction racine du bug clavier au redémarrage (« Ceinture + Bretelles »)** :
  - Passer `ConfigRepository` et `SecretStore` en initialisation **100 % paresseuse (`by lazy`)** dans `TuxApplication.kt` + garde *Direct Boot* (`UserManager.isUserUnlocked`) → démarrage < 20 ms, zéro crash/blocage au reboot.
  - Refondre `TuxQuickImeService.kt` :
    - Si l'IME Tux est ouvert au démarrage système sans bascule utilisateur explicite, ou sur un champ mot de passe/PIN/numérique → bascule immédiate (`switchToPreviousInputMethod()`) ou blocage sécurisé « Champ protégé ».
    - **Retour automatique garanti** vers le clavier habituel après action (activé par défaut) + bouton **`⌨ Clavier`** toujours visible et explicite (fini l'abréviation obscure `Clav.`).
    - **Bouton `↩ Annuler` (Undo 1-clic)** robuste (mémorise en RAM `(texte_original, texte_remplacé)` et réinjecte en lot atomique `beginBatchEdit`/`endBatchEdit` avec repli presse-papier sur WebViews récalcitrantes).
    - **Badge discret du moteur actif dans un coin** (`Cloud · Gemini`, `Local · Qwen3`, `Classique · Grammalecte`, `Hors-ligne`) avec couleur + texte/symbole distinct pour daltonisme.
  - **Supprimer le bouton dangereux `Choisir clavier`** de l'accueil simple (`activity_main.xml`) et ajouter un **détecteur permanent `DEFAULT_INPUT_METHOD`** : si Tuxthographe est défini par erreur comme clavier principal, afficher une bannière rouge claire + bouton 1-clic pour remettre le clavier habituel (Gboard, Samsung, etc.).
- [ ] **6.2** **Alignement cœur Kotlin avec la v0.5 Desktop** :
  - `SecretStore` & `KeyPool` multi-clés chiffrés Android Keystore AES-256-GCM + rotation auto sur `429` (RPM vs `PerDay`).
  - `HybridRouter` + Streaming SSE / timeout TTFT 4–5 s + **Liste noire Confidentialité par `packageName`** (via `EditorInfo.packageName` fiable à 100 %, zéro accès réseau sur apps bancaires/mots de passe) + **Style naturel anti-tics IA + post-nettoyage typographique** alignés avec Desktop.
  - `ErrorCatalog` (`TUX-*`) + `CrashGuard` (`Thread.setDefaultUncaughtExceptionHandler` écrivant `last_crash.json` schéma v2 sanitisé) + envoi 1-clic vers le Cloudflare Worker (`AlaarYo/Tuxthographe-reports`) + secours copier/partager.
- [ ] **6.3** **Scanner QR intégré 100 % hors-ligne** :
  - CameraX + ZXing embarqué léger → scanne le QR compact généré par le PC, demande le PIN 6 chiffres, déchiffre AES-256-GCM (PBKDF2 300k) et importe toutes les clés API d'un coup.
- [ ] **6.4** **Vérification silencieuse des mises à jour GitHub au démarrage** :
  - Dans `MainActivity`, vérification asynchrone non bloquante (cache `ETag`, respect 4G/limitée, comparaison `versionCode` + SemVer, vérification SHA-256 avant installation), bandeau optionnel (`Mettre à jour` / `Plus tard` / `Ignorer`).
- [ ] **6.5** **Refonte UX Android : Mode Simple (4 onglets), `Options avancées` & Tutoriel 4 étapes** :
  - **Mode Simple** centré sur **1 seule méthode : le Clavier compagnon Tuxthographe** (formulation universelle *« votre clavier habituel (Gboard, Samsung…) »*). Bulle flottante Accessibilité, Menu Sélection, Partager, Tuile rapide, Wi-Fi `manifest.json`, `owner/repo`, Ollama/LAN, Température et Prompts bruts rangés derrière **`Afficher les options avancées`**.
  - **Tutoriel interactif 4 étapes** :
    1. Bienvenue & Choix *En ligne* vs *Hors-ligne* + bouton **`Déjà installé sur PC ? Scanner le QR code`** + accès `A+`/Contraste.
    2. Clé API (guide 1-clic + collage intelligent + sauvegarde immédiate) OU Hors-ligne.
    3. Activer le Clavier Tuxthographe **sans le mettre par défaut** (schéma visuel + 1 seul bouton `Ouvrir les réglages claviers` + vérif auto `onResume`).
    4. Essai en vrai sur phrase pré-remplie avec détection en direct de la correction via la mini-barre clavier + lien *« Je ne trouve pas le bouton `⌨` → Aide (mon IA) »*.
  - Bouton **`Aide (mon IA)`** (*1 seul bouton ouvrant le sélecteur Android pour partager vers toutes les apps IA installées sur le téléphone*, `Q4.2`), support TalkBack complet, cibles tactiles ≥ 48 dp, et support `fontScale` 130–150 % sans texte tronqué.
- [ ] **6.6** **Choix du mode de clavier / d'utilisation au premier lancement Android** :
  - Demander explicitement à l'utilisateur dès le lancement de l'application ce qu'il préfère :
    1. **Clavier minimaliste sans saisie** (barre d'actions utilitaire `TuxQuickImeService`, qui ne peut pas écrire).
    2. **Remplacement total du clavier habituel** (option préparée pour un futur clavier complet basé sur un clavier open source existant, ex. HeliBoard/FlorisBoard — implémentation du clavier complet reportée à plus tard).
    3. **Version minimaliste** (expérience proche des autres versions / desktop, sans imposer de clavier).
  - Sauvegarder le choix pour ne pas le redemander à chaque ouverture (modifiable ensuite dans les réglages).

#### Techniques sûres vs Pièges évités
- **Piège évité #1 (`android:isAuxiliary="true"` seul) :** Exclut l'IME du bouton rapide 🌐/⌨️ sur plusieurs Android (Samsung/Xiaomi/AOSP) et casse le geste favori de l'utilisatrice ! → **Meilleure technique :** Architecture « Ceinture + Bretelles » (init `lazy` + garde Direct Boot + auto-retour + détecteur `DEFAULT_INPUT_METHOD`).
- **Piège évité #2 (Bouton « Choisir clavier » sur l'accueil) :** Pousse les proches à remplacer leur clavier principal par Tuxthographe. → **Meilleure technique :** Supprimé de l'accueil ; seul `Réglages claviers` reste accessible.

#### Tests autonomes à exécuter avant de rendre la main
- [ ] Tests unitaires JUnit + MockWebServer : `KeyPool` rotation `429`, `HybridRouter` liste noire (0 requête réseau), `ErrorCatalog`, `CrashGuard` (0 secret), `AppUpdater` (SemVer + `versionCode` + `ignoredVersion` + SHA-256).
- [ ] **Test d'interopérabilité crypto Python ↔ Kotlin** : Kotlin déchiffre exactement le vecteur QR AES-256-GCM généré par Python au Palier 4 (et rejette mauvais PIN / payload altéré).
- [ ] Tests Mode Simple vs Avancé (éléments avancés `View.GONE` par défaut) et détecteur `DEFAULT_INPUT_METHOD`.
- [ ] Compilation & tests complets : `gradlew.bat testStandardDebugUnitTest testBulleDebugUnitTest assembleStandardRelease assembleBulleRelease` + vérification permissions (`Standard` sans Accessibilité) et signatures.

#### Questions rapides à poser (Prompt 1 → Prompt 2)
- **Q6.1** — Après avoir appuyé sur `Corriger` ou `Reformuler` dans le clavier Tux, combien de secondes veux-tu laisser le bouton `↩ Annuler` visible avant le retour automatique vers ton clavier habituel ? (`A: Rester sur Tux pour pouvoir annuler facilement, avec bouton "⌨ Clavier" gros et évident` / `B: Retour auto après 3–4 s` / `C: Retour auto immédiat, option configurable`)
- **Q6.2** — Sur la mini-barre clavier Tux, où préfères-tu le badge discret du moteur actif ? (`A: En haut à droite (recommandé)` / `B: En haut à gauche` / `C: En bas`)
- **Q6.3** — Pour la liste noire Android (`packageName`), veux-tu pré-cocher automatiquement les apps bancaires / gestionnaires de mots de passe populaires (Bitwarden, KeePassDX, 1Password, banques FR…) ? (`Oui` / `Non, l'utilisateur choisit`)
- **Q6.4** — Veux-tu garder la petite vibration (retour haptique) activée par défaut quand une correction réussit sur téléphone ? (`Oui` / `Non`)
- *(L'IA ajoutera ici d'autres questions rapides.)*

#### Réponses & décisions d'affinage (Prompt 2 → Prompt 3)
*(Vide — à remplir après les réponses de l'utilisatrice)*

---

### PALIER 7 — IA Locale Android Complète (Grammalecte QuickJS, Stockage Interne/SD, `WorkManager` & Processus `:llm`)
- **Statut :** `[ ] À faire`
- **Branche cible :** `v05/p7-android-local-ai`

#### Ce qui est à faire
- [ ] **7.1** **Sonde matériel & réseau Android (`HardwareProbe.kt` & `NetworkProbe.kt`)** :
  - Détection RAM totale/libre (`ActivityManager.MemoryInfo`), ABI ARM64, GPU/Vulkan, niveau batterie + mode économie (`PowerManager.isPowerSaveMode()`).
  - Détection connexion 4G/limitée (`ConnectivityManager.isActiveNetworkMetered()`).
  - Recommandation automatique sur les **3 paliers** (`0: Grammalecte sans IA`, `1: SLM Équilibré`, `2: SLM Puissant`) + override manuel.
- [ ] **7.2** **Sélecteur de stockage natif POSIX (Stockage interne vs Carte SD)** :
  - Utiliser `context.getExternalFilesDirs(null)` pour lister Stockage interne et Carte SD amovible avec espace libre (`StatFs`), sans aucune permission intrusive et en vrai chemin POSIX compatible `mmap`.
  - Afficher la mention honnête : *« Carte SD : libère la mémoire du téléphone, premier chargement un peu plus lent, vitesse identique ensuite »*.
  - Boutons *« Déplacer le modèle »* et *« Supprimer les modèles »*.
- [ ] **7.3** **Palier 0 hors-ligne sans IA — Grammalecte via QuickJS** :
  - Embarquer/exécuter le cœur JS de Grammalecte dans QuickJS (100 % hors-ligne, ~15 Mo, 0 permission réseau).
  - Affichage explicite *« Correction classique Grammalecte — sans IA »* dans le badge clavier et l'UI.
- [ ] **7.4** **Téléchargements propres intégrés (`ModelDownloadWorker.kt`)** :
  - **`WorkManager` + `ForegroundService` (`dataSync`)** : ne se fait jamais tuer écran verrouillé.
  - Notification Android propre avec barre de progression, %, vitesse, boutons *Pause / Annuler*, alerte *« Prêt à l'emploi »*.
  - Reprise HTTP `Range`, fichier `.part`, vérification **SHA-256** obligatoire, **alerte 4G/limitée** avec option *« Démarrer automatiquement dès qu'un Wi-Fi illimité est disponible »* (`NetworkType.UNMETERED`).
- [ ] **7.5** **Processus isolé `LocalLlmService` (`android:process=":llm"`)** :
  - Exécution obligatoire du runtime SLM (LiteRT-LM prioritaire ou runtime GGUF isolé) dans un processus séparé `:llm` avec `ForegroundService` + déchargement auto après inactivité (*idle unload*) + gestion batterie (< 20–25 % → Cloud si autorisé ou Grammalecte, jamais sur liste noire).
  - Communication IPC propre (AIDL/Messenger) entre `:llm` et l'UI / `TuxQuickImeService`.
  - Option **Relais Wi-Fi / Tailscale vers mon PC Tuxthographe** rangée dans `Options avancées`.

#### Techniques sûres vs Pièges évités
- **Piège évité #1 (Charger un LLM dans le process IME) :** Le *Low Memory Killer* Android tue immédiatement le processus IME et fait disparaître le clavier de l'utilisateur ! → **Meilleure technique :** Isolation stricte dans `android:process=":llm"` : si Android manque de RAM et tue `:llm`, le clavier `TuxQuickImeService` reste 100 % vivant et bascule proprement sur Grammalecte ou affiche un message clair.
- **Piège évité #2 (SAF `ACTION_OPEN_DOCUMENT_TREE` pour carte SD) :** Donne des `content://` incompatibles avec `mmap`. → **Meilleure technique :** `getExternalFilesDirs(null)`.

#### Tests autonomes à exécuter avant de rendre la main
- [ ] Tests unitaires `HardwareProbe`, `NetworkProbe`, sélection volumes stockage & espace libre, politique batterie/liste noire, manifeste & vérification SHA-256.
- [ ] Test réel **Grammalecte QuickJS** sur un corpus de phrases françaises avec fautes (vérification corrections, latence, mémoire).
- [ ] Test de résilience IPC `:llm` : vérifier qu'un crash ou arrêt forcé de `:llm` laisse `TuxQuickImeService` et `MainActivity` 100 % stables avec message d'erreur `TUX-LOC-OOM` propre.
- [ ] Mesure de la taille des 2 APK Release (`Standard` & `Bulle`) : confirmer **< 35 Mo** hors modèles téléchargés à la demande.

#### Questions rapides à poser (Prompt 1 → Prompt 2)
- **Q7.1** — Si le téléchargement d'un modèle IA est lancé sur téléphone et que le Wi-Fi coupe en cours de route (passage en 4G), comportement par défaut ? (`A: Mettre en pause automatiquement et reprendre dès le retour du Wi-Fi (recommandé)` / `B: Continuer en 4G`)
- **Q7.2** — Si un téléphone n'a que 4 Go de RAM : `A: Masquer le bouton IA locale lourde en Mode Simple et proposer directement Grammalecte (recommandé, override dispo en Mode Avancé)` / `B: Montrer quand même le bouton avec un gros avertissement` ?
- **Q7.3** — Délai de déchargement auto du modèle local sur Android (*idle unload* pour préserver RAM & batterie) : `A: 2 minutes (recommandé mobile)` / `B: 5 minutes` ?
- *(L'IA ajoutera ici d'autres questions rapides techniques après mesure des tailles/perfs.)*

#### Réponses & décisions d'affinage (Prompt 2 → Prompt 3)
*(Vide — à remplir après les réponses de l'utilisatrice)*

---

### PALIER 8 — Passe Finale UX, Tutoriel & « Test Yeux Neufs » (Desktop + Android)
- **Statut :** `[ ] À faire`
- **Branche cible :** `v05/p8-ux-polish-audit`

#### Ce qui est à faire
- [ ] **8.1** **Relecture complète « Yeux Neufs »** de chaque écran, chaque bouton, chaque message d'erreur `TUX-*`, chaque explication pédagogique (`Style naturel`, `Patch`, `Empreinte`, `Grammalecte`, `Carte SD`, `Liste noire`, `Clavier compagnon`) et chaque étape des 2 tutoriels (Desktop & Android).
- [ ] **8.2** **Audit automatisé « Zéro Jargon » en Mode Simple** :
  - Test automatisé vérifiant qu'aucun écran visible en Mode Simple (Desktop & Android) ne contient de termes développeur (`DPAPI`, `manifest.json`, `owner/repo`, `Diff`, `tok`, `timeout`, `stdout`, `UIA`, `SSE`, `TTFT`, `mmap`).
- [ ] **8.3** **Audit Accessibilité WCAG 2.1 & Mobile complet** :
  - Desktop : contrastes AA (≥ 4,5:1) et AAA Contraste élevé (≥ 7:1), navigation 100 % clavier (`Tab`, `Ctrl+1..4`, `Échap`, `F1`), anneaux de focus visibles, échelle 90–130 %, double encodage couleur + symbole/texte partout (daltonisme).
  - Android : `contentDescription` TalkBack sur 100 % des éléments interactifs, cibles ≥ 48 dp, zéro texte coupé à `fontScale = 1.5f`.
- [ ] **8.4** **Vérification de bout en bout des parcours proches** :
  - Parcours 1 : *« Ma mère sur Windows 11 avec clé Gemini »*.
  - Parcours 2 : *« Un proche hors-ligne sur vieux PC 4 Go (Grammalecte) »*.
  - Parcours 3 : *« Un proche sur Android qui scanne le QR code du PC et utilise le 2e clavier »*.
  - Parcours 4 : *« Un proche rencontre un bug → clique Signaler ou Aide (mon IA) »*.

#### Tests autonomes à exécuter avant de rendre la main
- [ ] Tests automatisés Mode Simple (0 jargon + 4 vues/4 onglets seulement) sur Desktop et Android.
- [ ] Tests automatisés des 2 Tutoriels complets (toutes branches : En ligne, Hors-ligne, QR, Passer, Revoir, garde anti-clavier-par-défaut).
- [ ] Suite complète accessibilité (WCAG mathématique Python + lint/ressources Android).

#### Questions rapides à poser (Prompt 1 → Prompt 2)
- **Q8.1** — L'IA te listera ici tous les libellés/textes d'accueil, de boutons et d'explications où deux formulations sont possibles, pour que tu choisisses ton ton préféré en 1 minute.
- **Q8.2** — Y a-t-il une phrase d'exemple spécifique (ou drôle/sympa) que tu aimerais mettre dans le champ d'essai de l'Étape 4 du tutoriel ?
- *(L'IA ajoutera ici ses observations de la passe « Yeux Neufs ».)*

#### Réponses & décisions d'affinage (Prompt 2 → Prompt 3)
*(Vide — à remplir après les réponses de l'utilisatrice)*

---

### PALIER 9 — Packaging Multi-OS Léger, Recette Finale & Publication v0.5.0
- **Statut :** `[ ] À faire`
- **Branche cible :** `v05/p9-packaging-release`

#### Ce qui est à faire
- [ ] **9.1** **Packaging Windows léger sans droits admin (CI GitHub Actions)** :
  - Build `PyInstaller --onedir` empaqueté en installateur léger **Inno Setup** (`Tuxthographe-Setup-0.5.0.exe`, sans admin, mise à jour en place conservant clés/réglages) **+** archive **`Tuxthographe-0.5.0-windows-portable.zip`** (+ checksums `SHA256SUMS.txt`).
- [ ] **9.2** **Packaging Linux & NixOS** :
  - Mise à jour `flake.nix`, `shell.nix`, `installers/nixos/install_nixos.sh` (autostart stable sans `/nix/store`) **+** archive portable Linux dans la CI GitHub Releases.
- [ ] **9.3** **Packaging Android Release** :
  - Génération et vérification finale des 2 APK Release signés (`Tuxthographe-0.5.0-standard.apk` et `Tuxthographe-0.5.0-bulle.apk`) + `SHA256SUMS.txt`.
- [ ] **9.4** **Documentation & Guide « Proches » (1 page)** :
  - Mise à jour `README.md`, `CHANGELOG.md`, `AGENTS.md`, `docs/AIDE_IA.md`, `__version__ = "0.5.0"`.
  - Rédaction d'un **Guide d'installation 1 page ultra-simple pour tes proches** (`docs/GUIDE_PROCHES.md` : 1 bloc Windows, 1 bloc Android, 1 bloc « En cas de souci »).
- [ ] **9.5** **Recette finale « Zéro Régression » & Publication GitHub** :
  - Merge sur `main`, tag annoté `v0.5.0`, push et vérification des artefacts de la GitHub Release.
  - Installation locale sur ton PC Windows pour test final en conditions réelles.
- [ ] **9.6** **Déploiement & branchement réel du Cloudflare Worker (`AlaarYo/Tuxthographe-reports`)** *(reporté du Palier 4 — NE PAS OUBLIER)* :
  - Créer le compte Cloudflare gratuit + Fine-grained Token GitHub limité à `AlaarYo/Tuxthographe-reports` (`Issues: Read and write`), exécuter `.\installers\reports\deploy_worker.ps1`, tester `/health` + `POST /report` et renseigner l'URL `/report` par défaut dans Desktop et Android avant la publication finale.

#### Tests autonomes à exécuter avant de rendre la main
- [ ] 100 % des tests Python (`test_core.py`, `test_v03.py`, `test_v04.py`, `test_v05.py`) verts sur Windows **et** CI Ubuntu.
- [ ] 100 % des tests Android JUnit verts + 2 APK Release signés et vérifiés (`apksigner` / permissions).
- [ ] Audit sécurité complet sur le diff final (0 secret, chiffrement vérifié, liste noire vérifiée).
- [ ] Audit encodages & parité OS : LF strict sur `.sh`/`.nix`/`.yml`, UTF-8 BOM sur `install_windows.ps1`, parité 100 % des symboles `win32_ops`/`linux_ops`, aucun import Windows non protégé.
- [ ] Test réel de l'exécutable Windows packagé (lancement à froid, tutoriel, raccourcis, zone d'essai, diagnostic, auto-MAJ).

#### Questions rapides à poser (Prompt 1 → Prompt 2)
- **Q9.1** — Avant de publier la Release `v0.5.0` publique, veux-tu d'abord la marquer **`Pre-release` (Bêta proches)** sur GitHub ou directement **`Latest` (v0.5.0 stable)** ? (`A: Pre-release d'abord` / `B: Latest stable direct`)
- **Q9.2** — Veux-tu que j'installe automatiquement la `v0.5.0` sur ton PC Windows et lance `Partager_APK_WiFi.bat` à la toute fin pour tester sur ton téléphone ? (`Oui` / `Non, je le ferai`)
- *(L'IA ajoutera ici toute dernière question de release.)*

#### Réponses & décisions d'affinage (Prompt 2 → Prompt 3)
*(Vide — à remplir après les réponses de l'utilisatrice)*

---

## 5. Journal vivant des modifications (ajouts, retraits & explications)

> *Toute discussion qui ajoute, modifie ou retire un élément de cette roadmap ajoute une ligne ci-dessous avec la date et la raison.*

| Date | Discussion / Contexte | Action (Ajout / Retrait / Modification) | Explication |
| :--- | :--- | :--- | :--- |
| 2026-12-26 | Création initiale (`Préparation De Mise À Jour`) | Création de `ROADMAP_V05.md` + lien dans `AGENTS.md` | Consolidation exhaustive de toutes les discussions récentes (`Étude IA Locale`, `Optimisation Code & UX`, `Préparation Refonte v0.5`, `Redesign Logo`, `Coût en Go`, `Détection IA & Style Humain`), mise en place du protocole en 3 prompts par palier (`go` → réponses rapides → affinement) et pré-stockage des premières questions rapides. |
| 2026-12-26 | Palier 0 — Prompt 1 (`go palier 0`, branche `v0.5/p0-foundation-logo-ci`) | Exécution complète Palier 0 + durcissement `.gitignore` + CI Release Android + `tests/test_v05.py` | Logo Tux Professeur vérifié et commité, audit sécurité de tout l'historique Git (0 vraie clé/token, 0 fichier privé), signature Release Android persistante (`TUX_*`, `keystore.properties` gitignoré, `ANDROID_KEYSTORE_BASE64`/`B64`, `apksigner`, `SHA256SUMS.txt`, tags `v*`, fallback debug local), tests Python **93/93 OK**, CLI `--version`/`--diagnose` OK, tests unitaires Android (`Standard` + `Bulle`) et assemblage Release hors ligne OK (note : `lintVital` exclu en `--offline`). Questions `Q0.1` à `Q0.6` prêtes. |
| 2026-12-26 | Palier 0 — Prompts 2 & 3 (affinage & verrouillage, branche `v0.5`) | Passage en `0.5.0-dev` / `0.5.0-android-dev`, triggers CI `v0.5` & `v0.5/*`, script `setup_release_keystore.ps1` + `docs/GUIDE_KEYSTORE_ANDROID.md`, création branche d'intégration `v0.5`, préférence `ask_question` actée | Palier 0 marqué `[x] Validé & affiné` après passage de 100 % des tests autonomes Python, CLI et Android ; `main` préservée intacte sur `v0.4.0`. Prêt pour `go palier 1`. |
| 2026-12-26 | Palier 1 — Prompt 1 (`go palier 1`, branche `v05/p1-core-routing-latency`) | Création `tuxthographe/core/` (`error_catalog`, `http_transport`, `key_pool`, `privacy`, `uia_rules`, `routing`) & `tuxthographe/engines/` (`base`, `gemini`, `claude`, `openai_compat`, `registry`), façades rétrocompatibles, `httpx[http2]` dans `requirements.txt`/`flake.nix`/`shell.nix`, pools multi-clés DPAPI, `PROFILES_SCHEMA_VERSION = 3` (`mail_pro`), prompts compactés, UIA `50033` chirurgical, télémétrie enrichie, 9 nouveaux tests Palier 1 | Note branche : Git interdit `v0.5/*` lorsque la branche `v0.5` existe → branche `v05/p1-core-routing-latency`. Deux bugs réels attrapés et corrigés par les tests : `openai_compatible` compté disponible sans clé ni URL locale, et coffres web (`vault.bitwarden.com`) absents des mots-clés liste noire. Tests Python **103/103 OK** + CLI `--version`/`--diagnose` OK. Questions `Q1.1` à `Q1.6` prêtes. |
| 2026-12-26 | Palier 1 — Prompt 2 (réponses rapides enregistrées) | Consignation `Q1.1` à `Q1.6` dans `ROADMAP_V05.md` | Choix clés : TTFT `4,0 s`, bascule inter-fournisseurs active par défaut, liste noire **vide par défaut** (à remplir par l'utilisateur), invitation à installer hors-ligne (15 Mo) sur `TUX-PRIV-BLOCK`, cooldowns `60 s`/`1 h`, liste UIA `50033` validée. Prêt pour `go affinage`. |
| 2026-12-26 | Palier 1 — Prompt 3 (`go` / affinage & clôture, intégré dans `v0.5`) | Passage `ttft_timeout_s = 4.0`, `DEFAULT_PRIVACY_BLACKLIST_* = []` (+ `SUGGESTED_PRIVACY_BLACKLIST_*` opt-in), champ `stored_key_counts` en entiers dans `--diagnose`, tests Palier 1 mis à jour, fusion `--ff-only` dans `v0.5` | Palier 1 marqué `[x] Validé & affiné` après **103/103 tests Python OK** + CLI `--version`/`--diagnose` OK (`ttft_timeout_s: 4.0`, `privacy_blacklist_count: 0`, `stored_key_counts` entiers, 0 secret). `main` reste intacte sur `v0.4.0`. Prêt pour `go palier 2`. |
| 2026-12-26 | Audit pro & durcissement Paliers 0 & 1 (branche `v0.5`) | Correctifs complets des 10 points d'audit : `is_activity_event` SSE / `thinking_delta` Claude / TTFT adaptatif `low`/`high`, fallback `429 RPM` mono-clé sans verrouiller la clé, zéro multiplication des retries `503`/`504`/`TTFT` sur multi-clés, bascule `TransportNetworkError`, propagation `attempts` & `TUX-*`, routage `run_sandbox_test` via `HybridRouter` (`isolate_engines`), `close()` du transport partagé, suppression fallback `httpx2`, remplacement strict index 0 dans `set_provider_api_key`, frontières de mots regex dans `privacy.py` (+ `bnpparibas`), parité Linux `uia_rules.py`, triggers CI `v05/*` + branches Paliers 2–9 alignées | Tous les angles morts critiques/moyens/mineurs trouvés lors de l'audit des Paliers 0 et 1 sont corrigés avec tests de non-régression dédiés avant de démarrer le Palier 2. |
| 2026-12-26 | Palier 2 — Prompt 1 (`go palier 2`, branche `v05/p2-natural-style-antislop`) | Création `tuxthographe/core/natural_style.py` & `tuxthographe/core/surgical_patch.py`, refonte `DEFAULT_REFORMULATE_PROMPT` + `CLASSIC_REFORMULATE_PROMPT` (migration douce `V05_P1_DEFAULT_REFORMULATE_PROMPT`), post-nettoyage typographique déterministe dans `llm_common.py`, support `natural_style_cleanup` dans les 3 moteurs (+ cache rapide Gemini), intégration Voie A Patch JSON + repli transparent dans `HybridRouter`, Voie B Empreinte Few-Shot (`global`/`per_profile`, max 5, sanitisation, télémétrie compteur seul), `STYLE_UI_COPY` zéro jargon, benchmark `tests/benchmark_natural_style.py` & 5 nouveaux tests dans `tests/test_v05.py` | Benchmark corpus français : clichés IA `28 → 0`, édition moyenne `44,2 % → 3,5 %`, *burstiness* `8/10 → 10/10`, score préservation `44,0 → 97,7/100`, Voie A **`100 %` succès / `100 %` sécurité repli / `0` corruption / `0` fuite JSON**, perf `1,163 ms/texte`. Suite complète **115/115 OK** + CLI `--version`/`--diagnose` OK. Questions `Q2.1` à `Q2.6` prêtes. |
| 2026-12-26 | Palier 2 — Prompt 2 (réponses rapides enregistrées) | Consignation `Q2.1` à `Q2.6` dans `ROADMAP_V05.md` | Décisions clés : ton `Mail / Pro` naturel & pro, bouton « Appliquer le nouveau prompt naturel » si prompt perso v0.4, Empreinte *par profil* par défaut (`per_profile`), indicateur Zone d'essai en Mode Avancé seul, Voie A activée par défaut dès 200 car., **conservation des apostrophes typographiques `’`**. Prêt pour `go affinage`. |
| 2026-12-26 | Palier 2 — Prompt 3 (`go` / affinage & clôture, intégré dans `v0.5`) | Conservation par défaut de `’` (`normalize_apostrophes=False`), `style_footprint_scope = "per_profile"` par défaut, `has_custom_reformulate_prompt()` / `apply_natural_reformulate_prompt()` + bouton « Appliquer le nouveau prompt naturel » dans `ui.py`, libellés `STYLE_UI_COPY` complétés (`Q2.2`, `Q2.4`), tests & benchmark mis à jour, fusion `--ff-only` dans `v0.5` | Palier 2 marqué `[x] Validé & affiné` après **115/115 tests Python OK** (19,3 s), benchmark **`97,3/100`** / clichés `28 → 0` / Voie A **`100 %`** (`0` corruption, `0` fuite JSON, `1,2 ms/texte`), et CLI `--version`/`--diagnose` OK (`style_footprint_scope: "per_profile"`, 0 secret). `main` reste intacte sur `v0.4.0`. Prêt pour `go palier 3`. |
| 2026-12-27 | Ajout idée Android v0.5 (demande utilisatrice) | Ajout du point `6.6` dans le Palier 6 + mise à jour de la décision n°9 et de la ligne clavier open source | Proposer au premier lancement Android le choix entre : (1) un clavier minimaliste qui ne peut pas écrire, (2) le remplacement total du clavier habituel (prévu pour être basé plus tard sur un clavier open source existant), ou (3) une version minimaliste comme sur les autres plateformes. L'implémentation du clavier complet est reportée à plus tard. |
| 2026-12-27 | Palier 3 — Prompt 1 (`go palier 3`, branche `v05/p3-local-ai-desktop`) | Création `hardware_probe.py`, `network_probe.py`, `model_downloader.py`, `local_runtime.py`, `grammalecte_engine.py`, `models_manifest.json` (hashes HF/Grammalecte/llama.cpp `b13725` réels), timeouts adaptatifs `openai_compat.py`, politique batterie & bypass `classic_no_ai` dans `routing.py`, câblage `LocalAIManager` dans `controller.py` + `telemetry.py`/`config.py`/`llm_common.py`/`flake.nix` + 6 nouveaux tests complets dans `tests/test_v05.py` | 3 bugs réels attrapés et corrigés par les tests live : enum Linux `NMMetered` (`1`/`3` = metered, `4` = `GUESS_NO`), suggestions imbriquées Grammalecte (`'Réunion'` avant `'réunion'`), et protection des abréviations courtes (`svp` → `sep`). Live probes OK sur le PC (`32 Go RAM`, `RTX 4060 7,8 Go` → `puissant`/`vulkan`, connexion limitée `win_com` détectée). **121/121 tests OK** (19,88 s) + Grammalecte réel **15/15** + `--version`/`--diagnose` OK. Questions `Q3.1` à `Q3.8` prêtes. |
| 2026-12-27 | Palier 3 — Prompt 2 (réponses rapides enregistrées) | Consignation `Q3.1` à `Q3.8` dans `ROADMAP_V05.md` | 7/8 réponses confirment les choix actuels ; **ajustement clé `Q3.2`** : déclencher le mode économie batterie **uniquement lorsque le mode économie de Windows/Linux est activé** (plus à 20 % fixe). Prêt pour `go affinage`. |
| 2026-12-27 | Palier 3 — Prompt 3 (`go` / affinage & clôture, intégré dans `v0.5`) | `battery_saver_os_only = True` par défaut (`config.py`, `routing.py`, `telemetry.py`, config portable), repli automatique Vulkan → CPU (`-ngl 0`) dans `LocalLlamaRuntime.ensure_started()`, tests enrichis (`--fail-vulkan`, `battery_saver_os_only` True/False), fusion `--ff-only` dans `v0.5` | Palier 3 marqué `[x] Validé & affiné` après **121/121 tests Python OK**, Grammalecte réel **15/15**, et CLI `--version`/`--diagnose` OK (`battery_saver_os_only: true`, `hardware`, `network`, `local_ai`, 0 secret). `main` reste intacte sur `v0.4.0`. Prêt pour `go palier 4`. |
| 2026-12-27 | Audit pro & durcissement Paliers 2 & 3 (branche `v0.5`) | Correctifs ciblés : `surgical_patch.py` (`<think>`, `<texte>`, CRLF), `natural_style.py` (`orig_noprot`, frontières `\r\n` incises, puces vides, `<texte ...>`), `config.py` (`_safe_int`, symétrie `CLASSIC→DEFAULT`), `http_transport.py` (`trust_env`), `local_runtime.py` (`shutil.copyfileobj`, symlinks/hardlinks TAR relatifs sûrs, `_start_lock`, `stderr` post-join, loopback `trust_env=False`, note repli CPU, `get_local_ai_status_snapshot`), `routing.py` (propagation `natural_style_cleanup`, garde `has_heavy_local` batterie), `network_probe.py` (`LC_ALL=C` + tokens FR `nmcli`), `hardware_probe.py` (`card\d+`, `shutil.which("powerprofilesctl")`), `model_downloader.py` (valid. `Content-Range`, troncature silencieuse, refus `target=="."`), `grammalecte_engine.py` (`importlib.util`, glob sous-dossier, purge `sys.modules` obsolète, protection dictionnaire multi-mots, bornes avant `sValue`), `telemetry.py`/`controller.py`/`feedback_ui.py`/`main.py`/`flake.nix` (`CREDITS.md`, pools secrets `--diagnose`, toast reformulation Grammalecte, `local_ai_manager`) + 2 tests de non-régression dans `tests/test_v05.py` | Passe d'audit complète Paliers 2 & 3 sans toucher `CREDITS.md` (édition locale utilisatrice). |
| 2026-12-27 | Palier 4 — Prompt 1 (`go palier 4`, branche `v05/p4-updater-crash-qr-help`) | Refonte `updater.py` (SemVer 2.0.0 strict, `GitHubUpdateChecker`, cache ETag 12 h, `304`, silencieux hors-ligne, `SHA256SUMS.txt` + garde 4G), création `bug_reporter.py` (schéma v2 `AlaarYo/Tuxthographe-reports`, cap `<= 128 Ko`, client Worker + secours `.md`/`.json`), `crash_guard.py` (hooks `sys`/`threading`/`Tk`, `BreadcrumbRecorder`, `last_crash.json` sanitisé `<USER_HOME>`), `qr_transfer.py` (AES-256-GCM + PBKDF2 300k + PIN 6 chiffres, `segno`, vecteur interop Kotlin 188 o, `LanSyncServer` éphémère 2 min usage unique), `ai_help.py` + `docs/AIDE_IA.md` (16 codes `TUX-*`), `docs/GUIDE_WORKER_REPORTS.md` + `installers/reports/deploy_worker.ps1` (UTF-8 BOM), câblage `main.py`/`controller.py`/`ui.py`/`config.py`/`telemetry.py`, `requirements.txt`/`flake.nix`/`shell.nix` (`cryptography`, `segno`, `docs`), 11 nouveaux tests dans `tests/test_v05.py` | **134/134 tests Python OK** (23,75 s) + CLI `main.py --version` (`0.5.0-dev`) & `--diagnose` JSON valide (0 secret). Déploiement live du Worker (`4.3`) prêt dès réponse `Q4.4`. `CREDITS.md` laissé intact. Questions `Q4.1` à `Q4.7` prêtes. |
| 2026-12-27 | Palier 4 — Prompt 2 (réponses rapides enregistrées) | Consignation `Q4.1` à `Q4.7` dans `ROADMAP_V05.md` + ajustements Paliers 5 & 6 | Décisions clés : rapports **100 % anonymes** (`Q4.1`), **Aide IA** = copie du prompt seul sur PC / bouton de partage vers toutes les apps IA installées sur Android (`Q4.2`), vérif MAJ **à chaque ouverture avec cache ETag léger** (`Q4.3`), guidage Cloudflare au Prompt 3 (`Q4.4`), option avancée bêtas (`Q4.5`), fusion QR (`Q4.6`), notification crash discrète sans blocage (`Q4.7`). Prêt pour `go affinage`. |
| 2026-12-27 | Palier 4 — Prompt 3 (`go affinage`, intégré dans `v0.5`) | Rapports **100 % anonymes** (retrait `reporter_contact` dans `bug_reporter.py`), **Aide IA PC** = copie presse-papier seule sans liens vers des sites d'IA (`ai_help.py`, retrait `ai_help_preferred_assistant` de `config.py`), vérif MAJ à chaque ouverture (`update_check_interval_hours = 0`, garde anti-rafale 300 s + `ETag` `304`), option avancée `include_prerelease_updates = False` (sélection de la plus haute pré-release SemVer), notification discrète non bloquante après crash dans `ui.py` (doublon `_poll_queue` corrigé), tests mis à jour & fusion `--ff-only` dans `v0.5` | Palier 4 marqué `[x] Validé & affiné` après **134/134 tests Python OK** (23,44 s) + CLI `--version`/`--diagnose` OK (`interval_h: 0`, `include_beta: false`, 0 secret). Guide Cloudflare fourni en 3 étapes pour déployer `4.3` dès que le compte est prêt. `CREDITS.md` laissé intact, `main` intacte sur `v0.4.0`. Prêt pour `go palier 5`. |
| 2026-12-27 | Demande utilisatrice (post-Palier 4) | Report du déploiement live Cloudflare Worker vers le **Palier 9 (`9.6`)** | Le client, le guide (`docs/GUIDE_WORKER_REPORTS.md`) et le script (`installers/reports/deploy_worker.ps1`, corrigé pour `git clone`) sont prêts ; le déploiement effectif sur Cloudflare + branchement de l'URL `/report` est déplacé en `9.6` pour être fait avant la publication v0.5.0 sans risque d'oubli. |
| 2026-12-27 | Palier 5 — Prompt 1 (`go palier 5`, branche `v05/p5-desktop-ui-wizard`) | Éclatement complet de `tuxthographe/ui.py` en package modulaire `tuxthographe/ui/` (`app.py`, `wizard.py`, `helpers.py`, `modals.py`, `views/` : 8 vues), Mode Simple (4 vues) / Mode Avancé (7 vues), badge moteur WCAG (couleur + symbole daltonisme) + `tray_icon.set_engine_label()`, auto-save immédiat, notification unique 1re fermeture tray (`tray_hint_shown`), flags `advanced_mode`/`wizard_completed` avec migration v0.4, 8 nouveaux tokens WCAG dans `theme.py`, 4 nouveaux tests Palier 5 dont smoke test GUI CustomTkinter réel dans `tests/test_v05.py` | **138/138 tests Python OK** (37,69 s) + CLI `main.py --version` (`0.5.0-dev`) & `--diagnose` JSON valide (0 secret). 3 petits détails d'intégration attrapés et corrigés pendant les tests (`return cls(` dupliqué dans `config.py`, `usage['free_bytes']`, signature `DebugReportsTab`). `CREDITS.md` laissé intact. Questions `Q5.1` à `Q5.6` prêtes. |
| 2026-12-27 | Palier 5 — Prompt 2 (réponses rapides enregistrées) | Consignation `Q5.1` à `Q5.6` dans `ROADMAP_V05.md` | 4/6 réponses confirment l'existant (`Q5.1`, `Q5.2`, `Q5.4`, `Q5.5`) ; **2 ajustements d'affinage** : afficher **Gemini et Claude côte à côte** dans le Tutoriel Étape 2 (`Q5.3`), et ranger le bouton **`Effacer`** de l'Historique **uniquement en Mode Avancé** (`Q5.6`). Prêt pour `go affinage`. |
| 2026-12-27 | Palier 5 — Prompt 3 (`go affinage`, intégré dans `v0.5`) | `wizard.py` (**Gemini + Claude côte à côte** à l'Étape 2 En ligne + lien replié OpenAI/Mistral/Groq + `apply_provider_defaults`), `engines_keys.py` (`apply_provider_defaults`), `history.py` (bouton `Effacer` réservé au Mode Avancé), assertions ajoutées au smoke test GUI dans `tests/test_v05.py`, fusion `--ff-only` dans `v0.5` | Palier 5 marqué `[x] Validé & affiné` après **138/138 tests Python OK** (29,44 s) + CLI `main.py --version` (`0.5.0-dev`) & `--diagnose` JSON valide (`SECRET_HITS=0`). `CREDITS.md` laissé intact, `main` intacte sur `v0.4.0`. Prêt pour `go palier 6`. |
