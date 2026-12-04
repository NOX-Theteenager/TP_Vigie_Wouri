"""Mission 4, sans réseau : faux site (MockTransport) et fausse API Commons."""

import asyncio
import io
import json
from urllib.parse import parse_qs

import httpx2
import pytest
from PIL import Image

from vigie import base, commons, telechargement
from vigie.collecte import Collecteur
from vigie.config import Config

SITE = "http://127.0.0.1:8000"
ROBOTS = "User-agent: *\nDisallow: /images/originaux/\n"  # sans Crawl-delay : tests rapides


def jpeg(largeur=40, gps=True, couleur=(200, 30, 30)) -> bytes:
    image = Image.new("RGB", (largeur, 30), couleur)
    exif = Image.Exif()
    exif[0x010F], exif[0x0110], exif[0x9003] = "TECNO", "TECNO CL8", "2026:11:02 10:00:00"
    if gps:
        exif[0x8825] = {1: "N", 2: (4.0, 3.0, 0.0), 3: "E", 4: (9.0, 42.0, 0.0)}
    tampon = io.BytesIO()
    image.save(tampon, "JPEG", exif=exif)
    return tampon.getvalue()


class Site:
    """Sert des images, avec ETag et If-None-Match comme le vrai site."""

    def __init__(self, **pages):
        self.pages = pages
        self.recues = []

    def __call__(self, requete):
        chemin = requete.url.path
        self.recues.append(requete)
        if chemin == "/robots.txt":
            return httpx2.Response(200, text=ROBOTS)
        reponse = self.pages.get(chemin)
        if reponse is None:
            return httpx2.Response(404)
        if callable(reponse):
            return reponse(requete)
        corps, type_mime = reponse
        etag = f'"{hash(corps)}"'
        if requete.headers.get("if-none-match") == etag:
            return httpx2.Response(304, headers={"etag": etag})
        return httpx2.Response(200, content=corps, headers={"content-type": type_mime, "etag": etag})


@pytest.fixture
def connexion():
    c = base.ouvrir(":memory:")
    yield c
    c.close()


def reglages():
    return Config(groupe="G02", courriel="vigie@ecole.cm", url_wouri=SITE)


def telecharger(connexion, site, chemins, dossier):
    urls = [SITE + c for c in chemins]
    return asyncio.run(telechargement.telecharger_photos_annonces(
        reglages(), connexion, urls, dossier_images=dossier, transport=httpx2.MockTransport(site)))


def ligne(connexion, chemin):
    connexion.row_factory = None
    colonnes = [c[1] for c in connexion.execute("PRAGMA table_info(images_telechargees)")]
    valeurs = connexion.execute("SELECT * FROM images_telechargees WHERE url = ?", (SITE + chemin,)).fetchone()
    return dict(zip(colonnes, valeurs))


def test_image_telechargee_avec_empreintes_et_exif(connexion, tmp_path):
    corps = jpeg()
    telecharger(connexion, Site(**{"/images/a/p1.jpg": (corps, "image/jpeg")}), ["/images/a/p1.jpg"], tmp_path)
    r = ligne(connexion, "/images/a/p1.jpg")
    assert r["statut_validation"] == "ok" and (r["largeur"], r["hauteur"]) == (40, 30)
    assert r["exif_appareil"] == "TECNO CL8" and r["exif_date"] == "2026:11:02 10:00:00"
    assert r["exif_gps"] == "4.050000,9.700000"
    assert len(r["sha256"]) == 64 and len(r["phash"]) == 16
    fichier = tmp_path / telechargement.nom_stable(SITE + "/images/a/p1.jpg")
    assert fichier.read_bytes() == corps
    assert not list(tmp_path.glob(".tmp_img_*"))


