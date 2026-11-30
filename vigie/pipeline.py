"""Mission 6 : lancement unifié, tolérant aux pannes, idempotent par jour et rapport."""

from __future__ import annotations

import argparse
import html
import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


def initialiser_tables_pipeline(conn: sqlite3.Connection) -> None:
    """Crée les tables de suivi des passes et des erreurs de pipeline."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS passes_pipeline (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date_jour TEXT NOT NULL,
            demarre_le TEXT NOT NULL,
            termine_le TEXT,
            statut TEXT NOT NULL,
            duree_s REAL,
            resume_json TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS erreurs_pipeline (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            passe_id INTEGER,
            date_jour TEXT NOT NULL,
            etape TEXT NOT NULL,
            message TEXT NOT NULL,
            enregistre_le TEXT NOT NULL
        )
        """
    )
    conn.commit()


def _compter_table_securise(conn: sqlite3.Connection, table: str) -> int:
    existe = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    if not existe:
        return 0
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def _collecter_donnees_rapport(db_path: Path, date_jour: str) -> dict:
    """Rassemble les totaux, anomalies, photos GPS, images Commons et erreurs."""
    donnees = {
        "date_jour": date_jour,
        "totaux": {
            "annonces": 0,
            "photos": 0,
            "images_telechargees": 0,
            "commons_images": 0,
            "verifications": 0,
        },
        "annonces_signalees": [],
        "photos_gps": [],
        "commons_credits": [],
        "erreurs": [],
    }
    if not db_path.exists():
        return donnees

    with sqlite3.connect(db_path) as conn:
        for nom in ("annonces", "photos", "images_telechargees", "commons_images", "verifications"):
            donnees["totaux"][nom] = _compter_table_securise(conn, nom)

        tables = {
            r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }

        if "verifications" in tables:
            cols_v = {r[1] for r in conn.execute("PRAGMA table_info(verifications)")}
            if {"annonce_id", "statut_verification"}.issubset(cols_v):
                col_prix_s = "prix_saisi" if "prix_saisi" in cols_v else "NULL"
                col_prix_o = "prix_ocr" if "prix_ocr" in cols_v else "NULL"
                col_img = "source_image" if "source_image" in cols_v else "NULL"
                rows = conn.execute(
                    f"""
                    SELECT annonce_id, statut_verification, {col_prix_s}, {col_prix_o}, {col_img}
                    FROM verifications
                    WHERE statut_verification != 'coherent'
                    ORDER BY id DESC
                    LIMIT 50
                    """
                ).fetchall()
                for aid, statut, ps, po, img in rows:
                    donnees["annonces_signalees"].append(
                        {
                            "annonce_id": aid,
                            "statut": statut,
                            "prix_saisi": ps,
                            "prix_ocr": po,
                            "capture": img,
                        }
                    )

        if {"images_telechargees", "photos"}.issubset(tables):
            cols_i = {r[1] for r in conn.execute("PRAGMA table_info(images_telechargees)")}
            if "exif_gps" in cols_i:
                col_app = "exif_appareil" if "exif_appareil" in cols_i else "NULL"
                col_fic = "fichier_local" if "fichier_local" in cols_i else "NULL"
                has_ann = "annonces" in tables
                join_ann = "LEFT JOIN annonces a ON a.id = p.annonce" if has_ann else ""
                sel_part = "a.partenaire" if has_ann else "NULL"
                rows_gps = conn.execute(
                    f"""
                    SELECT DISTINCT p.annonce, {sel_part}, i.exif_gps, {col_app}, {col_fic}
                    FROM images_telechargees i
                    JOIN photos p ON p.url = i.url
                    {join_ann}
                    WHERE i.exif_gps IS NOT NULL AND trim(i.exif_gps) != ''
                    ORDER BY p.annonce
                    LIMIT 50
                    """
                ).fetchall()
                for ann_id, part, gps, app, fic in rows_gps:
                    donnees["photos_gps"].append(
                        {
                            "annonce": ann_id,
                            "partenaire": part,
                            "gps": gps,
                            "appareil": app,
                            "fichier": fic,
                        }
                    )

        if "commons_images" in tables:
            cols_c = {r[1] for r in conn.execute("PRAGMA table_info(commons_images)")}
            col_ville = "ville" if "ville" in cols_c else "NULL"
            col_titre = "titre" if "titre" in cols_c else ("fichier" if "fichier" in cols_c else "url")
            col_credit = "credit" if "credit" in cols_c else ("licence" if "licence" in cols_c else "url")
            rows_c = conn.execute(
                f"""
                SELECT {col_ville}, {col_titre}, {col_credit}
                FROM commons_images
                LIMIT 50
                """
            ).fetchall()
            for ville, titre, credit in rows_c:
                donnees["commons_credits"].append(
                    {"ville": ville, "titre": titre, "credit": credit}
                )

        if "erreurs_pipeline" in tables:
            rows_err = conn.execute(
                """
                SELECT etape, message, enregistre_le
                FROM erreurs_pipeline
                WHERE date_jour = ?
                ORDER BY id ASC
                """,
                (date_jour,),
            ).fetchall()
            for etape, msg, dt in rows_err:
                donnees["erreurs"].append({"etape": etape, "message": msg, "date": dt})

    return donnees


