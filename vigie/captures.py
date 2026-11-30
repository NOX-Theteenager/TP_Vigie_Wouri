"""Mission 3 : captures des fiches telles que l'acheteur les voit.

    python -m vigie.captures                  # toutes les annonces du dernier jour
    python -m vigie.captures A0001 A0003      # seulement celles-ci
"""

import asyncio
import hashlib
import logging
import sys
from datetime import date
from pathlib import Path

from playwright.async_api import Error as ErreurPlaywright
from scrapy.http import HtmlResponse

from collecte_annonces import extraction

from . import base, config, navigateur
from .collecte import Collecteur
from .erreurs import ErreurCollecte

journal = logging.getLogger("vigie.captures")

ECHECS_DE_SUITE_MAX = 3  # au-delà, le site est sans doute en panne

# Vrai quand la galerie est remplie et que toutes les images sont décodées.
GALERIE_PRETE = """() => {
  const suite = document.querySelector('.galerie-suite');
  const attendues = suite ? Number(suite.dataset.nb || 0) : 0;
  if (suite && suite.querySelectorAll('img').length < attendues) return false;
  return [...document.querySelectorAll('article.annonce img')].every(i => i.complete);
}"""

IMAGES_CASSEES = """() => [...document.querySelectorAll('article.annonce img')]
  .filter(i => i.naturalWidth === 0).map(i => i.currentSrc || i.src)"""

# Polices chargées, puis deux images affichées : le rendu est terminé.
RENDU_FINI = """async () => {
  await document.fonts.ready;
  for (let k = 0; k < 2; k++) await new Promise(requestAnimationFrame);
}"""

DEFILER = "pas => window.scrollBy(0, pas)"
EN_BAS = "() => window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 1"


class GroupeDifferent(ErreurCollecte):
    """Le site ne sert pas le groupe indiqué dans .env."""


class CaptureIncomplete(ErreurCollecte):
    """Une photo n'a pas pu être chargée : la capture ne montrerait pas l'annonce."""


async def defiler(page):
    """Descend par étapes, comme un acheteur ; s'arrête en bas de la page."""
    for _ in range(50):
        await page.evaluate(DEFILER, navigateur.FENETRE["height"] // 2)
        await page.evaluate("() => new Promise(requestAnimationFrame)")
        if await page.evaluate(EN_BAS):
            break


async def preparer(page, url):
    """Ouvre la fiche et attend qu'elle soit complètement affichée."""
    reponse = await page.goto(url, wait_until="load")
    if reponse is None or reponse.status != 200:
        raise ErreurCollecte(f"statut {reponse.status if reponse else 'inconnu'} : {url}")
    await defiler(page)
    await page.wait_for_function(GALERIE_PRETE)
    await defiler(page)  # les photos arrivées ont pu allonger la page
    if cassees := await page.evaluate(IMAGES_CASSEES):
        raise CaptureIncomplete(f"photos non chargées : {', '.join(cassees)}")
    await page.evaluate("() => window.scrollTo(0, 0)")
    await page.evaluate(RENDU_FINI)


async def capturer(page, annonce, url, dossier: Path) -> tuple[Path, str]:
    await preparer(page, url)
    image = await page.locator("article.annonce").screenshot(
        animations="disabled", caret="hide", scale="device")
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"{annonce}.png"
    provisoire = chemin.with_suffix(".tmp")
    provisoire.write_bytes(image)
    provisoire.replace(chemin)  # jamais de fichier à moitié écrit
    return chemin, hashlib.sha256(image).hexdigest()


async def photos_affichees(page):
    document = HtmlResponse(page.url, body=await page.content(), encoding="utf-8")
    return extraction.photos_srcset(document, document.xpath("//article//img"))


def relatif(chemin: Path) -> str:
    try:
        return str(chemin.relative_to(config.RACINE))
    except ValueError:
        return str(chemin)


async def tout_capturer(reglages, connexion, seulement=(), transport=None) -> dict:
    """Capture les annonces ; un échec est journalisé et n'arrête pas les autres."""
    lignes = connexion.execute("SELECT id, url FROM annonces_actuelles ORDER BY id").fetchall()
    annonces = [(i, u) for i, u in lignes if not seulement or i in seulement]
    bilan = {"annonces": len(annonces), "captures": 0, "echecs": []}
    if not annonces:
        raise ErreurCollecte("aucune annonce à capturer : lancer d'abord « scrapy crawl annonces »")

    async with (Collecteur(reglages, connexion, transport=transport) as vigie,
                navigateur.ouvrir(vigie, connexion) as (contexte, pont, nom)):
        de_suite = 0
        for rang, (annonce, url) in enumerate(annonces, 1):
            page = await contexte.new_page()
            try:
                dossier = reglages.captures / date.today().isoformat()
                chemin, sha256 = await capturer(page, annonce, url, dossier)
                if pont.groupe_lu not in (None, reglages.groupe):
                    chemin.unlink()
                    raise GroupeDifferent(
                        f"le site sert {pont.groupe_lu}, .env indique {reglages.groupe}")
                base.noter_capture(connexion, annonce, relatif(chemin), sha256,
                                   base.maintenant(), url, nom)
                for photo in await photos_affichees(page):
                    base.noter_photo(connexion, annonce, photo["url"], photo["largeur"])
                bilan["captures"] += 1
                de_suite = 0
            except GroupeDifferent:
                raise
            except (ErreurCollecte, ErreurPlaywright, OSError) as erreur:
                journal.error("%s : %s", annonce, erreur)
                bilan["echecs"].append(annonce)
                de_suite += 1
            finally:
                await page.close()
            if de_suite >= ECHECS_DE_SUITE_MAX:
                raise ErreurCollecte(f"arrêt après {de_suite} échecs de suite")
            if rang % 25 == 0:
                journal.info("%d annonces sur %d", rang, len(annonces))
    journal.info("%(captures)d captures sur %(annonces)d annonces, échecs : %(echecs)s", bilan)
    return bilan


def main(arguments) -> int:
    reglages = config.charger()
    connexion = base.ouvrir(reglages.base)
    try:
        bilan = asyncio.run(tout_capturer(reglages, connexion, set(arguments)))
        return 1 if bilan["echecs"] else 0
    except ErreurCollecte as erreur:
        journal.error("%s", erreur)
        return 1
    finally:
        connexion.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    sys.exit(main(sys.argv[1:]))
