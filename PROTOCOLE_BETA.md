# Protocole de Bêta-Test — Compagnon Moto PWA (Les Apprentis Voyageurs)

Fiche courte en **10 scénarios** à suivre sur **Android** et **iPhone** avant ouverture large.
En cas d'anomalie sur n'importe quelle étape : ouvrir **`Démo / PWA` → `📋 Copier le rapport de bug`** et coller le texte dans WhatsApp / SMS.

---

## Préparation (1 minute)
- Ouvrir l'URL GitHub Pages en ligne (Wi-Fi ou 4G/5G).
- Se connecter (écran pré-rempli) puis vérifier dans **`Démo / PWA`** que la version affichée est bien la dernière (ex. **`v20`**).

---

## Les 10 scénarios de test

| # | Scénario | Ce qu'il faut vérifier | Android | iPhone |
|---:|---|---|:---:|:---:|
| **1** | **Installation sur l'écran d'accueil** | Android : *Menu ⋮ → Installer l'application*. iPhone : *Partager → Sur l'écran d'accueil*. Vérifier la présence de l'icône Greg, l'ouverture sans barre d'adresse et qu'aucun bord (haut/bas) ne dépasse de l'écran. | ☐ | ☐ |
| **2** | **Choix de journée & verrouillage** | Ouvrir **La RGA** → choisir une date pour **J1** → ouvrir **J1**. Vérifier que la date est affichée dans la pilule en haut, que le jour reste figé (impossible de changer de jour par erreur) et que `←` ramène bien au choix de journée. | ☐ | ☐ |
| **3** | **Mode avion complet (hors-ligne)** | Passer le téléphone en **mode avion**, fermer totalement l'appli, puis la rouvrir depuis l'icône. Ouvrir tour à tour **Vercors**, **RGA** et **Cévennes** : tous les textes, traces et pictos s'affichent sans attente (le fond de carte gris en mode avion est normal). | ☐ | ☐ |
| **4** | **Carte : zoom & `Tout le trip`** | Zoomer manuellement sur un col de **J1**, ouvrir la fiche **Repas**, puis cliquer **Carte ✕** (ou glisser la poignée vers le bas) : **le niveau de zoom doit être conservé**. Passer ensuite sur **`Tout le trip`** : chaque jour apparaît dans sa couleur avec la légende, puis revenir sur **`Jour J1`**. | ☐ | ☐ |
| **5** | **Export vers DMD2 (GPX + POI)** | Cliquer sur le bouton ocre animé **`Envoyer J1 → DMD2 ↗`** (en ligne puis en mode avion). **Android** : ouvrir dans DMD2 et vérifier la présence de la trace complète + les POI **sans doublon**. **iPhone** : vérifier que le fichier `.gpx` se télécharge proprement dans Fichiers / Partage. | ☐ | ☐ |
| **6** | **Onglet `Étapes` : vague & notes** | Ouvrir **Étapes**, vérifier la lisibilité de la vague émeraude (notamment en extérieur / fort rétroéclairage), taper **`Je suis ici`** sur une autre étape (le repère se décale + bouton `Réinitialiser`), déplier une **Note de voyage** et attendre **1 minute** : la note doit rester ouverte. | ☐ | ☐ |
| **7** | **Saisie du budget** | Dans **Étapes** (en bas), saisir un montant dans **Hébergement**, puis passer directement dans **Repas / Café** : le clavier ne se ferme pas, la saisie ne disparaît pas, et les totaux se mettent à jour en direct. Tester **Solo / Duo**, puis fermer et rouvrir l'appli : les montants sont conservés. | ☐ | ☐ |
| **8** | **Onglet `Carburant`** | Changer l'autonomie (200 / 250 / 300 / 350 km), vérifier la barre de marge et les alertes rouges éventuelles (ex. RGA), puis appuyer sur **`J'ai fait le plein ici`** et annuler. | ☐ | ☐ |
| **9** | **Signalement & Modération Greg** | Vérifier que le bouton **`Signaler`** est présent dans **`Repas`**, **`Nuit`** et **`Carburant`**, et **absent** dans **`Étapes`**. Envoyer un signalement test, ouvrir **`⚙ → Démo / PWA → Modération Greg`**, approuver : la note apparaît sur la fiche du lieu. | ☐ | ☐ |
| **10** | **Mode Nuit, réglages `⚙` & Rapport de bug** | Avec une fiche ouverte, toucher **`⚙`** en haut à droite : le menu doit s'afficher **au-dessus** de la fiche. Activer le **Mode Nuit `☾`** (vérifier lisibilité sur carte + onglets + dock), puis ouvrir **`Démo / PWA` → `📋 Copier le rapport de bug`** et vérifier qu'il se colle proprement dans WhatsApp/SMS (avec **`0 err.`**). | ☐ | ☐ |

---

## Modèle rapide de retour bêta
- **Téléphone + OS** : *(ex. Samsung S24 / Android 15 ou iPhone 15 / iOS 18)*
- **Version appli (`Démo / PWA`)** : *(ex. v20)*
- **Scénarios KO (numéros)** :
- **Remarques terrain (lisibilité soleil, confort, bugs)** :
- **Rapport de bug collé** : *(si erreur > 0 ou comportement anormal)*
