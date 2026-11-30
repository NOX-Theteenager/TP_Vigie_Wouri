from pathlib import Path

import pytest
from pydantic import ValidationError
from scrapy.http import HtmlResponse

from collecte_annonces import extraction
from collecte_annonces.modeles import Annonce, Partenaire

PAGES = Path(__file__).parent / "pages"
SITE = "http://127.0.0.1:8000"


def page(nom, chemin="/annonce/x-a0001", **remplacements):
    html = (PAGES / nom).read_text()
    for avant, apres in remplacements.get("changer", {}).items():
        assert avant in html
        html = html.replace(avant, apres)
    return HtmlResponse(SITE + chemin, body=html, encoding="utf-8")


def test_fiche_complete():
    a = Annonce.model_validate(extraction.annonce(page("fiche_galerie.html")))
    assert (a.id, a.titre, a.prix, a.etat) == ("A0001", "Le chant des pêcheurs", 4500, "usé")
    assert (a.partenaire, a.ville, a.isbn) == ("librairie-saint-esprit", "Bafoussam", "9782620017712")
    assert a.nb_photos == 2  # la principale, plus une dans la galerie JavaScript


def test_photos_dans_toutes_les_tailles():
    a = Annonce.model_validate(extraction.annonce(page("fiche_galerie.html")))
    assert {p.largeur: p.url for p in a.photos} == {
        n: f"{SITE}/images/a/p99001ad0c2-{n}.jpg" for n in (400, 800, 1200)}


def test_fiche_avec_bandeau_canvas():
    """Le prix du bandeau n'est pas dans le HTML : on relève le prix saisi."""
    a = Annonce.model_validate(extraction.annonce(page("fiche_bandeau.html")))
    assert a.prix == 18500 and a.nb_photos == 1


def test_jeton_et_groupe():
    assert extraction.jeton(page("fiche_galerie.html")) == ("e7074d3afd2ae859", "G02")


def test_partenaire():
    p = Partenaire.model_validate(extraction.partenaire(
        page("partenaire_les-feuilles-du-wouri.html", "/partenaire/les-feuilles-du-wouri")))
    assert (p.slug, p.ville, p.nb_annonces) == ("les-feuilles-du-wouri", "Douala", 21)
    assert len(p.photos) == 6


@pytest.mark.parametrize("texte, attendu", [
    ("Prix : 4 500 FCFA", 4500), ("25 000 FCFA", 25000),
    ("12.000 FCFA", 12000), ("sur demande", None), ("", None)])
def test_montant(texte, attendu):
    assert extraction.montant(texte) == attendu


@pytest.mark.parametrize("avant, apres", [
    ("Prix : 4\u202f500 FCFA", "Prix : sur demande"),
    ("État : usé", "État : parfait"),
    ("<td>9782620017712</td>", "<td>9782620017713</td>"),   # clé fausse
    ("<td>9782620017712</td>", "<td>97826</td>"),
    ('"isbn": "9782620017712"', '"isbn": "9782569372576"'),  # autre livre
    ("<td>A0001</td>", "<td>A0002</td>"),
    ("<h1>Le chant des pêcheurs</h1>", "<h1> </h1>"),
    ("<td>2026-09-01</td>", "<td>2026-13-40</td>"),
])
def test_fiches_rejetees(avant, apres):
    brut = extraction.annonce(page("fiche_galerie.html", changer={avant: apres}))
    with pytest.raises(ValidationError):
        Annonce.model_validate(brut)


def test_prix_jsonld_different_conserve():
    brut = extraction.annonce(page("fiche_galerie.html", changer={'"price": 4500': '"price": 9000'}))
    a = Annonce.model_validate(brut)
    assert (a.prix, a.prix_jsonld) == (4500, 9000)


def test_jsonld_illisible_accepte():
    brut = extraction.annonce(page("fiche_galerie.html", changer={'{"@context"': '{{"@context"'}))
    assert Annonce.model_validate(brut).prix_jsonld is None


def test_page_vide_rejetee_sans_plantage():
    vide = HtmlResponse(SITE + "/annonce/x", body="<html></html>", encoding="utf-8")
    with pytest.raises(ValidationError):
        Annonce.model_validate(extraction.annonce(vide))
