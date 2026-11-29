# Maintenance & Suivi — Compagnon Moto PWA (Les Apprentis Voyageurs)

Document de référence pour générer les fichiers `.json` des 28 guides, recompiler le CSS statique si besoin, déployer les mises à jour (GitHub Pages puis WordPress/WooCommerce) et suivre l'avancement.

---

## 1. Vue d'ensemble des fichiers du projet

L'application est **100 % autonome hors-ligne** (zéro dépendance JS externe : Tailwind est compilé en CSS fixe et Leaflet est hébergé en local).

| Fichier / Dossier | Rôle | À publier en ligne ? |
|---|---|---|
| `index.html` | Application PWA (Maquette 2 plein écran + moteur JSON + export DMD2) | **Oui** |
| `app.css` | Feuille de style Tailwind CSS v3.4.17 compilée et minifiée (~19 Ko) | **Oui** |
| `manifest.json` | Configuration d'installation PWA (Android & iPhone) | **Oui** |
| `sw.js` | Service Worker hors-ligne (`cacheFirst` / `staleWhileRevalidate` / `networkFirst 1,5 s`) | **Oui** |
| `icons/` | Icônes PNG iPhone (`icon-180.png`), Android (`icon-192.png`, `icon-512.png`, `icon-maskable-512.png`) et logo léger in-app (`logo-app.webp`, ~20 Ko) | **Oui** |
| `vendor/leaflet/` | Bibliothèque de carte Leaflet 1.9.4 hébergée en local (`leaflet.min.js`, `leaflet.min.css`) | **Oui** |
| `vendor/offline-map.json` | Fond de carte vectoriel hors-ligne (~228 Ko : France, départements, Europe, Maroc, fleuves, villes) | **Oui** |
| `guides/<id>/guide.json` | Données complètes d'un guide (roadbook + traces GPX encodées pleine résolution + POI) | **Oui** *(GitHub Pages pour bêta, puis dossier privé WordPress)* |
| `logo-greg.webp` | Logo source haute définition (1000×1000) | **Optionnel** *(conservé comme source)* |
| `build_guide.py` | Script convertisseur `.xlsm`/`.xlsx` + `.gpx` → `guide.json` (zéro dépendance) | **Non** *(PC local uniquement)* |
| `MAINTENANCE.md` | Ce guide de maintenance et de suivi | **Non** *(PC local uniquement)* |
| `PROTOCOLE_BETA.md` | Fiche protocole de bêta-test (10 scénarios Android & iPhone) | **Non** *(PC local uniquement)* |
| Dossiers sources (`.xlsm`, `.pdf`, `.gpx`) | Fichiers originaux des guides (ZIP clients) | **Non** *(PC local uniquement)* |

---

## 2. Prérequis sur un PC Windows **sans Python**

Le script `build_guide.py` tourne uniquement sur ton ordinateur (Windows, Mac ou Linux). Il n'utilise **aucune bibliothèque externe** (`pip install` inutile) : seul Python 3 suffit.

### Étape A — Vérifier si Python est déjà présent
1. Ouvre le dossier du projet dans l'Explorateur Windows.
2. Clique dans la barre d'adresse en haut, tape `powershell` puis appuie sur **Entrée**.
3. Tape :
   ```powershell
   python --version
   ```
   *(Si ça ne répond pas, essaie aussi `py --version`.)*
4. Si un numéro s'affiche (ex. `Python 3.12.x` ou `3.14.x`), passe directement à la **Section 3**.

### Étape B — Installer Python sur un PC vierge (2 minutes, 1 seule fois)
Choisis **une** des deux méthodes ci-dessous :

- **Méthode 1 (installateur officiel)** :
  1. Va sur https://www.python.org/downloads/ et clique sur **Download Python 3.x**.
  2. Lance le fichier téléchargé.
  3. **TRÈS IMPORTANT** : coche la case en bas **`Add python.exe to PATH`** avant de cliquer sur **Install Now**.
  4. Ferme et rouvre PowerShell, puis vérifie avec `python --version`.

