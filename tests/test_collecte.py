"""Le module complet, face à un faux serveur (MockTransport) : aucun réseau."""

import asyncio
import time

import httpx2
import pytest

from vigie import base
from vigie.collecte import Collecteur
from vigie.config import Config
from vigie.erreurs import AdresseInterdite, AttenteTropLongue, EchecDefinitif, HoteInconnu

SITE = "http://127.0.0.1:8000"
API = "https://commons.wikimedia.org/w/api.php"
ROBOTS = "User-agent: *\nDisallow: /recherche\nDisallow: /images/originaux/\nCrawl-delay: 1\n"


class Banc:
    """Faux serveur, fausse horloge, base en mémoire."""

    def __init__(self, repondre=None, robots=ROBOTS, statut_robots=200, **options):
        self.t, self.recues = 1000.0, []
        self.repondre = repondre or (lambda requete: httpx2.Response(200, text="ok"))
        self.robots, self.statut_robots = robots, statut_robots
        self.connexion = base.ouvrir(":memory:")
        self.config = Config(groupe="G07", courriel="vigie@ecole.cm", url_wouri=SITE)
        options = {"horloge": lambda: self.t, "dormir": self.dormir, **options}
        self.vigie = Collecteur(self.config, self.connexion,
                                transport=httpx2.MockTransport(self.servir), **options)

    async def dormir(self, secondes):
        self.t += secondes

    async def servir(self, requete):
        self.recues.append((requete, self.t))
        if requete.url.path == "/robots.txt":
            return httpx2.Response(self.statut_robots, text=self.robots)
        reponse = self.repondre(requete)
        if asyncio.iscoroutine(reponse):
            reponse = await reponse
        if isinstance(reponse, Exception):
            raise reponse
        return reponse

    @property
    def chemins(self):
        return [r.url.path for r, _ in self.recues]

    @property
    def instants(self):
        return [t for _, t in self.recues]

    def table(self):
        return self.connexion.execute("SELECT source, url, statut, octets FROM requetes").fetchall()

    def lancer(self, *urls, methode="GET", **options):
        async def scenario():
            async with self.vigie:
                return [await self.vigie.requete(methode, u, **options) for u in urls]
        return asyncio.run(scenario())


def suite(*reponses):
    """Rend ces réponses dans l'ordre, une par requête."""
    reste = list(reponses)
    return lambda requete: reste.pop(0)


