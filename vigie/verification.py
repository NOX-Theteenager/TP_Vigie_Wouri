"""Mission 5 : OCR Tesseract, vérification des prix (verifications) et doublons perceptuels."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageOps

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None


def pretraiter_pour_ocr(image_path: Path | str, mode: str = "gris_contraste") -> Image.Image:
    """Prépare une capture ou image pour améliorer la reconnaissance OCR."""
    with Image.open(image_path) as img:
        img.load()
        gris = ImageOps.grayscale(img)
        largeur, hauteur = gris.size
        if largeur < 1200:
            echelle = 2
            gris = gris.resize((largeur * echelle, hauteur * echelle), Image.Resampling.LANCZOS)

        if mode == "brut":
            return gris
        if mode == "gris_contraste":
            return ImageOps.autocontrast(gris)
        if mode == "binaire":
            contraste = ImageOps.autocontrast(gris)
            return contraste.point(lambda x: 255 if x > 160 else 0, mode="1").convert("L")
        raise ValueError(f"Mode de prétraitement OCR inconnu : {mode}")


def extraire_texte_ocr(
    image_path: Path | str,
    *,
    lang: str = "fra+eng",
    pretraitement: str = "gris_contraste",
) -> str:
    """Extrait le texte d'une image via Tesseract OCR."""
    chemin = Path(image_path)
    if not chemin.exists() or not chemin.is_file():
        return ""
    if pytesseract is None:
        raise RuntimeError("pytesseract n'est pas installé dans l'environnement Python.")

    image_traitee = pretraiter_pour_ocr(chemin, mode=pretraitement)
    texte = pytesseract.image_to_string(image_traitee, lang=lang, config="--psm 6")
    return texte.strip()


_REGEX_PRIX = re.compile(
    r"(?<!\d)(\d{1,3}(?:[\s.,\u00a0]\d{3})+|\d{4,9})(?:\s*(?:fcfa|f\.?\s*cfa|cfa|xaf|€|eur|\$))?",
    re.IGNORECASE,
)


def extraire_prix_ocr(texte: str) -> float | None:
    """Extrait le montant numérique le plus plausible depuis un texte OCR."""
    if not texte:
        return None

    candidats: list[float] = []
    for match in _REGEX_PRIX.finditer(texte):
        brut = match.group(1)
        nettoye = re.sub(r"[\s\u00a0]", "", brut)
        # Si un séparateur décimal unique en fin de chaîne (ex: 12500.50), le gérer proprement
        if re.fullmatch(r"\d+[.,]\d{1,2}", nettoye):
            val = float(nettoye.replace(",", "."))
        else:
            chiffres_seuls = re.sub(r"[.,]", "", nettoye)
            if not chiffres_seuls.isdigit():
                continue
            val = float(chiffres_seuls)
        if val > 0:
            candidats.append(val)

    if not candidats:
        return None
    return max(candidats)


