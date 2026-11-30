"""Vrai Chromium, faux site : tout passe par MockTransport, sans réseau."""

import asyncio
import hashlib
import io
from pathlib import Path
from urllib.parse import parse_qs

import httpx2
import pytest
from PIL import Image

from collecte_annonces import extraction
from collecte_annonces.modeles import Annonce
from scrapy.http import HtmlResponse
from vigie import base, captures, espace, navigateur
from vigie.config import Config
from vigie.erreurs import ErreurCollecte

PAGES = Path(__file__).parent / "pages"
SITE = "http://127.0.0.1:8000"
GALERIE = "/annonce/le-chant-des-pecheurs-a0001"
BANDEAU = "/annonce/la-maison-des-anciens-a0003"

# Même principe que le site : galerie chargée quand elle devient visible.
SCRIPT_GALERIE = """
const suite = document.querySelector('.galerie-suite');
if (suite) new IntersectionObserver(async (e, obs) => {
  if (!e.some(x => x.isIntersecting)) return;
  obs.disconnect();
  const d = await (await fetch(`/api/annonces/${suite.dataset.annonce}/photos`)).json();
  suite.innerHTML = '';
  for (const p of d.photos) {
    const i = document.createElement('img'); i.src = p.src; i.srcset = p.srcset; suite.append(i);
  }
}).observe(suite);
"""
STYLE = "article.annonce{width:1000px;background:#fff} .visuel{margin-bottom:1500px}"
SCRIPT_ESPACE = """
fetch('/espace/api/statistiques', {headers: {'X-Requested-With': 'fetch'}}).then(r => r.json())
  .then(d => { document.getElementById('tableau').innerHTML =
    '<table class="stats"><tr><td>' + d.annonces.length + '</td></tr></table>'; });
"""
CONNEXION = """<!DOCTYPE html><html><head><meta name="wouri-controle" content="c1" data-groupe="G02">
</head><body><form method="post" action="/espace/connexion" id="form-connexion">
<input type="hidden" name="csrf" value="jeton-csrf"><input name="identifiant" id="identifiant">
<input name="mot_de_passe" id="mot_de_passe" type="password"><button type="submit">ok</button>
</form></body></html>"""
TABLEAU = """<!DOCTYPE html><html><body><div id="tableau"></div>
<script src="/static/espace.js"></script></body></html>"""


def jpeg():
    tampon = io.BytesIO()
    Image.new("RGB", (400, 300), "teal").save(tampon, "JPEG")
    return tampon.getvalue()


class FauxSite:
    def __init__(self):
        self.recues, self.remplacer = [], {}
        self.mot_de_passe = "bon"

    @property
    def chemins(self):
        return [r.url.raw_path.decode() for r in self.recues]

    def __call__(self, requete):
        self.recues.append(requete)
        chemin = requete.url.raw_path.decode()
        if chemin in self.remplacer:
            return self.remplacer[chemin]()
        if chemin == "/robots.txt":
            return httpx2.Response(200, text="User-agent: *\nDisallow: /images/originaux/\n")
        if chemin == GALERIE:
            return httpx2.Response(200, html=(PAGES / "fiche_galerie.html").read_text())
        if chemin == BANDEAU:
            return httpx2.Response(200, html=(PAGES / "fiche_bandeau.html").read_text())
        if chemin == "/static/annonce.js":
            return httpx2.Response(200, text=SCRIPT_GALERIE, headers={"content-type": "text/javascript"})
        if chemin == "/static/style.css":
            return httpx2.Response(200, text=STYLE, headers={"content-type": "text/css"})
        if chemin == "/api/annonces/A0001/photos":
            return httpx2.Response(200, json={"annonce": "A0001", "controle": "jeton-api", "photos": [{
                "rang": 2, "src": "/images/a/suite-800.jpg",
                "srcset": ", ".join(f"/images/a/suite-{n}.jpg {n}w" for n in (400, 800, 1200))}]})
        if chemin.startswith("/images/"):
            return httpx2.Response(200, content=jpeg(), headers={"content-type": "image/jpeg"})
        return self.espace(requete, chemin)

    def espace(self, requete, chemin):
        connecte = "session=ok" in requete.headers.get("cookie", "")
        if chemin == "/espace/connexion" and requete.method == "POST":
            envoi = parse_qs(requete.content.decode())
            if envoi.get("mot_de_passe") != [self.mot_de_passe] or envoi.get("csrf") != ["jeton-csrf"]:
                return httpx2.Response(302, headers={"Location": "/espace/connexion?erreur=1"})
            return httpx2.Response(302, headers={"Location": "/espace/", "Set-Cookie": "session=ok; Path=/"})
        if chemin.startswith("/espace/connexion"):
            return httpx2.Response(200, html=CONNEXION)
        if chemin == "/espace/" and connecte:
            return httpx2.Response(200, html=TABLEAU)
        if chemin == "/static/espace.js":
            return httpx2.Response(200, text=SCRIPT_ESPACE, headers={"content-type": "text/javascript"})
        if chemin == "/espace/api/statistiques":
            if not connecte:
                return httpx2.Response(403)
            if requete.headers.get("x-requested-with") != "fetch":
                return httpx2.Response(400)
            return httpx2.Response(200, json={
                "groupe": "G02", "genere_le": "2026-11-30T10:00:00", "controle": "jeton-stats",
                "annonces": [{"annonce": f"A000{n}", "vues": 10 * n, "clics": n,
                              "ajouts_panier": 1, "ventes": 0} for n in (1, 3)]})
        return httpx2.Response(404)


