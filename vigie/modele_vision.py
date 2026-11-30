"""Section 6 : ce que le modèle doit répondre, et ce que la Vigie en accepte.

Chaque capture donne trois questions, une par zone : le modèle réduit toute image à
336 pixels de côté, et une capture entière devient illisible. Les trois réponses
JSON sont imposées par un schéma, puis réunies dans une seule AnalyseVision.

Aucun champ ne porte de décision (statut, conforme, suspecte) : le modèle décrit.
"""

import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

Texte = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]

PRIX_MIN, PRIX_MAX = 100, 1_000_000
# Un nombre suivi de la monnaie. Le modèle écrit FCFA, CFA, FCA ou CFAF.
PRIX = re.compile(r"(\d{1,3}(?:[\s.,]\d{3})+|\d+)\s*F?C[FA]{1,3}\b", re.IGNORECASE)
MOT_PROMO = re.compile(r"\bpromo", re.IGNORECASE)


class Reponse(BaseModel):
    # extra="forbid" : un champ ajouté par le modèle (« statut ») rend la réponse invalide.
    model_config = ConfigDict(extra="forbid")


class ReponseFiche(Reponse):
    titre_lu: Annotated[Texte, Field(min_length=1)]
    prix_fiche: Texte


class ReponseBandeau(Reponse):
    texte_bandeau: Texte


class ReponsePersonne(Reponse):
    personne: StrictBool


class AnalyseVision(Reponse):
    titre_lu: Annotated[Texte, Field(min_length=1)]
    prix_affiche: Annotated[int, Field(ge=PRIX_MIN, le=PRIX_MAX)] | None  # None : illisible
    prix_fiche: Annotated[int, Field(ge=PRIX_MIN, le=PRIX_MAX)] | None
    prix_bandeau: Annotated[int, Field(ge=PRIX_MIN, le=PRIX_MAX)] | None
    texte_bandeau: Texte
    bandeau_promo: StrictBool
    personne: StrictBool


def lire_prix(texte: str) -> int | None:
    """« 18 500 FCFA » donne 18500. Sans monnaie, ou hors bornes : None."""
    trouve = PRIX.search(texte)
    if not trouve:
        return None
    prix = int(re.sub(r"\D", "", trouve[1]))
    return prix if PRIX_MIN <= prix <= PRIX_MAX else None


def reunir(fiche: ReponseFiche, bandeau: ReponseBandeau, personne: ReponsePersonne) -> AnalyseVision:
    """Le prix affiché à l'acheteur est celui du bandeau s'il y en a un, sinon celui de la fiche."""
    prix_fiche = lire_prix(fiche.prix_fiche)
    prix_bandeau = lire_prix(bandeau.texte_bandeau)
    # Le modèle recopie le texte du bandeau : un prix ou le mot PROMO prouve sa présence.
    present = prix_bandeau is not None or bool(MOT_PROMO.search(bandeau.texte_bandeau))
    return AnalyseVision(
        titre_lu=fiche.titre_lu, prix_fiche=prix_fiche, prix_bandeau=prix_bandeau,
        # Bandeau présent mais illisible : ne pas se rabattre sur la fiche, ce serait deviner.
        prix_affiche=prix_bandeau if present else prix_fiche,
        texte_bandeau=bandeau.texte_bandeau, bandeau_promo=present, personne=personne.personne)
