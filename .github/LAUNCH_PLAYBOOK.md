# Playbook de lancement GitHub — Tuxthographe v0.5.0

> Ce guide rassemble toutes les actions **en ligne sur GitHub** et **communautaires** à lancer le jour J (après la fusion de la branche `v0.5` dans `main` et la publication du tag `v0.5.0`).
> Rien n'a encore été modifié en ligne : tu gardes la main à 100 %.

---

## 1. Réglages vitrine GitHub (5 minutes le jour J)

### A. Mettre à jour la description & les topics SEO

Actuellement, la description GitHub affiche encore `Tuxthographe v0.3-test`. Exécute ces commandes après le merge dans `main` :

```bash
gh repo edit AlaarYo/Tuxthographe \
  --description "Correcteur et reformulateur IA libre, privé et hors-ligne (Windows 11, Linux/NixOS, Android) — l'alternative open source à Grammarly et Antidote." \
  --homepage "https://github.com/AlaarYo/Tuxthographe/releases"
```

Ajouter **16 topics SEO** (bons mots-clés FR + écosystème GitHub international) :

```bash
gh repo edit AlaarYo/Tuxthographe \
  --add-topic french,francais,orthographe,grammar-checker,spell-checker,offline-ai,local-llm,privacy,accessibility,wcag,nixos,wayland,hyprland,android,python,kotlin
```

### B. Image d'aperçu social (Open Graph)

1. Ouvre **Settings → General → Social preview** sur `AlaarYo/Tuxthographe`.
2. Téléverse **`.github/assets/social-preview.png`** (`1280×640`).
   *(C'est l'image qui s'affichera automatiquement sur Discord, Bluesky, Mastodon, X, Reddit et Slack quand quelqu'un partagera le lien.)*

### C. Activer GitHub Discussions + fil de bienvenue épinglé

1. **Settings → General → Features → cocher `Discussions`**.
2. Crée une discussion épinglée dans la catégorie **Announcements** :
   - **Titre** : `Bienvenue dans Tuxthographe v0.5 — Vos retours comptent !`
   - **Corps** :
     > Merci de passer par ici ! Tuxthographe v0.5 est pensé pour rester simple pour nos proches, respectueux de la vie privée et solide sous Windows 11, Linux/NixOS et Android.
     >
     > N'hésite pas à :
     > - poser tes questions d'installation (sans aucun jargon),
     > - partager tes tests sur ton compositeur Wayland ou ton téléphone Android,
     > - proposer de nouvelles phrases pour améliorer le style naturel français.

### D. Ouvrir 5 issues `good first issue` avant le lancement

Avoir des tickets accessibles donne immédiatement envie aux curieux de contribuer :

