# Mission 3 : rendu dynamique et captures d'écran

    playwright install --only-shell chromium   # une seule fois
    python -m vigie.captures             # toutes les annonces du dernier jour collecté
    python -m vigie.captures A0001 A0003 # seulement celles-ci
    python -m vigie.espace               # statistiques de l'espace partenaire

La mission 2 doit avoir été lancée avant : les adresses des fiches viennent de
la vue `annonces_actuelles`.

## Le principe : un navigateur sous contrôle

Chromium ignore le robots.txt, le Crawl-delay et la table `requetes`. Chaque requête
de la page est donc interceptée et confiée au `Collecteur` de la mission 1 :

    page ──requête──> Pont.traiter ──> Collecteur ──> site
    page <──réponse── route.fulfill <──┘

Si une requête échappait à l'interception, elle partirait vers un mandataire
inexistant (`--proxy-server=http://127.0.0.1:9`) et échouerait.

## Étapes d'une capture

1. Ouvrir la fiche et vérifier le statut 200.
2. Descendre par demi-écrans, jusqu'en bas : la galerie se charge quand elle est visible.
3. Attendre que la galerie compte `data-nb` photos et que toutes les images soient chargées.
4. Refuser la capture si une photo est cassée.
5. Remonter, attendre les polices et deux images affichées.
6. Capturer `article.annonce`, calculer le SHA-256, écrire le fichier.
7. Ajouter dans `photos` les photos découvertes, dans toutes leurs tailles.

## Espace partenaire

1. Le navigateur remplit le formulaire (le champ caché `csrf` part avec lui).
2. On observe la requête que la page envoie : `/espace/api/statistiques`.
3. Le navigateur est fermé. Le `Collecteur` rejoue la requête avec la session obtenue
   et l'en-tête `X-Requested-With`, sans lequel l'API répond 400.
4. La réponse est validée par Pydantic et enregistrée dans `statistiques`.

L'adresse de l'API est observée, pas écrite dans le code.

## Fichiers

| Fichier | Rôle |
|---|---|
| `vigie/navigateur.py` | Chromium réglé, `Pont` vers le `Collecteur`, relevé des jetons |
| `vigie/captures.py` | Défilement, attente, capture, photos |
| `vigie/espace.py` | Connexion, observation et rejeu de l'API |
| `vigie/base.py` | Tables `captures` et `statistiques` |
| `tests/test_captures.py` | Vrai Chromium sur un faux site |

## Tables

| Table | Unicité | Contenu |
|---|---|---|
| `captures` | annonce et jour | annonce, chemin, sha256, date, url, navigateur |
| `statistiques` | annonce et jour | vues, clics, ajouts_panier, ventes, genere_le |
| `photos` | annonce, url | complétée par les photos de la galerie |
| `controles` | voir mission 2 | source `api` : jetons des réponses JSON |

Les fichiers sont dans `captures/AAAA-MM-JJ/A0001.png`.

## Choix à savoir défendre

- **Fenêtre 1280 × 900, facteur 2, langue, fuseau et thème fixés** : deux captures se
  comparent. Deux captures du même jour sont identiques à l'octet près. D'un jour à
  l'autre, l'empreinte change au moins à cause du jeton visuel, qui dépend de la date.
- **Pourquoi un facteur 2 ?** Le texte est deux fois plus grand en pixels, ce qui aide l'OCR.
- **Pourquoi attendre `data-nb` et non quelques secondes ?** Une durée fixe est trop
  longue ou trop courte ; une condition est exacte.
- **Photo cassée : pas de capture.** Une capture incomplète ferait croire à un écart.
- **Feuille de style et script gardés en mémoire** pendant l'exécution, comme le cache
  d'un navigateur. Sans cela, il faudrait 2 requêtes de plus par annonce, donc 5 minutes.
- **Les redirections sont suivies par le `Collecteur`**, pas par Chromium : Playwright
  n'intercepte pas la requête qui suit une redirection.
- **Une seule tentative de connexion** : insister sur un compte refusé n'a pas de sens.
- **Le texte brouillé de `data-v` n'est pas décodé** : le bandeau et le contrôle visuel
  seront lus sur la capture.
- **Arrêt après 3 échecs de suite** : le site est sans doute en panne.

## Vérifications faites le 30 novembre 2026 (G02)

| Mesure | Résultat |
|---|---|
| Captures | 147 sur 147, aucun échec |
| Durée | 9 min 21 |
| Taille | 88 Mo |
| Photos après cette mission | 915 (305 photos × 3 tailles), 441 avant |
| Galeries incomplètes | 0 (comparaison avec `nb_photos`) |
| Empreintes SHA-256 exactes | 147 sur 147 |
| 10 annonces recapturées | identiques à l'octet près |
| Statistiques | 147 annonces |
| Jetons de source `api` | 105 (104 galeries et l'API des statistiques) |
| Réponses 429 | 0 |
| Adresses interdites demandées | 0 |

## Démonstration

    python -m pytest -v tests/test_captures.py
    python -m vigie.captures A0003
    python -m vigie.espace
    python -m sqlite3 vigie.sqlite3 'SELECT * FROM captures LIMIT 3'
    python -m sqlite3 vigie.sqlite3 'SELECT * FROM statistiques ORDER BY ventes DESC LIMIT 5'

Modifications simples possibles en direct : `FENETRE` et `ECHELLE` dans `navigateur.py`,
le bloc capturé (`article.annonce`) ou le nombre d'échecs toléré dans `captures.py`.