def test_seconde_execution_304_sans_rien_perdre(connexion, tmp_path):
    site = Site(**{"/images/a/p1.jpg": (jpeg(), "image/jpeg")})
    telecharger(connexion, site, ["/images/a/p1.jpg"], tmp_path)
    avant = ligne(connexion, "/images/a/p1.jpg")
    telecharger(connexion, site, ["/images/a/p1.jpg"], tmp_path)
    apres = ligne(connexion, "/images/a/p1.jpg")
    assert site.recues[-1].headers["if-none-match"] == avant["etag"]
    assert apres["statut_validation"] == "non_modifie"
    for cle in ("fichier_local", "largeur", "hauteur", "sha256", "phash", "exif_gps", "exif_appareil"):
        assert apres[cle] == avant[cle], cle


def test_fichier_efface_donc_pas_de_if_none_match(connexion, tmp_path):
    site = Site(**{"/images/a/p1.jpg": (jpeg(), "image/jpeg")})
    telecharger(connexion, site, ["/images/a/p1.jpg"], tmp_path)
    for f in tmp_path.iterdir():
        f.unlink()
    telecharger(connexion, site, ["/images/a/p1.jpg"], tmp_path)
    assert "if-none-match" not in site.recues[-1].headers
    assert ligne(connexion, "/images/a/p1.jpg")["statut_validation"] == "ok"


def test_noms_stables_quand_la_liste_change(connexion, tmp_path):
    site = Site(**{"/a.jpg": (jpeg(couleur=(1, 1, 1)), "image/jpeg"), "/b.jpg": (jpeg(), "image/jpeg")})
    telecharger(connexion, site, ["/b.jpg"], tmp_path)
    nom_b = ligne(connexion, "/b.jpg")["fichier_local"]
    telecharger(connexion, site, ["/a.jpg", "/b.jpg"], tmp_path)  # une nouvelle image arrive avant
    assert ligne(connexion, "/b.jpg")["fichier_local"] == nom_b


@pytest.mark.parametrize("reponse, statut", [
    (lambda r: httpx2.Response(200, text="<html>", headers={"content-type": "text/html"}), "rejete_type"),
    (lambda r: httpx2.Response(200, content=b"pas une image", headers={"content-type": "image/jpeg"}),
     "erreur_image"),
    (lambda r: httpx2.Response(404), "http_404"),
])
def test_refus(connexion, tmp_path, reponse, statut):
    telecharger(connexion, Site(**{"/x.jpg": reponse}), ["/x.jpg"], tmp_path)
    assert ligne(connexion, "/x.jpg")["statut_validation"] == statut
    assert not [f for f in tmp_path.iterdir()]


def test_taille_annoncee_refusee_avant_lecture(connexion, tmp_path, monkeypatch):
    monkeypatch.setattr(telechargement, "TAILLE_MAX_OCTETS", 100)
    lu = []

    async def corps():
        lu.append(1)
        yield b"x" * 1000

    site = Site(**{"/x.jpg": lambda r: httpx2.Response(
        200, content=corps(), headers={"content-type": "image/jpeg", "content-length": "1000"})})
    asyncio.run(_un(connexion, site, "/x.jpg", tmp_path, taille_max=100))
    assert ligne(connexion, "/x.jpg")["statut_validation"] == "rejete_taille" and lu == []


def test_taille_reelle_refusee_pendant_l_ecriture(connexion, tmp_path):
    site = Site(**{"/x.jpg": lambda r: httpx2.Response(
        200, content=blocs(b"x" * 60, b"x" * 60), headers={"content-type": "image/jpeg"})})
    asyncio.run(_un(connexion, site, "/x.jpg", tmp_path, taille_max=100))
    assert ligne(connexion, "/x.jpg")["statut_validation"] == "rejete_taille"
    assert not list(tmp_path.iterdir())


async def blocs(*morceaux):
    for morceau in morceaux:
        yield morceau


async def _un(connexion, site, chemin, dossier, **options):
    async with Collecteur(reglages(), connexion, transport=httpx2.MockTransport(site)) as vigie:
        return await telechargement.telecharger_image(vigie, connexion, SITE + chemin, dossier, "x.jpg", **options)


