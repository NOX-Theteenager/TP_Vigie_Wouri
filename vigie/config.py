"""Configuration : lue dans .env, jamais écrite dans le code."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

RACINE = Path(__file__).resolve().parent.parent
COURRIEL = re.compile(r"[^@\s;()]+@[^@\s;()]+\.[^@\s;()]+")


class ConfigInvalide(Exception):
    """Une valeur obligatoire manque ou est incorrecte."""


@dataclass(frozen=True)
class Config:
    groupe: str
    courriel: str
    url_wouri: str = "http://127.0.0.1:8000"
    identifiant: str = ""
    # repr=False : le mot de passe n'apparaît jamais dans un journal
    mot_de_passe: str = field(default="", repr=False)
    base: Path = RACINE / "vigie.sqlite3"
    captures: Path = RACINE / "captures"
    url_ollama: str = "http://127.0.0.1:11434"
    modele_vision: str = "llava:latest"


def charger(fichier: Path = RACINE / ".env", environ=None) -> Config:
    """Lit .env. Une variable d'environnement de même nom est prioritaire."""
    environ = os.environ if environ is None else environ
    valeurs = {**dotenv_values(fichier), **environ}

    groupe = (valeurs.get("WOURI_GROUPE") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", groupe):
        raise ConfigInvalide("WOURI_GROUPE absent ou incorrect (voir .env.example)")
    courriel = (valeurs.get("CONTACT_COURRIEL") or "").strip()
    if not COURRIEL.fullmatch(courriel):
        raise ConfigInvalide("CONTACT_COURRIEL doit être une adresse de contact réelle")

    return Config(
        groupe=groupe,
        courriel=courriel,
        url_wouri=(valeurs.get("WOURI_URL") or Config.url_wouri).rstrip("/"),
        identifiant=valeurs.get("WOURI_IDENTIFIANT") or groupe,
        mot_de_passe=valeurs.get("WOURI_MOT_DE_PASSE") or "",
        base=RACINE / (valeurs.get("VIGIE_BASE") or "vigie.sqlite3"),
        captures=RACINE / (valeurs.get("VIGIE_CAPTURES") or "captures"),
        url_ollama=(valeurs.get("OLLAMA_URL") or Config.url_ollama).rstrip("/"),
        modele_vision=valeurs.get("VISION_MODELE") or Config.modele_vision,
    )