class Banc:
    def __init__(self, tmp_path):
        self.site = FauxSite()
        self.connexion = base.ouvrir(tmp_path / "v.sqlite3")
        self.reglages = Config("G02", "vigie@ecole.cm", SITE, identifiant="G02", mot_de_passe="bon",
                               base=tmp_path / "v.sqlite3", captures=tmp_path / "captures")
        for nom, chemin in (("fiche_galerie.html", GALERIE), ("fiche_bandeau.html", BANDEAU)):
            page = HtmlResponse(SITE + chemin, body=(PAGES / nom).read_text(), encoding="utf-8")
            annonce = Annonce.model_validate(extraction.annonce(page))
            base.noter_annonce(self.connexion, annonce.model_dump(mode="json"), "2026-11-30")

    def capturer(self, *annonces):
        return asyncio.run(captures.tout_capturer(
            self.reglages, self.connexion, set(annonces), httpx2.MockTransport(self.site)))

    def statistiques(self):
        return asyncio.run(espace.relever(
            self.reglages, self.connexion, httpx2.MockTransport(self.site)))

    def lire(self, sql):
        return self.connexion.execute(sql).fetchall()


@pytest.fixture
def banc(tmp_path):
    return Banc(tmp_path)


# --- captures --------------------------------------------------------------

def test_capture_enregistree(banc):
    assert banc.capturer() == {"annonces": 2, "captures": 2, "echecs": []}
    for annonce, chemin, sha256, date, url, nom in banc.lire("SELECT * FROM captures"):
        contenu = Path(chemin).read_bytes()
        assert hashlib.sha256(contenu).hexdigest() == sha256
        assert Image.open(io.BytesIO(contenu)).width == 1000 * navigateur.ECHELLE
        assert url.startswith(SITE) and nom.startswith("chromium ") and nom.endswith("1280x900@2")


def test_galerie_defilee_et_photos_ajoutees(banc):
    """La galerie est à plus d'un écran : sans défilement, elle ne se charge pas."""
    assert banc.lire("SELECT count(*) FROM photos WHERE annonce='A0001'") == [(3,)]
    banc.capturer("A0001")
    assert dict(banc.lire("SELECT url, largeur FROM photos WHERE url LIKE '%suite%'")) == {
        f"{SITE}/images/a/suite-{n}.jpg": n for n in (400, 800, 1200)}
    assert banc.lire("SELECT count(*) FROM photos WHERE annonce='A0001'") == [(6,)]


def test_seconde_execution_identique_et_sans_doublon(banc):
    banc.capturer()
    avant = banc.lire("SELECT annonce, sha256 FROM captures ORDER BY annonce")
    banc.capturer()
    assert banc.lire("SELECT annonce, sha256 FROM captures ORDER BY annonce") == avant
    assert banc.lire("SELECT count(*) FROM photos") == [(9,)]


