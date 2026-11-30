# Mission 1 — Module de collecte responsable (`VigieWouri/1.0`)

## 1. Configuration et environnement
- Groupe : `G02` (`WOURI_GROUPE=G02`, `WOURI_IDENTIFIANT=` vide pour utiliser le code du groupe).
- Serveur local : `http://127.0.0.1:8000` lancé depuis `~/tp/site` avec `groupe.env` (`WOURI_GROUPE=G02`).
- Base de travail locale : `locale.sqlite3` (`VIGIE_BASE=locale.sqlite3`), ignorée par Git au même titre que `.env`, `captures/` et `.venv`.
- Contact réel renseigné dans `CONTACT_COURRIEL` (requis par `vigie/config.py`).

## 2. Vérifications effectuées
- Tests ciblés (`interdite` et `429`) : `10 passed`.
- Sonde sur `/annonces/` : statut `200`, `robots.txt` lu en premier puis requête `/annonces/` espacée du `Crawl-delay` (`1.0 s`).
- Sonde sur `/recherche?q=x` : bloquée (`AdresseInterdite`), seule la requête `robots.txt` est envoyée.
- Table `requetes` dans `locale.sqlite3` : contient uniquement les requêtes réellement envoyées (`robots.txt` et `/annonces/`), aucune trace de `/recherche`.

## 3. Expérimentations et garde-fous observés
1. **Désactivation du contrôle `robots.txt`** (`vigie/collecte.py`) : échec des tests bloquant `/recherche?q=a`, `/images/originaux/1.jpg`, `/images/400/../originaux/1.jpg`, les paramètres soumis au `robots.txt` et les redirections vers une URL interdite. Restauré via `git restore vigie/collecte.py`.
2. **Réduction de `ATTENTE_MIN` de `5.0` à `1.0`** (`vigie/debit.py`) : échec de `test_attente_sans_retry_after` et `test_sans_retry_after_au_moins_cinq_secondes` (`429` et `503`). Restauré via `git restore vigie/debit.py`.
3. **Passage de `simultanees` à `4` pour Commons** (`vigie/sources.py`) : refus immédiat (`ValueError: Commons : au plus 3 requêtes simultanées`). Restauré via `git restore vigie/sources.py`.

## 4. Points clés (Comprendre & S'évaluer)
- **Réponse `429` sur toute la source** : la limitation vise le client envers la source ; continuer sur une autre URL de la même source prolongerait le blocage.
- **Redirections non suivies automatiquement** : suivre aveuglément une redirection permettrait d'atteindre une URL interdite sans vérifier `robots.txt`.
- **Pas de rejeu automatique d'un `POST` interrompu** : un `POST` peut ne pas être idempotent et avoir déjà été traité côté serveur.
- **`robots.txt` de Wikimedia** : encadre les robots d'indexation ; l'usage de l'API suit la politique API Wikimedia (User-Agent avec contact, max 3 requêtes simultanées, respect de `Retry-After` / backoff d'au moins 5 s).
- **Tests d'attente (ex. 12 s)** : horloge et sommeil sont injectables/simulables dans les tests sans attendre en temps réel.
