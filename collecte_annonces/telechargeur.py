"""Pont entre Scrapy et le Collecteur : Scrapy décide quoi demander, le
Collecteur décide quand et si c'est permis."""

import logging

from scrapy.core.downloader.handlers.base import BaseDownloadHandler
from scrapy.exceptions import IgnoreRequest
from scrapy.http import Headers
from scrapy.responsetypes import responsetypes

from vigie import base, config
from vigie.collecte import Collecteur
from vigie.erreurs import AdresseInterdite, HoteInconnu

logging.getLogger("httpx2").setLevel(logging.WARNING)

# Décrivent le corps tel que transmis ; celui reçu ici est déjà décompressé.
ENTETES_TRANSPORT = ("content-encoding", "content-length", "transfer-encoding")


class TelechargeurVigie(BaseDownloadHandler):
    lazy = False

    def __init__(self, crawler):
        super().__init__(crawler)
        reglages = crawler.settings.get("VIGIE_CONFIG") or config.charger()
        self._connexion = base.ouvrir(reglages.base)
        self._collecteur = Collecteur(
            reglages, self._connexion, transport=crawler.settings.get("VIGIE_TRANSPORT"))

    async def download_request(self, request):
        try:
            recue = await self._collecteur.requete(
                request.method, request.url,
                headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.5"},
                content=request.body or None)
        except (AdresseInterdite, HoteInconnu) as erreur:
            raise IgnoreRequest(str(erreur)) from erreur
        entetes = Headers()
        for nom, valeur in recue.headers.multi_items():
            if nom.lower() not in ENTETES_TRANSPORT:
                entetes.appendlist(nom, valeur)
        adresse = str(recue.url)  # adresse finale, après redirection éventuelle
        classe = responsetypes.from_args(headers=entetes, url=adresse, body=recue.content)
        return classe(url=adresse, status=recue.status_code, headers=entetes,
                      body=recue.content, request=request)

    async def close(self):
        await self._collecteur.__aexit__(None, None, None)
        self._connexion.close()
