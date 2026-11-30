"""Module de collecte responsable : seul accès de la Vigie aux deux sources.

    async with Collecteur(config, connexion) as vigie:
        reponse = await vigie.requete("GET", url)          # corps en mémoire
        async with vigie.flux("GET", url) as reponse:      # corps par blocs
            async for bloc in reponse.aiter_bytes(): ...
"""

import asyncio
import logging
import sqlite3
import time
from contextlib import asynccontextmanager

import httpx2

from . import base
from .config import Config
from .debit import Limiteur, attente
from .erreurs import AdresseInterdite, AttenteTropLongue, EchecDefinitif, HoteInconnu
from .robots import Robots
from .sources import Source, origine, sources

journal = logging.getLogger("vigie.collecte")

TEMPORAIRES = {429, 500, 502, 503, 504}
REDIRECTIONS = {301, 302, 303, 307, 308}
REJOUABLES = {"GET", "HEAD"}  # un POST coupé a peut-être été traité
MAX_REDIRECTIONS = 5


class _Acces:
    """État d'une source pendant l'exécution : débit et robots.txt."""

    def __init__(self, source: Source, limiteur: Limiteur):
        self.source = source
        self.limiteur = limiteur
        self.robots: Robots | None = None
        self.robots_illisible = False
        self.verrou_robots = asyncio.Lock()