def initialiser_table_verifications(conn: sqlite3.Connection) -> None:
    """Crée la table verifications si elle n'existe pas encore."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS verifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            annonce_id TEXT NOT NULL,
            prix_saisi REAL,
            prix_ocr REAL,
            ecart_relatif REAL,
            statut_verification TEXT NOT NULL,
            texte_ocr TEXT,
            source_image TEXT,
            verifie_le TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_verifications_annonce ON verifications(annonce_id)"
    )
    conn.commit()


def _trouver_colonnes_annonces(conn: sqlite3.Connection) -> tuple[str, str | None]:
    cols = {r[1]: r[1] for r in conn.execute("PRAGMA table_info(annonces)")}
    col_id = "id" if "id" in cols else ("annonce_id" if "annonce_id" in cols else None)
    if not col_id:
        raise RuntimeError("Colonne identifiant introuvable dans la table annonces.")
    for candidat in ("prix", "prix_fcfa", "montant", "tarif"):
        if candidat in cols:
            return col_id, candidat
    return col_id, None


def _trouver_capture_annonce(annonce_id: str, captures_dir: Path, images_dir: Path) -> Path | None:
    for dossier in (captures_dir, images_dir):
        if not dossier.exists():
            continue
        for motif in (f"*{annonce_id}*",):
            correspondances = sorted(p for p in dossier.rglob("*") if p.is_file() and motif.strip("*") in p.name)
            if correspondances:
                return correspondances[0]
    return None


def verifier_annonces_ocr(
    db_path: Path | str = "locale.sqlite3",
    captures_dir: Path | str = "captures",
    images_dir: Path | str = "images",
    *,
    seuil_ecart: float = 0.25,
    lang: str = "fra+eng",
    pretraitement: str = "gris_contraste",
    limite: int | None = None,
) -> dict:
    """Exécute l'OCR sur les captures/images d'annonces et remplit la table verifications."""
    chemin_db = Path(db_path)
    cap_dir = Path(captures_dir)
    img_dir = Path(images_dir)
    now_iso = datetime.now(timezone.utc).isoformat()

    stats = {
        "total_examinees": 0,
        "prix_lus": 0,
        "coherentes": 0,
        "anomalies_prix": 0,
        "illisibles": 0,
        "sans_image": 0,
    }

    with sqlite3.connect(chemin_db) as conn:
        initialiser_table_verifications(conn)
        col_id, col_prix = _trouver_colonnes_annonces(conn)
        requete = f"SELECT {col_id}, {col_prix if col_prix else 'NULL'} FROM annonces"
        if limite is not None and limite > 0:
            requete += f" LIMIT {int(limite)}"

        lignes = conn.execute(requete).fetchall()

        for annonce_id, prix_saisi_raw in lignes:
            annonce_str = str(annonce_id)
            prix_saisi = float(prix_saisi_raw) if prix_saisi_raw is not None else None
            stats["total_examinees"] += 1

            fichier_img = _trouver_capture_annonce(annonce_str, cap_dir, img_dir)
            if fichier_img is None:
                stats["sans_image"] += 1
                conn.execute(
                    """
                    INSERT INTO verifications (
                        annonce_id, prix_saisi, prix_ocr, ecart_relatif,
                        statut_verification, texte_ocr, source_image, verifie_le
                    ) VALUES (?, ?, NULL, NULL, 'sans_capture', '', NULL, ?)
                    """,
                    (annonce_str, prix_saisi, now_iso),
                )
                continue

            texte_ocr = extraire_texte_ocr(fichier_img, lang=lang, pretraitement=pretraitement)
            prix_ocr = extraire_prix_ocr(texte_ocr)

            if prix_ocr is None:
                stats["illisibles"] += 1
                statut = "illisible"
                ecart = None
            else:
                stats["prix_lus"] += 1
                if prix_saisi and prix_saisi > 0:
                    ecart = round(abs(prix_ocr - prix_saisi) / prix_saisi, 4)
                    if ecart > seuil_ecart:
                        statut = "anomalie_prix"
                        stats["anomalies_prix"] += 1
                    else:
                        statut = "coherent"
                        stats["coherentes"] += 1
                else:
                    ecart = None
                    statut = "coherent"
                    stats["coherentes"] += 1

            conn.execute(
                """
                INSERT INTO verifications (
                    annonce_id, prix_saisi, prix_ocr, ecart_relatif,
                    statut_verification, texte_ocr, source_image, verifie_le
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    annonce_str,
                    prix_saisi,
                    prix_ocr,
                    ecart,
                    statut,
                    texte_ocr[:2000],
                    str(fichier_img),
                    now_iso,
                ),
            )

        conn.commit()

    stats["taux_lecture_prix"] = (
        round(stats["prix_lus"] / stats["total_examinees"], 4) if stats["total_examinees"] else 0.0
    )
    return stats


def distance_hamming_hex(h1: str, h2: str) -> int:
    """Calcule la distance de Hamming entre deux empreintes hexadécimales."""
    n1 = int(h1.strip(), 16)
    n2 = int(h2.strip(), 16)
    return (n1 ^ n2).bit_count()


