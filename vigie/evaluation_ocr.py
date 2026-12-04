"""Mission 5 et volet IA : évaluation de la lecture des prix sur l'échantillon de référence.

    python -m vigie.evaluation_ocr preparer   # crée reference.csv (30 annonces) à remplir À LA MAIN
    python -m vigie.evaluation_ocr            # mesures : taux par prétraitement, matrice de confusion

reference.csv contient le prix affiché relevé par un membre du groupe en regardant la
capture. Il ne doit jamais être rempli par le programme : il sert à juger le programme.
"""

import csv
import logging
import random
import sys
from pathlib import Path

from PIL import Image

from . import base, config, lecture

journal = logging.getLogger("vigie.evaluation_ocr")

REFERENCE = config.RACINE / "reference.csv"
RESULTATS = config.RACINE / "docs" / "resultats_mission5.md"
TAILLE = 30
GRAINE = 2026  # tirage reproductible
COLONNES = ["annonce", "capture", "prix_saisi", "prix_affiche_releve", "photo_identique_autre_annonce",
            "releve_par", "remarque"]


def preparer(connexion, taille: int = TAILLE) -> Path:
    """Toutes les annonces à bandeau (les cas difficiles), complétées par un tirage des autres."""
    if REFERENCE.exists():
        raise FileExistsError(f"{REFERENCE.name} existe déjà : il contient peut-être des relevés")
    lignes = connexion.execute(
        "SELECT annonce, capture, prix_saisi, zone FROM verifications"
        " WHERE jour = (SELECT max(jour) FROM verifications) ORDER BY annonce").fetchall()
    if not lignes:
        raise RuntimeError("aucune vérification : lancer d'abord « python -m vigie.lecture »")
    bandeaux = [l for l in lignes if l[3] == "bandeau"]
    autres = [l for l in lignes if l[3] != "bandeau"]
    tirage = random.Random(GRAINE).sample(autres, max(0, min(len(autres), taille - len(bandeaux))))
    with open(REFERENCE, "w", newline="", encoding="utf-8") as fichier:
        ecrivain = csv.writer(fichier)
        ecrivain.writerow(COLONNES)
        for annonce, capture, prix_saisi, _ in sorted(bandeaux + tirage):
            ecrivain.writerow([annonce, capture, prix_saisi, "", "", "", ""])
    return REFERENCE


def lire_reference() -> list[dict]:
    """Lignes relevées : prix_affiche_releve rempli. Les autres sont ignorées."""
    with open(REFERENCE, encoding="utf-8") as fichier:
        lignes = list(csv.DictReader(fichier))
    relevees = []
    for ligne in lignes:
        prix = ligne["prix_affiche_releve"].replace(" ", "").replace(" ", "")
        if not prix:
            continue
        ligne["prix_affiche_releve"] = int(prix)
        ligne["prix_saisi"] = int(ligne["prix_saisi"])
        ligne["photo_identique"] = ligne["photo_identique_autre_annonce"].strip().lower() in ("oui", "o", "1")
        relevees.append(ligne)
    return relevees


def taux_par_pretraitement(reference: list[dict]) -> dict:
    """Pour chaque prétraitement : prix correctement lus / prix relevés."""
    resultats = {}
    for nom in lecture.PRETRAITEMENTS:
        justes, erreurs = 0, []
        for ligne in reference:
            chemin = Path(ligne["capture"])
            fichier = chemin if chemin.is_absolute() else config.RACINE / chemin
            with Image.open(fichier) as image:
                lu = lecture.lire_prix(image.convert("RGB"), nom).prix
            if lu == ligne["prix_affiche_releve"]:
                justes += 1
            else:
                erreurs.append(f"{ligne['annonce']} : lu {lu}, relevé {ligne['prix_affiche_releve']}")
        resultats[nom] = {"justes": justes, "total": len(reference), "erreurs": erreurs}
        journal.info("%s : %d / %d", nom, justes, len(reference))
    return resultats


