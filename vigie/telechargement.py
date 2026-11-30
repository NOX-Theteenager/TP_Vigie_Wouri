"""Téléchargement asynchrone d'images via Collecteur, empreintes et EXIF."""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import tempfile
from pathlib import Path
from typing import Iterable

from PIL import ExifTags, Image

from . import base
from .collecte import Collecteur
from .config import Config

journal = logging.getLogger("vigie.telechargement")

TAILLE_MAX_OCTETS = 25 * 1024 * 1024  # 25 Mo plafond de sécurité
TAILLE_BLOC = 65536


def _convertir_rationnel(valeur) -> float | None:
    try:
        if hasattr(valeur, "numerator") and hasattr(valeur, "denominator"):
            return float(valeur.numerator) / float(valeur.denominator) if valeur.denominator else None
        if isinstance(valeur, (tuple, list)) and len(valeur) == 2:
            num, den = valeur
            return float(num) / float(den) if den else None
        return float(valeur)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _gps_en_degres(gps_info: dict) -> str | None:
    if not gps_info:
        return None
    noms = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_info.items()}
    lat = noms.get("GPSLatitude")
    lat_ref = noms.get("GPSLatitudeRef")
    lon = noms.get("GPSLongitude")
    lon_ref = noms.get("GPSLongitudeRef")
    if not (lat and lat_ref and lon and lon_ref) or len(lat) < 3 or len(lon) < 3:
        return None
    try:
        la = [_convertir_rationnel(x) for x in lat[:3]]
        lo = [_convertir_rationnel(x) for x in lon[:3]]
        if None in la or None in lo:
            return None
        lat_dec = la[0] + la[1] / 60.0 + la[2] / 3600.0
        lon_dec = lo[0] + lo[1] / 60.0 + lo[2] / 3600.0
        if str(lat_ref).upper() == "S":
            lat_dec = -lat_dec
        if str(lon_ref).upper() == "W":
            lon_dec = -lon_dec
        return f"{lat_dec:.6f},{lon_dec:.6f}"
    except Exception:
        return None


def extraire_exif(chemin_image: Path) -> dict[str, str | None]:
    """Extrait appareil photo, date de prise de vue et coordonnées GPS."""
    try:
        with Image.open(chemin_image) as img:
            exif = img.getexif()
            if not exif:
                return {"exif_appareil": None, "exif_date": None, "exif_gps": None}
            tags = {ExifTags.TAGS.get(k, str(k)): v for k, v in exif.items()}
            marque = str(tags.get("Make", "")).strip()
            modele = str(tags.get("Model", "")).strip()
            appareil = " ".join(x for x in (marque, modele) if x and x.lower() not in marque.lower()) or (marque or modele or None)
            if modele and marque and modele.lower().startswith(marque.lower()):
                appareil = modele
            date_val = tags.get("DateTimeOriginal") or tags.get("DateTime")
            date_str = str(date_val).strip() if date_val else None

            gps_str = None
            try:
                gps_ifd = exif.get_ifd(ExifTags.IFD.GPSInfo)
                gps_str = _gps_en_degres(gps_ifd)
            except Exception:
                raw_gps = tags.get("GPSInfo")
                if isinstance(raw_gps, dict):
                    gps_str = _gps_en_degres(raw_gps)

            return {
                "exif_appareil": appareil,
                "exif_date": date_str,
                "exif_gps": gps_str,
            }
    except Exception:
        return {"exif_appareil": None, "exif_date": None, "exif_gps": None}


def calculer_dhash(chemin_image: Path, taille_hash: int = 8) -> str | None:
    """Calcule une empreinte perceptuelle (dHash hexadécimal) via Pillow."""
    try:
        with Image.open(chemin_image) as img:
            gris = img.convert("L").resize(
                (taille_hash + 1, taille_hash), Image.Resampling.LANCZOS
            )
            pixels = list(gris.getdata())
            largeur = taille_hash + 1
            bits = 0
            for y in range(taille_hash):
                ligne = y * largeur
                for x in range(taille_hash):
                    bits = (bits << 1) | (1 if pixels[ligne + x] > pixels[ligne + x + 1] else 0)
            largeur_hex = (taille_hash * taille_hash) // 4
            return f"{bits:0{largeur_hex}x}"
    except Exception:
        return None


