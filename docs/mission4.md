# Mission 4 — Téléchargement asynchrone d'images, empreintes/EXIF et Wikimedia Commons

**Projet :** Vigie Wouri Marketplace (`G02`)  
**Branche de travail :** `LordLennyx`  
**Stack :** Python 3.12, `asyncio`, `httpx2`, `Pillow`, `SQLite`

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

## 4. Résultats et vérifications en base (`vigie.sqlite3`)

* **Photos d'annonces (`images_telechargees`) :**
  * `915` images téléchargées et validées (`statut_validation = 'ok'`).
  * `915` empreintes `sha256` et `915` empreintes perceptuelles `phash` renseignées.
  * `255` images avec appareil EXIF, `255` avec date EXIF et `45` avec coordonnées GPS EXIF.
* **Point d'attention sur Commons :** Wikimedia sert les aperçus sur `thumb.wikimedia.org`, ajouté dans `vigie/sources.py`. Voir aussi la section 6 : la largeur demandée n'est pas celle reçue.

---

## 5. Règles Git et hygiène du dépôt

* Tout le développement s'effectue sur la branche **`LordLennyx`** (jamais de commit direct sur la branche principale).
* Les fichiers sensibles ou volumineux générés localement (`.env`, `captures/`, `images/`) restent exclus du suivi Git. La base `vigie.sqlite3` est versionnée : c'est un livrable.

---

## 6. Corrections après vérification (4 décembre 2026)

Commandes :

    python -m vigie.commons --annonces-only    # photos des annonces
    python -m vigie.commons --commons-only     # Wikimedia Commons
    python -m pytest -v tests/test_telechargement.py

| Défaut constaté en exécutant | Correction |
| :--- | :--- |
| Après un 304, largeur et hauteur effacées en base | Un 304 garde toute la ligne précédente ; seuls la date, l'ETag et le statut changent |
| Fichier nommé d'après son rang (`photo_0001_…`) : une nouvelle photo décale les noms, et un 304 renverrait au fichier d'une autre image | Nom tiré de l'adresse (`nom_stable`) : le même à chaque exécution |
| `If-None-Match` envoyé même si le fichier local a disparu | Envoyé seulement si le fichier existe ; sinon l'image est retéléchargée |
| Une erreur sur une image arrêtait tout le lot (`asyncio.gather`) | L'image en échec est notée `erreur`, les autres continuent |
| Licences CC BY-NC, CC BY-ND et « Copyrighted » acceptées (recherche de « cc by » dans le texte) | Liste fermée : domaine public, CC0, CC BY, CC BY-SA ; tout le reste refusé |
| 73 miniatures Commons sur 92 faisaient 960 px : Wikimedia arrondit à des largeurs standard (330, 500, 960…), une demande à 800 donne 960 | Demande à 500 px, et largeur réelle vérifiée après téléchargement (refus `rejete_largeur` au-delà de 800) |
| Noms de fichiers Commons tronqués à 60 caractères : 8 collisions sur 100 | Nom tiré de l'adresse |
| Dossiers relatifs au dossier courant | Relatifs à la racine du projet |
| Aucun test | `tests/test_telechargement.py` : 24 tests, faux site et fausse API |