- **Méthode 2 (en 1 ligne dans PowerShell sur Windows 10/11)** :
  ```powershell
  winget install -e --id Python.Python.3.12
  ```
  Puis ferme et rouvre PowerShell pour vérifier avec `python --version`.

> **Astuce** : si `python` n'est pas reconnu après installation, remplace simplement `python` par `py` dans les commandes ci-dessous.

---

## 3. Générer ou mettre à jour un guide (`build_guide.py`)

### Commande pour convertir 1 guide
Ouvre PowerShell dans le dossier du projet (`app guides greg`), puis adapte et exécute :

```powershell
python build_guide.py `
  --id rga `
  --title "La RGA Aller-Retour (v2027-1)" `
  --excel "Guide-moto-RGA-v2027-1-ca3w1p/RGA aller et retour v2027-1.xlsm" `
  --gpx-dir "GPX-RGA-Classique-v2027-1-t6rteo" `
  --out "guides/rga/guide.json"
```

*(Optionnel : ajoute `--report "guides/rga/report.json"` pour enregistrer le rapport de contrôle en fichier.)*

### Paramètres
- `--id` : identifiant court du guide (doit correspondre à la colonne **`id`** du tableau des 28 guides ci-dessous, ex. `rga`, `vercors`, `cevennes`, `ardeche`).
- `--title` : titre affiché dans l'en-tête du lecteur de l'appli.
- `--excel` : chemin vers le fichier `.xlsm` ou `.xlsx` du guide.
- `--gpx-dir` : dossier racine des GPX (parcouru récursivement) contenant les traces `... J1 ...gpx`, `... J2 ...gpx` + le fichier des points GPS (`... Points GPS.gpx`).
- `--out` : chemin du `.json` à produire (convention : `guides/<id>/guide.json`).

### Lire le rapport de contrôle affiché à l'écran
À chaque exécution, le script affiche un résumé immédiat :
- **Gabarit Excel détecté** : `v2` (14 colonnes avec colonnes km) ou `v1` (12 colonnes sans colonnes km, cumul calculé automatiquement depuis `Itinéraire : Xmin - Ykm`).
- **Poids du fichier** : ~115 à 450 Ko par guide (inclut **100 % des points réels** de toutes les traces GPX encodées en polyline Google `1e5` + tous les POI).
- **Feuille Excel / Jours / Traces GPX** : vérifie que tous les jours (`J1` à `Jn`) ont bien trouvé leur fichier `.gpx`.
- **Alertes rouges détectées** : toutes les mises en garde écrites en rouge (`#FF0000`) dans Excel sont extraites automatiquement.
- **Correspondance Excel ↔ GPX en 2 passes** : associe les POI Excel aux waypoints exacts et ajoute automatiquement les points bonus (*ajouts de second passage*) sans doublon entre journées.

---

## 4. Conventions attendues pour uniformiser les 28 guides

Pour que `build_guide.py` convertisse les 28 guides sans accroc :

1. **Fichier Excel (`.xlsm` ou `.xlsx`)** :
   - Onglet principal nommé **`Planning`** (sinon le script prend le 1er onglet).
   - Deux gabarits sont reconnus automatiquement :
     - **Gabarit v2 (14 colonnes A–N)** : `A` Jour, `B` Période, `C` Étape, `D` Lieux, `E/F` Début/Fin, `G` Trajet/Infos, `H` Notes, `I/J/K` Km (`Jour` / `Total` / `Plein`), `L` Prix, `M` Devise, `N` Catégorie.
     - **Gabarit v1 (12 colonnes A–L)** : identique sans les 3 colonnes km `I/J/K` (les cumuls `kmDay`, `kmTotal` et `kmSinceFill` sont recalculés automatiquement).
   - Les alertes critiques (carburant, dangers) en **police rouge** sont détectées automatiquement.