def calculer_sha256(chemin_image: Path) -> str:
    h = hashlib.sha256()
    with chemin_image.open("rb") as f:
        while bloc := f.read(TAILLE_BLOC):
            h.update(bloc)
    return h.hexdigest()


def _etag_precedent(connexion, url: str) -> str | None:
    ligne = connexion.execute(
        "SELECT etag FROM images_telechargees WHERE url = ? AND etag IS NOT NULL",
        (url,),
    ).fetchone()
    return ligne[0] if ligne else None


async def telecharger_image(
    vigie: Collecteur,
    connexion,
    url: str,
    dossier_cible: Path,
    nom_fichier: str,
    *,
    taille_max: int = TAILLE_MAX_OCTETS,
) -> dict:
    """Télécharge une image en streaming via Collecteur, vérifie type/taille et calcule empreintes + EXIF."""
    dossier_cible.mkdir(parents=True, exist_ok=True)
    chemin_final = dossier_cible / nom_fichier
    etag_actuel = _etag_precedent(connexion, url)
    en_tetes = {"If-None-Match": etag_actuel} if etag_actuel else {}

    async with vigie.flux("GET", url, headers=en_tetes) as reponse:
        if reponse.status_code == 304:
            donnees = {
                "url": url,
                "fichier_local": str(chemin_final) if chemin_final.exists() else None,
                "etag": reponse.headers.get("etag") or etag_actuel,
                "type_mime": reponse.headers.get("content-type"),
                "octets": 0,
                "largeur": None,
                "hauteur": None,
                "sha256": calculer_sha256(chemin_final) if chemin_final.exists() else None,
                "phash": calculer_dhash(chemin_final) if chemin_final.exists() else None,
                "exif_appareil": None,
                "exif_date": None,
                "exif_gps": None,
                "statut_validation": "non_modifie",
                "date_telechargement": base.maintenant(),
            }
            if chemin_final.exists():
                donnees.update(extraire_exif(chemin_final))
            base.noter_image_telechargee(connexion, donnees)
            return donnees

        if reponse.status_code >= 400:
            donnees = {
                "url": url,
                "fichier_local": None,
                "etag": etag_actuel,
                "type_mime": reponse.headers.get("content-type"),
                "octets": 0,
                "largeur": None,
                "hauteur": None,
                "sha256": None,
                "phash": None,
                "exif_appareil": None,
                "exif_date": None,
                "exif_gps": None,
                "statut_validation": f"http_{reponse.status_code}",
                "date_telechargement": base.maintenant(),
            }
            base.noter_image_telechargee(connexion, donnees)
            return donnees

        type_mime = (reponse.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        if not type_mime.startswith("image/"):
            await reponse.aread()
            donnees = {
                "url": url,
                "fichier_local": None,
                "etag": reponse.headers.get("etag"),
                "type_mime": type_mime or None,
                "octets": len(reponse.content),
                "largeur": None,
                "hauteur": None,
                "sha256": None,
                "phash": None,
                "exif_appareil": None,
                "exif_date": None,
                "exif_gps": None,
                "statut_validation": "rejete_type",
                "date_telechargement": base.maintenant(),
            }
            base.noter_image_telechargee(connexion, donnees)
            return donnees

        longueur_annoncee = reponse.headers.get("content-length")
        if longueur_annoncee and longueur_annoncee.isdigit() and int(longueur_annoncee) > taille_max:
            donnees = {
                "url": url,
                "fichier_local": None,
                "etag": reponse.headers.get("etag"),
                "type_mime": type_mime,
                "octets": int(longueur_annoncee),
                "largeur": None,
                "hauteur": None,
                "sha256": None,
                "phash": None,
                "exif_appareil": None,
                "exif_date": None,
                "exif_gps": None,
                "statut_validation": "rejete_taille",
                "date_telechargement": base.maintenant(),
            }
            base.noter_image_telechargee(connexion, donnees)
            return donnees

        total_octets = 0
        depassement = False
        fd, tmp_name = tempfile.mkstemp(dir=str(dossier_cible), prefix=".tmp_img_")
        chemin_tmp = Path(tmp_name)
        try:
            with open(fd, "wb") as f_tmp:
                async for bloc in reponse.aiter_bytes(chunk_size=TAILLE_BLOC):
                    if not bloc:
                        continue
                    total_octets += len(bloc)
                    if total_octets > taille_max:
                        depassement = True
                        break
                    f_tmp.write(bloc)

            if depassement:
                chemin_tmp.unlink(missing_ok=True)
                donnees = {
                    "url": url,
                    "fichier_local": None,
                    "etag": reponse.headers.get("etag"),
                    "type_mime": type_mime,
                    "octets": total_octets,
                    "largeur": None,
                    "hauteur": None,
                    "sha256": None,
                    "phash": None,
                    "exif_appareil": None,
                    "exif_date": None,
                    "exif_gps": None,
                    "statut_validation": "rejete_taille",
                    "date_telechargement": base.maintenant(),
                }
                base.noter_image_telechargee(connexion, donnees)
                return donnees

            try:
                with Image.open(chemin_tmp) as img:
                    img.verify()
                with Image.open(chemin_tmp) as img:
                    largeur, hauteur = img.size
            except Exception:
                chemin_tmp.unlink(missing_ok=True)
                donnees = {
                    "url": url,
                    "fichier_local": None,
                    "etag": reponse.headers.get("etag"),
                    "type_mime": type_mime,
                    "octets": total_octets,
                    "largeur": None,
                    "hauteur": None,
                    "sha256": None,
                    "phash": None,
                    "exif_appareil": None,
                    "exif_date": None,
                    "exif_gps": None,
                    "statut_validation": "erreur_image",
                    "date_telechargement": base.maintenant(),
                }
                base.noter_image_telechargee(connexion, donnees)
                return donnees

            chemin_tmp.replace(chemin_final)
            exif_data = extraire_exif(chemin_final)
            donnees = {
                "url": url,
                "fichier_local": str(chemin_final),
                "etag": reponse.headers.get("etag"),
                "type_mime": type_mime,
                "octets": total_octets,
                "largeur": largeur,
                "hauteur": hauteur,
                "sha256": calculer_sha256(chemin_final),
                "phash": calculer_dhash(chemin_final),
                "exif_appareil": exif_data["exif_appareil"],
                "exif_date": exif_data["exif_date"],
                "exif_gps": exif_data["exif_gps"],
                "statut_validation": "ok",
                "date_telechargement": base.maintenant(),
            }
            base.noter_image_telechargee(connexion, donnees)
            return donnees
        except Exception:
            chemin_tmp.unlink(missing_ok=True)
            raise


async def telecharger_photos_annonces(
    config: Config,
    connexion,
    urls: Iterable[str] | None = None,
    *,
    dossier_images: Path = Path("images/annonces"),
    limite_concurrente: int = 2,
) -> list[dict]:
    """Télécharge les photos des annonces en asynchrone via Collecteur."""
    if urls is None:
        lignes = connexion.execute("SELECT DISTINCT url FROM photos ORDER BY url").fetchall()
        liste_urls = [r[0] for r in lignes]
    else:
        liste_urls = list(dict.fromkeys(urls))

    sem = asyncio.Semaphore(max(1, limite_concurrente))
    resultats: list[dict] = []

    async with Collecteur(config, connexion) as vigie:
        async def _tache(idx: int, url: str) -> dict:
            async with sem:
                ext = Path(url.split("?", 1)[0]).suffix.lower()
                if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
                    ext = ".jpg"
                digest_court = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
                nom = f"photo_{idx:04d}_{digest_court}{ext}"
                return await telecharger_image(vigie, connexion, url, dossier_images, nom)

        taches = [_tache(i, u) for i, u in enumerate(liste_urls, start=1)]
        resultats = await asyncio.gather(*taches)

    return list(resultats)
