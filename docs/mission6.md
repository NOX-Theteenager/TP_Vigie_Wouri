# Mission 6 — Lancement unifié, résilience, idempotence quotidienne et rapport

**Projet :** Vigie Wouri Marketplace (`G02`)  
**Branche de travail :** `LordLennyx`  
**Fichiers concernés :** `vigie/pipeline.py`, `tests/test_pipeline.py`, `docs/mission6.md`

---

## 1. Fonctionnalités clés (`vigie/pipeline.py`)

* **Commande unique :** `python3 -m vigie.pipeline` (avec options `--db`, `--rapports-dir`, `--limite-ocr` et `--forcer`).
* **Tolérance aux pannes d'étape :** chaque étape est exécutée isolément ; une exception est journalisée dans `erreurs_pipeline` sans interrompre les étapes suivantes.
* **Idempotence le même jour :** la table `passes_pipeline` enregistre l'exécution quotidienne ; si une passe est déjà `ok` pour la date du jour, une nouvelle exécution sans `--forcer` évite de dupliquer le traitement.
* **Rapport généré (`rapports/rapport_vigie_<AAAA-MM-JJ>.md` et `.html`) :** regroupe les totaux, les annonces signalées avec capture associée, les photos avec coordonnées GPS, les images Wikimedia Commons avec leurs crédits et les erreurs de la journée.

---

## 2. Commandes de vérification

```bash
python -m pytest tests/test_pipeline.py -v
python3 -m vigie.pipeline --limite-ocr 5
