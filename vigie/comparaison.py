"""Section 6 : tableau modèle / OCR sur l'échantillon de référence.

    python -m vigie.comparaison [reference.csv]

Lit reference.csv (prix relevés à la main), les analyses du modèle déjà en base, et
relit les mêmes captures avec l'OCR de la mission 5 pour mesurer son temps.
"""

import csv
import os
import platform
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

from . import base, config, lecture
from .erreurs import ErreurCollecte
from .ollama import Ollama


def lire_reference(chemin: Path) -> dict[str, dict]:
    """{annonce: prix relevé et capture}. Une ligne sans prix relevé est ignorée."""
    if not chemin.exists():
        raise ErreurCollecte(f"{chemin.name} absent : le groupe doit d'abord relever les prix à la main")
    with chemin.open(encoding="utf-8-sig", newline="") as fichier:
        lignes = list(csv.DictReader(fichier))
    try:
        return {l["annonce"].strip(): {"prix": int(re.sub(r"\s", "", l["prix_affiche_releve"])),
                                       "capture": config.RACINE / l["capture"]}
                for l in lignes if l["prix_affiche_releve"].strip()}
    except (KeyError, ValueError, TypeError, AttributeError) as erreur:
        raise ErreurCollecte(
            f"{chemin.name} : colonnes attendues annonce, capture, prix_affiche_releve ({erreur!r})") from erreur


def prix_modele(connexion, modele):
    """Dernière analyse de la capture la plus récente : {annonce: (prix, duree_ms)}."""
    return {a: (p, d) for a, p, d in connexion.execute(
        "SELECT v.annonce, v.prix_affiche, v.duree_ms FROM analyses_vision v"
        " JOIN captures c ON c.annonce = v.annonce AND c.sha256 = v.sha256"
        " WHERE v.modele = ? AND c.date = (SELECT max(date) FROM captures WHERE annonce = c.annonce)",
        (modele,))}


def prix_ocr(reference):
    """Relit les mêmes captures avec l'OCR de la mission 5, pour le juger et le chronométrer."""
    lectures = {}
    for annonce, ligne in reference.items():
        if not ligne["capture"].is_file():
            continue  # comptée comme non lue
        with Image.open(ligne["capture"]) as image:
            image = image.convert("RGB")
            debut = time.perf_counter()
            prix = lecture.lire_prix(image).prix
            lectures[annonce] = (prix, (time.perf_counter() - debut) * 1000)
    if not lectures:
        raise ErreurCollecte("aucune capture de l'échantillon n'est sur cette machine")
    return lectures


def mesurer(reference, lectures):
    """Une annonce sans lecture compte comme une erreur."""
    justes = sum(a in lectures and lectures[a][0] == l["prix"] for a, l in reference.items())
    durees = [lectures[a][1] for a in reference if a in lectures and lectures[a][1] is not None]
    return justes, sum(durees) / len(durees) / 1000 if durees else None


def ligne(nom, reference, lectures):
    justes, duree = mesurer(reference, lectures)
    n = len(reference)
    temps = f"{duree:.1f} s" if duree is not None else "non mesuré"
    return f"| {nom} | {justes} / {n} ({100 * justes / n:.1f} %) | {temps} |"


def machine() -> str:
    processeur = platform.processor()
    memoire = ""
    if Path("/proc/cpuinfo").exists():
        if trouve := re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text()):
            processeur = trouve[1]
        octets = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        memoire = f", {octets / 2**30:.0f} Gio de mémoire"
    carte = "sans carte graphique NVIDIA"
    try:
        sortie = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                                capture_output=True, text=True, timeout=10)
        carte = sortie.stdout.strip() if sortie.returncode == 0 else carte
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return f"{processeur}{memoire}, {carte}, {platform.system()} {platform.release()}"


def tableau(connexion, reference, reglages, description) -> str:
    nom = reglages.modele_vision
    return "\n".join([
        f"Échantillon : {len(reference)} annonces.", "",
        "| Lecture | Prix correctement lus | Temps moyen par capture |", "|---|---|---|",
        ligne(f"Modèle {nom}", reference, prix_modele(connexion, nom)),
        ligne("OCR Tesseract (mission 5)", reference, prix_ocr(reference)), "",
        f"- Modèle : {description['nom']}, {description['parametres']} de paramètres,"
        f" {description['quantification']}, {description['octets'] / 1e9:.1f} Go",
        f"- Version : empreinte {description['empreinte'][:12]}, Ollama {description['ollama']}",
        f"- Machine : {machine()}"])


def main(arguments) -> int:
    reglages = config.charger()
    connexion = base.ouvrir(reglages.base)
    chemin = Path(arguments[0]) if arguments else config.RACINE / "reference.csv"
    try:
        reference = lire_reference(chemin)
        if not reference:
            raise ErreurCollecte(f"{chemin.name} est vide")
        with Ollama(reglages.url_ollama, reglages.modele_vision) as modele:
            print(tableau(connexion, reference, reglages, modele.description()))
        return 0
    except (ErreurCollecte, sqlite3.Error) as erreur:
        print(f"Erreur : {erreur}", file=sys.stderr)
        return 1
    finally:
        connexion.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
