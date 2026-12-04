"""Les deux sources autorisées et leurs règles propres."""

from dataclasses import dataclass

import httpx2

from .config import Config

OUTIL = "VigieWouri/1.0"
MAX_COMMONS = 3  # imposé par la politique de Wikimedia


@dataclass(frozen=True)
class Source:
    nom: str
    origines: frozenset[str]  # schéma://hôte:port acceptés
    user_agent: str
    simultanees: int
    robots: bool              # lire et appliquer le robots.txt ?

    def __post_init__(self):
        if self.simultanees < 1:
            raise ValueError("simultanees doit valoir au moins 1")
        if self.nom == "commons" and self.simultanees > MAX_COMMONS:
            raise ValueError(f"Commons : au plus {MAX_COMMONS} requêtes simultanées")


def origine(url: httpx2.URL) -> str:
    port = url.port or {"http": 80, "https": 443}.get(url.scheme, 0)
    return f"{url.scheme}://{url.host}:{port}"


def sources(config: Config) -> list[Source]:
    return [
        Source(
            nom="wouri",
            origines=frozenset({origine(httpx2.URL(config.url_wouri))}),
            user_agent=f"{OUTIL} (+{config.groupe}; {config.courriel})",
            simultanees=2,
            robots=True,
        ),
        Source(
            nom="commons",
            origines=frozenset({
                "https://commons.wikimedia.org:443",
                "https://upload.wikimedia.org:443",
                "https://thumb.wikimedia.org:443",
            }),
            # Politique Wikimedia : outil/version (contact) bibliothèque/version
            user_agent=f"{OUTIL} ({config.courriel}) httpx2/{httpx2.__version__}",
            simultanees=MAX_COMMONS,
            # Le robots.txt de Wikimedia vise l'indexation ; l'API relève de la
            # politique d'utilisation des API (section 3.2 du sujet).
            robots=False,
        ),
    ]
