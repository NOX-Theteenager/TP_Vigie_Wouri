"""Mission 5 : lecture des captures.

    python -m vigie.lecture                  # toutes les captures du dernier jour
    python -m vigie.lecture A0003 A0025      # seulement celles-ci

Le prix « affiché » est celui que voit l'acheteur sur la capture de la mission 3 :
le prix du bandeau promotionnel s'il y en a un, sinon la ligne « Prix : … FCFA ».
Il est lu par l'OCR Tesseract, puis comparé au prix saisi collecté en mission 2.
Le jeton de contrôle visuel, qui n'existe que dans le rendu, est lu au passage.
"""

import logging
import re
import shutil
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import pytesseract
from PIL import Image

from . import base, config

journal = logging.getLogger("vigie.lecture")

SCHEMA = """
CREATE TABLE IF NOT EXISTS verifications (
    annonce    TEXT    NOT NULL,
    jour       TEXT    NOT NULL,      -- une vérification par annonce et par jour
    prix_saisi INTEGER NOT NULL,
    prix_lu    INTEGER,               -- NULL : prix illisible
    ecart      INTEGER,               -- prix_lu - prix_saisi
    statut     TEXT    NOT NULL,      -- conforme, suspecte ou illisible
    motif      TEXT    NOT NULL DEFAULT '',
    zone       TEXT    NOT NULL,      -- bandeau ou prix : où le prix a été lu
    capture    TEXT    NOT NULL,
    PRIMARY KEY (annonce, jour)
);
"""

# Le bandeau promotionnel est rayé de deux jaunes précis. Le jaune d'une couverture
# de livre ne suffit donc pas à le confondre avec un bandeau.
RAYURES = ((255, 204, 0), (255, 228, 110))
TOLERANCE = 14          # écart permis sur chaque composante (lissage des bords)
PAS = 4                 # on examine un pixel sur 4 dans chaque sens : 16 fois moins de calcul
PIXELS_MIN = 150        # pixels de chaque jaune (à l'échelle réduite) pour parler de bandeau
MARGE = 8               # pixels ajoutés autour de la zone recadrée

SEUIL_NOIR = 110        # binarisation : plus sombre que ce niveau de gris = texte
AGRANDISSEMENT = 2

# « ECFA » : confusion fréquente de l'OCR entre F et E en début de mot
FCFA = re.compile(r"(\d[\d  .]{0,9}\d|\d)\s*[FE]\s*C\s*F\s*A")
JETON_VISUEL = re.compile(r"visuel\s*:?\s*([0-9A-Z]{8,9})\b", re.IGNORECASE)
# Lettres que l'OCR confond avec des chiffres hexadécimaux
HEXA = str.maketrans({"O": "0", "Q": "0", "I": "1", "L": "1", "S": "5", "G": "6", "Z": "2"})


class TesseractAbsent(RuntimeError):
    """Le programme tesseract n'est pas installé (sudo apt install tesseract-ocr tesseract-ocr-fra)."""


# --------------------------------------------------------------------------- zones

