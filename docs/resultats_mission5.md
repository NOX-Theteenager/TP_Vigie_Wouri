# Mission 5 et volet IA : résultats

Échantillon de référence : 30 annonces relevées à la main (`reference.csv`).

## Taux de prix correctement lus, par prétraitement

| Prétraitement | Prix justes | Taux |
|---|---|---|
| aucun | 18 / 30 | 60.0 % |
| recadrage | 27 / 30 | 90.0 % |
| recadrage+agrandissement | 26 / 30 | 86.7 % |
| recadrage+agrandissement+binarisation | 30 / 30 | 100.0 % |

Meilleur prétraitement : **recadrage+agrandissement+binarisation**. Celui utilisé par la Vigie (`lecture.PRETRAITEMENT`) : **recadrage+agrandissement+binarisation**.

## Détection des annonces suspectes (matrice de confusion)

| | Signalée par la Vigie | Non signalée |
|---|---|---|
| **Réellement suspecte** | 10 (vrais positifs) | 0 (faux négatifs) |
| **Réellement conforme** | 0 (faux positifs) | 20 (vrais négatifs) |

- Précision = VP / (VP + FP) = 100.0 %
- Rappel = VP / (VP + FN) = 100.0 %

## Erreurs de lecture du meilleur prétraitement

- aucune
