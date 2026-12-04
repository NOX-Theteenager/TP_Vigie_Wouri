# Mission 4 — Téléchargement asynchrone d'images, empreintes/EXIF et Wikimedia Commons

**Projet :** Vigie Wouri Marketplace (`G02`)  
**Branche de travail :** `LordLennyx`  
**Stack :** Python 3.14+, `asyncio`, `httpx2`, `Pillow`, `SQLite`

---

## 1. Objectifs de la mission

La Mission 4 étend la collecte de la Vigie vers le traitement asynchrone des ressources visuelles et l'enrichissement contextuel géolocalisé via Wikimedia Commons, tout en respectant strictement les garde-fous réseau et éthiques du projet :

1. **Téléchargement asynchrone des photos d'annonces** à partir des URLs collectées en base (`photos`), via `Collecteur` (`asyncio` + `httpx2`).
2. **Sobriété réseau et sécurité d'écriture** : reprise sur erreurs temporaires, validation conditionnelle par `If-None-Match` (`ETag` / `304 Not Modified`), vérification du type MIME (`image/*`) et de la taille avant écriture, et écriture en streaming par blocs vers un fichier temporaire avant remplacement atomique.
3. **Indexation technique et métadonnées** : calcul de l'empreinte cryptographique **SHA-256**, calcul d'une empreinte perceptuelle (**dHash**) via `Pillow`, et extraction des métadonnées **EXIF** (appareil, date, coordonnées GPS).
4. **Collecte Wikimedia Commons** sur **Douala**, **Yaoundé** et **Bafoussam** via l'Action API (`https://commons.wikimedia.org/w/api.php`), avec gestion de la continuation (`continue`), respect strict des quotas (`<= 3` requêtes simultanées, `User-Agent` avec contact, `Retry-After` / backoff `>= 5 s` sur `429`/`503`), miniatures d'au plus **800 px** de large, filtrage des licences autorisées et génération de la mention de crédit.

---

## 2. Architecture et intégration dans le dépôt

| Fichier | Rôle dans la Mission 4 |
| :--- | :--- |
| `vigie/base.py` | Définit les tables `images_telechargees` et `commons_images` ainsi que les helpers `noter_image_telechargee()` et `noter_commons_image()`. |
| `vigie/telechargement.py` | Implémente le téléchargement en streaming via `Collecteur.flux()`, la gestion `ETag` / `304`, la vérification MIME/taille, le calcul SHA-256 & dHash, et l'extraction EXIF. |
| `vigie/commons.py` | Interroge l'API Wikimedia Commons avec pagination `continue`, filtre les licences autorisées et miniatures `<= 800 px`, télécharge les vignettes et génère les crédits. |
| `vigie/sources.py` | Déclare les hôtes autorisés pour la source `commons` (`commons.wikimedia.org:443`, `upload.wikimedia.org:443`, `thumb.wikimedia.org:443`) et le plafond de concurrence (`MAX_COMMONS = 3`). |

---

## 3. Détails d'implémentation

### 3.1 Téléchargement asynchrone des photos d'annonces (`vigie/telechargement.py`)

* **Passerelle unique `Collecteur` :** chaque requête passe par `Collecteur.flux("GET", url, headers=...)`, garantissant l'application du `User-Agent` de source, du respect de `robots.txt` / `Crawl-delay`, du mécanisme de reprise sur erreurs temporaires (`429`, `503`, `TransportError`) et de la traçabilité dans la table `requetes`.
* **Validation conditionnelle (`If-None-Match`) :** si un `ETag` est déjà présent dans `images_telechargees` pour l'URL, l'en-tête `If-None-Match` est envoyé. Une réponse `304 Not Modified` évite de retélécharger le corps de l'image et enregistre le statut `non_modifie`.
* **Contrôles avant et pendant le flux :**
  * Vérification du type `Content-Type` (`image/*`) : tout contenu non image est rejeté (`rejete_type`).
  * Vérification de la taille annoncée (`Content-Length`) et comptage cumulatif pendant la lecture par blocs (`65 536` octets via `aiter_bytes`) : tout dépassement de `TAILLE_MAX_OCTETS` interrompt l'écriture et marque `rejete_taille`.
  * Écriture dans un fichier temporaire (`tempfile.mkstemp`) puis `Path.replace()` uniquement après validation `Pillow` (`img.verify()` et lecture des dimensions).
* **Empreintes et EXIF :**
  * **SHA-256 :** calculé par lecture par blocs sur le fichier final.
  * **dHash :** conversion en niveaux de gris (`L`), redimensionnement `(9, 8)` en `LANCZOS` et comparaison des pixels adjacents horizontaux sur un hash hexadécimal 64 bits.
  * **EXIF :** extraction de l'appareil (`Make` / `Model`), de la date (`DateTimeOriginal` / `DateTime`) et des coordonnées GPS (`IFD.GPSInfo` converties en latitude/longitude décimales signées).

### 3.2 Collecte Wikimedia Commons (`vigie/commons.py`)

* **Requêtes paginées (`continue`) :** interrogation de `https://commons.wikimedia.org/w/api.php` avec `action=query`, `generator=categorymembers`, `gcmnamespace=6`, `gcmtype=file`, `prop=imageinfo`, `iiprop=url|size|sha1|extmetadata` et `iiurlwidth=800`. Tant que l'objet `continue` est présent dans la réponse JSON, les paramètres de continuation sont réinjectés dans l'appel suivant.
* **Politique de débit et `User-Agent` :** utilisation de la source `commons` (`simultanees <= 3`, `User-Agent` incluant outil et contact, gestion de `Retry-After` et pause minimale de `5 s` sur `429`/`503`).
* **Filtrage des licences et dimensions :**
  * Seules les miniatures de largeur `<= 800` pixels sont conservées.
  * Seules les licences libres autorisées sont acceptées : **domaine public** (`Public domain` / `PD`), **CC0**, **CC BY** et **CC BY-SA** (les variantes non commerciales ou sans dérivation sont exclues).
* **Mention de crédit :** chaque entrée enregistrée dans `commons_images` contient une chaîne de crédit normalisée regroupant l'**auteur**, la **licence** et l'**URL de description** du fichier sur Commons.

---

## 4. Résultats et vérifications en base (`locale.sqlite3`)

* **Photos d'annonces (`images_telechargees`) :**
  * `915` images téléchargées et validées (`statut_validation = 'ok'`).
  * `915` empreintes `sha256` et `915` empreintes perceptuelles `phash` renseignées.
  * `255` images avec appareil EXIF, `255` avec date EXIF et `45` avec coordonnées GPS EXIF.
* **Point d'attention résolu sur Commons :** lors d'un premier passage, Wikimedia a servi des aperçus sur `thumb.wikimedia.org` ; l'ajout de `https://thumb.wikimedia.org:443` dans `vigie/sources.py` et le maintien strict de `iiurlwidth=800` / `<= 800 px` ont permis d'aligner la collecte sur les règles de sécurité et de taille.

---

## 5. Règles Git et hygiène du dépôt

* Tout le développement s'effectue sur la branche **`LordLennyx`** (jamais de commit direct sur la branche principale).
* Les fichiers sensibles ou volumineux générés localement (`.env`, `*.sqlite3`, `captures/`, dossiers d'images téléchargées) restent exclus du suivi Git.
