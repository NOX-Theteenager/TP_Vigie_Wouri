# Volet ASI : exploitation de la plateforme

    python -m vigie.asi mesurer --depuis 2026-12-04T01:50   # fichiers, octets, 304, volume économisé
    python -m vigie.asi miniatures                         # vignettes des captures (rapports/miniatures)
    python -m vigie.asi purger                             # simulation : affiche ce qui serait effacé
    python -m vigie.asi purger --appliquer                 # efface vraiment
    python -m vigie.asi sauvegarder                        # copie de la base dans sauvegardes/
    python -m vigie.asi controler                          # code 1 si la collecte du jour a échoué
    scripts/run_asi_quotidien.sh                           # tout, dans l'ordre, avec alertes
    python -m pytest -v tests/test_asi.py

Tous les chemins partent de la racine du projet ; la base est celle de `.env` (`VIGIE_BASE`).

## Mesures

- **Fichiers produits** : nombre et taille par dossier (`captures`, `images`, `rapports`,
  `logs`, `sauvegardes`) et la base.
- **304 et volume économisé** : la table `requetes` (mission 1) note chaque réponse. Pour
  chaque 304 reçue depuis `--depuis`, le volume économisé est la taille de la dernière
  réponse 200 de la même adresse : ce qu'il aurait fallu retélécharger.
- **Durée de chaque étape** : écrite par le script quotidien dans `logs/vigie-quotidien.log`
  (lignes « début » et « fin »). Les durées de référence sont dans `resultats.md`.

## Purge

| Cible | Règle |
|---|---|
| Captures | plus de 30 jours, d'après la date en base et le nom du dossier `captures/AAAA-MM-JJ` |
| Images des annonces retirées | annonce absente de la dernière collecte, image affichée par aucune annonce actuelle |

Deux sécurités :
- **simulation par défaut** : rien n'est effacé sans `--appliquer` ;
- **après une collecte incomplète, aucune image n'est effacée** : une annonce peut
  manquer à cause d'une panne, pas parce qu'elle est retirée.

Une image purgée garde sa ligne en base, avec le statut `purge`.

## Sauvegarde

`sauvegarder_base` utilise l'API de sauvegarde de SQLite (`connexion.backup`) : la copie
est cohérente même pendant une écriture, et elle contient ce qui est encore dans le
journal WAL, qu'une copie de fichier oublierait. La copie est vérifiée
(`PRAGMA integrity_check`) ; les 14 dernières sont gardées.

## Exécution planifiée, journaux et alerte

`scripts/run_asi_quotidien.sh` enchaîne : collecte, contrôle de la collecte, sauvegarde,
purge, rotation des journaux. Chaque étape est journalisée dans `logs/vigie-quotidien.log` ;
une étape en échec déclenche une alerte **et la suite continue**. Le code de sortie vaut 1
s'il y a eu au moins une alerte.

- **Collecte** : `VIGIE_COMMANDE`, par défaut la mission 2 (`scrapy crawl annonces`). Quand la
  mission 6 existera, mettre sa commande unique dans cette variable.
- **Alerte en cas d'échec de la collecte** : la commande peut réussir sans tout voir ; le
  contrôle relit donc la table `collectes` (mission 2) et alerte si la collecte du jour
  manque ou est incomplète. L'alerte est écrite dans `logs/alertes.log` et sur la sortie
  d'erreur (que cron envoie par courriel s'il est configuré pour), et envoyée à
  `ALERTE_WEBHOOK_URL` si cette variable existe.
- **Rotation** : `logrotate` sans droits root, avec un état propre au projet. Le modèle
  `config/logrotate-vigie-asi` est complété au lancement avec le vrai dossier : quotidienne,
  14 archives compressées.

Mise en place de la planification (tous les jours à 2 h 30), depuis la racine du projet :

    ( crontab -l 2>/dev/null; echo "30 2 * * * $PWD/scripts/run_asi_quotidien.sh" ) | crontab -
    crontab -l              # vérifier
    crontab -e              # retirer la ligne après la soutenance

Le test `test_script_alerte_quand_la_collecte_echoue` lance le vrai script avec une
collecte qui échoue : il vérifie les deux alertes, la sauvegarde faite malgré tout, le
journal et le code de sortie.

## Fichiers

| Fichier | Rôle |
|---|---|
| `vigie/asi.py` | Mesures, miniatures, purge, sauvegarde, contrôle |
| `scripts/run_asi_quotidien.sh` | Exécution quotidienne avec alertes |
| `config/logrotate-vigie-asi` | Modèle de rotation des journaux |
| `tests/test_asi.py` | 8 tests, dont le script réel |
