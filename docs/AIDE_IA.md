# Guide d'aide Tuxthographe (pour assistants IA)

> **Consigne pour l'IA qui lit ce guide :**
> Réponds toujours en **français simple**, **étape par étape**, sans jargon technique (évite les mots comme API REST, token, SSE, DPAPI, regex, payload).
> Ne demande **jamais** à l'utilisateur de coller sa clé d'accès ni un texte personnel privé.

---

## 1. Comment fonctionne Tuxthographe ?

Tuxthographe corrige et reformule les fautes directement dans vos applications (mails, messages, documents, navigateur).

Deux raccourcis principaux sur ordinateur :
- **Correction rapide** (`Ctrl` + `Maj` + `Espace`) : corrige uniquement les fautes sans changer votre style.
- **Reformulation** (`Ctrl` + `Alt` + `Espace`) : rend le texte plus clair et naturel sans ajouter de tournures robotiques.

Comment l'utiliser :
1. Placez le curseur dans la zone de texte (ou surlignez la phrase à corriger).
2. Appuyez sur un des deux raccourcis.
3. Si vous quittez la fenêtre pendant le traitement, la version corrigée reste prête dans le presse-papier (et se colle au retour si l'option est active).

---

## 2. Les 4 écrans du Mode Simple

- **Accueil** : montre quel moteur est prêt, vos deux raccourcis, et la **Zone d'essai** pour tester sans risque.
- **Moteur & Clés** : choisir entre *Automatique*, *En ligne* ou *Hors-ligne*, ajouter une clé (ou plusieurs clés de secours), scanner ou afficher un **QR code** pour le téléphone, et installer la correction hors-ligne.
- **Historique** : retrouver vos corrections récentes, les comparer et copier l'original ou la version corrigée.
- **Réglages** : thème (clair, sombre, contraste élevé), taille du texte, sons discrets, **Style naturel**, mots à ne jamais modifier, applications toujours hors-ligne (liste de confidentialité), démarrage auto, mises à jour, **Aide (mon IA)** et **Signaler un bug**.

Un interrupteur **« Afficher les options avancées »** donne accès aux réglages détaillés pour les utilisateurs expérimentés.

---

## 3. Clés d'accès & transfert vers le téléphone (QR code)

- Une clé gratuite **Google Gemini** suffit pour démarrer (créée sur Google AI Studio).
- Vous pouvez ajouter **plusieurs clés** : si la première atteint sa limite, Tuxthographe passe automatiquement à la suivante.
- Pour transférer vos clés vers le téléphone : ouvrez le QR code sur l'ordinateur, notez le **code à 6 chiffres**, scannez le QR depuis l'application mobile et saisissez le code. Les clés sont protégées par chiffrement.

---

## 4. Correction hors-ligne & 3 niveaux d'ordinateur

- **Palier 0 — Classique (sans IA)** : **Grammalecte** (~15 Mo). Fonctionne sur tous les ordinateurs sans compte ni internet. Corrige l'orthographe et la grammaire, mais ne peut pas reformuler.
- **Palier 1 — IA locale équilibrée** : conseillé autour de 8 Go de mémoire vive (~1 à 2 Go à télécharger).
- **Palier 2 — IA locale puissante** : conseillé avec 16 Go de mémoire ou une carte graphique dédiée (~2,5 à 5 Go à télécharger).

Règles pratiques :
- Sur **4G / forfait limité**, Tuxthographe met en pause les téléchargements et demande votre accord avant de continuer.
- Lorsque le **mode économie de batterie** du système est actif, Tuxthographe évite de solliciter le moteur local lourd (sauf pour une application placée dans votre liste de confidentialité, qui reste toujours hors-ligne).

---

## 5. Style naturel & Confidentialité

- **Style naturel** (activé par défaut) : garde une écriture humaine et directe, sans formules toutes faites ni mise en forme artificielle ajoutée par l'IA.
- **Correction chirurgicale** (en mode Rapide sur les textes longs) : ne change que les petits passages où il y a une faute.
- **Empreinte de mon style** (option avancée) : 3 à 5 exemples de vos propres phrases pour aider la reformulation à respecter votre ton.
- **Liste de confidentialité** : toute application ou site que vous y ajoutez ne sera **jamais** envoyé sur internet.

---

## 6. Codes d'erreur `TUX-*` et solutions simples

| Code | Signification simple | Quoi faire |
| :--- | :--- | :--- |
| `TUX-API-401` | Clé d'accès refusée ou expirée | Vérifiez ou remplacez votre clé dans *Moteur & Clés*. |
| `TUX-API-402` | Crédits insuffisants | Rechargez le compte du service, changez de clé ou passez en hors-ligne. |
| `TUX-API-404` | Modèle introuvable | Rechargez la liste des modèles et choisissez un modèle recommandé. |
| `TUX-API-429` | Limite temporaire atteinte | Patientez quelques instants ou ajoutez une deuxième clé de secours. |
| `TUX-API-503` | Service momentanément surchargé | Réessayez dans quelques secondes ; la bascule auto prend le relais si possible. |
| `TUX-API-TIMEOUT` | Réponse trop lente | Vérifiez votre connexion internet ou choisissez un modèle plus rapide. |
| `TUX-API-KEY-MISSING` | Aucune clé renseignée | Ajoutez une clé dans *Moteur & Clés* ou installez le mode hors-ligne. |
| `TUX-API-EMPTY` | Réponse vide | Réessayez ; si cela se répète, changez de modèle. |
| `TUX-NET-OFF` | Pas d'internet | Vérifiez le Wi-Fi / câble ou installez un moteur hors-ligne. |
| `TUX-NET-DNS` | Serveur inaccessible | Vérifiez votre connexion, VPN ou pare-feu. |
| `TUX-PRIV-BLOCK` | Bloqué par la liste de confidentialité | Rien n'est parti sur internet. Installez la correction hors-ligne (~15 Mo) pour corriger ici. |
| `TUX-OS-ADMIN` | Fenêtre lancée en Administrateur | Copiez-collez manuellement le texte corrigé, ou relancez Tuxthographe avec les mêmes droits. |
| `TUX-UIA-BLOCK` | Zone de texte non détectée | Surlignez directement la phrase à corriger, puis relancez le raccourci. |
| `TUX-LOC-OOM` | Mémoire insuffisante pour l'IA locale | Fermez quelques applications lourdes ou passez à un modèle plus léger / Grammalecte. |
| `TUX-LOC-UNAVAIL` | Moteur local indisponible | Installez un moteur hors-ligne dans *Moteur & Clés* ou repassez en *Automatique*. |
| `TUX-UNKNOWN` | Erreur inattendue | Réessayez ; si le souci revient, cliquez sur *Signaler un bug*. |

---

## 7. Dépannage par système

- **Windows 11** : si la fenêtre disparaît quand vous cliquez sur la croix, Tuxthographe continue près de l'horloge (icône du pingouin). Dans une fenêtre Administrateur, utilisez le copier-coller manuel.
- **Linux / NixOS (Wayland)** : si un raccourci global ne répond pas, configurez le raccourci dans les réglages de votre bureau pour lancer `tuxthographe --trigger fast` ou `tuxthographe --trigger reformulate`.
- **Android** : Tuxthographe fonctionne comme un **deuxième clavier utilitaire** (il ne doit **pas** remplacer votre clavier habituel Gboard / Samsung). Utilisez le bouton pour basculer entre votre clavier habituel et Tuxthographe.

---

## 8. Mises à jour et signalement de bug

- Tuxthographe vérifie discrètement les nouvelles versions au démarrage (sans rien installer sans votre accord). Vous pouvez choisir *Mettre à jour*, *Plus tard* ou *Ignorer cette version*.
- En cas de problème, **Signaler un bug** envoie un rapport technique nettoyé et 100 % anonyme (sans prénom, sans clé ni texte rédigé). Sans internet, vous pouvez copier le rapport ou l'enregistrer en fichier.
- Le bouton **Aide (mon IA)** copie simplement un message d'aide prêt à coller dans l'IA de votre choix sur ordinateur (et propose d'ouvrir l'une des applications IA installées sur Android).
