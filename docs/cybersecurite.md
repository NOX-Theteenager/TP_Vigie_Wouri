# Volet Cybersécurité — Exposition EXIF/GPS, purge avant republication et détection du robot d'accès

**Projet :** Vigie Wouri Marketplace (`G02`)
**Branche de travail :** `LordLennyx`
**Périmètre technique :** `vigie/securite.py`, `tests/test_securite.py`, base `locale.sqlite3`

---

## 1. Contexte et enjeux de sécurité

Lors de l'exploitation de **Wouri Marketplace**, deux problématiques principales ressortent sur le plan de la sécurité :

* **Exposition de métadonnées sensibles (GPS / appareil) :** certaines photos d'annonces comportent des métadonnées EXIF, dont la position GPS de prise de vue, qu'il faut pouvoir lister et purger totalement avant republication.
* **Activité automatisée / robot (notamment le 14 novembre 2026) :** un robot a généré un fort trafic et sollicité des ressources en masse, justifiant une analyse objective du journal d'accès et une détection fiable sans faux positifs sur les visiteurs humains.

---

## 2. Vue d'ensemble des éléments du volet cybersécurité

| Élément | Rôle | Entrées / Sorties | Points de contrôle |
| :--- | :--- | :--- | :--- |
| Requête SQLite GPS | Lister les photos avec coordonnées GPS | `locale.sqlite3` (`images_telechargees`, `photos`, `annonces`) | `annonce`, `partenaire`, `latitude`, `longitude`, `appareil` |
| Purge métadonnées (`vigie/securite.py`) | Retirer toutes les métadonnées avant republication | Image source -> image nettoyée | Suppression EXIF / métadonnées et écriture propre |
| Détection robot (`vigie/securite.py`) | Analyser le journal d'accès et signaler le robot | Lignes de journal d'accès | Requêtes totales, débit max/min, part images, chemins interdits `robots.txt` |
| Tests (`tests/test_securite.py`) | Valider automatiquement le nettoyage et la détection | Cas de test `pytest` | Aucune métadonnée EXIF restante ; détection du robot sans faux positif humain |
| Documentation (`docs/cybersecurite.md`) | Documenter la démarche, les requêtes et les tests | Synthèse du volet cybersécurité | Lisibilité et traçabilité sur la branche |

---

## 3. Photos contenant une position GPS

La requête suivante permet d'extraire les images dont `exif_gps` est renseigné en base :

```sql
SELECT DISTINCT
    p.annonce,
    a.partenaire,
    substr(i.exif_gps, 1, instr(i.exif_gps, ',') - 1) AS latitude,
    substr(i.exif_gps, instr(i.exif_gps, ',') + 1) AS longitude,
    i.exif_appareil AS appareil
FROM images_telechargees i
JOIN photos p ON p.url = i.url
LEFT JOIN annonces a ON a.id = p.annonce
WHERE i.exif_gps IS NOT NULL
ORDER BY p.annonce;
```

---

## 4. Purge des métadonnées et détection de robot

* **Purge avant republication :** la fonction de nettoyage retire les métadonnées EXIF et les informations annexes de l'image avant enregistrement du fichier de sortie.
* **Indicateurs sur le journal d'accès :**
  * Nombre total de requêtes par acteur (`IP` + `User-Agent`).
  * Débit maximal par minute.
  * Part des requêtes portant sur des images.
  * Nombre d'adresses interdites par `robots.txt` demandées.
* **Règle de détection :** signale le robot à partir de son comportement/signature tout en évitant de marquer les visiteurs humains normaux.

---

## 5. Vérification et publication Git

```bash
python -m pytest tests/test_securite.py -v
git status --short
git add docs/cybersecurite.md
git commit -m "Cybersecurite : documentation du volet (GPS/EXIF, purge et detection robot)"
git push -u origin LordLennyx
```