def detecter_doublons_perceptuels(
    db_path: Path | str = "locale.sqlite3",
    *,
    seuil_distance: int = 6,
) -> list[dict]:
    """Détecte les paires d'images visuellement proches via l'empreinte perceptuelle."""
    chemin_db = Path(db_path)
    if not chemin_db.exists():
        return []

    with sqlite3.connect(chemin_db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(images_telechargees)")}
        col_hash = "phash" if "phash" in cols else ("dhash" if "dhash" in cols else None)
        if not col_hash:
            return []

        lignes = conn.execute(
            f"SELECT url, fichier_local, {col_hash} FROM images_telechargees WHERE {col_hash} IS NOT NULL"
        ).fetchall()

    items = [(url, f_loc, h.strip()) for url, f_loc, h in lignes if h and h.strip()]
    doublons: list[dict] = []

    for i in range(len(items)):
        url_a, fic_a, hash_a = items[i]
        for j in range(i + 1, len(items)):
            url_b, fic_b, hash_b = items[j]
            if len(hash_a) != len(hash_b):
                continue
            dist = distance_hamming_hex(hash_a, hash_b)
            if dist <= seuil_distance:
                doublons.append(
                    {
                        "url_a": url_a,
                        "fichier_a": fic_a,
                        "url_b": url_b,
                        "fichier_b": fic_b,
                        "hash": hash_a,
                        "distance_hamming": dist,
                    }
                )

    doublons.sort(key=lambda x: x["distance_hamming"])
    return doublons


def evaluer_reference(csv_path: Path | str = "reference.csv") -> dict:
    """Évalue la qualité de lecture OCR / détection d'anomalies sur reference.csv."""
    chemin = Path(csv_path)
    if not chemin.exists():
        return {"present": False, "nb_lignes": 0}

    with chemin.open("r", encoding="utf-8", newline="") as f:
        lignes = list(csv.DictReader(f))

    total = len(lignes)
    lus = 0
    corrects_prix = 0
    tp = fp = fn = 0

    for row in lignes:
        reel_str = (row.get("prix_reel") or "").strip()
        ocr_str = (row.get("prix_ocr") or "").strip()
        if ocr_str:
            lus += 1
        if reel_str and ocr_str:
            try:
                v_reel = float(reel_str)
                v_ocr = float(ocr_str)
                if v_reel > 0 and abs(v_ocr - v_reel) / v_reel <= 0.05:
                    corrects_prix += 1
            except ValueError:
                pass

        suspect_reel = (row.get("anomalie_reelle") or "").strip().lower() in ("1", "true", "oui", "yes")
        suspect_pred = (row.get("anomalie_predite") or "").strip().lower() in ("1", "true", "oui", "yes")
        if suspect_pred and suspect_reel:
            tp += 1
        elif suspect_pred and not suspect_reel:
            fp += 1
        elif not suspect_pred and suspect_reel:
            fn += 1

    precision = round(tp / (tp + fp), 4) if (tp + fp) else 0.0
    rappel = round(tp / (tp + fn), 4) if (tp + fn) else 0.0

    return {
        "present": True,
        "nb_lignes": total,
        "atteint_minimum_30": total >= 30,
        "taux_lecture_ocr": round(lus / total, 4) if total else 0.0,
        "precision_prix_5pct": round(corrects_prix / total, 4) if total else 0.0,
        "anomalies_tp": tp,
        "anomalies_fp": fp,
        "anomalies_fn": fn,
        "precision_anomalies": precision,
        "rappel_anomalies": rappel,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Mission 5 : OCR, vérifications et doublons perceptuels")
    parser.add_argument("--db", default="locale.sqlite3")
    parser.add_argument("--captures-dir", default="captures")
    parser.add_argument("--images-dir", default="images")
    parser.add_argument("--reference", default="reference.csv")
    parser.add_argument("--seuil-ecart", type=float, default=0.25)
    parser.add_argument("--seuil-hamming", type=int, default=6)
    parser.add_argument("--pretraitement", default="gris_contraste", choices=["brut", "gris_contraste", "binaire"])
    parser.add_argument("--limite", type=int, default=None)
    args = parser.parse_args()

    res_ocr = verifier_annonces_ocr(
        args.db,
        args.captures_dir,
        args.images_dir,
        seuil_ecart=args.seuil_ecart,
        pretraitement=args.pretraitement,
        limite=args.limite,
    )
    doublons = detecter_doublons_perceptuels(args.db, seuil_distance=args.seuil_hamming)
    ref = evaluer_reference(args.reference)

    print(
        json.dumps(
            {
                "verification_ocr": res_ocr,
                "doublons_perceptuels": {
                    "seuil_hamming": args.seuil_hamming,
                    "nb_paires": len(doublons),
                    "aperçu": doublons[:10],
                },
                "reference_csv": ref,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
