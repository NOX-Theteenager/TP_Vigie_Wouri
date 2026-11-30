"""Lecture et application d'un robots.txt."""

import posixpath
from urllib.parse import unquote

import httpx2
from protego import Protego

AGENT = "VigieWouri"


class Robots:
    def __init__(self, texte: str):
        self._regles = Protego.parse(texte)

    @classmethod
    def depuis_reponse(cls, statut: int, texte: str) -> "Robots":
        """Règles de la RFC 9309 : 2xx, on applique ; 4xx, pas de robots.txt,
        tout est permis ; autre cas, règles inconnues, tout est interdit."""
        if 200 <= statut < 300:
            return cls(texte)
        if 400 <= statut < 500:
            return cls("")
        return cls("User-agent: *\nDisallow: /")

    @property
    def delai(self) -> float:
        return float(self._regles.crawl_delay(AGENT) or 0)

    def autorise(self, url: httpx2.URL) -> bool:
        # On vérifie l'adresse telle quelle, puis sa forme décodée et simplifiée :
        # /images/x/..%2Foriginaux/ ne doit pas échapper à la règle.
        base = f"{url.scheme}://{url.netloc.decode()}"
        requete = f"?{url.query.decode()}" if url.query else ""
        brut = url.raw_path.decode().partition("?")[0]
        decode = unquote(brut)
        simple = "/" + posixpath.normpath(decode).lstrip("/")
        if decode.endswith("/") and simple != "/":
            simple += "/"
        return all(
            self._regles.can_fetch(base + chemin + requete, AGENT)
            for chemin in (brut, simple)
        )
