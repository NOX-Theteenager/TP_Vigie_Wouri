"""Volet ASI, sans le site : base temporaire, fichiers temporaires, script réel."""

import os
import sqlite3
import subprocess
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from vigie import asi, base
from vigie.config import RACINE


@pytest.fixture
def connexion(tmp_path):
    c = base.ouvrir(tmp_path / "vigie.sqlite3")
    yield c
    c.close()


def annonce(c, ident, jour):
    base.inserer(c, "annonces", {
        "id": ident, "jour": jour, "date_collecte": "x", "url": "x", "titre": "x", "auteur": "x", "isbn": "x",
        "publiee_le": "x", "prix": 1, "etat": "x", "partenaire": "x", "ville": "x", "description": "x",
        "nb_photos": 1})


def collecte(c, jour, complete):
    base.noter_collecte(c, jour, "x", 2, 2 if complete else 1, 0, 0, complete)


def test_gains_304(connexion):
    for url, statut, octets, instant in [
            ("u1", 200, 1000, "2026-11-30T10"), ("u2", 200, 500, "2026-11-30T10"),
            ("u1", 200, 1200, "2026-11-30T11"),
            ("u1", 304, 0, "2026-12-01T10"), ("u2", 304, 0, "2026-12-01T10"), ("u3", 200, 70, "2026-12-01T10")]:
        base.noter_requete(connexion, "wouri", url, statut, octets, 1, instant)
    gains = asi.mesurer_gains_304(connexion, "2026-12-01")
    assert gains["reponses_304"] == 2
    assert gains["octets_economises"] == 1200 + 500  # la dernière taille connue de chaque image
    assert gains["requetes"] == 3 and gains["octets_recus"] == 70


def preparer_purge(connexion, tmp_path, complete):
    captures = tmp_path / "captures"
    for jour in ("2026-10-01", "2026-11-30"):
        (captures / jour).mkdir(parents=True)
        fichier = captures / jour / "A0001.png"
        fichier.write_bytes(b"png")
        base.noter_capture(connexion, "A0001", str(fichier), "x", jour + "T12:00:00", "u", "n")
    images = {}
    for nom in ("retiree", "partagee", "actuelle"):
        images[nom] = tmp_path / f"{nom}.jpg"
        images[nom].write_bytes(b"jpg")
        base.noter_image_telechargee(connexion, {"url": nom, "fichier_local": str(images[nom]),
                                                 "statut_validation": "ok", "date_telechargement": "x"})
    annonce(connexion, "A0001", "2026-11-29")
    annonce(connexion, "A0002", "2026-11-29")
    annonce(connexion, "A0002", "2026-11-30")  # A0001 a disparu le 30
    base.noter_photo(connexion, "A0001", "retiree", 400)
    base.noter_photo(connexion, "A0001", "partagee", 400)
    base.noter_photo(connexion, "A0002", "partagee", 400)
    base.noter_photo(connexion, "A0002", "actuelle", 400)
    collecte(connexion, "2026-11-30", complete)
    return captures, images


def test_purge_simulation_par_defaut(connexion, tmp_path):
    captures, images = preparer_purge(connexion, tmp_path, complete=True)
    bilan = asi.purger_ressources(connexion, aujourd_hui=date(2026, 12, 4), dossier=captures)
    assert (bilan["mode"], bilan["captures"], bilan["images_annonces_retirees"]) == ("simulation", 1, 1)
    assert all(p.exists() for p in images.values()) and (captures / "2026-10-01" / "A0001.png").exists()


def test_purge_appliquee(connexion, tmp_path):
    captures, images = preparer_purge(connexion, tmp_path, complete=True)
    asi.purger_ressources(connexion, appliquer=True, aujourd_hui=date(2026, 12, 4), dossier=captures)
    assert not (captures / "2026-10-01" / "A0001.png").exists()
    assert (captures / "2026-11-30" / "A0001.png").exists()     # moins de 30 jours
    assert not images["retiree"].exists()
    assert images["partagee"].exists() and images["actuelle"].exists()  # encore affichées
    assert connexion.execute("SELECT statut_validation FROM images_telechargees WHERE url = 'retiree'"
                             ).fetchone() == ("purge",)


def test_rien_n_est_efface_apres_une_collecte_incomplete(connexion, tmp_path):
    captures, images = preparer_purge(connexion, tmp_path, complete=False)
    bilan = asi.purger_ressources(connexion, appliquer=True, aujourd_hui=date(2026, 12, 4), dossier=captures)
    assert bilan["images_annonces_retirees"] == 0 and images["retiree"].exists()


def test_sauvegarde_coherente_et_rotation(tmp_path):
    source = tmp_path / "vigie.sqlite3"
    ecrivain = base.ouvrir(source)  # WAL : les données sont encore dans le journal
    annonce(ecrivain, "A0001", "2026-11-30")
    dossier = tmp_path / "sauvegardes"
    for k in range(4):
        (dossier / f"vigie-2026010{k}-000000.sqlite3").parent.mkdir(exist_ok=True)
        (dossier / f"vigie-2026010{k}-000000.sqlite3").write_bytes(b"")
    copie = asi.sauvegarder_base(source, dossier, garder=3)
    with sqlite3.connect(copie) as c:
        assert c.execute("SELECT id FROM annonces").fetchall() == [("A0001",)]
    assert len(list(dossier.glob("vigie-*.sqlite3"))) == 3 and copie.exists()
    ecrivain.close()


def test_controle_de_la_collecte(connexion):
    assert not asi.controler_collecte(connexion, "2026-11-30")[0]
    collecte(connexion, "2026-11-30", False)
    assert "incomplète" in asi.controler_collecte(connexion, "2026-11-30")[1]
    collecte(connexion, "2026-11-30", True)
    assert asi.controler_collecte(connexion, "2026-11-30")[0]


def test_miniatures(tmp_path):
    source = tmp_path / "A0001.png"
    Image.new("RGB", (2000, 1500)).save(source)
    sortie, = asi.generer_miniatures_rapport([source], tmp_path / "m")
    with Image.open(sortie) as image:
        assert image.width == 320 and image.format == "JPEG"
    with Image.open(source) as image:
        assert image.width == 2000


def test_script_alerte_quand_la_collecte_echoue(tmp_path):
    env = {**os.environ, "VIGIE_COMMANDE": "exit 3", "VIGIE_LOGS": str(tmp_path / "logs"),
           "VIGIE_BASE": str(tmp_path / "vigie.sqlite3"), "VIGIE_SAUVEGARDES": str(tmp_path / "s"),
           "VIGIE_CAPTURES": str(tmp_path / "captures"), "WOURI_GROUPE": "G02",
           "CONTACT_COURRIEL": "vigie@ecole.cm", "VIGIE_PYTHON": os.sys.executable}
    env.pop("ALERTE_WEBHOOK_URL", None)
    base.ouvrir(tmp_path / "vigie.sqlite3").close()
    fini = subprocess.run(["bash", str(RACINE / "scripts" / "run_asi_quotidien.sh")], env=env,
                          capture_output=True, text=True, timeout=120)
    alertes = (tmp_path / "logs" / "alertes.log").read_text(encoding="utf-8")
    assert fini.returncode == 1
    assert "« collecte » (code 3)" in alertes and "contrôle de la collecte" in alertes
    assert "sauvegarde" not in alertes                   # les étapes suivantes ont continué
    assert list((tmp_path / "s").glob("vigie-*.sqlite3"))
    assert (tmp_path / "logs" / "vigie-quotidien.log").exists()
