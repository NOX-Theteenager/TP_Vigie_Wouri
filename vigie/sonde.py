"""Vérification manuelle : python -m vigie.sonde [chemin]

Fait une requête vers le site Wouri par le module de collecte, puis affiche
les lignes correspondantes de la table requetes.
"""

import asyncio
import logging
import sys

from . import base, config
from .collecte import Collecteur
from .erreurs import ErreurCollecte


async def sonder(chemin: str) -> int:
    reglages = config.charger()
    connexion = base.ouvrir(reglages.base)
    depart = connexion.execute("SELECT coalesce(max(rowid), 0) FROM requetes").fetchone()[0]
    code = 0
    async with Collecteur(reglages, connexion) as vigie:
        try:
            reponse = await vigie.requete("GET", reglages.url_wouri + chemin)
            print(reponse.status_code, reponse.headers.get("content-type"),
                  len(reponse.content), "octets")
        except ErreurCollecte as erreur:
            print(f"{type(erreur).__name__} : {erreur}")
            code = 1
    print("Requêtes réellement envoyées :")
    for ligne in connexion.execute("SELECT * FROM requetes WHERE rowid > ?", (depart,)):
        print("  ", *ligne)
    connexion.close()
    return code


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s : %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    sys.exit(asyncio.run(sonder(sys.argv[1] if len(sys.argv) > 1 else "/")))
