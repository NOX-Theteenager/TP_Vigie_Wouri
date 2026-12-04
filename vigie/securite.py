"""Volet cybersécurité : images à risque et robot du 14 novembre.

    python -m vigie.securite gps                          # photos qui révèlent une position
    python -m vigie.securite nettoyer IMAGE... -o DOSSIER # retire toutes les métadonnées
    python -m vigie.espace journal                        # télécharge le journal (espace partenaire)
    python -m vigie.securite robot logs/acces-2026-11-14.log

Le journal est téléchargé dans l'espace partenaire, par HTTP : la Vigie ne lit pas les
fichiers du site. Le robots.txt est relu sur le site, par le Collecteur.
"""

import asyncio
import io
import logging
import re
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps
from protego import Protego

from . import base, config
from .collecte import Collecteur
from .erreurs import ErreurCollecte

journal = logging.getLogger("vigie.securite")


# --------------------------------------------------------------------------- photos avec GPS

def photos_gps(connexion) -> list[dict]:
    """Photos des annonces actuelles dont l'EXIF contient une position.

    Le site sert chaque photo en plusieurs tailles, qui gardent le même EXIF : elles sont
    regroupées en une ligne, avec le nombre de fichiers concernés.
    """
    lignes = connexion.execute(
        "SELECT p.annonce, coalesce(pa.nom, a.partenaire), i.exif_gps, coalesce(i.exif_appareil, ''),"
        "       count(DISTINCT i.url)"
        " FROM images_telechargees i"
        " JOIN photos p ON p.url = i.url"
        " JOIN annonces_actuelles a ON a.id = p.annonce"
        " LEFT JOIN partenaires pa ON pa.slug = a.partenaire"
        " WHERE i.exif_gps IS NOT NULL AND i.exif_gps != ''"
        " GROUP BY p.annonce, i.exif_gps, i.exif_appareil ORDER BY p.annonce").fetchall()
    resultat = []
    for annonce, partenaire, gps, appareil, fichiers in lignes:
        latitude, longitude = (float(x) for x in gps.split(","))
        resultat.append({"annonce": annonce, "partenaire": partenaire, "latitude": latitude,
                         "longitude": longitude, "appareil": appareil, "fichiers": fichiers})
    return resultat


# --------------------------------------------------------------------------- nettoyage