def generer_rapports(donnees: dict, dossier_sortie: Path | str = "rapports") -> tuple[Path, Path]:
    """Génère un rapport Markdown et un rapport HTML horodatés par jour."""
    out = Path(dossier_sortie)
    out.mkdir(parents=True, exist_ok=True)
    jour = donnees["date_jour"]
    md_path = out / f"rapport_vigie_{jour}.md"
    html_path = out / f"rapport_vigie_{jour}.html"

    tot = donnees["totaux"]
    md_lines = [
        f"# Rapport Vigie Wouri Marketplace — {jour}",
        "",
        "## 1. Totaux globaux",
        "",
        "| Table / Indicateur | Total |",
        "| :--- | ---: |",
        f"| Annonces | {tot['annonces']} |",
        f"| Photos recensées | {tot['photos']} |",
        f"| Images téléchargées | {tot['images_telechargees']} |",
        f"| Images Wikimedia Commons | {tot['commons_images']} |",
        f"| Vérifications OCR | {tot['verifications']} |",
        "",
        "## 2. Annonces signalées et captures associées",
        "",
    ]

    if donnees["annonces_signalees"]:
        md_lines.append("| Annonce | Statut | Prix saisi | Prix OCR | Capture / Image |")
        md_lines.append("| :--- | :--- | ---: | ---: | :--- |")
        for item in donnees["annonces_signalees"]:
            md_lines.append(
                f"| {item['annonce_id']} | {item['statut']} | {item['prix_saisi'] or '-'} | "
                f"{item['prix_ocr'] or '-'} | {item['capture'] or '-'} |"
            )
    else:
        md_lines.append("_Aucune annonce signalée à ce stade._")

    md_lines.extend(["", "## 3. Photos avec coordonnées GPS", ""])
    if donnees["photos_gps"]:
        md_lines.append("| Annonce | Partenaire | GPS | Appareil | Fichier |")
        md_lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for g in donnees["photos_gps"]:
            md_lines.append(
                f"| {g['annonce']} | {g['partenaire'] or '-'} | {g['gps']} | "
                f"{g['appareil'] or '-'} | {g['fichier'] or '-'} |"
            )
    else:
        md_lines.append("_Aucune photo GPS détectée._")

    md_lines.extend(["", "## 4. Images Wikimedia Commons et crédits", ""])
    if donnees["commons_credits"]:
        md_lines.append("| Ville | Fichier / Titre | Crédit / Licence |")
        md_lines.append("| :--- | :--- | :--- |")
        for c in donnees["commons_credits"]:
            md_lines.append(f"| {c['ville'] or '-'} | {c['titre'] or '-'} | {c['credit'] or '-'} |")
    else:
        md_lines.append("_Aucune image Commons enregistrée._")

    md_lines.extend(["", "## 5. Erreurs enregistrées sur la journée", ""])
    if donnees["erreurs"]:
        for err in donnees["erreurs"]:
            md_lines.append(f"* **[{err['etape']}]** ({err['date']}) : {err['message']}")
    else:
        md_lines.append("_Aucune erreur enregistrée sur cette journée._")

    md_content = "\n".join(md_lines) + "\n"
    md_path.write_text(md_content, encoding="utf-8")

    corps_html = [
        "<!doctype html>",
        "<html lang='fr'>",
        "<head><meta charset='utf-8'><title>Rapport Vigie Wouri</title>",
        "<style>body{font-family:sans-serif;margin:2rem;line-height:1.5}table{border-collapse:collapse;width:100%;margin-bottom:1.5rem}th,td{border:1px solid #ccc;padding:6px 10px;text-align:left}</style>",
        "</head><body>",
        f"<h1>Rapport Vigie Wouri Marketplace — {html.escape(jour)}</h1>",
        "<h2>Totaux globaux</h2>",
        "<ul>",
        f"<li>Annonces : {tot['annonces']}</li>",
        f"<li>Photos recensées : {tot['photos']}</li>",
        f"<li>Images téléchargées : {tot['images_telechargees']}</li>",
        f"<li>Images Wikimedia Commons : {tot['commons_images']}</li>",
        f"<li>Vérifications OCR : {tot['verifications']}</li>",
        "</ul>",
        f"<h2>Annonces signalées ({len(donnees['annonces_signalees'])})</h2>",
        f"<h2>Photos GPS ({len(donnees['photos_gps'])})</h2>",
        f"<h2>Images Commons ({len(donnees['commons_credits'])})</h2>",
        f"<h2>Erreurs ({len(donnees['erreurs'])})</h2>",
        "<ul>",
    ]
    for err in donnees["erreurs"]:
        corps_html.append(
            f"<li><strong>{html.escape(err['etape'])}</strong> : {html.escape(err['message'])}</li>"
        )
    corps_html.extend(["</ul>", "</body></html>"])
    html_path.write_text("\n".join(corps_html) + "\n", encoding="utf-8")

    return md_path, html_path


