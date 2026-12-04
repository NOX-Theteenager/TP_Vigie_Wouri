# Mission 3 — Rendu dynamique, captures d'écran et espace partenaire

## 1. Exécution des captures et de l'espace partenaire (`G02`)
- Essai ciblé (`A0001`, `A0003`, `A0011`) : `3 captures sur 3 annonces, échecs : []`.
- Collecte complète (`python -m vigie.captures`) : `147 captures sur 147 annonces, échecs : []` (~9 min 19 s).
- Espace partenaire (`python -m vigie.espace`) : authentification avec identifiant `G02` et `WOURI_MOT_DE_PASSE` (`vigie2026`), relevé de `147` annonces.
- Contrôles SQLite (`locale.sqlite3`) :
  - `captures` : `147` lignes.
  - `photos` : `915` lignes (`441` issues de la mission 2 + galeries chargées dynamiquement).
  - Galeries incomplètes : `0` ligne.
  - `controles` : `105` de source `api` et `172` de source `html`.
  - Top 5 des ventes (`statistiques`) : `A0096` (34 ventes), `A0074` (23 ventes), `A0006` (22 ventes), `A0066` (21 ventes), `A0103` (21 ventes).

## 2. Expérimentations et garde-fous observés
1. **Réduction de l'échelle (`ECHELLE = 1` au lieu de `2` dans `vigie/navigateur.py`)** :
   - Échec de `test_capture_enregistree` (`1 failed, 14 passed` sur `tests/test_captures.py`), car le nom/échelle attendu `1280x900@2` ne correspond plus. Restauré via `git restore vigie/navigateur.py`.
2. **Suppression de la vérification `x-requested-with` (`vigie/espace.py`)** :
   - Échec de 3 tests (`3 failed, 12 passed` sur `tests/test_captures.py`) avec `ErreurCollecte: API interne : statut 400`. Restauré via `git restore vigie/espace.py`.

## 3. Points clés (Comprendre & S'évaluer)
- **Attendre `data-nb` plutôt qu'une durée fixe** : une attente temporelle fixe est soit trop courte, soit trop longue ; attendre `data-nb` vérifie exactement que le chargement attendu est effectif.
- **Facteur d'échelle `2`** : double la résolution en pixels du texte capturé, ce qui améliore la fiabilité de la lecture OCR.
- **Refus d'une capture avec photo cassée** : évite d'enregistrer une vue incomplète qui ne reflète pas l'affichage réel et créerait de faux écarts.
- **Variation quotidienne de l'empreinte SHA-256** : le jeton visuel rendu dépend de la date, ce qui modifie l'image et son empreinte d'un jour à l'autre.
- **Fermeture du navigateur avant de rejouer l'API** : démontre que la requête d'API interne s'exécute via un client HTTP standard avec la session et les en-têtes observés, sans dépendre d'un navigateur ouvert.