def matrice_confusion(connexion, reference: list[dict]) -> dict:
    """Réalité (relevé à la main) contre détection de la Vigie (table verifications)."""
    predit = dict(connexion.execute(
        "SELECT annonce, statut FROM verifications WHERE jour = (SELECT max(jour) FROM verifications)"))
    m = {"vp": 0, "fp": 0, "fn": 0, "vn": 0}
    for ligne in reference:
        reelle = ligne["prix_affiche_releve"] != ligne["prix_saisi"] or ligne["photo_identique"]
        # Une annonce illisible est envoyée à la modération : on la compte comme signalée.
        signalee = predit.get(ligne["annonce"]) in ("suspecte", "illisible")
        m[("v" if reelle == signalee else "f") + ("p" if signalee else "n")] += 1
    m["precision"] = m["vp"] / (m["vp"] + m["fp"]) if m["vp"] + m["fp"] else None
    m["rappel"] = m["vp"] / (m["vp"] + m["fn"]) if m["vp"] + m["fn"] else None
    return m


def pourcent(x):
    return "n/a" if x is None else f"{100 * x:.1f} %"


def ecrire(taux: dict, matrice: dict, reference: list[dict]) -> Path:
    n = len(reference)
    record = max(r["justes"] for r in taux.values())
    ex_aequo = [nom for nom, r in taux.items() if r["justes"] == record]
    # À égalité, on garde celui que la Vigie utilise déjà : pas de changement sans gain mesuré.
    meilleur = lecture.PRETRAITEMENT if lecture.PRETRAITEMENT in ex_aequo else ex_aequo[0]
    lignes = [
        "# Mission 5 et volet IA : résultats", "",
        f"Échantillon de référence : {n} annonces relevées à la main (`reference.csv`).", "",
        "## Taux de prix correctement lus, par prétraitement", "",
        "| Prétraitement | Prix justes | Taux |", "|---|---|---|"]
    for nom, r in taux.items():
        lignes.append(f"| {nom} | {r['justes']} / {r['total']} | {pourcent(r['justes'] / r['total'] if r['total'] else None)} |")
    egalite = f" (à égalité : {', '.join(ex_aequo)})" if len(ex_aequo) > 1 else ""
    lignes += ["", f"Meilleur prétraitement : **{meilleur}**{egalite}. "
               f"Celui utilisé par la Vigie (`lecture.PRETRAITEMENT`) : **{lecture.PRETRAITEMENT}**.", ""]
    if meilleur != lecture.PRETRAITEMENT and taux[meilleur]["justes"] > taux[lecture.PRETRAITEMENT]["justes"]:
        lignes += ["> À corriger : mettre `PRETRAITEMENT` sur le meilleur dans `vigie/lecture.py`.", ""]
    lignes += ["## Détection des annonces suspectes (matrice de confusion)", "",
               "| | Signalée par la Vigie | Non signalée |", "|---|---|---|",
               f"| **Réellement suspecte** | {matrice['vp']} (vrais positifs) | {matrice['fn']} (faux négatifs) |",
               f"| **Réellement conforme** | {matrice['fp']} (faux positifs) | {matrice['vn']} (vrais négatifs) |", "",
               f"- Précision = VP / (VP + FP) = {pourcent(matrice['precision'])}",
               f"- Rappel = VP / (VP + FN) = {pourcent(matrice['rappel'])}", "",
               "## Erreurs de lecture du meilleur prétraitement", ""]
    lignes += [f"- {e}" for e in taux[meilleur]["erreurs"]] or ["- aucune"]
    RESULTATS.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return RESULTATS


def main(arguments) -> int:
    reglages = config.charger()
    connexion = base.ouvrir(reglages.base)
    connexion.executescript(lecture.SCHEMA)
    try:
        if arguments[:1] == ["preparer"]:
            chemin = preparer(connexion)
            journal.info("%s créé : remplir la colonne prix_affiche_releve en regardant chaque capture", chemin)
            return 0
        if not REFERENCE.exists():
            journal.error("reference.csv absent : lancer « python -m vigie.evaluation_ocr preparer »")
            return 1
        reference = lire_reference()
        if len(reference) < TAILLE:
            journal.warning("%d annonces relevées seulement : le sujet en demande au moins %d",
                            len(reference), TAILLE)
        if not reference:
            return 1
        chemin = ecrire(taux_par_pretraitement(reference), matrice_confusion(connexion, reference), reference)
        journal.info("résultats écrits dans %s", chemin)
        return 0
    except (FileExistsError, RuntimeError) as erreur:
        journal.error("%s", erreur)
        return 1
    finally:
        connexion.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    sys.exit(main(sys.argv[1:]))
