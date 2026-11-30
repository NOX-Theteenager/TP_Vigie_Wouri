# Mission 5 — Lecture OCR des captures, vérification des prix et doublons perceptuels

**Projet :** Vigie Wouri Marketplace (`G02`)  
**Branche de travail :** `LordLennyx`  
**Fichiers concernés :** `vigie/verification.py`, `reference.csv`, `tests/test_verification.py`, `docs/mission5.md`

---

## 1. Objectifs de la Mission 5

La Mission 5 vérifie la cohérence des prix affichés visuellement sur les captures ou images d'annonces par rapport aux données saisies et repère les doublons visuels :

1. **OCR Tesseract (`extraire_texte_ocr` / `extraire_prix_ocr`)** avec prétraitement d'image (`gris_contraste`, `binaire`, `brut`) et extraction des montants numériques.
2. **Persistance dans `verifications` (`verifier_annonces_ocr`)** : comparaison au prix saisi, calcul de l'écart relatif et qualification des anomalies de prix (`anomalie_prix`, `coherent`, `illisible`, `sans_capture`).
3. **Jeu de référence manuel (`reference.csv`)** : relevé manuel sur **au moins 30 annonces** pour mesurer le taux de lecture OCR et la détection des anomalies (`evaluer_reference`).
4. **Détection des doublons visuels (`detecter_doublons_perceptuels`)** : comparaison des empreintes perceptuelles (`phash` / `dhash`) via la distance de Hamming.

---

## 2. Commandes d'exécution et de validation

```bash
python -m pytest tests/test_verification.py -v
python3 -m vigie.verification --limite 20
