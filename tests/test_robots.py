import httpx2
import pytest

from vigie.robots import Robots

TEXTE = """User-agent: *
Disallow: /recherche
Disallow: /images/originaux/
Crawl-delay: 1

User-agent: GPTBot
Disallow: /
"""


@pytest.mark.parametrize("chemin, permis", [
    ("/", True),
    ("/annonces/?page=2", True),
    ("/images/400/a.jpg", True),
    ("/recherche", False),
    ("/recherche?q=conte", False),
    ("/recherch%65?q=conte", False),
    ("/images/originaux/a.jpg", False),
    ("/images/400/../originaux/a.jpg", False),
    ("/images%2Foriginaux/a.jpg", False),
    ("//images/originaux/a.jpg", False),
    ("/images/originaux/", False),
])
def test_adresses(chemin, permis):
    assert Robots(TEXTE).autorise(httpx2.URL("http://site" + chemin)) is permis


def test_crawl_delay():
    assert Robots(TEXTE).delai == 1.0
    assert Robots("").delai == 0.0


@pytest.mark.parametrize("statut, permis", [(200, False), (404, True), (500, False)])
def test_statut_du_robots(statut, permis):
    robots = Robots.depuis_reponse(statut, TEXTE)
    assert robots.autorise(httpx2.URL("http://site/recherche")) is permis
