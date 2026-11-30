"""Débit d'une source : simultanéité, délai entre requêtes, suspension."""

import asyncio
import random
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

ATTENTE_MIN = 5.0  # secondes, quand Retry-After est absent


class Limiteur:
    def __init__(self, simultanees, delai=0.0, horloge=time.monotonic, dormir=asyncio.sleep):
        self.delai = delai
        self._horloge = horloge
        self._dormir = dormir
        self._places = asyncio.Semaphore(simultanees)
        self._tour = asyncio.Lock()
        self._prochaine = 0.0      # plus tôt possible d'après le Crawl-delay
        self._suspendu_jusqua = 0.0  # plus tôt possible d'après Retry-After

    def suspendre(self, secondes: float) -> None:
        """Retarde TOUTES les requêtes suivantes vers la source."""
        self._suspendu_jusqua = max(self._suspendu_jusqua, self._horloge() + secondes)

    def espacer(self) -> None:
        """Applique le délai dès maintenant : la lecture du robots.txt compte."""
        self._prochaine = max(self._prochaine, self._horloge() + self.delai)

    @asynccontextmanager
    async def place(self):
        """Occupe une place pendant toute la requête, corps compris."""
        async with self._places:
            async with self._tour:
                # Boucle : une suspension peut arriver pendant le sommeil.
                while (reste := max(self._prochaine, self._suspendu_jusqua) - self._horloge()) > 0:
                    await self._dormir(reste)
                self._prochaine = self._horloge() + self.delai
            yield


def lire_retry_after(valeur: str | None, maintenant: datetime | None = None) -> float | None:
    """Retry-After : nombre de secondes ou date HTTP. None si absent ou illisible."""
    if not valeur:
        return None
    valeur = valeur.strip()
    if valeur.isascii() and valeur.isdigit():
        return float(valeur)
    try:
        date = parsedate_to_datetime(valeur)
    except ValueError:
        return None
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    maintenant = maintenant or datetime.now(timezone.utc)
    return max(0.0, (date - maintenant).total_seconds())


def attente(retry_after: str | None, essai: int) -> float:
    """Délai avant le prochain essai (essai = 0 pour le premier échec)."""
    impose = lire_retry_after(retry_after)
    if impose is not None:
        return impose
    # 5, 10, 20... secondes, avec un léger aléa qui ne descend jamais sous 5.
    return ATTENTE_MIN * 2**essai + random.uniform(0, 1)
