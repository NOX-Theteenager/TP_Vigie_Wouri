"""Navigateur Playwright dont TOUTES les requêtes passent par le Collecteur.

Chromium ne connaît ni le robots.txt ni le Crawl-delay. Chaque requête est donc
interceptée, confiée au Collecteur (mission 1), et sa réponse rendue à la page.
"""

import json
import logging
from contextlib import asynccontextmanager
from datetime import date
from urllib.parse import urlsplit

from playwright.async_api import Error as ErreurPlaywright
from playwright.async_api import async_playwright
from scrapy.http import HtmlResponse

from collecte_annonces import extraction

from . import base
from .collecte import Collecteur
from .erreurs import ErreurCollecte

journal = logging.getLogger("vigie.navigateur")

# Fixés : deux captures de jours différents restent comparables.
FENETRE = {"width": 1280, "height": 900}
ECHELLE = 2
ATTENTE_MS = 120_000  # une page peut attendre son tour chez le Collecteur

# En-têtes de la page transmis au site ; les autres relèvent du Collecteur.
A_TRANSMETTRE = ("accept", "accept-language", "content-type", "referer", "x-requested-with")
ENTETES_TRANSPORT = ("content-encoding", "content-length", "transfer-encoding", "set-cookie")

# Filet de sécurité : une requête qui échapperait à l'interception irait vers ce
# mandataire inexistant et échouerait, au lieu d'atteindre un site.
OPTIONS = ["--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>"]


class Pont:
    """Relie les pages du navigateur au Collecteur et relève les jetons."""

    def __init__(self, vigie: Collecteur, connexion):
        self._vigie = vigie
        self._connexion = connexion
        self._statiques = {}     # feuilles de style et scripts : une fois par exécution
        self.groupe_lu = None    # code de groupe inscrit dans les pages
        self.refus = []          # adresses non demandées ou en échec

    async def traiter(self, route):
        requete = route.request
        try:
            reponse = await self._demander(requete)
        except ErreurCollecte as erreur:
            journal.warning("%s : %s", requete.url, erreur)
            self.refus.append(requete.url)
            await self._sans_bruit(route.abort("blockedbyclient"))
            return
        await self._sans_bruit(route.fulfill(
            status=reponse.status_code,
            headers={n: v for n, v in reponse.headers.items() if n not in ENTETES_TRANSPORT},
            body=reponse.content))

    async def _demander(self, requete):
        statique = requete.method == "GET" and urlsplit(requete.url).path.startswith("/static/")
        if statique and requete.url in self._statiques:
            return self._statiques[requete.url]
        entetes = {n: v for n, v in requete.headers.items() if n in A_TRANSMETTRE}
        reponse = await self._vigie.requete(
            requete.method, requete.url, headers=entetes, content=requete.post_data_buffer)
        if statique and reponse.status_code == 200:
            self._statiques[requete.url] = reponse
        self._relever_jeton(reponse)
        return reponse

    def _relever_jeton(self, reponse):
        type_contenu = reponse.headers.get("content-type", "")
        jeton, source = None, ""
        if type_contenu.startswith("text/html"):
            page = HtmlResponse(str(reponse.url), body=reponse.content, encoding="utf-8")
            jeton, groupe = extraction.jeton(page)
            source = "html"
            self.groupe_lu = groupe or self.groupe_lu
        elif type_contenu.startswith("application/json"):
            try:
                donnees = reponse.json()
            except json.JSONDecodeError:
                return
            jeton = donnees.get("controle") if isinstance(donnees, dict) else None
            source = "api"
        if jeton:
            base.noter_controle(self._connexion, chemin_de(reponse.url), str(jeton),
                                date.today().isoformat(), source)

    @staticmethod
    async def _sans_bruit(action):
        try:
            await action
        except ErreurPlaywright:
            pass  # la page a été fermée entre-temps


def chemin_de(url) -> str:
    adresse = urlsplit(str(url))
    return adresse.path + (f"?{adresse.query}" if adresse.query else "")


@asynccontextmanager
async def ouvrir(vigie: Collecteur, connexion):
    """Rend (contexte, pont, description du navigateur)."""
    async with async_playwright() as playwright:
        chromium = await playwright.chromium.launch(headless=True, args=OPTIONS)
        try:
            contexte = await chromium.new_context(
                viewport=FENETRE, device_scale_factor=ECHELLE, locale="fr-FR",
                timezone_id="Africa/Douala", color_scheme="light", reduced_motion="reduce",
                service_workers="block")
            contexte.set_default_timeout(ATTENTE_MS)
            contexte.set_default_navigation_timeout(ATTENTE_MS)
            pont = Pont(vigie, connexion)
            await contexte.route("**/*", pont.traiter)
            nom = (f"chromium {chromium.version} "
                   f"{FENETRE['width']}x{FENETRE['height']}@{ECHELLE}")
            yield contexte, pont, nom
        finally:
            await chromium.close()
