# Mission 1 : module de collecte responsable

Toute requête de la Vigie passe par `Collecteur` (`vigie/collecte.py`). Les règles
sont donc écrites une seule fois, et aucun composant ne peut les oublier.

## Parcours d'une requête

1. `Collecteur.requete()` ou `flux()` reçoit l'adresse et y intègre les paramètres.
2. `verifier()` cherche la source d'après le schéma, l'hôte et le port. Un autre
   hôte est refusé (`HoteInconnu`).
3. Pour le site Wouri, le robots.txt est lu avant la première requête, une seule fois.
   Une adresse interdite lève `AdresseInterdite` : rien n'est envoyé.
4. `Limiteur.place()` attend une place libre, puis l'instant permis par le
   Crawl-delay et par une éventuelle suspension.
5. La requête part avec le User-Agent de la source.
6. Une ligne est écrite dans `requetes`, même en cas d'échec.
7. Réponse 429 ou 503 : la source entière est suspendue, puis nouvel essai.
   Redirection : la nouvelle adresse repart à l'étape 2.

## Fichiers

| Fichier | Rôle |
|---|---|
| `vigie/config.py` | Lit `.env`, vérifie le code du groupe et le courriel |
| `vigie/base.py` | Ouvre SQLite, crée la table `requetes`, y ajoute une ligne |
| `vigie/sources.py` | Les deux sources : hôtes, User-Agent, simultanéité |
| `vigie/robots.py` | Analyse du robots.txt, adresse permise ou non, Crawl-delay |
| `vigie/debit.py` | `Limiteur`, lecture de Retry-After, calcul de l'attente |
| `vigie/collecte.py` | `Collecteur` : assemble le tout, essais, redirections |
| `vigie/erreurs.py` | Les erreurs, toutes filles de `ErreurCollecte` |
| `vigie/sonde.py` | Essai à la main : `python -m vigie.sonde /annonces/` |
| `tests/` | Tests sans réseau |

## Exigences du sujet

| Exigence | Où | Test |
|---|---|---|
| User-Agent par source | `sources.py`, imposé dans `_un_essai` | `test_user_agent_*` |
| robots.txt lu d'abord | `Collecteur.verifier`, `_lire_robots` | `test_robots_lu_en_premier...` |
| Adresses interdites refusées | `Robots.autorise` | `test_adresse_interdite_jamais_demandee` |
| Crawl-delay | `Limiteur.place` | `test_crawl_delay_applique` |
| Simultanéité bornée, 3 pour Commons | sémaphore de `Limiteur` | `test_commons_au_plus_trois...` |
| Retry-After | `lire_retry_after`, `suspendre` | `test_429_retarde_la_requete_suivante...` |
| Au moins 5 s sans Retry-After | `debit.attente` | `test_sans_retry_after...` |
| Identifiants dans `.env` | `config.py`, `.gitignore` | `test_config.py` |
| Table `requetes` | `base.noter_requete` | `test_chaque_requete_est_enregistree` |

## Choix à savoir défendre

- **Pourquoi suspendre toute la source après un 429 ?** La limite porte sur le client,
  pas sur une adresse. Si les autres requêtes continuaient, elles prolongeraient le blocage.
- **Pourquoi simplifier l'adresse avant de consulter le robots.txt ?** Protego compare
  du texte. Il laisse passer `/images/400/../originaux/` ou `/images%2Foriginaux/`, que
  le serveur pourrait comprendre comme `/images/originaux/`.
- **Pourquoi suivre les redirections à la main ?** Le suivi automatique de httpx2
  demanderait la nouvelle adresse sans contrôle.
- **robots.txt en erreur 5xx ou injoignable** : on ne collecte rien de toute l'exécution. En 404, il n'y a
  pas de règle et tout est permis (RFC 9309).
- **Pourquoi pas le robots.txt de Wikimedia ?** Il vise les robots d'indexation ; l'API
  relève de la politique des API (sujet, section 3.2).
- **Un POST coupé n'est pas rejoué** : le serveur l'a peut-être déjà traité.
- **Attente supérieure à 300 s** : on abandonne l'étape au lieu de bloquer l'exécution.
- **Temps simulé dans les tests** : l'horloge et le sommeil sont des paramètres du
  `Collecteur`. Les délais sont vérifiés exactement et sans attendre.

## Limites

- Le Crawl-delay est tenu par `Collecteur`, donc par processus. Les étapes doivent
  se suivre, ou partager le même `Collecteur`.
- Playwright (mission 3) envoie ses propres requêtes. Il devra les faire passer par
  `Collecteur` (interception avec `page.route`) pour respecter les mêmes règles.

## Démonstration

    python -m pytest -v
    python -m vigie.sonde /annonces/
    python -m vigie.sonde '/recherche?q=x'     # refusée, seul robots.txt est demandé
    python -m sqlite3 vigie.sqlite3 'SELECT * FROM requetes'

Avec un nouveau code de groupe : modifier `WOURI_GROUPE` dans `.env` (ou exporter la
variable), relancer le site, supprimer `vigie.sqlite3`. Aucun changement de code.

Modifications simples possibles en direct : simultanéité dans `sources.py`, attente
minimale `ATTENTE_MIN` dans `debit.py`, nombre d'essais dans `Collecteur(essais=...)`.