def test_une_erreur_n_arrete_pas_les_autres(connexion, tmp_path):
    # Une adresse hors des deux sources est refusée par le Collecteur : une exception.
    resultats = telecharger_urls(connexion, Site(**{"/ok.jpg": (jpeg(), "image/jpeg")}),
                                 ["http://exemple.com/x.jpg", SITE + "/ok.jpg"], tmp_path)
    assert [r["statut_validation"] for r in resultats] == ["erreur", "ok"]


def telecharger_urls(connexion, site, urls, dossier):
    return asyncio.run(telechargement.telecharger_photos_annonces(
        reglages(), connexion, urls, dossier_images=dossier, transport=httpx2.MockTransport(site)))


# --- Commons

@pytest.mark.parametrize("licence, retenue", [
    ("CC BY-SA 4.0", True), ("CC BY 2.0", True), ("CC0", True), ("Public domain", True),
    ("PD-old-70", True), ("CC BY-SA 3.0 igo", True),
    ("CC BY-NC 4.0", False), ("CC BY-NC-SA 4.0", False), ("CC BY-ND 4.0", False),
    ("cc-by-nc-2.0", False), ("GFDL", False), ("Copyrighted, pdf only", False), ("", False)])
def test_licences(licence, retenue):
    assert commons._licence_autorisee({"LicenseShortName": {"value": licence}})[0] is retenue


def page_api(titres, suite=None):
    pages = [{"title": f"File:{t}.jpg", "imageinfo": [{
        "thumburl": f"https://upload.wikimedia.org/thumb/{t}/{largeur}px-{t}.jpg",
        "thumbwidth": 500, "thumbheight": 300, "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{t}.jpg",
        "sha1": "x", "extmetadata": {"LicenseShortName": {"value": licence},
                                    "Artist": {"value": f"<a href='u'>Auteur {t}</a>"}}}]}
        for t, licence, largeur in titres]
    corps = {"query": {"pages": pages}}
    if suite:
        corps["continue"] = {"gcmcontinue": suite, "continue": "gcmcontinue||"}
    return corps


def test_commons_continuation_licences_largeur_et_credit(connexion, tmp_path):
    vues = []

    def servir(requete):
        if requete.url.host == "commons.wikimedia.org":
            vues.append(parse_qs(requete.url.query.decode()))
            if "gcmcontinue" not in vues[-1]:
                return httpx2.Response(200, json=page_api(
                    [("A", "CC BY-SA 4.0", 500), ("B", "CC BY-NC 4.0", 500)], suite="p2"))
            return httpx2.Response(200, json=page_api([("C", "CC0", 960)]))
        largeur = int(requete.url.path.rsplit("/", 1)[1].split("px")[0])
        tampon = io.BytesIO()
        Image.new("RGB", (largeur, 20)).save(tampon, "JPEG")
        return httpx2.Response(200, content=tampon.getvalue(), headers={"content-type": "image/jpeg"})

    async def scenario():
        async with Collecteur(reglages(), connexion, transport=httpx2.MockTransport(servir)) as vigie:
            return await commons.collecter_commons_ville(
                vigie, connexion, "Douala", ["Category:Douala"], dossier_images=tmp_path)

    retenues = asyncio.run(scenario())
    assert len(vues) == 2 and vues[0]["iiurlwidth"] == ["500"] and vues[1]["gcmcontinue"] == ["p2"]
    assert [r["titre_fichier"] for r in retenues] == ["File:A.jpg"]  # B : NC ; C : 960 px
    assert retenues[0]["largeur"] == 500
    assert retenues[0]["mention_credit"] == (
        "« Auteur A » — CC BY-SA 4.0 (https://commons.wikimedia.org/wiki/File:A.jpg)")
    connexion.row_factory = None
    assert connexion.execute(
        "SELECT statut_validation FROM images_telechargees WHERE url LIKE '%C.jpg'").fetchone() == ("rejete_largeur",)
