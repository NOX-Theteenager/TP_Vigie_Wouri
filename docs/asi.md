# Volet ASI — Stockage, gains HTTP 304, miniatures, purge, sauvegarde, rotation des logs et planification

**Projet :** Vigie Wouri Marketplace (`G02`)  
**Branche de travail :** `LordLennyx`  
**Fichiers concernés :** `vigie/asi.py`, `scripts/run_asi_quotidien.sh`, `config/logrotate-vigie-asi`, `docs/asi.md`

---

## 1. Vue d'ensemble du volet ASI

Le volet **ASI (Administration Système et Infrastructure)** couvre la mesure de l'empreinte disque et des temps d'exécution, l'évaluation des gains réseau liés aux réponses HTTP `304 Not Modified`, la génération de miniatures pour les rapports, la purge contrôlée des données anciennes ou retirées, ainsi que l'exploitation quotidienne (sauvegarde SQLite, rotation des journaux, alertes d'échec et planification).

| Composant | Rôle principal | Entrées / Sorties | Commande de vérification |
| :--- | :--- | :--- | :--- |
| `vigie/asi.py` | Mesure stockage/durées, gains `304`, miniatures et purge | `locale.sqlite3`, dossiers locaux -> rapport JSON / miniatures | `python3 -m vigie.asi` |
| `scripts/run_asi_quotidien.sh` | Exécute sauvegarde SQLite + audit ASI + gestion d'erreur/alerte | `locale.sqlite3` -> `sauvegardes/`, `logs/asi.log`, `logs/alertes.log` | `./scripts/run_asi_quotidien.sh` |
| `config/logrotate-vigie-asi` | Définit la rotation et la compression des journaux `logs/*.log` | `logs/*.log` -> archives journalières compressées (`14` jours) | `logrotate -d config/logrotate-vigie-asi` |
| `cron` (`02h30`) | Déclenche automatiquement la routine quotidienne à `02h30` | Tâche planifiée -> exécution de `scripts/run_asi_quotidien.sh` | `crontab -l` |
| `docs/asi.md` | Documente l'architecture, les règles et l'exploitation ASI | Synthèse technique et procédures | Lecture sur la branche `LordLennyx` |

---

## 2. Stockage, durées d'exécution, gains `304` et miniatures

* **Mesure du stockage et des durées (`mesurer_stockage` / `main`) :**
  * Calcule le nombre de fichiers et la taille totale (`octets` et `Mo`) sur `captures/`, `images/`, `commons/`, `rapports/`, `logs/` et `sauvegardes/`.
  * Mesure la durée globale d'exécution (`duree_execution_s`) de la passe ASI.
* **Estimation des gains liés aux `304 Not Modified` (`mesurer_gains_304`) :**
  * Interroge la table `requetes` de `locale.sqlite3` pour compter les réponses `304` et `200`, calculer la taille moyenne des réponses `200` et estimer la bande passante économisée (`octets_economises_estimes` / `mo_economises_estimes`).
* **Génération de miniatures pour le rapport (`generer_miniatures_rapport`) :**
  * Produit des miniatures redimensionnées (`thumbnail`, largeur max `320` px par défaut, JPEG qualité `80`) dans `rapports/miniatures/` sans altérer les images sources.

---

## 3. Purge contrôlée des captures anciennes et des images d'annonces retirées

La fonction `purger_ressources` applique deux règles de nettoyage :

* **Captures périmées :** cible les fichiers présents dans `captures/` dont la date de modification (`mtime`) est antérieure à `jours_retention` (`30` jours par défaut).
* **Images d'annonces retirées :** identifie dans `locale.sqlite3` (`images_telechargees` jointe à `photos` et `annonces`) les fichiers locaux rattachés à des annonces dont le statut correspond à une annonce retirée, supprimée, inactive ou archivée.
* **Sécurité (`dry-run` par défaut) :** aucune suppression effective n'est réalisée sans l'option `--appliquer-purge` ; par défaut, le script retourne un bilan prévisionnel (`mode: "dry-run"`).

---

## 4. Sauvegarde quotidienne, rotation des logs, alerte d'échec et planification

* **Sauvegarde quotidienne (`sauvegarder_base` dans `scripts/run_asi_quotidien.sh`) :**
  * Copie horodatée de `locale.sqlite3` vers `sauvegardes/locale_<AAAAMMJJ_HHMMSS>.sqlite3` à chaque passage quotidien.
* **Alerte en cas d'échec (`trap ... ERR` dans `scripts/run_asi_quotidien.sh`) :**
  * Active `set -euo pipefail` et intercepte toute erreur (`ERR`) pour enregistrer un message horodaté dans `logs/alertes.log` (sur `stderr` et fichier) et envoyer une notification JSON si `ALERTE_WEBHOOK_URL` est défini.
* **Rotation des journaux (`config/logrotate-vigie-asi`) :**
  * Rotation quotidienne (`daily`), conservation de `14` archives (`rotate 14`), compression (`compress` / `delaycompress`), tolérance à l'absence de fichier (`missingok`), ignorer les fichiers vides (`notifempty`) et troncature sur place (`copytruncate`) pour `logs/*.log`.
* **Planification quotidienne à 02h30 (`cron`) :**
  * Entrée planifiée : `30 2 * * * cd /home/bechard/tp/TP_Vigie_Wouri && ./scripts/run_asi_quotidien.sh`.