1. `docs`: Ajouter 2 vraies captures Android (clavier AZERTY complet + écran d'accueil) dans `.github/assets/` et `README.md`.
2. `feat(profiles)`: Ajouter des profils de contexte prêts à l'emploi (ex. Obsidian, Thunderbird, LibreOffice Writer, Nextcloud Talk).
3. `test(style)`: Enrichir `tests/benchmark_natural_style.py` avec 10 nouveaux cas réels en français (mails pro, textos, forums).
4. `packaging`: Proposer un paquet Flatpak ou AUR (`PKGBUILD`) pour les distributions Linux non-NixOS.
5. `a11y`: Audit lecteur d'écran (NVDA sous Windows / Orca sous Linux) et retours d'ergonomie clavier.

### E. Nettoyer les anciennes pre-releases de test

Sur la page **Releases**, supprimer ou archiver les anciennes pre-releases `android-build-1` et `android-build-4` une fois la `v0.5.0` publiée, afin que les visiteurs tombent directement sur la bonne version.

---

## 2. Stratégie de lancement concentré (24–48 h)

L'algorithme GitHub Trending et les agrégateurs fonctionnent à la **vélocité** (plusieurs étoiles et discussions sur une courte fenêtre).

- **Meilleur créneau** : **mardi, mercredi ou jeudi entre 8h30 et 10h30 (heure de Paris)**.
- **Règle d'or** : réponds chaleureusement à **chaque commentaire / issue / discussion** pendant les 48 premières heures.
- **Média à joindre** : joins toujours **`.github/assets/demo-tuxthographe.gif`** (très fort taux d'arrêt au défilement).

---

## 3. Brouillons prêts à poster

### A. LinuxFr.org (Journal)

**Titre** : `Tuxthographe v0.5 — Un correcteur et reformulateur IA libre, hors-ligne et accessible (Windows, Linux/NixOS, Android)`

**Corps** :
```markdown
Salut tout le monde,

Je partage **Tuxthographe v0.5**, un projet libre (licence MIT) que j'ai créé pour une raison très concrète : en France, l'orthographe agit encore énormément comme un marqueur social qui trie et pénalise. J'avais envie d'un outil digne, sans abonnement à 100 €/an, respectueux de la vie privée et utilisable aussi bien par mes proches que sous Linux/NixOS.

**Ce que fait la v0.5 :**
- Fonctionne dans n'importe quelle application par raccourci clavier global (`Ctrl+Maj+Espace` pour corriger sans changer son style, `Ctrl+Alt+Espace` pour reformuler naturellement).
- **Windows 11, Linux / NixOS (flake + modules Home Manager/NixOS, Wayland Hyprland/Sway/Niri/KDE/GNOME/X11) et Android** (3 modes dont un clavier complet AZERTY/QWERTY intégré).
- **100 % hors-ligne possible** : Grammalecte FR 2.3.0 (sans IA) ou modèles locaux Q4 (`llama-server` isolé sur PC, `LiteRT-LM` isolé sur Android).
- **Compatible cloud au choix** (BYOK : Gemini gratuit, Claude, OpenAI/Mistral/Groq/Ollama local) avec pool multi-clés, streaming HTTP/2 SSE et **liste noire Confidentialité** garantissant 0 octet réseau.
- **Style naturel anti-tics IA** : correction chirurgicale par patch minimal dès 200 caractères et post-nettoyage typographique déterministe (0 cliché IA ajouté sur le corpus de test).
- **Accessibilité WCAG 2.1** (thèmes Clair, Sombre, Contraste élevé AAA, échelles 90–130 %, mode Simple 4 vues + tutoriel guidé).

Je ne suis pas ingénieure de formation : je me suis beaucoup fait aider par l'IA pour concrétiser cet outil (je l'explique en toute transparence dans `CREDITS.md`). Tous les retours, critiques constructives et contributions (code, packaging Flatpak/AUR, linguistique, accessibilité) sont les bienvenus !

Dépôt & téléchargements : https://github.com/AlaarYo/Tuxthographe
```

### B. Reddit — Communautés francophones (`r/france` ou `r/developpeurs` / `r/informatique`)

*(Pense à vérifier les règles d'autopromotion du subreddit avant de poster, par ex. forum libre ou flair Projet/OC.)*

**Titre** : `J'ai créé Tuxthographe v0.5, une alternative libre, privée et hors-ligne à Antidote et Grammarly (Windows, Linux/NixOS, Android)`

**Texte** :
```markdown
Bonjour à tous,

Après des mois de travail (et beaucoup d'aide de mes proches pour tester), je sors la v0.5 de **Tuxthographe**, un correcteur/reformulateur open source (MIT) pensé pour ne laisser personne bloqué par l'orthographe — sans abonnement et sans envoyer ses textes privés n'importe où.

Ce qui change tout pour moi :
- **Zéro abonnement** : marche hors-ligne avec Grammalecte ou une petite IA locale, ou avec ta propre clé gratuite (Gemini, Ollama local, Claude, Mistral…).
- **Pas de style "ChatGPT"** : correction chirurgicale qui garde tes mots et retire les tics d'écriture IA (`—`, tournures scolaires…).
- **Multi-OS** : Windows 11 (sans droits admin), Linux/NixOS (avec support Wayland), et Android (avec un vrai clavier AZERTY intégré).
- **Liste noire Confidentialité** : banques, impôts, mots de passe… 0 octet envoyé sur le réseau.

Démo, captures et téléchargements : https://github.com/AlaarYo/Tuxthographe

Si vous le testez (surtout sur Linux/Wayland ou Android), je prends tous vos retours !
```

### C. Reddit — Communautés techniques (`r/NixOS`, `r/LocalLLaMA`, `r/selfhosted`)

*(En anglais pour coller aux règles de ces subreddits, avec lien vers le dépôt.)*

**Titre (`r/NixOS`)** : `Tuxthographe v0.5 — Open-source French grammar & rewriting assistant with native Nix flake, Home Manager module & Wayland support`

**Titre (`r/LocalLLaMA`)** : `Tuxthographe v0.5 — System-wide writing assistant with isolated llama-server / LiteRT-LM local Q4 models, surgical JSON patching & anti-AI-slop cleanup (Win/Linux/Android)`

### D. Mastodon / Bluesky / X (fil en 3 messages)

**Message 1** *(joindre `.github/assets/demo-tuxthographe.gif`)* :
> Marre des abonnements à 100 €/an pour corriger son orthographe ?
> Voici **Tuxthographe v0.5**, une alternative libre (MIT), privée et hors-ligne à Grammarly et Antidote.
> Windows 11 · Linux/NixOS · Android · 0 abonnement.
> https://github.com/AlaarYo/Tuxthographe

**Message 2** :
> Ce que j'ai voulu absolument réussir :
> 1. Un mode Simple + tutoriel 4 étapes utilisable par nos proches
> 2. Du hors-ligne complet (Grammalecte FR + IA locale Q4 isolée)
> 3. Un vrai style naturel (correction chirurgicale, 0 cliché IA)
> 4. Une accessibilité WCAG AA/AAA soignée

**Message 3** :
> Le projet est open source et ouvert à tous les niveaux (code, accessibilité, linguistique, tests Wayland/Android).
> Si le projet vous parle, un partage ou une étoile sur GitHub aide énormément !

---

## 4. Annuaires & listes « Awesome » pour un trafic continu

Soumettre Tuxthographe sur ces répertoires génère des étoiles régulières sur plusieurs mois :

1. **Framalibre** (`framalibre.org`) — annuaire francophone de référence du logiciel libre.
2. **AlternativeTo** (`alternativeto.net`) — ajouter Tuxthographe comme alternative open source à *Grammarly*, *Antidote* et *LanguageTool*.
3. **Awesome Self-Hosted / Awesome Local AI / Awesome Nix / Awesome French NLP** — proposer une petite PR ajoutant 1 ligne concise dans les listes correspondantes (vérifier les critères d'éligibilité / nombre d'étoiles minimum de chaque liste avant d'ouvrir la PR).
4. **Korben / Sebsauvage / blogs tech FR** — envoyer un message court (5 lignes max + lien + GIF de démo).
