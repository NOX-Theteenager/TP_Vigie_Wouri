"""Outils ASI : métriques stockage/durées, gains 304, miniatures et purge."""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image


def mesurer_stockage(racine: Path | str = ".") -> dict:
    """Compte les fichiers et la taille totale sur les dossiers clés du projet."""
    base = Path(racine)
    cibles = ["captures", "images", "commons", "rapports", "logs", "sauvegardes"]
    details: dict[str, dict] = {}
    total_fichiers = 0
    total_octets = 0

    for nom in cibles:
        dossier = base / nom
        if not dossier.exists():
            details[nom] = {"fichiers": 0, "octets": 0, "mo": 0.0}
            continue
        fichiers = [p for p in dossier.rglob("*") if p.is_file()]
        octets = sum(p.stat().st_size for p in fichiers)
        nb = len(fichiers)
        details[nom] = {
            "fichiers": nb,
            "octets": octets,
            "mo": round(octets / (1024 * 1024), 2),
        }
        total_fichiers += nb
        total_octets += octets

    return {
        "total_fichiers": total_fichiers,
        "total_octets": total_octets,
        "total_mo": round(total_octets / (1024 * 1024), 2),
        "par_dossier": details,
    }


def mesurer_gains_304(db_path: Path | str = "locale.sqlite3") -> dict:
    """Estime les requêtes 304 et la bande passante économisée depuis la table requetes."""
    chemin_db = Path(db_path)
    if not chemin_db.exists():
        return {"disponible": False, "nb_304": 0, "nb_200": 0, "octets_economises_estimes": 0}

    with sqlite3.connect(chemin_db) as conn:
        colonnes = {row[1] for row in conn.execute("PRAGMA table_info(requetes)")}
        if not colonnes:
            return {"disponible": False, "nb_304": 0, "nb_200": 0, "octets_economises_estimes": 0}

        col_statut = "statut" if "statut" in colonnes else ("code_statut" if "code_statut" in colonnes else None)
        col_taille = (
            "taille_octets"
            if "taille_octets" in colonnes
            else ("octets" if "octets" in colonnes else ("taille" if "taille" in colonnes else None))
        )

        if not col_statut:
            return {"disponible": False, "nb_304": 0, "nb_200": 0, "octets_economises_estimes": 0}

        nb_304 = conn.execute(f"SELECT COUNT(*) FROM requetes WHERE {col_statut} = 304").fetchone()[0]
        nb_200 = conn.execute(f"SELECT COUNT(*) FROM requetes WHERE {col_statut} = 200").fetchone()[0]

        moyenne_200 = 0.0
        if col_taille:
            val = conn.execute(
                f"SELECT AVG({col_taille}) FROM requetes WHERE {col_statut} = 200 AND {col_taille} > 0"
            ).fetchone()[0]
            moyenne_200 = float(val or 0.0)

        octets_economises = int(nb_304 * moyenne_200)
        return {
            "disponible": True,
            "nb_304": nb_304,
            "nb_200": nb_200,
            "taille_moyenne_200_octets": round(moyenne_200, 1),
            "octets_economises_estimes": octets_economises,
            "mo_economises_estimes": round(octets_economises / (1024 * 1024), 2),
        }


def generer_miniatures_rapport(
    sources: list[Path],
    dossier_sortie: Path | str = "rapports/miniatures",
    largeur_max: int = 320,
) -> list[Path]:
    """Génère des miniatures légères pour le rapport sans altérer les originaux."""
    out_dir = Path(dossier_sortie)
    out_dir.mkdir(parents=True, exist_ok=True)
    generees: list[Path] = []

    for src in sources:
        if not src.exists() or not src.is_file():
            continue
        dst = out_dir / f"thumb_{src.name}"
        with Image.open(src) as img:
            img.load()
            copie = img.copy()
            copie.thumbnail((largeur_max, largeur_max))
            if copie.mode not in ("RGB", "L"):
                copie = copie.convert("RGB")
            copie.save(dst, format="JPEG", quality=80, optimize=True)
        generees.append(dst)

    return generees