def nettoyer(source: Path, destination: Path) -> Path:
    """Réécrit l'image avec ses seuls pixels : ni EXIF, ni GPS, ni XMP, ni profil, ni commentaire.

    L'orientation EXIF est appliquée d'abord, sinon la photo republiée serait tournée.
    """
    with Image.open(source) as image:
        format_ = image.format or "PNG"
        image = ImageOps.exif_transpose(image)
        propre = Image.frombytes(image.mode, image.size, image.tobytes())
        if image.mode == "P":
            propre.putpalette(image.getpalette())
            if "transparency" in image.info:
                propre.info["transparency"] = image.info["transparency"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    provisoire = destination.with_name(f".{destination.name}.tmp")
    options = {"quality": 95} if format_ == "JPEG" else {}
    if format_ == "PNG" and "transparency" in propre.info:
        options["transparency"] = propre.info["transparency"]
    propre.save(provisoire, format=format_, **options)  # aucune métadonnée transmise
    provisoire.replace(destination)
    return destination


def metadonnees(chemin: Path) -> dict:
    """Ce qui subsiste dans un fichier image, pour les tests et la vérification."""
    with Image.open(chemin) as image:
        restes = {cle: True for cle in ("exif", "icc_profile", "xmp", "comment", "XML:com.adobe.xmp",
                                         "photoshop", "dpi") if cle in image.info}
        if len(image.getexif()):
            restes["exif"] = True
        restes.update({f"texte:{c}": True for c in getattr(image, "text", {})})
    return restes


# --------------------------------------------------------------------------- journal d'accès

LIGNE = re.compile(r'(?P<ip>\S+) \S+ \S+ \[(?P<date>[^\]]+)\] "(?P<methode>\S+) (?P<chemin>\S+)[^"]*" '
                   r'(?P<statut>\d{3}) (?P<octets>\S+) "(?P<referer>[^"]*)" "(?P<ua>[^"]*)"')
IMAGE = re.compile(r"\.(?:jpe?g|png|webp|gif)(?:\?|$)", re.IGNORECASE)
ROBOT_DECLARE = re.compile(r"bot|crawler|spider|slurp", re.IGNORECASE)

# Seuils. Un seul signe ne suffit pas : un bureau derrière une même adresse peut
# dépasser 60 requêtes par minute, mais il charge les styles et envoie un Referer.
DEBIT_MAX = 60            # requêtes par minute
PART_IMAGES = 0.5
PART_SANS_REFERER = 0.9
PAGES_MIN = 5             # pages vues avant de juger l'absence de styles
SIGNES_MIN = 3


@dataclass
class Visiteur:
    ip: str
    user_agent: str
    requetes: list = field(default_factory=list)

    def ajouter(self, date, chemin, statut, referer):
        self.requetes.append((date, chemin, statut, referer))

    def mesures(self, robots: Protego) -> dict:
        minutes = Counter(d.replace(second=0) for d, *_ in self.requetes)
        chemins = [c for _, c, *_ in self.requetes]
        images = sum(bool(IMAGE.search(c)) for c in chemins)
        styles = sum(c.startswith("/static/") or c.endswith((".css", ".js")) for c in chemins)
        interdites = [c for c in chemins if not robots.can_fetch(c, self.user_agent)]
        n = len(self.requetes)
        return {
            "ip": self.ip, "user_agent": self.user_agent, "requetes": n,
            "debit_max_minute": max(minutes.values()),
            "part_images": images / n,
            "requetes_interdites": len(interdites),
            "adresses_interdites": len(set(interdites)),
            "part_sans_referer": sum(r in ("", "-") for *_, r in self.requetes) / n,
            "pages": n - images - styles, "styles": styles,
            "reponses_429": sum(s == 429 for _, _, s, _ in self.requetes),
            "debut": min(d for d, *_ in self.requetes), "fin": max(d for d, *_ in self.requetes),
        }


def lire_journal(lignes) -> tuple[dict, int]:
    """{(ip, user-agent): Visiteur} ; le nombre de lignes illisibles est rendu à part."""
    visiteurs, illisibles = {}, 0
    for ligne in lignes:
        trouve = LIGNE.match(ligne)
        if not trouve:
            illisibles += ligne.strip() != ""
            continue
        cle = (trouve["ip"], trouve["ua"])
        visiteur = visiteurs.setdefault(cle, Visiteur(*cle))
        visiteur.ajouter(datetime.strptime(trouve["date"], "%d/%b/%Y:%H:%M:%S %z"), trouve["chemin"],
                         int(trouve["statut"]), trouve["referer"])
    return visiteurs, illisibles


def signes(m: dict) -> list[str]:
    trouves = []
    if m["adresses_interdites"]:
        trouves.append("adresses interdites par le robots.txt")
    if m["debit_max_minute"] >= DEBIT_MAX:
        trouves.append(f"plus de {DEBIT_MAX} requêtes par minute")
    if m["part_images"] >= PART_IMAGES:
        trouves.append("surtout des images")
    if m["pages"] >= PAGES_MIN and not m["styles"]:
        trouves.append("pages sans feuille de style ni script")
    if m["part_sans_referer"] >= PART_SANS_REFERER:
        trouves.append("jamais de Referer")
    return trouves


def detecter(lignes, robots_txt: str) -> dict:
    """Signale les visiteurs qui cumulent au moins SIGNES_MIN signes de robot."""
    robots = Protego.parse(robots_txt)
    visiteurs, illisibles = lire_journal(lignes)
    suspects, declares = [], []
    for visiteur in visiteurs.values():
        mesures = visiteur.mesures(robots)
        mesures["signes"] = signes(mesures)
        if len(mesures["signes"]) >= SIGNES_MIN:
            suspects.append(mesures)
        elif ROBOT_DECLARE.search(visiteur.user_agent):
            declares.append(mesures)
    suspects.sort(key=lambda m: -m["requetes"])
    return {"visiteurs": len(visiteurs), "illisibles": illisibles, "suspects": suspects, "declares": declares}


async def lire_robots(reglages, connexion) -> str:
    async with Collecteur(reglages, connexion) as vigie:
        reponse = await vigie.requete("GET", reglages.url_wouri + "/robots.txt")
    if reponse.status_code != 200:
        raise ErreurCollecte(f"robots.txt : statut {reponse.status_code}")
    return reponse.text


# --------------------------------------------------------------------------- affichage

def _tableau_gps(lignes) -> str:
    sortie = ["| Annonce | Partenaire | Latitude | Longitude | Appareil | Fichiers |", "|---|---|---|---|---|---|"]
    sortie += [f"| {l['annonce']} | {l['partenaire']} | {l['latitude']:.6f} | {l['longitude']:.6f} |"
               f" {l['appareil']} | {l['fichiers']} |" for l in lignes]
    return "\n".join(sortie)


def _rapport_robot(bilan) -> str:
    sortie = [f"{bilan['visiteurs']} visiteurs (adresse IP et User-Agent), "
              f"{bilan['illisibles']} lignes illisibles."]
    for m in bilan["suspects"]:
        sortie += ["", f"ROBOT : {m['ip']}", f"  User-Agent : {m['user_agent']}",
                   f"  de {m['debut']:%H:%M:%S} à {m['fin']:%H:%M:%S}",
                   f"  requêtes : {m['requetes']}", f"  débit maximal : {m['debit_max_minute']} par minute",
                   f"  part d'images : {100 * m['part_images']:.1f} %",
                   f"  adresses interdites demandées : {m['adresses_interdites']}"
                   f" ({m['requetes_interdites']} requêtes)",
                   f"  réponses 429 reçues : {m['reponses_429']}",
                   f"  signes : {', '.join(m['signes'])}"]
    for m in bilan["declares"]:
        sortie.append(f"Robot déclaré, non signalé : {m['ip']} {m['user_agent'][:60]} ({m['requetes']} requêtes,"
                      f" {m['adresses_interdites']} adresses interdites)")
    return "\n".join(sortie)


def main(arguments) -> int:
    commande, *reste = arguments or ["aide"]
    if commande == "nettoyer":
        if "-o" not in reste or reste.index("-o") == len(reste) - 1:
            print("usage : python -m vigie.securite nettoyer IMAGE... -o DOSSIER", file=sys.stderr)
            return 2
        i = reste.index("-o")
        dossier = Path(reste[i + 1])
        for source in map(Path, reste[:i] + reste[i + 2:]):
            cible = nettoyer(source, dossier / source.name)
            journal.info("%s -> %s, restes : %s", source, cible, metadonnees(cible) or "aucun")
        return 0
    reglages = config.charger()
    connexion = base.ouvrir(reglages.base)
    try:
        if commande == "gps":
            print(_tableau_gps(photos_gps(connexion)))
            return 0
        if commande == "robot" and reste:
            texte = Path(reste[0]).read_text(encoding="utf-8", errors="replace")
            robots = asyncio.run(lire_robots(reglages, connexion))
            bilan = detecter(texte.splitlines(), robots)
            print(_rapport_robot(bilan))
            return 0 if bilan["suspects"] else 1
        print(__doc__, file=sys.stderr)
        return 2
    except ErreurCollecte as erreur:
        journal.error("%s", erreur)
        return 1
    finally:
        connexion.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    sys.exit(main(sys.argv[1:]))
