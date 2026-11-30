"""Mission 3 : espace partenaire, puis rejeu de l'API interne.

    python -m vigie.espace

1. Le navigateur se connecte et affiche le tableau de bord.
2. On observe la requête que la page envoie à l'API interne.
3. Cette requête est rejouée sans navigateur, par le Collecteur, avec la même session.
"""

import asyncio
import logging
import sys
from datetime import date
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError

from . import base, config, navigateur
from .collecte import Collecteur
from .erreurs import ErreurCollecte

journal = logging.getLogger("vigie.espace")

Compteur = Annotated[int, Field(ge=0)]


class ConnexionRefusee(ErreurCollecte):
    """Identifiants refusés par le site."""


class Statistique(BaseModel):
    annonce: Annotated[str, Field(pattern=r"^A\d+$")]
    vues: Compteur
    clics: Compteur
    ajouts_panier: Compteur
    ventes: Compteur


class Reponse(BaseModel):
    groupe: str
    genere_le: str
    controle: str
    annonces: list[Statistique]


async def observer_api(reglages, contexte):
    """Se connecte et rend (adresse, en-têtes) de la requête vers l'API interne."""
    page = await contexte.new_page()
    vues = []
    page.on("request", lambda r: vues.append(r) if r.resource_type in ("fetch", "xhr") else None)
    await page.goto(reglages.url_wouri + "/espace/connexion")
    await page.fill("#identifiant", reglages.identifiant)
    await page.fill("#mot_de_passe", reglages.mot_de_passe)
    await page.click("#form-connexion button[type=submit]")
    await page.wait_for_load_state("load")
    # Une seule tentative : insister sur un compte refusé n'aurait aucun sens.
    if await page.locator("#form-connexion").count():
        raise ConnexionRefusee(
            f"compte « {reglages.identifiant} » refusé : vérifier WOURI_IDENTIFIANT"
            " et WOURI_MOT_DE_PASSE dans .env")
    await page.locator("table.stats").wait_for()
    for requete in vues:
        if urlsplit(requete.url).path.startswith("/espace/api/"):
            utiles = {n: v for n, v in requete.headers.items() if n == "x-requested-with"}
            return requete.url, utiles
    raise ErreurCollecte("aucune requête vers l'API interne observée")


async def relever(reglages, connexion, transport=None) -> int:
    if not reglages.mot_de_passe:
        raise ConnexionRefusee("WOURI_MOT_DE_PASSE absent de .env")
    async with Collecteur(reglages, connexion, transport=transport) as vigie:
        async with navigateur.ouvrir(vigie, connexion) as (contexte, _, _):
            adresse, entetes = await observer_api(reglages, contexte)
        # Navigateur fermé : la suite est un simple client HTTP.
        reponse = await vigie.requete("GET", adresse, headers=entetes)
    if reponse.status_code != 200:
        raise ErreurCollecte(f"API interne : statut {reponse.status_code}")
    try:
        donnees = Reponse.model_validate_json(reponse.content)
    except ValidationError as erreur:
        raise ErreurCollecte(f"API interne : réponse inattendue ({erreur.error_count()} erreurs)") from erreur
    if donnees.groupe != reglages.groupe:
        raise ErreurCollecte(f"statistiques du groupe {donnees.groupe}, attendu {reglages.groupe}")

    jour = date.today().isoformat()
    for ligne in donnees.annonces:
        base.noter_statistique(connexion, jour, donnees.genere_le, ligne.model_dump())
    base.noter_controle(connexion, navigateur.chemin_de(adresse), donnees.controle, jour, "api")
    journal.info("%d annonces, statistiques du %s", len(donnees.annonces), donnees.genere_le)
    return len(donnees.annonces)


def main() -> int:
    reglages = config.charger()
    connexion = base.ouvrir(reglages.base)
    try:
        asyncio.run(relever(reglages, connexion))
        return 0
    except ErreurCollecte as erreur:
        journal.error("%s", erreur)
        return 1
    finally:
        connexion.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    sys.exit(main())
