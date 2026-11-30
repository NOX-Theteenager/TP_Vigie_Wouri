import pytest

from vigie import config


def ecrire(tmp_path, texte):
    fichier = tmp_path / ".env"
    fichier.write_text(texte)
    return fichier


def test_lecture_du_fichier_env(tmp_path):
    f = ecrire(tmp_path, "WOURI_GROUPE=G07\nCONTACT_COURRIEL=a@ecole.cm\nWOURI_MOT_DE_PASSE=xyz\n")
    c = config.charger(f, environ={})
    assert (c.groupe, c.identifiant, c.mot_de_passe) == ("G07", "G07", "xyz")
    assert "xyz" not in repr(c)


def test_variable_environnement_prioritaire(tmp_path):
    f = ecrire(tmp_path, "WOURI_GROUPE=G07\nCONTACT_COURRIEL=a@ecole.cm\n")
    assert config.charger(f, environ={"WOURI_GROUPE": "G09"}).groupe == "G09"


@pytest.mark.parametrize("texte", [
    "CONTACT_COURRIEL=a@ecole.cm\n",
    "WOURI_GROUPE=G07\n",
    "WOURI_GROUPE=G07\nCONTACT_COURRIEL=pas-une-adresse\n",
])
def test_valeur_obligatoire_absente(tmp_path, texte):
    with pytest.raises(config.ConfigInvalide):
        config.charger(ecrire(tmp_path, texte), environ={})
