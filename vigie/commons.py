"""Collecte d'images sur Wikimedia Commons pour Douala, Yaoundé et Bafoussam."""

from __future__ import annotations

import asyncio
import html
import logging
import re
from pathlib import Path
from typing import Iterable

from . import base
from .collecte import Collecteur
from .config import Config
from .telechargement import telecharger_image

journal = logging.getLogger("vigie.commons")

API_COMMONS = "https://commons.wikimedia.org/w/api.php"
VILLES_CATEGORIES: dict[str, list[str]] = {
    "Douala": ["Category:Douala", "Category:Buildings in Douala"],
    "Yaoundé": ["Category:Yaoundé", "Category:Buildings in Yaoundé"],
    "Bafoussam": ["Category:Bafoussam"],
}
LARGEUR_MAX_MINIATURE = 800
LICENCES_AUTORISEES = (
    "public domain",
    "pd",
    "cc0",
    "cc by",
    "cc-by",
    "cc by-sa",
    "cc-by-sa",
)


def _nettoyer_html(texte: str | None) -> str:
    if not texte:
        return ""
    sans_balises = re.sub(r"<[^>]+>", " ", texte)
    propre = html.unescape(sans_balises)
    return re.sub(r"\s+", " ", propre).strip()


def _licence_autorisee(extmetadata: dict) -> tuple[bool, str]:
    """Vérifie si la licence déclarée est dans les licences autorisées."""
    short_name = _nettoyer_html((extmetadata.get("LicenseShortName") or {}).get("value"))
    license_id = _nettoyer_html((extmetadata.get("License") or {}).get("value"))
    usage_terms = _nettoyer_html((extmetadata.get("UsageTerms") or {}).get("value"))

    candidat = short_name or license_id or usage_terms or "Inconnue"
    norm = candidat.lower().replace("_", " ").strip()

    # Refuser explicitement les variantes NonCommercial ou NoDerivatives
    if "noncommercial" in norm or "nc" in re.findall(r"\b[a-z0-9-]+\b", norm) and "cc-by-nc" in norm:
        return False, candidat
    if "no derivatives" in norm or "nd" in re.findall(r"\b[a-z0-9-]+\b", norm) and "nd" in norm.split():
        return False, candidat

    for motif in LICENCES_AUTORISEES:
        if motif in norm:
            return True, candidat

    return False, candidat


def formater_credit(auteur: str, licence: str, url_description: str) -> str:
    """Produit une mention de crédit claire (auteur, licence, lien)."""
    auteur_propre = auteur.strip() or "Auteur inconnu"
    licence_propre = licence.strip() or "Licence non précisée"
    return f"« {auteur_propre} » — {licence_propre} ({url_description})"


