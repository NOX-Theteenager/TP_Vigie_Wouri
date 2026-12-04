# Volet cybersécurité : images à risque et robot du 14 novembre

    python -m vigie.securite gps                            # photos qui révèlent une position
    python -m vigie.securite nettoyer IMAGE... -o DOSSIER   # retire toutes les métadonnées
    python -m vigie.espace journal                          # télécharge le journal du 14 novembre
    python -m vigie.securite robot logs/acces-2026-11-14.log
    python -m pytest -v tests/test_securite.py

La mission 4 doit avoir été lancée avant `gps` : les positions viennent de
`images_telechargees.exif_gps`.

## 1. Photos qui contiennent une position GPS

`photos_gps` relie `images_telechargees` (EXIF lu en mission 4) à `photos` (quelle
annonce montre l'image), `annonces_actuelles` et `partenaires` (nom du libraire).
Résultat : annonce, partenaire, latitude, longitude, appareil. La liste du groupe G02
est dans `resultats.md`.

Pourquoi c'est un risque : une photo prise chez soi avec un téléphone donne l'adresse
du libraire, à quelques mètres près.

## 2. Retirer les métadonnées avant republication

`nettoyer(source, destination)` :

1. applique l'orientation EXIF (sinon la photo republiée serait tournée) ;
2. recopie **les seuls pixels** dans une image neuve : `Image.frombytes(mode, taille, octets)` ;
3. enregistre sans rien transmettre : ni EXIF, ni GPS, ni XMP, ni profil ICC, ni commentaire ;
4. écrit dans un fichier provisoire, puis le renomme.

Pourquoi ne pas supprimer seulement la balise GPS ? Parce que d'autres blocs (XMP,
commentaire, appareil, date) peuvent eux aussi trahir quelqu'un : on ne garde rien.

Tests (`tests/test_securite.py`) : JPEG, PNG, PNG à palette et WebP chargés d'EXIF, GPS,
XMP, profil et commentaire. Après nettoyage, `metadonnees()` est vide, `getexif()` est
vide, et aucune des chaînes cachées ne figure dans les octets du fichier. Les pixels
sont identiques à l'octet près.

## 3. Le journal du 14 novembre

Le journal est publié dans l'espace partenaire (`/espace/journaux/`). `python -m vigie.espace
journal` s'y connecte comme en mission 3, trouve le lien « 14 novembre » sur la page,
et le télécharge par le `Collecteur` dans `logs/` (non versionné). La Vigie ne lit
jamais les fichiers du site.

Un visiteur = une adresse IP **et** un User-Agent. Pour chacun : nombre de requêtes,
débit maximal par minute, part d'images, adresses interdites par le robots.txt (relu
sur le site, et appliqué avec Protego comme en mission 1), réponses 429.

### Le robot (G02)

| Mesure | Valeur |
|---|---|
| Adresse IP | 154.72.93.224 |
| User-Agent | `Mozilla/5.0 (Linux; Android 14; TECNO CL8) … Chrome/140.0.0.0 Mobile Safari/537.36` |
| Période | 14:35:16 à 14:40:47 |
| Requêtes | 1 229 |
| Débit maximal | 228 par minute |
| Part d'images | 87,0 % |
| Adresses interdites demandées | 154 (toutes dans `/images/originaux/`) |
| Réponses 429 reçues | 47 |

Il se fait passer pour un téléphone : son User-Agent est celui de nombreux vrais
visiteurs. Il faut donc juger le **comportement**, pas le nom.

### La règle de détection

Cinq signes ; un visiteur est signalé s'il en cumule au moins **trois** :

| Signe | Seuil | Robot | Bureau 41.202.59.76 | bingbot |
|---|---|---|---|---|
| adresses interdites par le robots.txt | au moins 1 | oui | non | non |
| débit | 60 par minute | oui (228) | **oui (94)** | non |
| part d'images | 50 % | oui (87 %) | non | non |
| pages sans feuille de style ni script | 5 pages | oui | non | oui |
| sans Referer | 90 % | oui | non | oui |

Le piège est 41.202.59.76 : 165 requêtes, jusqu'à 94 par minute. Une règle fondée sur
le seul débit le signalerait. Mais il charge les styles et les scripts et envoie un
Referer : plusieurs personnes derrière une même adresse (bureau, cybercafé). bingbot
s'annonce comme robot et respecte le robots.txt : il est cité à part, sans être signalé.

Sur le journal complet : 73 visiteurs, 0 ligne illisible, **1 signalé**, le robot.
Les tests le vérifient sur un extrait réel (`tests/journaux/`) et sur des journaux
fabriqués ; ils échouent si l'on abaisse la règle à un seul signe.

## Fichiers

| Fichier | Rôle |
|---|---|
| `vigie/securite.py` | Liste GPS, nettoyage, lecture du journal, détection |
| `vigie/espace.py` | `telecharger_journal` : téléchargement depuis l'espace partenaire |
| `tests/test_securite.py` | 10 tests, sans le site |
| `tests/journaux/extrait-2026-11-14.log` | 740 lignes réelles : le robot, le bureau, bingbot, 3 lecteurs |