def purger_ressources(
    db_path: Path | str = "locale.sqlite3",
    captures_dir: Path | str = "captures",
    jours_retention: int = 30,
    *,
    appliquer: bool = False,
) -> dict:
    """Purge les captures > N jours et les images d'annonces retirées (dry-run par défaut)."""
    limite = datetime.now(timezone.utc) - timedelta(days=jours_retention)
    cap_path = Path(captures_dir)
    chemin_db = Path(db_path)

    captures_a_supprimer: list[Path] = []
    if cap_path.exists():
        for fichier in cap_path.rglob("*"):
            if not fichier.is_file():
                continue
            mtime = datetime.fromtimestamp(fichier.stat().st_mtime, tz=timezone.utc)
            if mtime < limite:
                captures_a_supprimer.append(fichier)

    images_retirees_a_supprimer: list[Path] = []
    if chemin_db.exists():
        with sqlite3.connect(chemin_db) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if {"images_telechargees", "photos", "annonces"}.issubset(tables):
                cols_img = {r[1] for r in conn.execute("PRAGMA table_info(images_telechargees)")}
                cols_ann = {r[1] for r in conn.execute("PRAGMA table_info(annonces)")}
                if "fichier_local" in cols_img and "statut" in cols_ann:
                    lignes = conn.execute(
                        """
                        SELECT DISTINCT i.fichier_local
                        FROM images_telechargees i
                        JOIN photos p ON p.url = i.url
                        JOIN annonces a ON a.id = p.annonce
                        WHERE i.fichier_local IS NOT NULL
                          AND lower(a.statut) IN ('retiree', 'retirée', 'supprimee', 'supprimée', 'inactive', 'archivee', 'archivée')
                        """
                    ).fetchall()
                    for (f_loc,) in lignes:
                        p_img = Path(f_loc)
                        if p_img.exists() and p_img.is_file():
                            images_retirees_a_supprimer.append(p_img)

    octets_liberes = 0
    if appliquer:
        for f in captures_a_supprimer + images_retirees_a_supprimer:
            if f.exists():
                octets_liberes += f.stat().st_size
                f.unlink()
    else:
        octets_liberes = sum(f.stat().st_size for f in captures_a_supprimer + images_retirees_a_supprimer)

    return {
        "mode": "applique" if appliquer else "dry-run",
        "seuil_jours": jours_retention,
        "captures_ciblees": len(captures_a_supprimer),
        "images_annonces_retirees_ciblees": len(images_retirees_a_supprimer),
        "octets_concernes": octets_liberes,
        "mo_concernes": round(octets_liberes / (1024 * 1024), 2),
    }


def sauvegarder_base(db_path: Path | str = "locale.sqlite3", dest_dir: Path | str = "sauvegardes") -> Path:
    """Crée une copie cohérente de la base SQLite avec horodatage."""
    src = Path(db_path)
    out = Path(dest_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = out / f"{src.stem}_{stamp}{src.suffix}"
    shutil.copy2(src, dst)
    return dst


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit et maintenance ASI Vigie Wouri")
    parser.add_argument("--db", default="locale.sqlite3")
    parser.add_argument("--jours-retention", type=int, default=30)
    parser.add_argument("--appliquer-purge", action="store_true")
    parser.add_argument("--sauvegarder", action="store_true")
    args = parser.parse_args()

    t0 = time.perf_counter()
    stockage = mesurer_stockage(".")
    gains_304 = mesurer_gains_304(args.db)
    purge = purger_ressources(
        args.db,
        jours_retention=args.jours_retention,
        appliquer=args.appliquer_purge,
    )
    sauvegarde = str(sauvegarder_base(args.db)) if args.sauvegarder and Path(args.db).exists() else None
    duree_s = round(time.perf_counter() - t0, 3)

    rapport = {
        "duree_execution_s": duree_s,
        "stockage": stockage,
        "gains_304": gains_304,
        "purge": purge,
        "sauvegarde": sauvegarde,
    }
    print(json.dumps(rapport, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