def test_jetons_des_pages_et_de_l_api(banc):
    banc.capturer("A0001")
    assert set(banc.lire("SELECT chemin, jeton, source FROM controles")) == {
        (GALERIE, "e7074d3afd2ae859", "html"),
        ("/api/annonces/A0001/photos", "jeton-api", "api")}


def test_tout_passe_par_le_collecteur(banc):
    banc.capturer("A0001")
    assert banc.site.chemins[0] == "/robots.txt"
    assert {r.headers["user-agent"] for r in banc.site.recues} == {"VigieWouri/1.0 (+G02; vigie@ecole.cm)"}
    assert banc.lire("SELECT count(*) FROM requetes") == [(len(banc.site.recues),)]


def test_image_interdite_jamais_demandee_et_hote_etranger_bloque(banc):
    page = (PAGES / "fiche_bandeau.html").read_text().replace(
        "</article>", '<img src="/images/originaux/x.jpg"><img src="http://exemple.test/y.jpg"></article>')
    banc.site.remplacer[BANDEAU] = lambda: httpx2.Response(200, html=page)
    assert banc.capturer("A0003")["echecs"] == ["A0003"]
    assert not any("originaux" in c for c in banc.site.chemins)
    assert {r.url.host for r in banc.site.recues} == {"127.0.0.1"}


def test_un_echec_n_arrete_pas_les_autres(banc):
    banc.site.remplacer[GALERIE] = lambda: httpx2.Response(404)
    assert banc.capturer() == {"annonces": 2, "captures": 1, "echecs": ["A0001"]}


def test_photo_absente_pas_de_capture_trompeuse(banc):
    banc.site.remplacer["/images/a/suite-800.jpg"] = lambda: httpx2.Response(404)
    for n in (400, 1200):
        banc.site.remplacer[f"/images/a/suite-{n}.jpg"] = lambda: httpx2.Response(404)
    assert banc.capturer("A0001")["echecs"] == ["A0001"]
    assert banc.lire("SELECT count(*) FROM captures") == [(0,)]


def test_style_et_script_demandes_une_seule_fois(banc):
    banc.capturer()
    assert banc.site.chemins.count("/static/style.css") == 1


def test_mauvais_groupe(banc):
    page = (PAGES / "fiche_galerie.html").read_text().replace('"G02"', '"G55"')
    banc.site.remplacer[GALERIE] = lambda: httpx2.Response(200, html=page)
    with pytest.raises(captures.GroupeDifferent):
        banc.capturer()
    assert banc.lire("SELECT count(*) FROM captures") == [(0,)]


def test_base_vide(banc):
    banc.connexion.execute("DELETE FROM annonces")
    with pytest.raises(ErreurCollecte, match="scrapy crawl"):
        banc.capturer()


# --- espace partenaire -------------------------------------------------------

def test_statistiques_rejouees_sans_navigateur(banc):
    assert banc.statistiques() == 2
    assert banc.site.chemins.count("/espace/api/statistiques") == 2  # la page, puis le rejeu
    assert banc.lire("SELECT annonce, vues, clics FROM statistiques ORDER BY annonce") == [
        ("A0001", 10, 1), ("A0003", 30, 3)]
    assert ("/espace/api/statistiques", "jeton-stats", "api") in banc.lire(
        "SELECT chemin, jeton, source FROM controles")


def test_statistiques_sans_doublon(banc):
    banc.statistiques()
    banc.statistiques()
    assert banc.lire("SELECT count(*) FROM statistiques") == [(2,)]


def test_connexion_refusee_une_seule_tentative(banc):
    banc.site.mot_de_passe = "autre"
    with pytest.raises(espace.ConnexionRefusee, match="WOURI_IDENTIFIANT"):
        banc.statistiques()
    assert [r.method for r in banc.site.recues].count("POST") == 1


def test_mot_de_passe_jamais_enregistre(banc):
    banc.reglages = Config(**{**banc.reglages.__dict__, "mot_de_passe": "tres-secret"})
    banc.site.mot_de_passe = "tres-secret"
    banc.statistiques()
    assert "tres-secret" not in "\n".join(banc.connexion.iterdump())
