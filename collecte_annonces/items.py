"""Ce que le spider remet aux pipelines."""

from dataclasses import dataclass


@dataclass
class AnnonceItem:
    brut: dict
    url: str


@dataclass
class PartenaireItem:
    brut: dict
    url: str


@dataclass
class ControleItem:
    chemin: str
    jeton: str
    source: str  # "html" ici ; les autres missions ajoutent leurs sources
