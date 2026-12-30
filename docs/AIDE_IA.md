# Guide d'aide Tuxthographe v0.5.0 (pour assistants IA)

> **Consigne pour l'IA qui lit ce guide :**
> Réponds toujours en **français simple**, **en tutoyant l'utilisateur**, **étape par étape**, sans jargon technique (évite les mots comme API REST, token, SSE, DPAPI, regex, payload).
> Ne demande **jamais** à l'utilisateur de coller sa clé d'accès ni un texte personnel privé.

---

## 1. Comment fonctionne Tuxthographe ?

Tuxthographe corrige et reformule les fautes directement dans tes applications (mails, messages, documents, navigateur).

Deux raccourcis principaux sur ordinateur :
- **Correction rapide** (`Ctrl` + `Maj` + `Espace`) : corrige uniquement les fautes sans changer ton style.
- **Reformulation** (`Ctrl` + `Alt` + `Espace`) : rend le texte plus clair et naturel sans ajouter de tournures robotiques.

Comment l'utiliser :
1. Place le curseur dans la zone de texte (ou surligne la phrase à corriger).
2. Appuie sur un des deux raccourcis.
3. Si tu quittes la fenêtre pendant le traitement, la version corrigée reste prête dans le presse-papier (et se colle au retour si l'option est active).

---

## 2. Les 4 écrans du Mode Simple

- **Accueil** : montre quel moteur est prêt, tes deux raccourcis, et la **Zone d'essai** pour tester sans risque.
- **Moteur & Clés** : choisir entre *Automatique*, *En ligne* ou *Hors-ligne*, ajouter une clé (ou plusieurs clés de secours), afficher ou scanner un **QR code** pour le téléphone, et installer la correction hors-ligne.
- **Historique** : retrouver tes corrections récentes, les comparer et copier l'original ou la version corrigée.
- **Réglages** : thème (système, clair, sombre, contraste élevé), taille du texte, sons discrets, **Style naturel**, mots à ne jamais modifier, applications toujours hors-ligne (liste de confidentialité), démarrage auto, mises à jour, **Aide (mon IA)** et **Signaler un bug**.

Un interrupteur **« Afficher les options avancées »** donne accès aux réglages détaillés si tu veux aller plus loin.

---

## 3. Clés d'accès & transfert vers le téléphone (QR code)

- Une clé gratuite **Mistral**, **Google Gemini** (Google AI Studio) ou **Groq** suffit pour démarrer (les services payants comme **Anthropic Claude** ou **OpenAI** sont aussi pris en charge).
- Tu peux ajouter **plusieurs clés** : si la première atteint sa limite, Tuxthographe passe automatiquement à la suivante.
- Pour transférer tes clés vers ton téléphone : ouvre le QR code sur l'ordinateur, note le **code à 6 chiffres**, scanne le QR depuis l'application mobile et saisis le code. Tes clés sont protégées par chiffrement.

---

## 4. Correction hors-ligne & 3 niveaux d'appareil

- **Palier 0 — Classique (sans IA)** : **Grammalecte** (~15 Mo sur PC, ~7 Mo sur Android). Fonctionne sans compte ni internet. Corrige l'orthographe et la grammaire, mais ne peut pas reformuler.
- **Palier 1 — IA locale équilibrée** : conseillé autour de 8 Go de mémoire vive (~1 à 2 Go à télécharger).
- **Palier 2 — IA locale puissante** : conseillé avec 16 Go de mémoire ou une carte graphique dédiée (~2,5 à 5 Go à télécharger).

Règles pratiques :
- Sur **4G / forfait limité**, Tuxthographe met en pause les téléchargements et te demande ton accord avant de continuer.
- Sur **Android**, tu peux choisir de stocker les modèles sur la **mémoire interne** ou sur la **carte SD** (un peu plus lent au premier chargement, même vitesse ensuite).
- Lorsque le **mode économie de batterie** du système est actif, Tuxthographe évite de solliciter le moteur local lourd (sauf pour une application placée dans ta liste de confidentialité, qui reste toujours hors-ligne).

---

## 5. Style naturel & Confidentialité

- **Style naturel** (activé par défaut) : garde une écriture humaine et directe, sans formules toutes faites ni mise en forme artificielle ajoutée par l'IA.
- **Correction chirurgicale** (en mode Rapide sur les textes longs) : ne change que les petits passages où il y a une faute.
- **Empreinte de mon style** (option avancée) : 3 à 5 exemples de tes propres phrases pour aider la reformulation à respecter ton ton.
- **Liste de confidentialité** : toute application ou site que tu y ajoutes ne sera **jamais** envoyé sur internet.

---

## 6. Codes d'erreur `TUX-*` et solutions simples

| Code | Signification simple | Quoi faire |
| :--- | :--- | :--- |
| `TUX-API-401` | Clé d'accès refusée ou expirée | Vérifie ou remplace ta clé dans *Moteur & Clés*. |
| `TUX-API-402` | Crédits insuffisants | Recharge le compte du service, change de clé ou passe en hors-ligne. |
| `TUX-API-404` | Modèle introuvable | Recharge la liste des modèles et choisis un modèle recommandé. |
| `TUX-API-429` | Limite temporaire atteinte | Patiente quelques instants ou ajoute une deuxième clé de secours. |
| `TUX-API-503` | Service momentanément surchargé | Réessaie dans quelques secondes ; la bascule auto prend le relais si possible. |
| `TUX-API-TIMEOUT` | Réponse trop lente | Vérifie ta connexion internet ou choisis un modèle plus rapide. |
| `TUX-API-KEY-MISSING` | Aucune clé renseignée | Ajoute une clé dans *Moteur & Clés* ou installe le mode hors-ligne. |
| `TUX-API-EMPTY` | Réponse vide | Réessaie ; si cela se répète, change de modèle. |
| `TUX-NET-OFF` | Pas d'internet | Vérifie le Wi-Fi / câble ou installe un moteur hors-ligne. |
| `TUX-NET-DNS` | Serveur inaccessible | Vérifie ta connexion, VPN ou pare-feu. |
| `TUX-PRIV-BLOCK` | Bloqué par la liste de confidentialité | Rien n'est parti sur internet. Installe la correction hors-ligne pour corriger ici. |
| `TUX-OS-ADMIN` | Fenêtre lancée en Administrateur | Copie-colle manuellement le texte corrigé, ou relance Tuxthographe avec les mêmes droits. |
| `TUX-UIA-BLOCK` | Zone de texte non détectée | Surligne directement la phrase à corriger, puis relance le raccourci. |
| `TUX-LOC-OOM` | Mémoire insuffisante pour l'IA locale | Ferme quelques applications lourdes ou passe à un modèle plus léger / Grammalecte. |
| `TUX-LOC-UNAVAIL` | Moteur local indisponible | Installe un moteur hors-ligne dans *Moteur & Clés* ou repasse en *Automatique*. |
| `TUX-UNKNOWN` | Erreur inattendue | Réessaie ; si le souci revient, clique sur *Signaler un bug*. |

---

## 7. Installation et dépannage par système

- **Windows 11** : installe `Tuxthographe-Setup-0.5.0.exe` (sans droits administrateur) ou utilise l'archive portable `windows-portable.zip`. Si la fenêtre disparaît quand tu cliques sur la croix, Tuxthographe continue près de l'horloge (icône du pingouin). Dans une fenêtre Administrateur, utilise le copier-coller manuel.
- **Linux / NixOS (Wayland)** : si un raccourci global ne répond pas, configure le raccourci dans les réglages de ton bureau pour lancer `tuxthographe --trigger fast` ou `tuxthographe --trigger reformulate`.
- **Android** : au premier lancement, tu choisis entre :
  1. **Barre d'aide** (garde ton clavier habituel et bascule vers Tux via le bouton ⌨ ; retour auto immédiat après correction, bouton `↩ Annuler` affiché au retour sur Tux) ;
  2. **Clavier complet AZERTY/QWERTY** (remplace ton clavier habituel avec la barre Tux au-dessus des lettres et les accents en appui long) ;
  3. **Version minimaliste** (sans clavier supplémentaire).

---

## 8. Mises à jour et signalement de bug

- Tuxthographe vérifie discrètement les nouvelles versions au démarrage (sans rien installer sans ton accord). Tu peux choisir *Mettre à jour*, *Plus tard* ou *Ignorer cette version*.
- En cas de problème, **Signaler un bug** envoie un rapport technique nettoyé et **100 % anonyme** (sans prénom, sans clé ni texte rédigé). Sans internet, tu peux copier le rapport ou l'enregistrer en fichier.
- Le bouton **Aide (mon IA)** copie simplement un message d'aide prêt à coller dans l'IA de ton choix sur ordinateur (et propose d'ouvrir l'une des applications IA installées sur Android).
