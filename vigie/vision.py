"""Section 6 : lecture des captures par un modèle de vision local.

    python -m vigie.vision                  # captures pas encore analysées
    python -m vigie.vision A0001 A0003      # seulement celles-ci
    python -m vigie.vision --refaire        # recommence tout

Le modèle décrit, il ne décide pas : voir `verrouiller`.
"""

import hashlib
import logging
import sqlite3
import sys
import time
from pathlib import Path

from PIL import Image
from pydantic import ValidationError

from . import base, config
from .erreurs import ErreurCollecte
from .modele_vision import ReponseBandeau, ReponseFiche, ReponsePersonne, reunir
from .ollama import Ollama, OllamaIndisponible, ReponseInvalide

journal = logging.getLogger("vigie.vision")

ECHECS_DE_SUITE_MAX = 3  # au-delà, Ollama est sans doute arrêté
TABLES_AUTORISEES = {"analyses_vision", "rejets_vision"}

# Zones d'une capture de 2000 pixels de large (gauche, haut, droite, bas).
ZONE_FICHE = (1180, 0, 2000, 620)
ZONE_BANDEAU = (40, 40, 700, 340)
ZONE_PHOTOS = (40, 40, 1280, 1400)

CONSIGNE_FICHE = (
    "Copy exactly the French text. titre_lu: the bold title at the top (keep accents). "
    'prix_fiche: the whole bold line that starts with "Prix :", in CFA francs.')
CONSIGNE_BANDEAU = (
    "texte_bandeau: copy the text printed on the yellow rounded label in the top left corner. "
    'If there is no yellow label, answer "aucun".')
CONSIGNE_PERSONNE = (
    "Is there a cartoon person (round head with eyes, body, arms) in this image? "
    "Answer false when there are only books and geometric shapes.")


def verrouiller(connexion: sqlite3.Connection) -> None:
    """Interdit toute écriture hors des tables de la vision, par SQLite lui-même.

    Même un code défaillant, ou une réponse hostile du modèle, ne peut pas
    toucher au statut d'une annonce avec cette connexion.
    """
    lectures = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
                sqlite3.SQLITE_TRANSACTION}
    ecritures = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE}

    def autoriser(action, table, *_):
        permis = action in lectures or (action in ecritures and table in TABLES_AUTORISEES)
        return sqlite3.SQLITE_OK if permis else sqlite3.SQLITE_DENY

    connexion.set_authorizer(autoriser)


def decouper(image: Image.Image, zone) -> Image.Image:
    gauche, haut, droite, bas = zone
    return image.crop((gauche, haut, min(droite, image.width), min(bas, image.height)))


def analyser(image: Image.Image, modele: Ollama):
    """Trois questions, une seule analyse validée."""
    return reunir(
        modele.demander(decouper(image, ZONE_FICHE), CONSIGNE_FICHE, ReponseFiche),
        modele.demander(decouper(image, ZONE_BANDEAU), CONSIGNE_BANDEAU, ReponseBandeau),
        modele.demander(decouper(image, ZONE_PHOTOS), CONSIGNE_PERSONNE, ReponsePersonne))


def dernieres_captures(connexion, seulement=()) -> list[tuple[str, Path, str]]:
    """La capture la plus récente de chaque annonce du dernier jour collecté."""
    lignes = connexion.execute(
        "SELECT c.annonce, c.chemin, c.sha256 FROM captures c"
        " JOIN annonces_actuelles a ON a.id = c.annonce"
        " WHERE c.date = (SELECT max(date) FROM captures WHERE annonce = c.annonce)"
        " ORDER BY c.annonce").fetchall()
    return [(a, config.RACINE / c, s) for a, c, s in lignes if not seulement or a in seulement]


def ouvrir_capture(chemin: Path, sha256: str) -> Image.Image:
    octets = chemin.read_bytes()
    if hashlib.sha256(octets).hexdigest() != sha256:
        raise ErreurCollecte(f"{chemin.name} a changé depuis la capture (SHA-256 différent)")
    with Image.open(chemin) as image:
        return image.convert("RGB")


def tout_analyser(reglages, connexion, seulement=(), refaire=False, transport=None) -> dict:
    captures = dernieres_captures(connexion, seulement)
    if not captures:
        raise ErreurCollecte("aucune capture : lancer d'abord « python -m vigie.captures »")
    bilan = {"captures": len(captures), "analysees": 0, "deja": 0, "invalides": [], "echecs": []}
    verrouiller(connexion)
    with Ollama(reglages.url_ollama, reglages.modele_vision, transport=transport) as modele:
        empreinte = modele.description()["empreinte"]
        faites = {tuple(l) for l in connexion.execute(
            "SELECT annonce, sha256 FROM analyses_vision WHERE modele = ? AND empreinte = ?",
            (modele.modele, empreinte))}
        de_suite = 0
        for rang, (annonce, chemin, sha256) in enumerate(captures, 1):
            if (annonce, sha256) in faites and not refaire:
                bilan["deja"] += 1
                continue
            debut = time.monotonic()
            cle = {"annonce": annonce, "sha256": sha256, "modele": modele.modele, "empreinte": empreinte}
            try:
                analyse = analyser(ouvrir_capture(chemin, sha256), modele)
            except (ReponseInvalide, ValidationError) as erreur:
                # Réponse refusée : journalisée, et on passe à la suivante.
                motif = " ".join(str(erreur).split())[:500]
                journal.warning("%s : réponse invalide, %s", annonce, motif)
                base.inserer(connexion, "rejets_vision", {
                    **cle, "motif": motif, "reponse": getattr(erreur, "texte", "")[:2000],
                    "date": base.maintenant()})
                # Une analyse précédente serait périmée : on ne la garde pas à côté d'un rejet.
                connexion.execute(
                    "DELETE FROM analyses_vision WHERE annonce = ? AND sha256 = ? AND modele = ?",
                    (annonce, sha256, modele.modele))
                bilan["invalides"].append(annonce)
                de_suite = 0
            except (OllamaIndisponible, ErreurCollecte, OSError) as erreur:
                journal.error("%s : %s", annonce, erreur)
                bilan["echecs"].append(annonce)
                de_suite += isinstance(erreur, OllamaIndisponible)
                if de_suite >= ECHECS_DE_SUITE_MAX:
                    raise ErreurCollecte(f"arrêt après {de_suite} échecs de suite : Ollama est-il lancé ?")
            else:
                base.inserer(connexion, "analyses_vision", {
                    **cle, **analyse.model_dump(), "duree_ms": round((time.monotonic() - debut) * 1000),
                    "date": base.maintenant()})
                connexion.execute(
                    "DELETE FROM rejets_vision WHERE annonce = ? AND sha256 = ? AND modele = ?",
                    (annonce, sha256, modele.modele))
                bilan["analysees"] += 1
                de_suite = 0
            if rang % 10 == 0:
                journal.info("%d captures sur %d", rang, len(captures))
    journal.info("%(analysees)d analysées, %(deja)d déjà faites, invalides : %(invalides)s,"
                 " échecs : %(echecs)s", bilan)
    return bilan


def main(arguments) -> int:
    reglages = config.charger()
    connexion = base.ouvrir(reglages.base)
    refaire = "--refaire" in arguments
    try:
        bilan = tout_analyser(reglages, connexion, set(arguments) - {"--refaire"}, refaire)
        return 1 if bilan["echecs"] else 0
    except ErreurCollecte as erreur:
        journal.error("%s", erreur)
        return 1
    finally:
        connexion.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    sys.exit(main(sys.argv[1:]))
