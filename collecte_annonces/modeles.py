"""Modèles Pydantic : ce qu'une annonce doit respecter pour entrer en base."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Texte = Annotated[str, Field(min_length=1)]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9-]+$")]


class Modele(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Photo(Modele):
    url: Annotated[str, Field(pattern=r"^https?://")]
    largeur: Annotated[int, Field(gt=0)] | None


class Annonce(Modele):
    id: Annotated[str, Field(pattern=r"^A\d+$")]
    url: Texte
    titre: Texte
    auteur: Texte
    isbn: str
    reference: str
    publiee_le: date
    prix: Annotated[int, Field(gt=0)]          # prix saisi, en FCFA
    etat: Literal["neuf", "bon état", "usé"]
    partenaire: Slug
    ville: Texte
    description: str
    nb_photos: Annotated[int, Field(ge=1)]     # à atteindre en mission 3
    isbn_jsonld: str | None
    reference_jsonld: str | None
    prix_jsonld: int | None                    # conservé pour comparaison
    devise_jsonld: Literal["XAF"] | None
    photos: Annotated[list[Photo], Field(min_length=1)]

    @field_validator("isbn")
    @classmethod
    def isbn_13(cls, valeur: str) -> str:
        chiffres = valeur.replace("-", "").replace(" ", "")
        if len(chiffres) != 13 or not (chiffres.isascii() and chiffres.isdigit()):
            raise ValueError("ISBN : 13 chiffres attendus")
        if sum(int(c) * (1, 3)[rang % 2] for rang, c in enumerate(chiffres)) % 10:
            raise ValueError("ISBN : clé de contrôle fausse")
        return chiffres

    @model_validator(mode="after")
    def coherente(self):
        """La fiche et son JSON-LD doivent décrire le même livre. Un prix différent
        n'est pas un motif de rejet : c'est ce que la Vigie doit signaler."""
        if self.reference != self.id or self.reference_jsonld not in (None, self.id):
            raise ValueError("référence différente de l'identifiant")
        if self.isbn_jsonld not in (None, self.isbn):
            raise ValueError("ISBN différent dans le JSON-LD")
        return self


class Partenaire(Modele):
    id: Annotated[str, Field(pattern=r"^P\d+$")]
    slug: Slug
    url: Texte
    nom: Texte
    adresse: Texte
    ville: Texte
    depuis: date | None
    nb_annonces: Annotated[int, Field(ge=0)] | None
    photos: list[Photo]
