"""Volet ASI : mesures, miniatures, purge, sauvegarde et contrôle de la collecte.

    python -m vigie.asi mesurer [--depuis AAAA-MM-JJ]   # fichiers, octets, 304 et volume économisé
    python -m vigie.asi miniatures                      # vignettes des captures pour le rapport
    python -m vigie.asi purger [--appliquer]            # par défaut, n'efface rien : affiche
    python -m vigie.asi sauvegarder                     # copie cohérente de la base
    python -m vigie.asi controler                       # code 1 si la collecte du jour a échoué

Tous les chemins partent de la racine du projet et de la base indiquée dans .env.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from PIL import Image

from . import base, config
from .config import RACINE

DOSSIERS = ("captures", "images", "rapports", "logs", "sauvegardes")
SAUVEGARDES_GARDEES = 14
RETENTION_JOURS = 30


# --------------------------------------------------------------------------- mesures

def mesurer_stockage(racine: Path = RACINE, base_sqlite: Path | None = None) -> dict:
    """Nombre et taille des fichiers produits, par dossier."""
    details, total_fichiers, total_octets = {}, 0, 0
    for nom in DOSSIERS:
        fichiers = [p for p in (racine / nom).rglob("*") if p.is_file()] if (racine / nom).exists() else []
        octets = sum(p.stat().st_size for p in fichiers)
        details[nom] = {"fichiers": len(fichiers), "octets": octets, "mo": round(octets / 2**20, 2)}
        total_fichiers += len(fichiers)
        total_octets += octets
    if base_sqlite and base_sqlite.exists():
        octets = base_sqlite.stat().st_size
        details["base"] = {"fichiers": 1, "octets": octets, "mo": round(octets / 2**20, 2)}
        total_fichiers += 1
        total_octets += octets
    return {"total_fichiers": total_fichiers, "total_octets": total_octets,
            "total_mo": round(total_octets / 2**20, 2), "par_dossier": details}


def mesurer_gains_304(connexion, depuis: str) -> dict:
    """Réponses 304 reçues depuis une date, et volume économisé.

    Pour chaque 304, le volume économisé est la taille de la dernière réponse 200
    reçue pour la même adresse : c'est ce qu'il aurait fallu retélécharger.
    """
    lignes = connexion.execute(
        "SELECT r.source, count(*), sum(coalesce((SELECT p.octets FROM requetes p"
        "   WHERE p.url = r.url AND p.statut = 200 AND p.date < r.date ORDER BY p.date DESC LIMIT 1), 0))"
        " FROM requetes r WHERE r.statut = 304 AND r.date >= ? GROUP BY r.source", (depuis,)).fetchall()
    total = connexion.execute(
        "SELECT count(*), coalesce(sum(octets), 0) FROM requetes WHERE date >= ?", (depuis,)).fetchone()
    par_source = {s: {"reponses_304": n, "octets_economises": o} for s, n, o in lignes}
    economises = sum(v["octets_economises"] for v in par_source.values())
    return {"depuis": depuis, "requetes": total[0], "octets_recus": total[1],
            "reponses_304": sum(v["reponses_304"] for v in par_source.values()),
            "octets_economises": economises, "mo_economises": round(economises / 2**20, 2),
            "par_source": par_source}


# --------------------------------------------------------------------------- miniatures

def generer_miniatures_rapport(sources: list[Path], dossier_sortie: Path = RACINE / "rapports" / "miniatures",
                               largeur_max: int = 320) -> list[Path]:
    """Vignettes JPEG légères pour le rapport ; les originaux ne sont pas modifiés."""
    dossier_sortie.mkdir(parents=True, exist_ok=True)
    generees = []
    for source in sources:
        if not source.is_file():
            continue
        cible = dossier_sortie / f"{source.stem}.jpg"
        with Image.open(source) as image:
            copie = image.convert("RGB")
            copie.thumbnail((largeur_max, largeur_max * 4))
            copie.save(cible, "JPEG", quality=80, optimize=True)
        generees.append(cible)
    return generees


def captures_du_dernier_jour(connexion) -> list[Path]:
    return [RACINE / c for (c,) in connexion.execute(
        "SELECT chemin FROM captures WHERE substr(date, 1, 10) = (SELECT max(substr(date, 1, 10)) FROM captures)")]


# --------------------------------------------------------------------------- purge

def a_purger(connexion, aujourd_hui: date, jours: int = RETENTION_JOURS,
             dossier: Path = RACINE / "captures") -> dict:
    """Ce que la purge effacerait : captures trop anciennes, images des annonces retirées."""
    limite = (aujourd_hui - timedelta(days=jours)).isoformat()
    captures = [RACINE / c for (c,) in connexion.execute(
        "SELECT chemin FROM captures WHERE substr(date, 1, 10) < ?", (limite,))]
    # Dossiers datés oubliés par la base (captures/AAAA-MM-JJ)
    if dossier.exists():
        for sous in dossier.iterdir():
            if sous.is_dir() and sous.name < limite and len(sous.name) == 10:
                captures += [p for p in sous.iterdir() if p.is_file()]
    captures = sorted({p for p in captures if p.is_file()})

    # Une annonce est retirée si elle n'est plus vue alors que la dernière collecte a tout vu.
    # Après une collecte incomplète, on ne supprime rien : l'annonce manque peut-être par erreur.
    complete = connexion.execute(
        "SELECT complete FROM collectes WHERE jour = (SELECT max(jour) FROM annonces)").fetchone()
    images = []
    if complete and complete[0]:
        images = [RACINE / f for (f,) in connexion.execute(
            "SELECT DISTINCT i.fichier_local FROM images_telechargees i JOIN photos p ON p.url = i.url"
            " WHERE i.fichier_local IS NOT NULL"
            "   AND p.annonce NOT IN (SELECT id FROM annonces_actuelles)"
            "   AND i.url NOT IN (SELECT url FROM photos WHERE annonce IN (SELECT id FROM annonces_actuelles))")]
        images = [p for p in images if p.is_file()]
    return {"captures": captures, "images": images, "collecte_complete": bool(complete and complete[0])}


def purger_ressources(connexion, *, appliquer: bool = False, aujourd_hui: date | None = None,
                      jours: int = RETENTION_JOURS, dossier: Path = RACINE / "captures") -> dict:
    cibles = a_purger(connexion, aujourd_hui or date.today(), jours, dossier)
    fichiers = cibles["captures"] + cibles["images"]
    octets = sum(p.stat().st_size for p in fichiers)
    if appliquer:
        for p in fichiers:
            p.unlink(missing_ok=True)
        for p in cibles["images"]:
            connexion.execute(
                "UPDATE images_telechargees SET fichier_local = NULL, statut_validation = 'purge'"
                " WHERE fichier_local IN (?, ?)", (_relatif(p), str(p)))
    return {"mode": "applique" if appliquer else "simulation", "seuil_jours": jours,
            "captures": len(cibles["captures"]), "images_annonces_retirees": len(cibles["images"]),
            "collecte_complete": cibles["collecte_complete"], "octets": octets,
            "mo": round(octets / 2**20, 2)}


def _relatif(chemin: Path) -> str:
    try:
        return str(chemin.relative_to(RACINE))
    except ValueError:
        return str(chemin)


# --------------------------------------------------------------------------- sauvegarde

def sauvegarder_base(source: Path, dossier: Path = RACINE / "sauvegardes",
                     garder: int = SAUVEGARDES_GARDEES) -> Path:
    """Copie cohérente par l'API de sauvegarde de SQLite, même pendant une écriture.

    Une simple copie de fichier oublierait le journal WAL. La copie est vérifiée,
    et seules les `garder` dernières sont conservées.
    """
    if not source.exists():
        raise FileNotFoundError(f"base introuvable : {source}")
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / f"{source.stem}-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
    with sqlite3.connect(source) as depart, sqlite3.connect(cible) as arrivee:
        depart.backup(arrivee)
        if arrivee.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError(f"sauvegarde corrompue : {cible}")
    anciennes = sorted(dossier.glob(f"{source.stem}-*.sqlite3"))[:-garder]
    for vieille in anciennes:
        vieille.unlink()
    return cible


# --------------------------------------------------------------------------- contrôle

def controler_collecte(connexion, jour: str) -> tuple[bool, str]:
    """La collecte du jour a-t-elle eu lieu et tout vu ?"""
    ligne = connexion.execute(
        "SELECT collectees, annoncees, rejets, erreurs, complete FROM collectes WHERE jour = ?", (jour,)).fetchone()
    if ligne is None:
        return False, f"aucune collecte enregistrée le {jour}"
    collectees, annoncees, rejets, erreurs, complete = ligne
    if not complete:
        return False, f"collecte incomplète le {jour} : {collectees}/{annoncees}, {rejets} rejets, {erreurs} erreurs"
    return True, f"collecte complète le {jour} : {collectees} annonces"


def main(arguments=None) -> int:
    analyse = argparse.ArgumentParser(description="Volet ASI de la Vigie")
    commandes = analyse.add_subparsers(dest="commande", required=True)
    mesure = commandes.add_parser("mesurer")
    mesure.add_argument("--depuis", default=date.today().isoformat())
    commandes.add_parser("miniatures")
    purge = commandes.add_parser("purger")
    purge.add_argument("--appliquer", action="store_true")
    purge.add_argument("--jours", type=int, default=RETENTION_JOURS)
    commandes.add_parser("sauvegarder")
    commandes.add_parser("controler")
    args = analyse.parse_args(arguments)

    reglages = config.charger()
    if args.commande == "sauvegarder":
        dossier = os.environ.get("VIGIE_SAUVEGARDES")
        print(sauvegarder_base(reglages.base, Path(dossier) if dossier else RACINE / "sauvegardes"))
        return 0
    connexion = base.ouvrir(reglages.base)
    try:
        if args.commande == "mesurer":
            resultat = {"stockage": mesurer_stockage(RACINE, reglages.base),
                        "gains_304": mesurer_gains_304(connexion, args.depuis)}
        elif args.commande == "miniatures":
            resultat = {"miniatures": len(generer_miniatures_rapport(captures_du_dernier_jour(connexion)))}
        elif args.commande == "purger":
            resultat = purger_ressources(connexion, appliquer=args.appliquer, jours=args.jours)
        else:
            reussie, message = controler_collecte(connexion, date.today().isoformat())
            print(message)
            return 0 if reussie else 1
        print(json.dumps(resultat, indent=2, ensure_ascii=False))
        return 0
    finally:
        connexion.close()


if __name__ == "__main__":
    sys.exit(main())