def _etapes_par_defaut(db_path: Path, limite_ocr: int | None = None) -> list[tuple[str, Callable[[], object]]]:
    """Construit la liste des étapes tolérantes aux pannes."""
    etapes: list[tuple[str, Callable[[], object]]] = []

    def etape_verification() -> object:
        from vigie.verification import detecter_doublons_perceptuels, verifier_annonces_ocr

        res_ocr = verifier_annonces_ocr(db_path, limite=limite_ocr)
        doublons = detecter_doublons_perceptuels(db_path)
        return {"ocr": res_ocr, "doublons": len(doublons)}

    def etape_asi() -> object:
        from vigie.asi import mesurer_gains_304, mesurer_stockage

        return {"stockage": mesurer_stockage("."), "gains_304": mesurer_gains_304(db_path)}

    etapes.append(("verification_ocr_doublons", etape_verification))
    etapes.append(("audit_asi", etape_asi))
    return etapes


def executer_pipeline(
    db_path: Path | str = "locale.sqlite3",
    rapports_dir: Path | str = "rapports",
    *,
    etapes: list[tuple[str, Callable[[], object]]] | None = None,
    forcer_relance: bool = False,
    limite_ocr: int | None = None,
) -> dict:
    """Lance le pipeline complet : idempotent par jour, tolérant aux pannes et avec rapport."""
    chemin_db = Path(db_path)
    chemin_db.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    date_jour = datetime.now().strftime("%Y-%m-%d")
    maintenant_iso = datetime.now(timezone.utc).isoformat()

    with sqlite3.connect(chemin_db) as conn:
        initialiser_tables_pipeline(conn)
        deja_ok = conn.execute(
            "SELECT id, resume_json FROM passes_pipeline WHERE date_jour = ? AND statut = 'ok' ORDER BY id DESC LIMIT 1",
            (date_jour,),
        ).fetchone()

        if deja_ok and not forcer_relance:
            donnees = _collecter_donnees_rapport(chemin_db, date_jour)
            md_path, html_path = generer_rapports(donnees, rapports_dir)
            return {
                "statut": "deja_execute_aujourdhui",
                "date_jour": date_jour,
                "passe_id": deja_ok[0],
                "rapport_md": str(md_path),
                "rapport_html": str(html_path),
            }

        cur = conn.execute(
            "INSERT INTO passes_pipeline (date_jour, demarre_le, statut) VALUES (?, ?, 'en_cours')",
            (date_jour, maintenant_iso),
        )
        passe_id = cur.lastrowid
        conn.commit()

        liste_etapes = etapes if etapes is not None else _etapes_par_defaut(chemin_db, limite_ocr)
        resultats_etapes: dict[str, object] = {}
        nb_erreurs = 0

        for nom_etape, fn in liste_etapes:
            try:
                resultats_etapes[nom_etape] = fn()
            except Exception as exc:
                nb_erreurs += 1
                msg = f"{type(exc).__name__}: {exc}"
                resultats_etapes[nom_etape] = {"erreur": msg}
                conn.execute(
                    """
                    INSERT INTO erreurs_pipeline (passe_id, date_jour, etape, message, enregistre_le)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (passe_id, date_jour, nom_etape, msg, datetime.now(timezone.utc).isoformat()),
                )
                conn.commit()

        duree_s = round(time.perf_counter() - t0, 3)
        statut_final = "ok" if nb_erreurs == 0 else "termine_avec_erreurs"
        resume_json = json.dumps(resultats_etapes, ensure_ascii=False, default=str)

        conn.execute(
            """
            UPDATE passes_pipeline
            SET termine_le = ?, statut = ?, duree_s = ?, resume_json = ?
            WHERE id = ?
            """,
            (datetime.now(timezone.utc).isoformat(), statut_final, duree_s, resume_json, passe_id),
        )
        conn.commit()

    donnees_rapport = _collecter_donnees_rapport(chemin_db, date_jour)
    md_path, html_path = generer_rapports(donnees_rapport, rapports_dir)

    return {
        "statut": statut_final,
        "date_jour": date_jour,
        "passe_id": passe_id,
        "duree_s": duree_s,
        "nb_erreurs": nb_erreurs,
        "etapes": resultats_etapes,
        "rapport_md": str(md_path),
        "rapport_html": str(html_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Mission 6 : lancement unifié Vigie Wouri")
    parser.add_argument("--db", default="locale.sqlite3")
    parser.add_argument("--rapports-dir", default="rapports")
    parser.add_argument("--forcer", action="store_true", help="Relance même si une passe OK existe aujourd'hui")
    parser.add_argument("--limite-ocr", type=int, default=None)
    args = parser.parse_args()

    res = executer_pipeline(
        args.db,
        args.rapports_dir,
        forcer_relance=args.forcer,
        limite_ocr=args.limite_ocr,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
