"""Mission 4 : téléchargement asynchrone d'images via le Collecteur, empreintes et EXIF.

Les fichiers portent un nom tiré de leur adresse : le même d'une exécution à l'autre,
ce qui permet de répondre à un 304 avec le fichier déjà présent.
"""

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
from .config import RACINE, Config
from .erreurs import ErreurCollecte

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
            pixels = list(gris.get_flattened_data() if hasattr(gris, "get_flattened_data") else gris.getdata())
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


def _precedent(connexion, url: str) -> dict | None:
    """Dernier téléchargement réussi de cette adresse, si son fichier existe encore."""
    ligne = connexion.execute(
        "SELECT * FROM images_telechargees WHERE url = ? AND fichier_local IS NOT NULL", (url,)).fetchone()
    if ligne is None:
        return None
    colonnes = [c[1] for c in connexion.execute("PRAGMA table_info(images_telechargees)")]
    precedent = dict(zip(colonnes, ligne))
    return precedent if (RACINE / precedent["fichier_local"]).is_file() else None


def _relatif(chemin: Path) -> str:
    try:
        return str(chemin.resolve().relative_to(RACINE))
    except ValueError:
        return str(chemin)


def _echec(url: str, statut: str, type_mime=None, etag=None, octets=0) -> dict:
    return {"url": url, "fichier_local": None, "etag": etag, "type_mime": type_mime, "octets": octets,
            "largeur": None, "hauteur": None, "sha256": None, "phash": None, "exif_appareil": None,
            "exif_date": None, "exif_gps": None, "statut_validation": statut,
            "date_telechargement": base.maintenant()}


def nom_stable(url: str) -> str:
    """Le même nom pour la même adresse, d'une exécution à l'autre."""
    extension = Path(url.split("?", 1)[0]).suffix.lower()
    if extension not in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        extension = ".jpg"
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:20] + extension


async def telecharger_image(
    vigie: Collecteur,
    connexion,
    url: str,
    dossier_cible: Path,
    nom_fichier: str,
    *,
    taille_max: int = TAILLE_MAX_OCTETS,
    largeur_max: int | None = None,
) -> dict:
    """Télécharge une image par blocs via le Collecteur, vérifie type, taille et largeur,
    puis calcule empreintes et EXIF. Une image inchangée (304) n'est pas retéléchargée."""
    precedent = _precedent(connexion, url)
    chemin_final = RACINE / precedent["fichier_local"] if precedent else dossier_cible / nom_fichier
    en_tetes = {"If-None-Match": precedent["etag"]} if precedent and precedent["etag"] else {}

    async with vigie.flux("GET", url, headers=en_tetes) as reponse:
        if reponse.status_code == 304 and precedent:
            # Rien n'a changé : on garde tout ce qui est connu, seule la date change.
            donnees = {**precedent, "etag": reponse.headers.get("etag") or precedent["etag"],
                       "statut_validation": "non_modifie", "date_telechargement": base.maintenant()}
            base.noter_image_telechargee(connexion, donnees)
            return donnees

        etag = reponse.headers.get("etag")
        type_mime = (reponse.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        if reponse.status_code != 200:
            donnees = _echec(url, f"http_{reponse.status_code}", type_mime or None)
        elif not type_mime.startswith("image/"):
            donnees = _echec(url, "rejete_type", type_mime or None, etag)
        elif (annonce := reponse.headers.get("content-length", "")).isdigit() and int(annonce) > taille_max:
            # Refusé sur la taille annoncée, avant de lire le corps.
            donnees = _echec(url, "rejete_taille", type_mime, etag, int(annonce))
        else:
            donnees = await _ecrire(reponse, url, chemin_final, type_mime, etag, taille_max, largeur_max)
    base.noter_image_telechargee(connexion, donnees)
    return donnees


async def _ecrire(reponse, url, chemin_final: Path, type_mime, etag, taille_max, largeur_max) -> dict:
    chemin_final.parent.mkdir(parents=True, exist_ok=True)
    fd, nom_tmp = tempfile.mkstemp(dir=str(chemin_final.parent), prefix=".tmp_img_")
    chemin_tmp = Path(nom_tmp)
    total = 0
    try:
        with open(fd, "wb") as fichier:
            async for bloc in reponse.aiter_bytes(chunk_size=TAILLE_BLOC):
                total += len(bloc)
                if total > taille_max:  # le serveur a menti sur la taille, ou ne l'a pas donnée
                    chemin_tmp.unlink(missing_ok=True)
                    return _echec(url, "rejete_taille", type_mime, etag, total)
                fichier.write(bloc)
        try:
            with Image.open(chemin_tmp) as image:
                image.verify()
            with Image.open(chemin_tmp) as image:
                largeur, hauteur = image.size
        except Exception:
            chemin_tmp.unlink(missing_ok=True)
            return _echec(url, "erreur_image", type_mime, etag, total)
        if largeur_max and largeur > largeur_max:
            chemin_tmp.unlink(missing_ok=True)
            return _echec(url, "rejete_largeur", type_mime, etag, total)
        chemin_tmp.replace(chemin_final)  # jamais de fichier à moitié écrit
    except BaseException:
        chemin_tmp.unlink(missing_ok=True)
        raise
    return {"url": url, "fichier_local": _relatif(chemin_final), "etag": etag, "type_mime": type_mime,
            "octets": total, "largeur": largeur, "hauteur": hauteur,
            "sha256": calculer_sha256(chemin_final), "phash": calculer_dhash(chemin_final),
            **extraire_exif(chemin_final), "statut_validation": "ok",
            "date_telechargement": base.maintenant()}


async def telecharger_photos_annonces(
    config: Config,
    connexion,
    urls: Iterable[str] | None = None,
    *,
    dossier_images: Path | None = None,
    limite_concurrente: int = 2,
    transport=None,
) -> list[dict]:
    """Télécharge les photos des annonces. Une image en échec n'arrête pas les autres."""
    dossier = dossier_images or RACINE / "images" / "annonces"
    if urls is None:
        liste_urls = [r[0] for r in connexion.execute("SELECT DISTINCT url FROM photos ORDER BY url")]
    else:
        liste_urls = list(dict.fromkeys(urls))
    sem = asyncio.Semaphore(max(1, limite_concurrente))

    async with Collecteur(config, connexion, transport=transport) as vigie:
        async def tache(url: str) -> dict:
            async with sem:
                try:
                    return await telecharger_image(vigie, connexion, url, dossier, nom_stable(url))
                except (ErreurCollecte, OSError) as erreur:
                    journal.error("%s : %s", url, erreur)
                    donnees = _echec(url, "erreur")
                    if _precedent(connexion, url) is None:  # ne pas effacer un bon résultat ancien
                        base.noter_image_telechargee(connexion, donnees)
                    return donnees

        resultats = await asyncio.gather(*(tache(u) for u in liste_urls))
    bilan = {}
    for r in resultats:
        bilan[r["statut_validation"]] = bilan.get(r["statut_validation"], 0) + 1
    journal.info("photos : %s", bilan)
    return list(resultats)
