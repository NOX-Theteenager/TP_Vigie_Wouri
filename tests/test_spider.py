"""Le vrai spider, de bout en bout, sur le faux site."""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

FAUX_SITE = Path(__file__).parent / "faux_site.py"
TABLES = ("annonces", "photos", "partenaires", "photos_partenaires", "controles", "collectes")


@pytest.fixture
def lancer(tmp_path):
    base = tmp_path / "vigie.sqlite3"

    def _lancer(scenario="normal"):
        fini = subprocess.run([sys.executable, FAUX_SITE, base, scenario],
                              capture_output=True, text=True, timeout=60, cwd=FAUX_SITE.parent.parent)
        assert fini.returncode == 0, fini.stderr
        connexion = sqlite3.connect(base)
        connexion.row_factory = sqlite3.Row
        return connexion, json.loads(fini.stdout.splitlines()[-1]), fini.stderr
    return _lancer


def compter(connexion):
    return {t: connexion.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}


def bilan(connexion):
    return dict(connexion.execute("SELECT * FROM collectes").fetchone())


def test_collecte_complete(lancer):
    connexion, demandes, _ = lancer()
    assert compter(connexion) == {"annonces": 3, "photos": 9, "partenaires": 3,
                                  "photos_partenaires": 18, "controles": 9, "collectes": 1}
    assert bilan(connexion)["complete"] == 1
    assert demandes[0][0] == "/robots.txt"
    assert {ua for _, ua in demandes} == {"VigieWouri/1.0 (+G02; vigie@ecole.cm)"}
    pages = [c for c, _ in demandes if c != "/robots.txt"]
    assert len(pages) == len(set(pages)), "une page a été demandée deux fois"


def test_pagination_et_jetons(lancer):
    connexion, _, _ = lancer()
    chemins = {r["chemin"] for r in connexion.execute("SELECT chemin FROM controles WHERE source='html'")}
    assert {"/annonces/", "/annonces/?page=2", "/partenaires/"} <= chemins


def test_seconde_execution_sans_doublon(lancer):
    premiere = compter(lancer()[0])
    connexion, _, _ = lancer("prix_change")
    assert compter(connexion) == premiere
    prix = connexion.execute("SELECT prix FROM annonces WHERE id='A0001'").fetchone()[0]
    assert prix == 4900  # la valeur la plus récente du jour


def test_requetes_enregistrees_par_la_mission_1(lancer):
    connexion, demandes, _ = lancer()
    assert connexion.execute("SELECT count(*) FROM requetes").fetchone()[0] == len(demandes)


def test_rejet_journalise_sans_arreter(lancer):
    connexion, _, journal = lancer("fiche_fausse")
    rejet = connexion.execute("SELECT * FROM rejets").fetchone()
    assert rejet["url"].endswith("a0145") and "ISBN" in rejet["motif"]
    assert "rejet de" in journal
    assert compter(connexion)["annonces"] == 2
    assert (bilan(connexion)["rejets"], bilan(connexion)["complete"]) == (1, 1)


def test_rejet_leve_si_la_fiche_est_corrigee(lancer):
    lancer("fiche_fausse")
    connexion, _, _ = lancer()
    assert connexion.execute("SELECT count(*) FROM rejets").fetchone()[0] == 0


def test_page_absente_collecte_incomplete(lancer):
    connexion, _, _ = lancer("fiche_absente")
    assert compter(connexion)["annonces"] == 2
    assert (bilan(connexion)["erreurs"], bilan(connexion)["complete"]) == (1, 0)


def test_lien_interdit_jamais_demande(lancer):
    _, demandes, _ = lancer("lien_interdit")
    assert "/partenaires/" in [c for c, _ in demandes]
    assert not any(c.startswith("/recherche") for c, _ in demandes)


def test_429_repris_par_le_collecteur(lancer):
    connexion, demandes, _ = lancer("429")
    assert compter(connexion)["annonces"] == 3
    assert [c for c, _ in demandes].count("/annonce/le-chant-des-pecheurs-a0001") == 2


def test_mauvais_groupe_arrete_la_collecte(lancer):
    connexion, _, journal = lancer("autre_groupe")
    assert compter(connexion)["annonces"] == 0 and "groupe_different" in journal