async def collecter_commons_ville(
    vigie: Collecteur,
    connexion,
    ville: str,
    categories: Iterable[str],
    *,
    dossier_images: Path = Path("images/commons"),
    telecharger_fichiers: bool = True,
    limite_par_categorie: int = 25,
) -> list[dict]:
    """Interroge l'API Commons avec pagination continue pour une ville."""
    retenues: list[dict] = []
    vues_titres: set[str] = set()

    for categorie in categories:
        params_base = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "generator": "categorymembers",
            "gcmtitle": categorie,
            "gcmnamespace": "6",  # Espace de noms Fichier / File
            "gcmtype": "file",
            "gcmlimit": str(min(50, max(1, limite_par_categorie))),
            "prop": "imageinfo",
            "iiprop": "url|size|sha1|extmetadata",
            "iiurlwidth": str(min(800, LARGEUR_MAX_MINIATURE)),
        }
        suite: dict[str, str] = {}
        collectees_cat = 0

        while collectees_cat < limite_par_categorie:
            reponse = await vigie.requete("GET", API_COMMONS, params={**params_base, **suite})
            if reponse.status_code != 200:
                journal.warning("Commons %s (%s) : statut %s", ville, categorie, reponse.status_code)
                break

            donnees = reponse.json()
            pages = ((donnees.get("query") or {}).get("pages")) or []
            for page in pages:
                if collectees_cat >= limite_par_categorie:
                    break
                titre = page.get("title") or ""
                if not titre or titre in vues_titres:
                    continue
                infos = page.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                thumb_url = info.get("thumburl") or info.get("url")
                thumb_width = info.get("thumbwidth") or info.get("width")
                thumb_height = info.get("thumbheight") or info.get("height")
                url_desc = info.get("descriptionurl") or info.get("url") or ""

                if not thumb_url or not thumb_width or int(thumb_width) > LARGEUR_MAX_MINIATURE:
                    continue

                ext = info.get("extmetadata") or {}
                autorisee, licence_libelle = _licence_autorisee(ext)
                if not autorisee:
                    continue

                auteur = _nettoyer_html((ext.get("Artist") or {}).get("value")) or "Auteur inconnu"
                credit = formater_credit(auteur, licence_libelle, url_desc)

                if telecharger_fichiers:
                    nom_propre = re.sub(r"[^A-Za-z0-9._-]", "_", titre.split(":", 1)[-1])[:60]
                    if not nom_propre.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        nom_propre = f"{nom_propre}.jpg"
                    res_dl = await telecharger_image(
                        vigie, connexion, thumb_url, dossier_images / ville.lower(), nom_propre
                    )
                    if res_dl["statut_validation"] not in ("ok", "non_modifie"):
                        continue

                vues_titres.add(titre)
                collectees_cat += 1
                ligne = {
                    "titre_fichier": titre,
                    "ville": ville,
                    "url_miniature": thumb_url,
                    "largeur": int(thumb_width),
                    "hauteur": int(thumb_height) if thumb_height else None,
                    "sha1": info.get("sha1"),
                    "licence": licence_libelle,
                    "auteur": auteur,
                    "mention_credit": credit,
                    "url_description": url_desc,
                    "date_collecte": base.maintenant(),
                }
                base.noter_commons_image(connexion, ligne)
                retenues.append(ligne)

            continuer = donnees.get("continue")
            if not continuer or not isinstance(continuer, dict):
                break
            suite = {k: str(v) for k, v in continuer.items() if k != "continue"}
            if not suite:
                break

    return retenues


async def executer_mission4(
    config: Config,
    connexion,
    *,
    villes: dict[str, list[str]] | None = None,
    telecharger_annonces: bool = True,
    telecharger_commons: bool = True,
    limite_par_categorie: int = 20,
) -> dict:
    """Lance le téléchargement des photos d'annonces et la collecte Wikimedia Commons."""
    from .telechargement import telecharger_photos_annonces

    bilan = {"annonces": [], "commons": []}
    if telecharger_annonces:
        bilan["annonces"] = await telecharger_photos_annonces(config, connexion)

    if telecharger_commons:
        cibles = villes or VILLES_CATEGORIES
        async with Collecteur(config, connexion) as vigie:
            for ville, cats in cibles.items():
                items = await collecter_commons_ville(
                    vigie,
                    connexion,
                    ville,
                    cats,
                    limite_par_categorie=limite_par_categorie,
                )
                bilan["commons"].extend(items)

    return bilan


def main() -> None:
    import sys
    from .config import charger

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s : %(message)s",
    )
    reglages = charger()
    connexion = base.ouvrir(reglages.base)
    args = set(sys.argv[1:])
    only_annonces = "--annonces-only" in args
    only_commons = "--commons-only" in args

    resultat = asyncio.run(
        executer_mission4(
            reglages,
            connexion,
            telecharger_annonces=not only_commons,
            telecharger_commons=not only_annonces,
        )
    )
    journal.info(
        "Mission 4 terminée : %d photos d'annonces traitées, %d images Commons retenues",
        len(resultat["annonces"]),
        len(resultat["commons"]),
    )


if __name__ == "__main__":
    main()
