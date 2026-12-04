"""Mission 5 : lecture des captures, sans le site, à partir de captures enregistrées.

tests/images/ contient trois vraies captures de la mission 3 (groupe G02) :
- A0001 : pas de bandeau, « Prix : 4 500 FCFA » ;
- A0003 : bandeau « PROMO 18 500 FCFA », égal au prix saisi ;
- A0025 : bandeau « PROMO 21 500 FCFA », alors que le prix saisi est 23 500 FCFA.
"""

import shutil
from pathlib import Path

import pytest
from PIL import Image

from vigie import base, evaluation_ocr, lecture

IMAGES = Path(__file__).parent / "images"
pytestmark = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract absent")

# annonce : (prix saisi, prix affiché, zone, jeton visuel), relevés à l'œil sur les captures
CAS = {
    "A0001": (4500, 4500, "prix", "4D871367"),
    "A0003": (18500, 18500, "bandeau", "7FE195D9"),
    "A0025": (23500, 21500, "bandeau", "32B057E5"),
}


def ouvrir(annonce):
    with Image.open(IMAGES / f"{annonce}.png") as image:
        return image.convert("RGB")


@pytest.mark.parametrize("annonce", CAS)
def test_bandeau_reconnu_a_ses_rayures(annonce):
    assert (lecture.trouver_bandeau(ouvrir(annonce)) is not None) == (CAS[annonce][2] == "bandeau")


@pytest.mark.parametrize("annonce", CAS)
def test_prix_affiche_lu(annonce):
    _, affiche, zone, _ = CAS[annonce]
    resultat = lecture.lire_prix(ouvrir(annonce))
    assert (resultat.prix, resultat.zone) == (affiche, zone)


@pytest.mark.parametrize("annonce", CAS)
def test_jeton_visuel_lu(annonce):
    assert lecture.lire_jeton_visuel(ouvrir(annonce)) == CAS[annonce][3]


@pytest.mark.parametrize("nom", lecture.PRETRAITEMENTS)
def test_chaque_pretraitement_rend_une_lecture(nom):
    # Tous les prétraitements comparés en évaluation fonctionnent sur un bandeau.
    resultat = lecture.lire_prix(ouvrir("A0003"), nom)
    assert resultat.zone == "bandeau" and isinstance(resultat.texte, str)


def test_jeton_dans_corrige_le_zero_pointe():
    # La police du contrôle visuel dessine le zéro avec un point : l'OCR rend parfois « O0 ».
    # Textes réellement rendus par Tesseract sur les captures A0123 et A0132.
    assert lecture.jeton_dans("Contrôle visuel : O0E522FA1") == "0E522FA1"
    assert lecture.jeton_dans("Contrôle visuel : 9O0ACE547") == "90ACE547"
    assert lecture.jeton_dans("Contrôle visuel : 7FE195D9") == "7FE195D9"
    assert lecture.jeton_dans("Contrôle visuel : 7FE19") is None


def test_prix_dans():
    assert lecture.prix_dans("PROMO 18 500 FCFA") == 18500
    assert lecture.prix_dans("PROMO 22 000 ECFA") == 22000      # F lu E
    assert lecture.prix_dans("Prix : 4 500 FCFA") == 4500    # espace insécable du site
    assert lecture.prix_dans("rien ici") is None


def test_statut():
    assert lecture.statut(23500, 21500) == ("suspecte", "prix affiché 21500 au lieu de 23500")
    assert lecture.statut(4500, 4500) == ("conforme", "")
    assert lecture.statut(4500, None)[0] == "illisible"


# --------------------------------------------------------------------------- base de données

def base_de_test(tmp_path):
    connexion = base.ouvrir(tmp_path / "test.sqlite3")
    for annonce, (prix, *_ ) in CAS.items():
        url = f"http://127.0.0.1:8000/annonce/test-{annonce.lower()}"
        connexion.execute(
            "INSERT INTO annonces (id, jour, date_collecte, url, titre, auteur, isbn, publiee_le, prix,"
            " etat, partenaire, ville, description, nb_photos)"
            " VALUES (?, '2026-11-30', '2026-11-30', ?, 't', 'a', '9780000000000', '2026-11-01', ?,"
            " 'neuf', 'p', 'Douala', 'd', 1)", (annonce, url, prix))
        base.noter_capture(connexion, annonce, str(IMAGES / f"{annonce}.png"), "0" * 64,
                           "2026-11-30T12:00:00", url, "test")
    return connexion


def test_verifications_et_jetons_visuels(tmp_path):
    connexion = base_de_test(tmp_path)
    bilan = lecture.verifier(None, connexion)
    assert (bilan["captures"], bilan["suspectes"], bilan["jetons"]) == (3, 1, 3)
    ligne = connexion.execute(
        "SELECT prix_saisi, prix_lu, ecart, statut FROM verifications WHERE annonce = 'A0025'").fetchone()
    assert ligne == (23500, 21500, -2000, "suspecte")
    jetons = dict(connexion.execute("SELECT chemin, jeton FROM controles WHERE source = 'visuel'"))
    assert jetons["/annonce/test-a0003"] == "7FE195D9"


def test_seconde_execution_sans_doublon(tmp_path):
    connexion = base_de_test(tmp_path)
    lecture.verifier(None, connexion)
    lecture.verifier(None, connexion)
    assert connexion.execute("SELECT count(*) FROM verifications").fetchone()[0] == 3
    assert connexion.execute("SELECT count(*) FROM controles WHERE source = 'visuel'").fetchone()[0] == 3


def test_photos_presque_identiques(tmp_path):
    connexion = base_de_test(tmp_path)
    lecture.verifier(None, connexion)
    # Comme la mission 4 : empreinte par adresse de photo, et photos -> annonce
    for annonce, url, empreinte in (("A0001", "u1", "ffff0000ffff0000"),
                                    ("A0003", "u3", "ffff0000ffff0001"),   # 1 bit d'écart : presque identique
                                    ("A0025", "u25", "0123456789abcdef")):
        base.noter_photo(connexion, annonce, url, 400)
        connexion.execute("INSERT INTO images_telechargees (url, phash, statut_validation, date_telechargement)"
                          " VALUES (?, ?, 'ok', '2026-11-30')", (url, empreinte))
    jour = connexion.execute("SELECT max(jour) FROM verifications").fetchone()[0]
    assert lecture.signaler_photos_identiques(connexion, jour) == 2
    assert lecture.signaler_photos_identiques(connexion, jour) == 0   # pas de motif en double
    statut, motif = connexion.execute(
        "SELECT statut, motif FROM verifications WHERE annonce = 'A0001'").fetchone()
    assert statut == "suspecte" and "A0003" in motif


def test_distance_de_hamming():
    assert lecture.distance("ff", "fe") == 1
    assert lecture.distance("0000", "ffff") == 16


def test_matrice_de_confusion(tmp_path):
    connexion = base_de_test(tmp_path)
    lecture.verifier(None, connexion)
    reference = [  # relevés à la main
        {"annonce": "A0001", "prix_saisi": 4500, "prix_affiche_releve": 4500, "photo_identique": False},
        {"annonce": "A0003", "prix_saisi": 18500, "prix_affiche_releve": 18500, "photo_identique": False},
        {"annonce": "A0025", "prix_saisi": 23500, "prix_affiche_releve": 21500, "photo_identique": False},
    ]
    m = evaluation_ocr.matrice_confusion(connexion, reference)
    assert (m["vp"], m["fp"], m["fn"], m["vn"]) == (1, 0, 0, 2)
    assert m["precision"] == 1.0 and m["rappel"] == 1.0