2. **Fichiers GPX (Pack Classique)** :
   - 1 fichier par jour contenant `J1`, `J2`, `J3`... dans le nom du fichier (ex. `RGA J1 267km.gpx`).
   - 1 fichier de waypoints (`Points GPS.gpx`) respectant les préfixes habituels : `[Nuit]`, `[Carb.]`, `PT01..` ou les icônes `icon-X.png`.
   - Les waypoints présents dans `Points GPS.gpx` mais absents du tableau Excel (*ajouts de second passage*) sont automatiquement ajoutés dans l'appli et inclus dans l'export DMD2.

---

## 5. Recompiler `app.css` (Tailwind CSS statique — uniquement si le design change)

### Quand NE PAS toucher à `app.css` (99 % des cas)
Tu n'as **jamais** besoin de recompiler `app.css` pour :
- ajouter de nouveaux guides (`guide.json` + ligne dans `CATALOG_GUIDES`),
- modifier des textes, titres, prix, liens boutique ou de la logique JavaScript,
- ajouter un bloc HTML qui réutilise des classes déjà présentes dans `index.html` (`bg-sign`, `bg-ink`, `bg-route`, `bg-emerald-600`, `bg-white`, `rounded-2xl`, etc.).

### Quand recompiler `app.css`
Uniquement si tu ajoutes dans `index.html` une **nouvelle classe Tailwind jamais utilisée auparavant** (par exemple une nouvelle couleur comme `bg-purple-600` ou un nouvel espacement absent du fichier).

### Procédure sans Node.js (Windows PowerShell)
1. Télécharger le binaire autonome officiel Tailwind CSS **v3.4.17** (1 seule fois, à garder hors du dépôt GitHub, ex. dans `C:\outils\tailwindcss.exe`) :
   https://github.com/tailwindlabs/tailwindcss/releases/download/v3.4.17/tailwindcss-windows-x64.exe
