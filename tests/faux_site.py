"""Faux site Wouri servi depuis tests/pages, et lancement du vrai spider dessus.

Exécuté dans un processus à part : python tests/faux_site.py base.sqlite3 scenario
(la boucle d'événements de Scrapy ne peut pas être relancée dans un même processus).
"""

import json
import sys
from pathlib import Path

PAGES = Path(__file__).parent / "pages"
sys.path.insert(0, str(PAGES.parent.parent))

import httpx2  # noqa: E402

from vigie.config import Config  # noqa: E402

SITE = "http://127.0.0.1:8000"
ROUTES = {
    "/annonces/": "liste_1.html",
    "/annonces/?page=2": "liste_2.html",
    "/annonce/le-chant-des-pecheurs-a0001": "fiche_galerie.html",
    "/annonce/la-maison-des-anciens-a0003": "fiche_bandeau.html",
    "/annonce/le-chant-de-foumban-a0145": "fiche_a0145.html",
    "/partenaires/": "partenaires.html",
    "/partenaire/librairie-saint-esprit": "partenaire_librairie-saint-esprit.html",
    "/partenaire/les-feuilles-du-wouri": "partenaire_les-feuilles-du-wouri.html",
    "/partenaire/librairie-du-plateau": "partenaire_librairie-du-plateau.html",
}


class FauxSite:
    def __init__(self, scenario="normal"):
        self.scenario, self.demandes = scenario, []

    def __deepcopy__(self, memo):
        return self  # Scrapy copie ses réglages ; les demandes doivent rester ici

    def __call__(self, requete):
        chemin = requete.url.raw_path.decode()
        self.demandes.append((chemin, requete.headers["user-agent"]))
        if chemin == "/robots.txt":
            return httpx2.Response(200, text="User-agent: *\nDisallow: /recherche\n")
        if chemin not in ROUTES:
            return httpx2.Response(404)
        page = (PAGES / ROUTES[chemin]).read_text()
        if self.scenario == "fiche_fausse" and chemin.endswith("a0145"):
            page = page.replace('"isbn": "97', '"isbn": "96')
        if self.scenario == "fiche_absente" and chemin.endswith("a0145"):
            return httpx2.Response(404)
        if self.scenario == "lien_interdit" and chemin == "/partenaires/":
            page = page.replace("/partenaire/librairie-saint-esprit", "/recherche?q=x")
        if self.scenario == "prix_change":
            # Le site écrit ses prix avec une espace insécable.
            page = page.replace("4\u202f500 FCFA", "4\u202f900 FCFA")
        if self.scenario == "429" and chemin.endswith("a0001") and (
                [c for c, _ in self.demandes].count(chemin) == 1):
            return httpx2.Response(429, headers={"Retry-After": "1"})
        return httpx2.Response(200, html=page)


def main(base, scenario):
    from scrapy.crawler import CrawlerProcess
    from scrapy.utils.project import get_project_settings

    groupe = "G99" if scenario == "autre_groupe" else "G02"
    site = FauxSite(scenario)
    reglages = get_project_settings()
    reglages.setmodule("collecte_annonces.settings")
    reglages.update({
        "VIGIE_CONFIG": Config(groupe, "vigie@ecole.cm", SITE, base=Path(base)),
        "VIGIE_TRANSPORT": httpx2.MockTransport(site),
    })
    processus = CrawlerProcess(reglages)
    processus.crawl("annonces")
    processus.start()
    print(json.dumps(site.demandes))


if __name__ == "__main__":
    main(*sys.argv[1:])