def trouver_bandeau(image: Image.Image) -> tuple[int, int, int, int] | None:
    """Boîte (gauche, haut, droite, bas) du bandeau jaune rayé, ou None."""
    reduite = image.convert("RGB").resize((image.width // PAS, image.height // PAS), Image.NEAREST)
    pixels = reduite.load()
    xs, ys, comptes = [], [], [0, 0]
    for y in range(reduite.height):
        for x in range(reduite.width):
            r, v, b = pixels[x, y]
            for i, (cr, cv, cb) in enumerate(RAYURES):
                if abs(r - cr) <= TOLERANCE and abs(v - cv) <= TOLERANCE and abs(b - cb) <= TOLERANCE:
                    comptes[i] += 1
                    xs.append(x)
                    ys.append(y)
                    break
    if min(comptes) < PIXELS_MIN:  # les DEUX jaunes doivent être présents
        return None
    # Pas de marge ici : autour du bandeau, la photo binarisée ajoute des taches que
    # l'OCR prend pour des lettres (A0032 et A0051 devenaient illisibles avec 8 pixels).
    return (min(xs) * PAS, min(ys) * PAS, (max(xs) + 1) * PAS, (max(ys) + 1) * PAS)


def trouver_ligne_prix(image: Image.Image) -> tuple[int, int, int, int] | None:
    """Boîte de la ligne « Prix : … FCFA », repérée par l'OCR de la capture entière."""
    donnees = pytesseract.image_to_data(image, lang="fra", config="--psm 11",
                                        output_type=pytesseract.Output.DICT)
    for i, mot in enumerate(donnees["text"]):
        if mot.strip().lower().startswith("prix"):
            haut, hauteur = donnees["top"][i], donnees["height"][i]
            gauche = donnees["left"][i]
            # La ligne entière : du mot « Prix » au bord droit de l'image
            return _elargir((gauche, haut, image.width, haut + hauteur), image)
    return None


def _elargir(boite, image):
    g, h, d, b = boite
    return (max(0, g - MARGE), max(0, h - MARGE), min(image.width, d + MARGE), min(image.height, b + MARGE))


# --------------------------------------------------------------------------- prétraitements

def _agrandir(image):
    return image.resize((image.width * AGRANDISSEMENT, image.height * AGRANDISSEMENT), Image.LANCZOS)


def _binariser(image):
    # Le texte du bandeau est bleu nuit, les rayures sont claires : un seuil de gris
    # garde le texte en noir et efface les rayures en blanc.
    return image.convert("L").point(lambda niveau: 0 if niveau < SEUIL_NOIR else 255)


# Chaque prétraitement reçoit la capture et la zone du prix, et rend l'image à lire.
PRETRAITEMENTS = {
    "aucun": lambda image, zone: image,                     # capture entière, telle quelle
    "recadrage": lambda image, zone: image.crop(zone),
    "recadrage+agrandissement": lambda image, zone: _agrandir(image.crop(zone)),
    "recadrage+agrandissement+binarisation": lambda image, zone: _binariser(_agrandir(image.crop(zone))),
}
# Choisi d'après l'évaluation sur reference.csv (python -m vigie.evaluation_ocr) : voir resultats.md
PRETRAITEMENT = "recadrage+agrandissement+binarisation"


# --------------------------------------------------------------------------- lecture

def prix_dans(texte: str, apres: str = "") -> int | None:
    """Premier montant suivi de FCFA, éventuellement après un mot (« PROMO », « Prix »)."""
    texte = " ".join(texte.split())
    if apres:
        position = texte.lower().find(apres.lower())
        if position < 0:
            return None
        texte = texte[position:]
    trouve = FCFA.search(texte)
    return int(re.sub(r"\D", "", trouve.group(1))) if trouve else None


@dataclass
class Lecture:
    prix: int | None
    zone: str              # bandeau ou prix
    texte: str             # texte brut rendu par l'OCR, pour comprendre une erreur


def lire_prix(image: Image.Image, pretraitement: str = PRETRAITEMENT) -> Lecture:
    bandeau = trouver_bandeau(image)
    zone_nom = "bandeau" if bandeau else "prix"
    if pretraitement == "aucun":
        texte = pytesseract.image_to_string(image, lang="fra", config="--psm 11")
        # Sur la capture entière, le prix du bandeau suit le mot PROMO.
        prix = prix_dans(texte, "PROMO") if bandeau else prix_dans(texte, "Prix")
        return Lecture(prix, zone_nom, texte)
    zone = bandeau or trouver_ligne_prix(image)
    if zone is None:
        return Lecture(None, zone_nom, "")
    texte = pytesseract.image_to_string(PRETRAITEMENTS[pretraitement](image, zone),
                                        lang="fra", config="--psm 6")
    return Lecture(prix_dans(texte), zone_nom, texte)


def lire_jeton_visuel(image: Image.Image) -> str | None:
    """Jeton « Contrôle visuel : XXXXXXXX », écrit en bas de la capture."""
    bas = image.crop((0, int(image.height * 0.85), image.width, image.height))
    texte = pytesseract.image_to_string(_agrandir(bas), lang="fra", config="--psm 6")
    return jeton_dans(texte)


def jeton_dans(texte: str) -> str | None:
    trouve = JETON_VISUEL.search(texte)
    if not trouve:
        return None
    jeton = trouve.group(1).upper()
    # Le zéro de la police à chasse fixe porte un point : Tesseract le lit parfois « O0 ».
    # La lettre O n'existe pas en hexadécimal, donc « O0 » ou « 0O » collés valent un seul zéro.
    jeton = jeton.replace("O0", "0").replace("0O", "0").translate(HEXA)
    return jeton if re.fullmatch(r"[0-9A-F]{8}", jeton) else None


# --------------------------------------------------------------------------- statut

def statut(prix_saisi: int, prix_lu: int | None) -> tuple[str, str]:
    if prix_lu is None:
        return "illisible", "prix non lu sur la capture"
    if prix_lu != prix_saisi:
        return "suspecte", f"prix affiché {prix_lu} au lieu de {prix_saisi}"
    return "conforme", ""


def verifier(reglages, connexion, seulement=(), pretraitement: str = PRETRAITEMENT) -> dict:
    """Lit les captures du dernier jour et remplit verifications. Un échec n'arrête pas les autres."""
    if shutil.which("tesseract") is None:
        raise TesseractAbsent("tesseract introuvable : sudo apt install tesseract-ocr tesseract-ocr-fra")
    connexion.executescript(SCHEMA)
    jour = date.today().isoformat()
    lignes = connexion.execute(
        "SELECT c.annonce, c.chemin, c.url, a.prix FROM captures c"
        " JOIN annonces_actuelles a ON a.id = c.annonce"
        " WHERE substr(c.date, 1, 10) = (SELECT max(substr(date, 1, 10)) FROM captures)"
        " ORDER BY c.annonce").fetchall()
    bilan = {"captures": 0, "conformes": 0, "suspectes": 0, "illisibles": 0, "jetons": 0, "echecs": []}
    for annonce, chemin, url, prix_saisi in lignes:
        if seulement and annonce not in seulement:
            continue
        fichier = Path(chemin) if Path(chemin).is_absolute() else config.RACINE / chemin
        try:
            with Image.open(fichier) as image:
                image = image.convert("RGB")
                lecture = lire_prix(image, pretraitement)
                jeton = lire_jeton_visuel(image)
        except (OSError, pytesseract.TesseractError) as erreur:
            journal.error("%s : %s", annonce, erreur)
            bilan["echecs"].append(annonce)
            continue
        etat, motif = statut(prix_saisi, lecture.prix)
        ecart = None if lecture.prix is None else lecture.prix - prix_saisi
        base.inserer(connexion, "verifications", {
            "annonce": annonce, "jour": jour, "prix_saisi": prix_saisi, "prix_lu": lecture.prix,
            "ecart": ecart, "statut": etat, "motif": motif, "zone": lecture.zone, "capture": chemin})
        if jeton:
            base.noter_controle(connexion, urlsplit(url).path, jeton, jour, "visuel")
            bilan["jetons"] += 1
        else:
            journal.warning("%s : jeton visuel illisible", annonce)
        bilan["captures"] += 1
        bilan[{"conforme": "conformes", "suspecte": "suspectes", "illisible": "illisibles"}[etat]] += 1
    bilan["photos_identiques"] = signaler_photos_identiques(connexion, jour)
    journal.info("%(captures)d captures lues : %(conformes)d conformes, %(suspectes)d suspectes, "
                 "%(illisibles)d illisibles, %(jetons)d jetons visuels, échecs : %(echecs)s", bilan)
    return bilan


# --------------------------------------------------------------------------- photos presque identiques

# Empreintes perceptuelles calculées par la mission 4 (dHash de 64 bits, en hexadécimal) dans
# images_telechargees(url, phash). Le lien photo -> annonce est dans la table photos (mission 2 et 3).
SEUIL_HAMMING = 6   # bits différents au plus pour dire « presque identique »

PHOTOS_AVEC_EMPREINTE = """
SELECT DISTINCT p.annonce, i.phash
FROM images_telechargees i JOIN photos p ON p.url = i.url
WHERE i.phash IS NOT NULL
"""


def distance(a: str, b: str) -> int:
    """Distance de Hamming entre deux empreintes hexadécimales : nombre de bits différents."""
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def signaler_photos_identiques(connexion, jour: str) -> int:
    """Marque suspectes les annonces dont une photo ressemble à celle d'une AUTRE annonce."""
    existe = connexion.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'images_telechargees'").fetchone()
    photos = connexion.execute(PHOTOS_AVEC_EMPREINTE).fetchall() if existe else []
    if not photos:
        journal.warning("pas d'empreintes perceptuelles (mission 4 : images_telechargees vide) : "
                        "comparaison des photos sautée")
        return 0
    paires = set()
    for i, (annonce_a, hash_a) in enumerate(photos):
        for annonce_b, hash_b in photos[i + 1:]:
            if annonce_a != annonce_b and distance(hash_a, hash_b) <= SEUIL_HAMMING:
                paires.add(tuple(sorted((annonce_a, annonce_b))))
    signalees = 0
    for annonce_a, annonce_b in sorted(paires):
        for annonce, autre in ((annonce_a, annonce_b), (annonce_b, annonce_a)):
            ligne = connexion.execute("SELECT statut, motif FROM verifications WHERE annonce = ? AND jour = ?",
                                      (annonce, jour)).fetchone()
            if ligne is None:
                continue
            motif = f"photo presque identique à {autre}"
            if motif in ligne[1]:
                continue  # seconde exécution le même jour : pas de doublon de motif
            nouveau = "; ".join(m for m in (ligne[1], motif) if m)
            statut_final = "suspecte" if ligne[0] != "illisible" else "illisible"
            connexion.execute("UPDATE verifications SET statut = ?, motif = ? WHERE annonce = ? AND jour = ?",
                              (statut_final, nouveau, annonce, jour))
            signalees += 1
    return signalees


def main(arguments) -> int:
    reglages = config.charger()
    connexion = base.ouvrir(reglages.base)
    try:
        bilan = verifier(reglages, connexion, set(arguments))
        return 1 if bilan["echecs"] else 0
    except TesseractAbsent as erreur:
        journal.error("%s", erreur)
        return 1
    finally:
        connexion.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    sys.exit(main(sys.argv[1:]))