async def par_blocs(total):
    """Corps lu au fil de l'eau, comme sur le réseau."""
    for _ in range(total // 10):
        yield b"x" * 10


# --- robots.txt ----------------------------------------------------------

@pytest.mark.parametrize("chemin", [
    "/recherche?q=a", "/images/originaux/1.jpg", "/images/400/../originaux/1.jpg"])
def test_adresse_interdite_jamais_demandee(chemin):
    banc = Banc()
    with pytest.raises(AdresseInterdite):
        banc.lancer(SITE + chemin)
    assert banc.chemins == ["/robots.txt"]
    assert [u for _, u, _, _ in banc.table()] == [SITE + "/robots.txt"]


def test_parametres_soumis_au_robots():
    banc = Banc(robots="User-agent: *\nDisallow: /*tri=\n")
    with pytest.raises(AdresseInterdite):
        banc.lancer(SITE + "/annonces/", params={"tri": "prix"})
    assert banc.chemins == ["/robots.txt"]


def test_redirection_vers_adresse_interdite_non_suivie():
    banc = Banc(suite(httpx2.Response(302, headers={"Location": "/recherche"})))
    with pytest.raises(AdresseInterdite):
        banc.lancer(SITE + "/annonces/")
    assert banc.chemins == ["/robots.txt", "/annonces/"]


def test_robots_lu_en_premier_et_une_seule_fois_en_parallele():
    banc = Banc()

    async def scenario():
        async with banc.vigie as v:
            await asyncio.gather(*(v.requete("GET", f"{SITE}/p{n}") for n in range(5)))
    asyncio.run(scenario())
    assert banc.chemins[0] == "/robots.txt" and banc.chemins.count("/robots.txt") == 1


def test_robots_inaccessible_aucune_collecte():
    banc = Banc(statut_robots=503, essais=2)
    with pytest.raises(EchecDefinitif):
        banc.lancer(SITE + "/")
    assert set(banc.chemins) == {"/robots.txt"}


def test_robots_inaccessible_pas_relu_pour_chaque_adresse():
    banc = Banc(statut_robots=503, essais=2)

    async def scenario():
        async with banc.vigie as v:
            for chemin in ("/a", "/b", "/c"):
                with pytest.raises(EchecDefinitif):
                    await v.requete("GET", SITE + chemin)
    asyncio.run(scenario())
    assert banc.chemins == ["/robots.txt", "/robots.txt"]


def test_crawl_delay_applique():
    banc = Banc()
    banc.lancer(SITE + "/a", SITE + "/b")
    assert banc.instants == [1000, 1001, 1002]


# --- 429 et 503 ------------------------------------------------------------

def test_429_retarde_la_requete_suivante_du_delai_indique():
    banc = Banc(suite(httpx2.Response(429, headers={"Retry-After": "12"}),
                      httpx2.Response(200, text="ok")))
    assert banc.lancer(SITE + "/a")[0].status_code == 200
    _, premier, second = banc.instants
    assert second - premier == 12


def test_429_retarde_aussi_les_autres_adresses_en_attente():
    async def rep(requete):
        if requete.url.path == "/a" and banc.chemins.count("/a") == 1:
            return httpx2.Response(429, headers={"Retry-After": "12"})
        return httpx2.Response(200)
    banc = Banc(rep)

    async def scenario():
        async with banc.vigie as v:
            await v.verifier(SITE + "/")
            tache = asyncio.create_task(v.requete("GET", SITE + "/a"))
            while "/a" not in banc.chemins:
                await asyncio.sleep(0)
            await asyncio.sleep(0)
            await v.requete("GET", SITE + "/b")
            await tache
    asyncio.run(scenario())
    instants = dict(zip(banc.chemins[2:], banc.instants[2:]))
    assert min(instants.values()) >= banc.instants[1] + 12


@pytest.mark.parametrize("statut", [429, 503])
def test_sans_retry_after_au_moins_cinq_secondes(statut):
    banc = Banc(suite(httpx2.Response(statut), httpx2.Response(statut), httpx2.Response(200)))
    banc.lancer(SITE + "/a")
    _, un, deux, trois = banc.instants
    assert deux - un >= 5 and trois - deux >= 10


def test_429_en_temps_reel():
    banc = Banc(suite(httpx2.Response(429, headers={"Retry-After": "1"}), httpx2.Response(200)),
                robots="", horloge=time.monotonic, dormir=asyncio.sleep)
    debut = time.monotonic()
    banc.lancer(SITE + "/a")
    assert time.monotonic() - debut >= 1


def test_attente_demesuree_abandonnee():
    banc = Banc(suite(httpx2.Response(429, headers={"Retry-After": "86400"})))
    with pytest.raises(AttenteTropLongue):
        banc.lancer(SITE + "/a")
    assert banc.chemins == ["/robots.txt", "/a"]


# --- erreurs temporaires -----------------------------------------------------

def test_reprise_apres_coupure_reseau():
    banc = Banc(suite(httpx2.ConnectError("coupure"), httpx2.Response(200, text="ok")))
    assert banc.lancer(SITE + "/a")[0].text == "ok"
    assert [s for _, _, s, _ in banc.table()] == [200, None, 200]


def test_abandon_apres_le_nombre_d_essais():
    banc = Banc(lambda r: httpx2.Response(503), essais=3)
    with pytest.raises(EchecDefinitif):
        banc.lancer(SITE + "/a")
    assert banc.chemins.count("/a") == 3


def test_post_non_rejoue_apres_coupure():
    banc = Banc(suite(httpx2.ReadError("coupure")))
    with pytest.raises(EchecDefinitif):
        banc.lancer(SITE + "/espace/connexion", methode="POST", data={"x": "1"})
    assert banc.chemins.count("/espace/connexion") == 1


def test_corps_interrompu_redemande():
    async def corps_coupe():
        yield b"debut"
        raise httpx2.ReadError("coupure")
    banc = Banc(suite(httpx2.Response(200, content=corps_coupe()),
                      httpx2.Response(200, text="entier")))
    assert banc.lancer(SITE + "/a")[0].text == "entier"


def test_404_rendu_sans_nouvel_essai():
    banc = Banc(lambda r: httpx2.Response(404))
    assert banc.lancer(SITE + "/absent")[0].status_code == 404
    assert banc.chemins.count("/absent") == 1


# --- sources -------------------------------------------------------------------

def test_user_agent_wouri_non_modifiable():
    banc = Banc()
    banc.lancer(SITE + "/", headers={"user-agent": "Mozilla/5.0"})
    attendu = "VigieWouri/1.0 (+G07; vigie@ecole.cm)"
    assert {r.headers["user-agent"] for r, _ in banc.recues} == {attendu}


def test_user_agent_commons_et_pas_de_robots():
    banc = Banc()
    banc.lancer(API)
    (requete, _), = banc.recues
    assert requete.url.path == "/w/api.php"
    assert requete.headers["user-agent"].startswith("VigieWouri/1.0 (vigie@ecole.cm) httpx2/")


def test_commons_au_plus_trois_requetes_simultanees():
    en_cours = maximum = 0

    async def lente(requete):
        nonlocal en_cours, maximum
        en_cours += 1
        maximum = max(maximum, en_cours)
        await asyncio.sleep(0.01)
        en_cours -= 1
        return httpx2.Response(200)
    banc = Banc(lente)

    async def scenario():
        async with banc.vigie as v:
            await asyncio.gather(*(v.requete("GET", API, params={"n": n}) for n in range(10)))
    asyncio.run(scenario())
    assert maximum == 3


@pytest.mark.parametrize("url", ["https://example.org/", "http://127.0.0.1:9000/",
                                 "http://commons.wikimedia.org/"])
def test_autre_hote_refuse(url):
    banc = Banc()
    with pytest.raises(HoteInconnu):
        banc.lancer(url)
    assert banc.recues == []


# --- table requetes et flux ------------------------------------------------------

def test_chaque_requete_est_enregistree():
    banc = Banc(lambda r: httpx2.Response(200, content=par_blocs(50)))
    banc.lancer(SITE + "/a")
    assert banc.table()[1] == ("wouri", SITE + "/a", 200, 50)
    duree, date = banc.connexion.execute("SELECT duree_ms, date FROM requetes").fetchone()
    assert duree >= 0 and date[:2] == "20"


def test_304_enregistre():
    banc = Banc(lambda r: httpx2.Response(304 if "if-none-match" in r.headers else 200))
    banc.lancer(SITE + "/a", headers={"If-None-Match": '"e"'})
    assert banc.table()[1][2] == 304


def test_lecture_par_blocs():
    banc = Banc(lambda r: httpx2.Response(200, content=par_blocs(1000)))

    async def scenario():
        async with banc.vigie as v, v.flux("GET", SITE + "/i") as reponse:
            return [len(b) async for b in reponse.aiter_bytes(400)]
    assert asyncio.run(scenario()) == [400, 400, 200]
    assert banc.table()[1][3] == 1000
