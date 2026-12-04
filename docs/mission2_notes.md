# Mission 2 — Collecte des annonces avec Scrapy

## 1. Exécution de la collecte (`G02`)
- Commande exécutée : `scrapy crawl annonces`
- Bilan enregistré dans `collectes` (`locale.sqlite3`) :
  - Date : `2026-11-30` (`14:50:47` → `14:53:38`, durée ~171 s)
  - Annoncées : `147`
  - Collectées : `147`
  - Rejetées : `0`
  - Erreurs : `0`
  - Statut `complete` : `1`
- Répartition des photos initiales (`photos`) : `147` entrées par largeur (`400`, `800` et `1200` pixels, soit `441` lignes avant la galerie JS de la mission 3).
- Jetons de contrôle (`controles`) : `170` jetons de source `html`.
- Cohérence partenaires (`partenaires` vs `annonces_actuelles`) : correspondance exacte sur les 9 libraires (`La Case aux Livres`: 9, `Bouquinerie Ndé`: 17, `Librairie Mont Fébé`: 14, `Pages d'Akwa`: 19, `Kiosque du Marché`: 13, `Librairie Saint-Esprit`: 23, `Les Feuilles du Wouri`: 21, `Librairie du Plateau`: 13, `Librairie des Peuples`: 18).

## 2. Expérimentations et garde-fous observés
1. **Restriction de l'état dans Pydantic** (`collecte_annonces/modeles.py`, suppression de `"usé"` dans `Literal["neuf", "bon état", "usé"]`) :
   - Résultat : `4 failed, 17 passed` sur `tests/test_extraction.py` (`test_fiche_complete`, `test_photos_dans_toutes_les_tailles`, `test_prix_jsonld_different_conserve`, `test_jsonld_illisible_accepte`).
   - Restauré via `git restore collecte_annonces/modeles.py`.
2. **Altération du sélecteur de pagination** (`collecte_annonces/spiders/annonces.py`, `rel="next"` remplacé par `rel="suivant"`) :
   - Résultat : `5 failed, 5 passed` sur `tests/test_spider.py` (seule la première page est parcourue).
   - Restauré via `git restore collecte_annonces/spiders/annonces.py`.

## 3. Points clés (Comprendre & S'évaluer)
- **Clé primaire `(id, jour)`** : empêche les doublons lors d'une seconde collecte le même jour tout en conservant l'historique d'évolution des prix d'un jour à l'autre.
- **3 photos par annonce à l'issue de la mission 2** : le reste de la galerie est chargé dynamiquement via JavaScript au défilement (traité en mission 3) ; le champ `nb_photos` indique le nombre total attendu.
- **Écart de prix JSON-LD vs ISBN différent** : un prix JSON-LD différent du prix HTML n'est pas rejeté (il est conservé comme signal d'écart à contrôler), alors qu'un ISBN incohérent entraîne le rejet de la fiche.
- **Attribut `data-v` des bandeaux promotionnels** : ne pas le décoder directement ; la lecture du prix promotionnel doit passer par le rendu visuel (capture + OCR) pour éviter tout contournement.
- **Indicateur `collectes.complete`** : permet de distinguer une collecte interrompue/incomplète d'une réelle suppression d'annonces lors des opérations de purge.