2. Créer temporairement 2 petits fichiers (dans `C:\outils\` par exemple) :
   - **`input.css`** :
     ```css
     @tailwind base;
     @tailwind components;
     @tailwind utilities;
     ```
   - **`tailwind.config.js`** :
     ```js
     module.exports = {
       content: ["./index.html"],
       theme: {
         extend: {
           fontFamily: {
             sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
             display: ['Plus Jakarta Sans', 'Inter', 'system-ui', 'sans-serif']
           },
           colors: {
             sign: '#F5B800',
             ink: '#182026',
             paper: '#F6F7F9',
             muted: '#64748B',
             route: '#1D6FD8',
             ok: '#15803D',
             danger: '#DC2626'
           }
         }
       }
     };
     ```
3. Depuis le dossier du projet (`app guides greg`), lancer :
   ```powershell
   C:\outils\tailwindcss.exe -c C:\outils\tailwind.config.js -i C:\outils\input.css -o ./app.css --minify
   ```
4. Incrémenter `CACHE_NAME` dans `sw.js` puis publier `index.html`, `app.css` et `sw.js`.

---

## 6. Checklist de déploiement & mise à jour

### Phase actuelle : bêta-test sur GitHub Pages
1. Générer / mettre à jour `guides/<id>/guide.json` via `build_guide.py`.
2. Si un nouveau guide est prêt : passer son statut à `ready: true` + `dataUrl: './guides/<id>/guide.json'` dans `CATALOG_GUIDES` (`index.html`). Les guides ne sont plus dans `APP_ASSETS` : ils sont stockés dans IndexedDB et mis à jour via `guides/versions.json` (régénéré automatiquement par `build_guide.py`).
3. **Important (cache hors-ligne)** : à chaque modification de `index.html`, `app.css`, `manifest.json` ou d'un `guide.json`, incrémenter `CACHE_NAME` dans `sw.js` (ex. `lav-pwa-v19` → `lav-pwa-v20`) pour que les téléphones installés mettent automatiquement à jour leur cache à la prochaine ouverture en ligne.
4. Publier sur GitHub Pages :
   - `index.html`
   - `app.css`
   - `manifest.json`
   - `sw.js`
   - dossier `icons/`
   - dossier `vendor/leaflet/`
   - dossier `guides/`
5. Tester sur smartphone (Android & iPhone) : ouvrir en ligne → vérifier le chargement → passer en **mode avion** → vérifier les 4 onglets (`Repas`, `Nuit`, `Carburant`, `Étapes`) + la saisie du budget + l'export **Envoyer Jx → DMD2**.

### Phase future : production sur `lesapprentisvoyageurs.fr` (WordPress + WooCommerce)
- Les 28 `guide.json` seront stockés dans un dossier protégé sur le site WordPress.
- Un petit plugin WordPress exposera 2 routes `/wp-json/lav/v1/...` (déjà exclues du cache dans `sw.js`) :
  - Connexion client + liste des guides achetés (commandes WooCommerce payées).
  - Téléchargement sécurisé du `guide.json` autorisé (avec marquage éventuel côté serveur) et réception réelle des signalements vers l'admin de Greg.

---

## 7. Suivi des 28 guides

Légende : `[x]` converti & vérifié · `[ ]` à scanner / convertir

### France (19 guides)

| # | État | `id` | Titre du guide | Version source | Nb jours | Notes / Anomalies au scan |
|---:|:---:|---|---|---|---|---|
| 1 | `[x]` | `vercors` | Le Vercors sur un weekend | `v2` | 2 j (+J0/J3) | Offert — 115,3 Ko, Excel v2, 17 872 pts GPX, 13 matchés + 17 bonus |
| 2 | `[x]` | `rga` | La RGA Aller-Retour | `v2027-1` | 6 j (+J0/J7) | OK — 342,9 Ko, Excel v2, 63 334 pts GPX, 57 matchés + 35 bonus, 2 alertes rouges |
| 3 | `[ ]` | `ardeche` | Ardèche : 42 cols sur 3 jours | — | 3 j | |
| 4 | `[x]` | `cevennes` | Le meilleur des Cévennes | `v2` | 3 j (+J0/J4) | OK — 201,1 Ko, Excel v1 (km recalculés), 37 777 pts GPX, 34 matchés + 14 bonus |
| 5 | `[ ]` | `auvergne` | Auvergne sur 3 jours (+Livradois) | — | 3 j | |
| 6 | `[ ]` | `drome` | Cols de la Drôme | — | 4 j | |
| 7 | `[ ]` | `verdon` | Entre Verdon et Ventoux | — | 3 j | |
| 8 | `[ ]` | `haute-loire` | Haute-Loire : guide complet | — | 3 j | |
| 9 | `[ ]` | `aubrac` | Road trip en Aubrac | — | 2 j | |
| 10 | `[ ]` | `limousin` | Faire le Limousin à moto | — | 3 j | |
| 11 | `[ ]` | `morvan` | Le Morvan en 2 jours | — | 2 j | |
| 12 | `[ ]` | `jura` | Jura et Doubs à moto | — | 3 j | |
| 13 | `[ ]` | `vosges` | Les Vosges sur 3 jours | — | 3 j | |
| 14 | `[ ]` | `pyrenees` | Traversée des Pyrénées | — | 6 j | |
| 15 | `[ ]` | `pyrenees-ar` | Pyrénées Aller-Retour (FR/ES) | — | 8 j | |
| 16 | `[ ]` | `corse-classique` | Tour de Corse (Classique) | — | 7 j | |
| 17 | `[ ]` | `corse-terres` | Corse par les terres | — | 5 j | |
| 18 | `[ ]` | `dtf-ouest` | Demi-Tour de France : OUEST | — | 12 j | |
| 19 | `[ ]` | `dtf-est` | Demi-Tour de France : EST | — | 12 j | |

### Europe & Maroc (9 guides)

| # | État | `id` | Titre du guide | Version source | Nb jours | Notes / Anomalies au scan |
|---:|:---:|---|---|---|---|---|
| 20 | `[ ]` | `sardaigne-sauvage` | Sardaigne sauvage sur 6 jours | — | 6 j | |
| 21 | `[ ]` | `sardaigne-tour` | Tour de Sardaigne à moto | — | 8 j | |
| 22 | `[ ]` | `dolomites` | Dolomites en Italie | — | 5 j | |
| 23 | `[ ]` | `tyrol` | Tyrol & Dolomites en Road trip | — | 6 j | |
| 24 | `[ ]` | `espagne-sud` | Le Sud de l'Espagne (Andalousie) | — | 6 j | |
| 25 | `[ ]` | `picos` | Picos de Europa (Espagne) | — | 12 j | |
| 26 | `[ ]` | `bardenas` | Désert des Bardenas | — | 5 j | |
| 27 | `[ ]` | `irlande` | Tour d'Irlande à moto | — | 9 j | |
| 28 | `[ ]` | `maroc` | Maroc à moto par la route | — | 12 j | |

---

## 8. Journal des évolutions & prochaines étapes

- **v22 (état actuel — prêt pour bêta-test Android & iPhone)** :
  - **Fond vectoriel hors-ligne intégré (`vendor/offline-map.json`, ~228 Ko)** : dessiné sous les tuiles Esri (France, 112 départements, Europe & Maroc, rivières, 159 villes adaptatives au zoom, compatible Mode Nuit ; activable en 1 tap via *Simuler perte de réseau* dans `Démo / PWA`).
  - **Budget réinitialisable par guide (`v21`)** : bouton `Remettre à 0` dans le bandeau de choix de journée et lien `Remettre le budget du guide à 0` dans `Étapes`.
  - **UX Maquette 2 validée** : écran amont de choix de journée (jour verrouillé dans le lecteur), carte plein écran + mode `Jour Jx / Tout le trip` multicolore, dock sombre flottant (`Repas`, `Nuit`, `Carburant`, `Étapes`), tiroir coulissant coloré, bouton DMD2 avec reflet lumineux, vague émeraude douce + calage silencieux `Je suis ici` dans `Étapes`, signalement dans `Repas`/`Nuit`/`Carburant`, taille typographique confortable unique calibrée pour l'extérieur + Mode Nuit `☾`.
  - **3 guides réels intégrés** (`rga`, `vercors`, `cevennes`) + catalogue des 28 guides synchronisé avec les prix/URLs officiels WooCommerce (28/28 HTTP 200).
  - **Lot 1 (stabilité)** : saisie budget sans perte de focus, rafraîchissement 60 s non destructif, zoom carte préservé, Leaflet 1.9.4 hébergé en local (`vendor/leaflet/`), Blob DMD2 conservé 60 s, connexion IndexedDB réutilisée, nettoyage du code mort.
  - **Lot 2 (hors-ligne & data)** : stratégies `sw.js` différenciées (`cacheFirst`, `staleWhileRevalidate`, `networkFirst` 1,5 s), 1 seule vérif réseau par guide et par session, un seul guide en RAM à la fois.
  - **Lot 3 (performances & iOS/Android)** : Tailwind compilé en `app.css` (`18,9 Ko` au lieu de `398 Ko` CDN), `preferCanvas: true` sur Leaflet, icônes PNG dédiées iPhone/Android (`icons/`) + logo in-app allégé (`19,9 Ko`).
  - **Lot 4 (outils bêta-test)** : journal d'erreurs JS silencieux (`window.error` + `unhandledrejection`, 15 dernières entrées), numéro de version (`v20`) + bouton `📋 Copier le rapport de bug` dans `Démo / PWA`, et fiche de 10 scénarios dans `PROTOCOLE_BETA.md`.
- **À venir** :
  - [ ] Mode batch (`build_all.bat` / scan automatique) pour convertir les 25 guides restants en série.
  - [ ] Mini-plugin WordPress/WooCommerce sur `lesapprentisvoyageurs.fr` (auth client, livraison sécurisée des `.json`, remontée réelle des signalements vers Greg).
