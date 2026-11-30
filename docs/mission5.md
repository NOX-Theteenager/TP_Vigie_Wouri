# Mission 5 : lecture des captures (et volet IA)

    sudo apt install -y tesseract-ocr tesseract-ocr-fra   # une seule fois
    python -m vigie.lecture                  # toutes les captures du dernier jour
    python -m vigie.lecture A0003 A0025      # seulement celles-ci
    python -m vigie.evaluation_ocr preparer  # crée reference.csv, à remplir À LA MAIN
    python -m vigie.evaluation_ocr           # mesures sur reference.csv -> docs/resultats_mission5.md

La mission 3 doit avoir été lancée avant : les captures viennent de la table `captures`,
le prix saisi de la vue `annonces_actuelles`.

## Ce que l'on lit sur une capture

| Élément | Où | Pourquoi la capture |
|---|---|---|
| Bandeau « PROMO … FCFA » | `canvas.bandeau` ou dans la photo | absent du HTML : seul le rendu le montre |
| « Prix : … FCFA » | à droite de la photo | le prix vu par l'acheteur quand il n'y a pas de bandeau |
| « Contrôle visuel : XXXXXXXX » | en bas de la capture | jeton enregistré dans `controles` avec la source `visuel` |

Le texte brouillé de `data-v` n'est pas décodé : ce serait contourner la lecture visuelle demandée.

## Étapes, pour chaque capture

1. **Trouver le bandeau** : il est rayé de deux jaunes précis, (255, 204, 0) et (255, 228, 110).
   Les deux doivent être présents : une couverture jaune ne suffit pas.
2. **Zone du prix** : le bandeau s'il existe, sinon la ligne « Prix », repérée par
   `image_to_data` (positions des mots trouvés par Tesseract).
3. **Prétraitement** de la zone, puis OCR (`--psm 6` : un bloc de texte).
4. **Prix lu** : premier nombre suivi de « FCFA » (« ECFA » accepté : F lu E).
5. **Statut** : `conforme` si prix lu = prix saisi, `suspecte` sinon, `illisible` si rien n'est lu.
6. **Jeton visuel** : bas de la capture agrandi, puis OCR. « O0 » est ramené à « 0 » :
   la police dessine le zéro avec un point et la lettre O n'existe pas en hexadécimal.
7. **Photos presque identiques** : la mission 4 calcule l'empreinte perceptuelle (dHash, 64 bits)
   de chaque photo dans `images_telechargees(url, phash)` ; la table `photos` relie chaque photo
   à son annonce. Deux photos d'annonces différentes à 6 bits d'écart au plus (distance de
   Hamming) rendent les deux annonces suspectes.

Table produite :

    verifications(annonce, jour, prix_saisi, prix_lu, ecart, statut, motif, zone, capture)

Clé `(annonce, jour)` : une seconde exécution le même jour remplace, sans doublon.

## Prétraitements comparés (volet IA)

| Nom | Ce qu'il fait | Pourquoi |
|---|---|---|
| `aucun` | capture entière | référence : ce que donne l'OCR sans aide |
| `recadrage` | zone du prix seule | moins de texte parasite (titre de couverture, auteur) |
| `recadrage+agrandissement` | zone × 2 | Tesseract lit mieux des caractères d'au moins 30 pixels de haut |
| `recadrage+agrandissement+binarisation` | gris < 110 en noir, le reste en blanc | efface les rayures du bandeau, garde le texte bleu nuit |

La Vigie utilise `lecture.PRETRAITEMENT`, choisi d'après les mesures de
`docs/resultats_mission5.md`.

## Échantillon de référence

`reference.csv` liste 30 annonces : toutes celles à bandeau (les cas difficiles), complétées
par un tirage des autres (graine fixe, donc reproductible). **Un membre du groupe** ouvre
chaque capture et remplit :

- `prix_affiche_releve` : le prix qu'il voit (bandeau s'il y en a un) ;
- `photo_identique_autre_annonce` : oui ou non ;
- `releve_par` : son prénom.

Le programme ne remplit jamais ce fichier : il sert à le juger.

## Mesures

- **Taux de lecture** = prix lus égaux au relevé / annonces relevées, pour chaque prétraitement.
- **Matrice de confusion** : réalité (relevé à la main) contre statut de la Vigie.
  Une annonce `illisible` est comptée comme signalée : elle part chez la modération.
- **Précision** = VP / (VP + FP) : parmi les annonces signalées, combien le sont à raison.
- **Rappel** = VP / (VP + FN) : parmi les annonces réellement suspectes, combien sont trouvées.

## Difficultés rencontrées

- **Jaune trop large** : la première détection par « pixel jaune » trouvait 71 bandeaux sur 147,
  à cause des couvertures. La signature des deux jaunes exacts en trouve 24.
- **Marge autour du bandeau** : 8 pixels de photo binarisée ajoutaient des taches lues comme
  des lettres (A0032 et A0051 illisibles). Sans marge : lus.
- **Zéro pointé** : A0123 lu « O0E522FA1 » (9 caractères). Corrigé par la règle « O0 » → « 0 ».
  Une liste blanche des caractères hexadécimaux a été essayée : elle supprimait des zéros (7 jetons faux).

## Tests

`tests/test_lecture.py`, sans le site, sur trois vraies captures de `tests/images/` :
A0001 (sans bandeau), A0003 (bandeau égal au prix saisi), A0025 (bandeau à 21 500 FCFA pour
un prix saisi de 23 500 FCFA). Ils sont sautés si Tesseract n'est pas installé.

    python -m pytest -q tests/test_lecture.py
