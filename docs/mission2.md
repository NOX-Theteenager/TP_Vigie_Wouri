# Mission 2 : collecte des annonces avec Scrapy

    scrapy crawl annonces

Durée pour environ 150 annonces : 3 minutes, à cause du `Crawl-delay: 1` du site.

## Parcours

    /annonces/ ── rel="next" ──> page 2 ──> ... ──> dernière page
        └─> fiche de chaque annonce ──> page de son partenaire
    /partenaires/ ──> page de chaque partenaire

Chaque page passe par les mêmes étapes :

    spider ──> telechargeur ──> Collecteur (mission 1) ──> site
    réponse ──> extraction ──> item ──> validation ──> SQLite

## Fichiers

| Fichier | Rôle |
|---|---|
| `scrapy.cfg` | Désigne le module de réglages |
| `collecte_annonces/settings.py` | Réglages : téléchargeur, pipelines, fonctions désactivées |
| `collecte_annonces/telechargeur.py` | Fait passer les requêtes de Scrapy par le `Collecteur` |
| `collecte_annonces/spiders/annonces.py` | Le parcours : quels liens suivre |
| `collecte_annonces/extraction.py` | Lit une page et rend des valeurs brutes |
| `collecte_annonces/modeles.py` | Modèles Pydantic : ce qui est acceptable |
| `collecte_annonces/items.py` | Objets remis par le spider aux pipelines |
| `collecte_annonces/pipelines.py` | Validation et rejets, puis écriture en base |
| `vigie/base.py` | Tables et écritures |
| `tests/pages/` | Pages enregistrées |
| `tests/faux_site.py` | Faux site pour faire tourner le vrai spider |

## Tables

| Table | Clé primaire | Contenu |
|---|---|---|
| `annonces` | id, jour | une ligne par annonce et par jour |
| `annonces_actuelles` | (vue) | les annonces du dernier jour collecté |
| `photos` | annonce, url | toutes les tailles du `srcset` |
| `partenaires` | id | les libraires |
| `photos_partenaires` | partenaire, url | photos de ville et de boutique |
| `controles` | chemin, jeton, jour, source | jetons de contrôle ; `source` vaut `html` ici |
| `rejets` | jour, url | annonces ou partenaires refusés, avec le motif |
| `collectes` | jour | bilan du jour : complet ou non |

## Choix à savoir défendre

- **Pourquoi un téléchargeur à nous ?** Le sujet impose le module de la mission 1 à tous
  les composants. Les fonctions de Scrapy qui font le même travail (nouveaux essais,
  redirections, cookies, décompression) sont désactivées.
- **Pas de doublon** : les clés primaires l'empêchent, et une seconde exécution du même
  jour remplace les valeurs. Le lendemain, une nouvelle ligne garde l'historique du prix.
- **Pourquoi séparer extraction et validation ?** L'extraction rend ce qu'elle trouve,
  même faux ; le modèle juge. Un rejet a toujours un motif lisible.
- **Prix différent dans le JSON-LD : pas de rejet.** C'est justement ce que la Vigie
  cherche. Le prix du HTML est gardé comme prix saisi, l'autre dans `prix_jsonld`.
- **Rejet si ISBN ou référence se contredisent** : on ne sait plus de quel livre on parle.
- **Collecte complète ou non** : on compare au total affiché par le site
  (« 147 annonces »). La purge (volet ASI) doit exiger `complete = 1`, sinon une panne
  ferait passer des annonces pour retirées.
- **Les bandeaux ne sont pas lus ici.** Le texte des `canvas` figure brouillé dans
  `data-v` et la clé est dans `annonce.js`. Le décoder contournerait la lecture
  visuelle demandée. Le prix des bandeaux et le jeton visuel relèvent des captures
  (missions 3 et 5).
- **Photos de la galerie** : elles sont chargées par JavaScript, donc en mission 3.
  `nb_photos` indique combien de photos attendre. `noter_photo()` sert à les ajouter.
- **Mauvais code de groupe** : si le site ne sert pas le groupe de `.env`, le spider
  s'arrête avec un message clair.

## Vérifications faites le 30 novembre 2026 (G02)

| Mesure | Résultat |
|---|---|
| Annonces annoncées / collectées / rejetées | 147 / 147 / 0 |
| Photos (3 tailles par annonce) | 441 |
| Partenaires, et photos de partenaires | 9, et 54 |
| Jetons (13 listes, 147 fiches, 9 partenaires, 1 liste de partenaires) | 170 |
| Durée | 2 min 51 |
| Seconde exécution | mêmes nombres, aucun doublon |
| Réponses autres que 200 | 0 |
| Annonces par partenaire | égal au nombre affiché sur chaque page partenaire |
| Site arrêté | collecte incomplète en 1 min 17, sans plantage |
| Autre code (G00, entraînement), base vide | 146 annonces sur 146, 0 rejet |

## Démonstration

    python -m pytest -v tests/test_extraction.py tests/test_spider.py
    scrapy crawl annonces
    python -m sqlite3 vigie.sqlite3 'SELECT * FROM collectes'
    python -m sqlite3 vigie.sqlite3 'SELECT id, titre, prix, etat, partenaire FROM annonces_actuelles LIMIT 10'
    python -m sqlite3 vigie.sqlite3 'SELECT largeur, count(*) FROM photos GROUP BY largeur'
    python -m sqlite3 vigie.sqlite3 'SELECT * FROM controles LIMIT 10'
    python -m sqlite3 vigie.sqlite3 'SELECT * FROM rejets'

Modifications simples possibles en direct : ajouter un état accepté (`modeles.py`),
relever un champ de plus (`extraction.py`, `modeles.py`, table `annonces`),
n'afficher que les erreurs (`LOG_LEVEL`).
