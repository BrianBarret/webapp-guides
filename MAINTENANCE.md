# Maintenance & Exploitation — Compagnon Moto PWA (Les Apprentis Voyageurs)

## Sommaire

- **Partie 1 — Pour Greg (ajouts, mises à jour et mise en ligne)**
  - [1.1 Convertir ou mettre à jour un guide (`.exe`)](#11-convertir-ou-mettre-à-jour-un-guide-exe)
  - [1.2 Déposer les fichiers par FTP (guides & application)](#12-déposer-les-fichiers-par-ftp-guides--application)
  - [1.3 Ajouter un tout nouveau guide (29e+ guide)](#13-ajouter-un-tout-nouveau-guide-29e-guide)
- **Partie 2 — Technique (maintenance développeur)**
  - [2.1 Fichiers actifs du projet](#21-fichiers-actifs-du-projet)
  - [2.2 Ajouter un 29e+ guide dans le code (alignement ID / WooCommerce)](#22-ajouter-un-29e-guide-dans-le-code-alignement-id--woocommerce)
  - [2.3 Mise à jour PWA (`sw.js`), CSS (`app.css`) et `.exe` (`build_exe.bat`)](#23-mise-à-jour-pwa-swjs-css-appcss-et-exe-build_exebat)
  - [2.4 Référentiel des 28 guides officiels (`id` ↔ `wcId`)](#24-référentiel-des-28-guides-officiels-id--wcid)

---

# Partie 1 — Pour Greg (ajouts, mises à jour et mise en ligne)

## 1.1 Convertir ou mettre à jour un guide (`.exe`)

Tout se fait avec **`dist/Convertisseur_Guides_LAV.exe`** (autonome, rien à installer).
- Suivre le pas-à-pas détaillé dans **[GUIDE_UTILISATION_CONVERTISSEUR.md](GUIDE_UTILISATION_CONVERTISSEUR.md)**.
- Pour les **28 guides existants**, toujours sélectionner le guide dans le menu déroulant **« Guide existant ou nouveau »** afin de conserver l'**ID officiel exact** (le **Titre du guide** reste librement modifiable).
- Le convertisseur génère dans ton dossier de sortie :
  - `versions.json` *(dates de mise à jour, déclenche le retéléchargement sur le téléphone des clients)*
  - `<id>/guide.json` *(roadbook, traces GPX complètes, points GPS et liens Booking/sites extraits de la brochure PDF)*

## 1.2 Déposer les fichiers par FTP (guides & application)

Voir la notice complète dans **[GUIDE_INSTALLATION_PLUGIN_WP.md](GUIDE_INSTALLATION_PLUGIN_WP.md)** :
1. **Plugin WordPress** (1 seule fois) : téléverser **`wp-plugin/lav-pwa-companion.zip`** dans WordPress (*Extensions → Ajouter → Téléverser*) puis l'activer.
2. **Guides convertis (privés)** : envoyer par FTP `versions.json` et les dossiers `<id>/guide.json` dans :
   - **`/wp-content/uploads/lav-guides/`** *(ne jamais supprimer le `.htaccess` ni `index.php` créés par le plugin)*.
3. **Application PWA (publique)** : envoyer par FTP `index.html`, `app.css`, `sw.js`, `manifest.json`, `icons/` et `vendor/` dans :
   - **`/app/`** à la racine du site (`https://lesapprentisvoyageurs.fr/app/`).

## 1.3 Ajouter un tout nouveau guide (29e+ guide)

1. Tu peux le convertir dès maintenant avec le `.exe` en choisissant **`Nouveau guide (ID personnalisé)...`** (ID en minuscules sans espace ni accent, ex. `corse-nord`).
2. Avant sa mise en vente sur l'appli, transmets à **Brian** *(ou à ton assistant / développeur si tu reprends la main plus tard)* :
   - l'**ID** choisi (ex. `corse-nord`),
   - son **ID produit WooCommerce** (`wcId`),
   - son **titre**, **durée**, **kilométrage**, **prix** et **URL produit**.
3. **Fichiers à mettre à jour côté code** *(voir détails en [Section 2.2](#22-ajouter-un-29e-guide-dans-le-code-alignement-id--woocommerce))* :
   - `index.html` *(tableau `CATALOG_GUIDES`)*
   - `wp-plugin/lav-pwa-companion/lav-pwa-companion.php` *(fonction `lav_pwa_get_guide_product_map()`, puis rezipper `lav-pwa-companion.zip` et réinstaller dans WordPress)*
   - `sw.js` *(incrémenter `CACHE_NAME`)*
   - `gui_greg.py` *(optionnel — liste `OFFICIAL_GUIDES`, puis recompiler le `.exe` via `build_exe.bat`)*

---

# Partie 2 — Technique (maintenance développeur)

## 2.1 Fichiers actifs du projet

| Fichier / Dossier | Rôle | Où publier ? |
|---|---|---|
| `index.html`, `app.css`, `manifest.json`, `sw.js` | Application PWA complète (Leaflet + hors-ligne IndexedDB) | `/app/` (ou GitHub Pages en bêta) |
| `icons/`, `vendor/` | Icônes PWA + Leaflet 1.9.4 + fond vectoriel `offline-map.json` | `/app/` (ou GitHub Pages en bêta) |
| `guides/` | Dossier de travail/bêta (`versions.json` + `<id>/guide.json`) | `/wp-content/uploads/lav-guides/` en prod |
| `wp-plugin/lav-pwa-companion/` & `.zip` | Plugin WordPress REST (`/wp-json/lav/v1/login`, `my-guides`, `guide/<id>`, `report`) | Admin WordPress (Extensions) |
| `gui_greg.py`, `audit_guides.py`, `build_guide.py`, `build_exe.bat` | Sources du convertisseur Windows + PyMuPDF | Local uniquement |
| `dist/Convertisseur_Guides_LAV.exe` | Exécutable autonome pour Greg | À envoyer à Greg |

## 2.2 Ajouter un 29e+ guide dans le code (alignement ID / WooCommerce)

> **⚠️ IMPORTANT** : Pour les **28 guides actuels**, tout est déjà mappé. À chaque création d'un nouveau guide sur la boutique WooCommerce, aligner son `id` et son `wcId` à ces **3 endroits** :
> 1. **`index.html`** → tableau `CATALOG_GUIDES` : ajouter `{ id: '...', wcId: ..., title: '...', region: 'france'|'europe', days: '...', km: '...', price: '...', owned: false, ready: false, url: '...' }`.
> 2. **`wp-plugin/lav-pwa-companion/lav-pwa-companion.php`** → fonction `lav_pwa_get_guide_product_map()` : ajouter `'id' => wcId`, puis rezipper `wp-plugin/lav-pwa-companion.zip` et réinstaller dans WordPress.
> 3. **`gui_greg.py`** *(confort)* → liste `OFFICIAL_GUIDES` : ajouter `("id", "Titre par défaut")` et relancer `build_exe.bat`.

## 2.3 Mise à jour PWA (`sw.js`), CSS (`app.css`) et `.exe` (`build_exe.bat`)

- **Cache PWA (`sw.js`)** : à chaque modification de `index.html`, `app.css` ou `manifest.json`, incrémenter `CACHE_NAME` dans `sw.js` (actuellement `lav-pwa-v0.55`) pour forcer la mise à jour sur les téléphones.
- **Recompiler le `.exe`** : lancer `build_exe.bat` (nécessite Python 3, `pyinstaller` et `pymupdf`), puis supprimer les dossiers temporaires `build/` et `*.spec`.
- **Recompiler `app.css`** *(uniquement si une nouvelle classe Tailwind absente de `app.css` est ajoutée dans `index.html`)* :
  ```powershell
  C:\outils\tailwindcss.exe -c C:\outils\tailwind.config.js -i C:\outils\input.css -o ./app.css --minify
  ```

## 2.4 Référentiel des 28 guides officiels (`id` ↔ `wcId`)

| # | `id` | `wcId` | Titre catalogue |
|---:|---|---:|---|
| 1 | `vercors` | `15901` | Le Vercors sur un weekend (v2) |
| 2 | `rga` | `6440` | La RGA Aller-Retour (v2027-1) |
| 3 | `ardeche` | `5313` | Ardèche : 42 cols sur 3 jours |
| 4 | `cevennes` | `10497` | Le meilleur des Cévennes (v2) |
| 5 | `auvergne` | `17156` | Auvergne sur 3 jours (+Livradois) |
| 6 | `drome` | `3644` | Cols de la Drôme |
| 7 | `verdon` | `9944` | Entre Verdon et Ventoux |
| 8 | `haute-loire` | `9638` | Haute-Loire : guide complet |
| 9 | `aubrac` | `18342` | Road trip en Aubrac |
| 10 | `limousin` | `26065` | Faire le Limousin à moto |
| 11 | `morvan` | `13762` | Le Morvan en 2 jours |
| 12 | `jura` | `10785` | Jura et Doubs à moto |
| 13 | `vosges` | `9644` | Les Vosges sur 3 jours |
| 14 | `pyrenees` | `3684` | Traversée des Pyrénées |
| 15 | `pyrenees-ar` | `19033` | Pyrénées Aller-Retour (FR/ES) |
| 16 | `corse-classique` | `4388` | Tour de Corse (Classique) |
| 17 | `corse-terres` | `16238` | Corse par les terres |
| 18 | `dtf-ouest` | `20174` | Demi-Tour de France : OUEST |
| 19 | `dtf-est` | `5685` | Demi-Tour de France : EST |
| 20 | `sardaigne-sauvage` | `26956` | Sardaigne sauvage sur 6 jours |
| 21 | `sardaigne-tour` | `3913` | Tour de Sardaigne à moto |
| 22 | `dolomites` | `3771` | Dolomites en Italie |
| 23 | `tyrol` | `3778` | Tyrol & Dolomites en Road trip |
| 24 | `espagne-sud` | `25430` | Le Sud de l'Espagne (Andalousie) |
| 25 | `picos` | `4307` | Picos de Europa (Espagne) |
| 26 | `bardenas` | `4664` | Désert des Bardenas |
| 27 | `irlande` | `6207` | Tour d'Irlande à moto |
| 28 | `maroc` | `27356` | Maroc à moto par la route |
