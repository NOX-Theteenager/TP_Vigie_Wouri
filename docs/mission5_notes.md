# Mission 5 — Lecture des captures, prix affiché et volet IA

**Projet :** Vigie Wouri Marketplace (`G02`)
**Branche de travail :** `marvin`
**Outils :** Tesseract 5 (français), `pytesseract`, `Pillow`, SQLite

---

## 1. Le problème à résoudre

La modération ne lit que la base, alors que l'acheteur voit la page. Le prix d'un bandeau
« PROMO » n'existe que **dans l'image** (élément `canvas` ou photo) : il est absent du HTML.
La mission 5 lit donc ce prix **sur la capture de la mission 3**, comme le ferait l'œil de
l'acheteur, et le compare au prix saisi collecté en mission 2.

## 2. Exécution sur le site du groupe (`G02`, 30/11/2026)

| Étape | Commande | Résultat |
| :--- | :--- | :--- |
| Lecture des captures | `python -m vigie.lecture` | 147 captures lues en 2 min 30, 0 échec, 0 illisible |
| Prix lus | | 147 / 147 (24 sur un bandeau, 123 sur la ligne « Prix ») |
| Jetons visuels | | 147 / 147 enregistrés dans `controles` (source `visuel`) |
| Écarts de prix | | **9 annonces** : le bandeau affiche moins que le prix facturé |
| Photos presque identiques | (empreintes de la mission 4) | **8 paires**, soit 16 annonces |
| Total signalé | | **25 annonces suspectes** sur 147 |

### Les 9 écarts de prix (prix affiché − prix saisi)

| Annonce | Prix saisi | Prix affiché (bandeau) | Écart |
| :--- | ---: | ---: | ---: |
| A0025 | 23 500 | 21 500 | −2 000 |
| A0050 | 17 500 | 15 000 | −2 500 |
| A0053 | 20 500 | 18 000 | −2 500 |
| A0064 | 10 500 | 7 500 | −3 000 |
| A0088 | 14 500 | 11 500 | −3 000 |
| A0093 | 9 500 | 6 500 | −3 000 |
| A0104 | 25 000 | 23 500 | −1 500 |
| A0116 | 19 000 | 16 500 | −2 500 |
| A0121 | 17 500 | 16 000 | −1 500 |

Tous les écarts sont négatifs : l'acheteur voit un prix promotionnel plus bas que celui qu'il
paie. C'est la réclamation décrite dans le sujet.

### Les 8 paires de photos presque identiques

A0008 / A0111 · A0013 / A0131 · A0030 / A0034 · A0044 / A0066 · A0046 / A0090 ·
A0070 / A0119 · A0079 / A0118 · A0084 / A0136

Vérifié à l'œil sur A0079 : l'annonce « Les voix du Mont Cameroun » montre la couverture de
« La route du quartier », qui est la photo de A0118. L'acheteur recevrait un autre livre que
celui de la photo.

## 3. Volet IA : qualité de la lecture des prix

Échantillon de référence : `reference.csv`, **30 annonces** (les 24 à bandeau et 6 tirées au
hasard), prix relevés à la main par le groupe (Bechard, Marvin, Stéphane, Vicky).

| Prétraitement avant l'OCR | Prix justes | Taux |
| :--- | :---: | :---: |
| aucun (capture entière) | 18 / 30 | 60,0 % |
| recadrage sur la zone du prix | 27 / 30 | 90,0 % |
| recadrage + agrandissement × 2 | 26 / 30 | 86,7 % |
| **recadrage + agrandissement + binarisation** | **30 / 30** | **100,0 %** |

La Vigie utilise le dernier (`lecture.PRETRAITEMENT`). La binarisation (gris < 110 en noir,
le reste en blanc) efface les rayures jaunes du bandeau et ne garde que le texte bleu nuit.

### Matrice de confusion (annonce suspecte ou conforme)

| | Signalée par la Vigie | Non signalée |
| :--- | :---: | :---: |
| **Réellement suspecte** | 9 | 0 |
| **Réellement conforme** | 1 | 20 |

- **Précision** = 9 / 10 = **90 %**
- **Rappel** = 9 / 9 = **100 %**

**Analyse du faux positif.** C'est A0079, relevée « photo identique : non ». La Vigie la
signale pour sa photo, presque identique à celle de A0118 (§ 2). La vérification à l'œil
montre que la Vigie a raison et que le relevé initial a manqué la ressemblance : on ne voit
pas une photo dupliquée en regardant une seule annonce. Après correction du relevé par le
groupe, la matrice devient 10 / 0 / 0 / 20 (précision et rappel de 100 %).

## 4. Expérimentations et difficultés

1. **Détecter le bandeau par « pixel jaune »** : 71 captures sur 147 détectées, à cause des
   couvertures jaunes. **Solution** : le bandeau est rayé de deux jaunes précis,
   (255, 204, 0) et (255, 228, 110), qui doivent être présents ensemble : 24 bandeaux, tous réels.
2. **Marge de 8 pixels autour du bandeau** : A0032 et A0051 devenaient illisibles (des taches
   de la photo, binarisées, étaient lues comme des lettres). **Solution** : recadrage sans marge.
3. **Zéro pointé du jeton visuel** : A0123 lu `O0E522FA1` (9 caractères) au lieu de `0E522FA1`.
   La lettre O n'existant pas en hexadécimal, « O0 » est ramené à « 0 ». Une liste blanche
   de caractères hexadécimaux a été essayée : elle supprimait des zéros (7 jetons faux), rejetée.
4. **« ECFA »** : l'OCR lit parfois le F de FCFA comme un E ; les deux sont acceptés.
5. **Égalité entre prétraitements** sur un premier échantillon de 10 : l'évaluation choisissait
   le premier de la liste. **Solution** : à égalité, on garde celui déjà utilisé.

## 5. Points clés (Comprendre & S'évaluer)

- **Pourquoi lire l'image et pas décoder `data-v` ?** Le texte brouillé de `data-v` est
  décodable avec la clé de `annonce.js`, mais ce serait contourner la lecture visuelle
  demandée : la Vigie doit voir ce que voit l'acheteur.
- **Pourquoi deux jaunes ?** Une seule couleur est trop fréquente sur les couvertures ; la
  combinaison des deux est la signature du bandeau.
- **Pourquoi la binarisation aide-t-elle ?** Tesseract est entraîné sur du texte noir sur fond
  blanc ; les rayures diagonales créent de faux traits que la binarisation supprime.
- **Pourquoi relever à la main ?** Pour juger l'OCR, il faut une vérité qui ne vienne pas de l'OCR.
- **Précision et rappel** : la précision dit si les accusations sont justes (pas d'annonce
  honnête signalée à tort) ; le rappel dit si les tricheries sont toutes trouvées.
- **Une seconde exécution le même jour** ne crée pas de doublon : clé `(annonce, jour)` dans
  `verifications`, et un motif « photo presque identique » n'est jamais ajouté deux fois.

## 6. Tests

`tests/test_lecture.py` : 21 tests, sans le site, sur trois vraies captures (`tests/images/`) :
bandeau reconnu, prix lu, jeton visuel lu, statut, absence de doublon, photos presque
identiques (avec le schéma de la mission 4), matrice de confusion. Suite complète : **126 passed**.