class Collecteur:
    def __init__(self, config: Config, connexion: sqlite3.Connection, *,
                 transport=None, horloge=time.monotonic, dormir=asyncio.sleep,
                 essais: int = 5, attente_max: float = 300):
        self.config = config
        self._connexion = connexion
        self._essais = essais
        self._attente_max = attente_max
        self._acces = [
            _Acces(s, Limiteur(s.simultanees, horloge=horloge, dormir=dormir))
            for s in sources(config)
        ]
        # Redirections suivies à la main : chaque étape repasse par les contrôles.
        self._http = httpx2.AsyncClient(
            timeout=30, follow_redirects=False, transport=transport)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self._http.aclose()

    # --- accès public ----------------------------------------------------

    async def requete(self, methode: str, url: str, **options) -> httpx2.Response:
        """Requête complète ; un corps interrompu est redemandé (GET et HEAD)."""
        for essai in range(self._essais):
            async with self.flux(methode, url, **options) as reponse:
                try:
                    await reponse.aread()
                    return reponse
                except httpx2.TransportError as erreur:
                    if methode.upper() not in REJOUABLES:
                        raise EchecDefinitif(f"{url} : corps interrompu") from erreur
                    journal.warning("%s : corps interrompu (%r)", url, erreur)
                    self._suspendre(self._acces_pour(reponse.url), None, essai)
        raise EchecDefinitif(f"{url} : corps interrompu {self._essais} fois")

    @asynccontextmanager
    async def flux(self, methode: str, url: str, **options):
        """Comme requete(), mais le corps reste à lire, par blocs."""
        methode, cible = methode.upper(), httpx2.URL(url)
        # Paramètres intégrés d'abord : le robots.txt juge l'adresse complète.
        if params := options.pop("params", None):
            cible = cible.copy_merge_params(params)
        for _ in range(MAX_REDIRECTIONS + 1):
            acces = await self.verifier(cible)
            suite = None
            async with self._avec_essais(acces, methode, cible, options) as reponse:
                lieu = reponse.headers.get("location")
                if reponse.status_code not in REDIRECTIONS or not lieu:
                    yield reponse
                    return
                suite = cible.join(lieu)
            if reponse.status_code == 303 or (
                    reponse.status_code in (301, 302) and methode == "POST"):
                methode = "GET"  # le formulaire n'est pas renvoyé
                options = {k: v for k, v in options.items()
                           if k not in ("data", "json", "content", "files")}
            if origine(suite) != origine(cible) and methode not in REJOUABLES:
                raise HoteInconnu(f"envoi redirigé vers un autre hôte : {suite}")
            cible = suite
        raise EchecDefinitif(f"{url} : trop de redirections")

    async def verifier(self, url) -> "_Acces":
        """Lève une erreur si l'adresse ne doit pas être demandée. N'envoie rien
        d'autre, au besoin, que la lecture du robots.txt."""
        url = httpx2.URL(url)
        acces = self._acces_pour(url)
        if acces.source.robots:
            if acces.robots is None:
                await self._lire_robots(acces, url)
            if not acces.robots.autorise(url):
                journal.warning("refusée par le robots.txt, non demandée : %s", url)
                raise AdresseInterdite(str(url))
        return acces

    # --- mécanique interne -------------------------------------------------

    def _acces_pour(self, url: httpx2.URL) -> _Acces:
        for acces in self._acces:
            if origine(url) in acces.source.origines:
                return acces
        raise HoteInconnu(f"hors des sources autorisées : {url}")

    async def _lire_robots(self, acces: _Acces, url: httpx2.URL) -> None:
        async with acces.verrou_robots:  # une seule lecture, même en parallèle
            if acces.robots is not None:
                return
            if acces.robots_illisible:
                raise EchecDefinitif(f"robots.txt illisible, {url} non demandée")
            adresse = url.copy_with(raw_path=b"/robots.txt", fragment=None)
            try:
                async with self._avec_essais(acces, "GET", adresse, {}) as reponse:
                    await reponse.aread()
                    acces.robots = Robots.depuis_reponse(reponse.status_code, reponse.text)
            except (httpx2.TransportError, EchecDefinitif) as erreur:
                # Sans règles, on ne collecte pas. L'échec vaut pour toute l'exécution :
                # inutile de refaire cinq essais pour chaque adresse.
                acces.robots_illisible = True
                raise EchecDefinitif(f"robots.txt illisible : {adresse}") from erreur
            acces.limiteur.delai = acces.robots.delai
            acces.limiteur.espacer()
            journal.info("robots.txt de %s lu, Crawl-delay %s s",
                         acces.source.nom, acces.robots.delai)

    @asynccontextmanager
    async def _avec_essais(self, acces, methode, url, options):
        """Recommence après une erreur temporaire ; rend la première réponse finale."""
        cause = None
        for essai in range(self._essais):
            remise = False
            try:
                async with self._un_essai(acces, methode, url, options) as reponse:
                    if reponse.status_code not in TEMPORAIRES:
                        remise = True
                        yield reponse
                        return
                    cause = f"statut {reponse.status_code}"
                    # Avant de rendre la place : personne ne passe entre-temps.
                    self._suspendre(acces, reponse.headers.get("retry-after"), essai)
            except httpx2.TransportError as erreur:
                if remise:
                    raise  # erreur pendant la lecture par l'appelant
                cause = repr(erreur)
                if methode not in REJOUABLES:
                    raise EchecDefinitif(f"{url} : {cause}") from erreur
                self._suspendre(acces, None, essai)
            journal.warning("%s : %s (essai %d/%d)", url, cause, essai + 1, self._essais)
        raise EchecDefinitif(f"{url} : {cause} après {self._essais} essais")

    def _suspendre(self, acces: _Acces, retry_after: str | None, essai: int) -> None:
        secondes = attente(retry_after, essai)
        acces.limiteur.suspendre(secondes)
        if secondes > self._attente_max:
            raise AttenteTropLongue(f"{acces.source.nom} demande {secondes:.0f} s d'attente")

    @asynccontextmanager
    async def _un_essai(self, acces, methode, url, options):
        """Une requête réelle sur le réseau, et sa ligne dans la table requetes."""
        options = dict(options)
        entetes = httpx2.Headers(options.pop("headers", None))
        entetes["User-Agent"] = acces.source.user_agent  # jamais modifiable
        demande = self._http.build_request(methode, url, headers=entetes, **options)
        async with acces.limiteur.place():
            date, debut = base.maintenant(), time.perf_counter()
            reponse = None
            try:
                reponse = await self._http.send(demande, stream=True)
                yield reponse
            finally:
                if reponse is not None:
                    await reponse.aclose()
                base.noter_requete(
                    self._connexion, acces.source.nom, str(demande.url),
                    reponse.status_code if reponse is not None else None,
                    reponse.num_bytes_downloaded if reponse is not None else 0,
                    round((time.perf_counter() - debut) * 1000), date)
