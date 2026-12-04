"""Volet cybersécurité, sans le site : images fabriquées et extrait du journal du 14 novembre."""

import io
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from vigie import base, securite

JOURNAUX = Path(__file__).parent / "journaux"
ROBOTS = "User-agent: *\nDisallow: /recherche\nDisallow: /images/originaux/\nCrawl-delay: 1\n"


# --------------------------------------------------------------------------- nettoyage

def image_bavarde(chemin: Path, format_="JPEG", mode="RGB"):
    image = Image.new(mode, (30, 20), 120 if mode in ("L", "P") else (10, 120, 200))
    exif = Image.Exif()
    exif[0x010F], exif[0x0110], exif[0x0112] = "TECNO", "TECNO CL8", 6  # orientation : 90°
    exif[0x8825] = {1: "N", 2: (4.0, 3.0, 0.0), 3: "E", 4: (9.0, 42.0, 0.0)}
    options = {"exif": exif, "icc_profile": b"profil" * 20}
    if format_ == "JPEG":
        options |= {"comment": b"chez moi", "xmp": b"<x:xmpmeta>GPS</x:xmpmeta>"}
    image.save(chemin, format_, **options)
    return chemin


@pytest.mark.parametrize("format_, mode, nom", [("JPEG", "RGB", "a.jpg"), ("PNG", "RGB", "a.png"),
                                                ("PNG", "P", "p.png"), ("WEBP", "RGB", "a.webp")])
def test_plus_aucune_metadonnee(tmp_path, format_, mode, nom):
    source = image_bavarde(tmp_path / nom, format_, mode)
    assert securite.metadonnees(source)  # le fichier de départ en a bien
    cible = securite.nettoyer(source, tmp_path / "propre" / nom)
    assert securite.metadonnees(cible) == {}
    with Image.open(cible) as image:
        assert not image.getexif() and image.format == format_
    octets = cible.read_bytes()
    for marque in (b"Exif\x00\x00", b"TECNO", b"xmpmeta", b"chez moi", b"profil"):
        assert marque not in octets


def test_orientation_appliquee_avant_nettoyage(tmp_path):
    cible = securite.nettoyer(image_bavarde(tmp_path / "a.jpg"), tmp_path / "b.jpg")
    with Image.open(cible) as image:
        assert image.size == (20, 30)  # tournée comme l'affichait l'appareil


def test_pixels_conserves(tmp_path):
    source = tmp_path / "a.png"
    Image.effect_mandelbrot((40, 30), (-2, -1, 1, 1), 50).convert("RGB").save(source)
    cible = securite.nettoyer(source, tmp_path / "b.png")
    with Image.open(source) as a, Image.open(cible) as b:
        assert a.tobytes() == b.tobytes()


# --------------------------------------------------------------------------- photos GPS

def test_liste_gps():
    c = base.ouvrir(":memory:")
    base.inserer(c, "annonces", {
        "id": "A0001", "jour": "2026-11-30", "date_collecte": "x", "url": "x", "titre": "x", "auteur": "x",
        "isbn": "x", "publiee_le": "x", "prix": 1, "etat": "x", "partenaire": "pages-d-akwa", "ville": "x",
        "description": "x", "nb_photos": 2})
    base.inserer(c, "partenaires", {"id": "P1", "slug": "pages-d-akwa", "url": "x", "nom": "Pages d'Akwa",
                                    "adresse": "x", "ville": "Douala", "date_collecte": "x"})
    for url, gps in (("u1-400", "4.050000,9.700000"), ("u1-800", "4.050000,9.700000"), ("u2", None)):
        base.noter_photo(c, "A0001", url, 400)
        base.noter_image_telechargee(c, {"url": url, "exif_gps": gps, "exif_appareil": "TECNO CL8",
                                         "statut_validation": "ok", "date_telechargement": "x"})
    assert securite.photos_gps(c) == [{"annonce": "A0001", "partenaire": "Pages d'Akwa", "latitude": 4.05,
                                       "longitude": 9.7, "appareil": "TECNO CL8", "fichiers": 2}]


# --------------------------------------------------------------------------- robot

def ligne(ip, instant, chemin, ua, referer="-", statut=200):
    return (f'{ip} - - [{instant:%d/%b/%Y:%H:%M:%S} +0100] "GET {chemin} HTTP/1.1" {statut} 500 '
            f'"{referer}" "{ua}"')


MOBILE = "Mozilla/5.0 (Linux; Android 14; TECNO CL8) AppleWebKit/537.36 Chrome/140.0.0.0 Mobile Safari/537.36"
BUREAU = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/141.0.0.0 Safari/537.36"
T0 = datetime(2026, 11, 14, 14, 0, 0)


def humain(ip, ua, pages=6, intervalle=20, depart=T0):
    """Une page, sa feuille de style, son script et deux photos, avec Referer."""
    lignes, t = [], depart
    for k in range(pages):
        page = f"/annonce/livre-a{k:04d}"
        lignes.append(ligne(ip, t, page, ua, referer="http://wouri/annonces/"))
        for chemin in ("/static/style.css", "/static/annonce.js", f"/images/a/p{k}-400.jpg", f"/images/a/p{k}-800.jpg"):
            lignes.append(ligne(ip, t, chemin, ua, referer="http://wouri" + page))
        t += timedelta(seconds=intervalle)
    return lignes


def test_robot_deguise_signale_et_aucun_humain():
    robot = [ligne("154.72.93.224", T0 + timedelta(seconds=k // 4),
                   "/images/originaux/p%d.jpg" % k if k % 8 == 0 else "/images/a/p%d-800.jpg" % k, MOBILE)
             for k in range(400)]
    robot += [ligne("154.72.93.224", T0, f"/annonces/?page={k}", MOBILE) for k in range(10)]
    # Un bureau derrière une seule adresse : débit élevé, mais un navigateur normal.
    bureau = humain("41.202.59.76", BUREAU, pages=40, intervalle=1)
    lecteur = humain("129.0.32.211", MOBILE)  # même User-Agent que le robot
    bot = [ligne("157.55.39.12", T0 + timedelta(minutes=k), f"/annonce/a{k}",
                 "Mozilla/5.0 (compatible; bingbot/2.0)") for k in range(30)]
    bilan = securite.detecter(robot + bureau + lecteur + bot + ["ligne abîmée"], ROBOTS)
    assert [m["ip"] for m in bilan["suspects"]] == ["154.72.93.224"]
    m = bilan["suspects"][0]
    assert m["requetes"] == 410 and m["adresses_interdites"] == 50 and m["debit_max_minute"] == 250  # 240 images + 10 pages de liste
    assert [d["ip"] for d in bilan["declares"]] == ["157.55.39.12"]
    assert bilan["illisibles"] == 1


def test_un_seul_signe_ne_suffit_pas():
    rapide = humain("41.202.59.76", BUREAU, pages=40, intervalle=1)
    mesures = securite.detecter(rapide, ROBOTS)
    assert mesures["suspects"] == []


def test_extrait_reel_du_14_novembre():
    """Extrait du journal téléchargé dans l'espace partenaire du groupe G02."""
    lignes = (JOURNAUX / "extrait-2026-11-14.log").read_text(encoding="utf-8").splitlines()
    bilan = securite.detecter(lignes, ROBOTS)
    assert [(m["ip"], m["user_agent"][:30]) for m in bilan["suspects"]] == [
        ("154.72.93.224", "Mozilla/5.0 (Linux; Android 14")]
    assert bilan["illisibles"] == 0 and bilan["visiteurs"] == 6
