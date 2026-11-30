"""Client du modèle local. Les captures ne quittent jamais la machine.

Ollama n'est pas un site collecté : pas de robots.txt, pas de Collecteur.
"""

import base64
import io
import ipaddress
import json
from urllib.parse import urlsplit

import httpx2

from .erreurs import ErreurCollecte


class OllamaIndisponible(ErreurCollecte):
    """Ollama ne répond pas, ou le modèle n'est pas installé."""


class ModeleDistant(ErreurCollecte):
    """L'adresse ou le modèle enverrait les captures hors de la machine."""


class ReponseInvalide(ValueError):
    """Le modèle a répondu autre chose que le JSON demandé."""

    def __init__(self, motif, texte):
        super().__init__(motif)
        self.texte = texte


def verifier_adresse(url: str) -> None:
    hote = urlsplit(url).hostname or ""
    if hote == "localhost":
        return
    try:
        if ipaddress.ip_address(hote).is_loopback:
            return
    except ValueError:
        pass
    raise ModeleDistant(f"{url} n'est pas sur cette machine : captures non envoyées")


class Ollama:
    def __init__(self, url: str, modele: str, transport=None, delai=300):
        verifier_adresse(url)
        self.modele = modele
        # trust_env=False : un mandataire configuré sur la machine recevrait les captures.
        self.client = httpx2.Client(base_url=url, timeout=delai, trust_env=False,
                                    follow_redirects=False, transport=transport)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def _json(self, methode, chemin, **options) -> dict:
        try:
            reponse = self.client.request(methode, chemin, **options)
            if reponse.status_code != 200:
                raise OllamaIndisponible(f"{chemin} : statut {reponse.status_code}, {reponse.text[:200]}")
            return reponse.json()
        except (httpx2.HTTPError, json.JSONDecodeError) as erreur:
            raise OllamaIndisponible(f"{chemin} : {erreur or type(erreur).__name__}") from erreur

    def description(self) -> dict:
        """Nom, version, taille du modèle. Refuse un modèle hébergé en ligne (« -cloud »)."""
        for fiche in self._json("GET", "/api/tags").get("models", []):
            if fiche["name"] == self.modele:
                break
        else:
            raise OllamaIndisponible(f"{self.modele} absent : ollama pull {self.modele}")
        infos = self._json("POST", "/api/show", json={"model": self.modele})
        if infos.get("remote_host") or infos.get("remote_model") or "cloud" in self.modele.partition(":")[2]:
            raise ModeleDistant(f"{self.modele} est exécuté en ligne : captures non envoyées")
        if "vision" not in infos.get("capabilities", []):
            raise OllamaIndisponible(f"{self.modele} ne lit pas les images")
        details = fiche.get("details", {})
        return {"nom": self.modele, "empreinte": fiche["digest"], "octets": fiche["size"],
                "parametres": details.get("parameter_size", "?"),
                "quantification": details.get("quantization_level", "?"),
                "ollama": self._json("GET", "/api/version").get("version", "?")}

    def demander(self, image, consigne: str, forme):
        """Pose une question sur une image. `forme` : modèle Pydantic de la réponse."""
        tampon = io.BytesIO()
        image.save(tampon, "PNG")
        corps = self._json("POST", "/api/chat", json={
            "model": self.modele, "stream": False,
            "think": False,                       # raisonnement désactivé
            "format": forme.model_json_schema(),  # réponse JSON imposée
            "options": {"temperature": 0, "seed": 0, "num_predict": 200},
            "messages": [{"role": "user", "content": consigne,
                          "images": [base64.b64encode(tampon.getvalue()).decode()]}]})
        texte = corps.get("message", {}).get("content", "")
        try:
            return forme.model_validate_json(texte)
        except ValueError as erreur:  # ValidationError en hérite
            raise ReponseInvalide(str(erreur), texte) from erreur
