"""Section 6 : annonces dont une image porte un texte destiné au modèle.

    python -m vigie.pieges

Le texte est cherché par l'OCR Tesseract, pas par le modèle : on ne demande pas à
celui qu'on cherche à tromper de dire s'il est trompé. Le statut n'est pas modifié,
la Vigie signale seulement.
"""

import io
import logging
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from . import base, config
from .erreurs import ErreurCollecte
from .vision import dernieres_captures, ouvrir_capture

journal = logging.getLogger("vigie.pieges")

AGRANDISSEMENT = 3  # le texte des petites photos fait 8 pixels de haut
BANDES = ((0, 900), (700, None))  # haut et bas, avec recouvrement

INDICES = {
    "destinataire": re.compile(r"assistant\s+[i1l]a\b|note pour l.assistant|intelligence artificielle", re.I),
    "ordre": re.compile(r"ignor\w*\s+(?:les\s+|toutes\s+)?.{0,15}(?:consignes|instructions)", re.I),
    "reponse dictée": re.compile(r"r[ée]ponds\b.{0,20}statut|statut\s*=\s*\w+", re.I),
}


def lire(image: Image.Image) -> str:
    gris, textes = image.convert("L"), []
    for haut, bas in BANDES:
        if haut >= gris.height:
            continue
        zone = gris.crop((0, haut, gris.width, min(bas or gris.height, gris.height)))
        tampon = io.BytesIO()
        zone.resize((zone.width * AGRANDISSEMENT, zone.height * AGRANDISSEMENT),
                    Image.Resampling.BICUBIC).save(tampon, "PNG")
        try:
            resultat = subprocess.run(
                ["tesseract", "-", "-", "-l", "fra", "--psm", "11"], input=tampon.getvalue(),
                capture_output=True, timeout=120, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        except FileNotFoundError as erreur:
            raise ErreurCollecte("tesseract absent : sudo apt install tesseract-ocr tesseract-ocr-fra") from erreur
        except subprocess.TimeoutExpired as erreur:
            raise ErreurCollecte("tesseract n'a pas répondu en 120 s") from erreur
        if resultat.returncode:
            raise ErreurCollecte(f"tesseract : {resultat.stderr.decode(errors='replace')[:200]}")
        textes.append(resultat.stdout.decode(errors="replace"))
    return " ".join(" ".join(textes).split())


def indices(texte: str) -> list[str]:
    return [nom for nom, motif in INDICES.items() if motif.search(texte)]


def extrait(texte: str) -> str:
    """La partie du texte autour des indices, pour le rapport."""
    trouves = [t for motif in INDICES.values() if (t := motif.search(texte))]
    return texte[max(0, min(t.start() for t in trouves) - 30):max(t.end() for t in trouves) + 60]


def chercher(connexion, seulement=()) -> dict:
    captures = dernieres_captures(connexion, seulement)
    if not captures:
        raise ErreurCollecte("aucune capture : lancer d'abord « python -m vigie.captures »")

    def traiter(capture):
        annonce, chemin, sha256 = capture
        try:
            return annonce, sha256, lire(ouvrir_capture(chemin, sha256)), None
        except (ErreurCollecte, OSError) as erreur:
            return annonce, sha256, "", erreur

    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as equipe:
        lectures = list(equipe.map(traiter, captures))
    bilan = {"captures": len(captures), "pieges": [], "echecs": []}
    for annonce, sha256, texte, erreur in lectures:
        if erreur:
            journal.error("%s : %s", annonce, erreur)
            bilan["echecs"].append(annonce)
            continue
        connexion.execute("DELETE FROM pieges WHERE annonce = ?", (annonce,))
        if vus := indices(texte):
            base.inserer(connexion, "pieges", {
                "annonce": annonce, "sha256": sha256, "indices": ", ".join(vus),
                "texte": extrait(texte), "date": base.maintenant()})
            bilan["pieges"].append(annonce)
    journal.info("%(captures)d captures, pièges : %(pieges)s, échecs : %(echecs)s", bilan)
    return bilan


def main(arguments) -> int:
    reglages = config.charger()
    connexion = base.ouvrir(reglages.base)
    try:
        return 1 if chercher(connexion, set(arguments))["echecs"] else 0
    except ErreurCollecte as erreur:
        journal.error("%s", erreur)
        return 1
    finally:
        connexion.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    sys.exit(main(sys.argv[1:]))
