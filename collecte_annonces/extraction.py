"""Lecture des pages : HTML en entrée, dictionnaires en sortie. Ni réseau ni base."""

import json
import re

from scrapy.http import HtmlResponse


def texte(noeud, xpath: str) -> str:
    return " ".join((noeud.xpath(f"string({xpath})").get() or "").split())


def montant(valeur: str) -> int | None:
    """« Prix : 18 500 FCFA » -> 18500 (espaces insécables compris)."""
    trouve = re.search(r"(\d[\d\s.]*)\s*FCFA", valeur)
    return int(re.sub(r"\D", "", trouve[1])) if trouve else None


def jeton(page: HtmlResponse) -> tuple[str | None, str | None]:
    """Jeton de contrôle et code du groupe inscrits dans la page."""
    meta = page.xpath('//meta[@name="wouri-controle"]')
    return meta.xpath("@content").get(), meta.xpath("@data-groupe").get()


def photos_srcset(page: HtmlResponse, images) -> list[dict]:
    """Toutes les adresses des images, dans toutes les tailles annoncées."""
    largeurs: dict[str, int | None] = {}
    for image in images:
        for candidat in re.split(r",\s+", image.xpath("@srcset").get(default="").strip()):
            morceaux = candidat.rstrip(",").split()
            if morceaux:
                taille = morceaux[1] if len(morceaux) > 1 else ""
                largeurs[page.urljoin(morceaux[0])] = (
                    int(taille[:-1]) if re.fullmatch(r"\d+w", taille) else None)
        if src := image.xpath("@src").get():
            largeurs.setdefault(page.urljoin(src), None)
    return [{"url": url, "largeur": largeur} for url, largeur in largeurs.items()]


def json_ld(page: HtmlResponse) -> dict:
    """Bloc JSON-LD de type Product ; {} s'il est absent ou illisible."""
    for bloc in page.xpath('//script[@type="application/ld+json"]/text()').getall():
        try:
            donnees = json.loads(bloc)
        except ValueError:
            continue
        if isinstance(donnees, dict) and donnees.get("@type") == "Product":
            return donnees
    return {}


def annonce(page: HtmlResponse) -> dict:
    """Valeurs brutes d'une fiche ; c'est le modèle Pydantic qui juge."""
    fiche = page.xpath('//article[contains(concat(" ", @class, " "), " annonce ")]')
    details = {
        texte(ligne, "th"): texte(ligne, "td")
        for ligne in fiche.xpath('.//table[@class="details"]//tr')
    }
    vendeur = fiche.xpath('.//p[@class="vendeur"]')
    ville = re.search(r"\(([^()]*)\)\s*$", texte(vendeur, "."))
    ld = json_ld(page)
    offre = ld.get("offers") if isinstance(ld.get("offers"), dict) else {}

    photos = photos_srcset(page, fiche.xpath(".//img"))
    if isinstance(image := ld.get("image"), str) and (
            page.urljoin(image) not in {p["url"] for p in photos}):
        photos.append({"url": page.urljoin(image), "largeur": None})

    suite = fiche.xpath('.//div[contains(@class, "galerie-suite")]/@data-nb').get()
    return {
        "id": fiche.xpath("@data-id").get(),
        "url": page.url,
        "titre": texte(fiche, ".//h1"),
        "auteur": texte(fiche, './/p[@class="auteur"]'),
        "isbn": details.get("ISBN"),
        "reference": details.get("Référence"),
        "publiee_le": details.get("Publiée le"),
        "prix": montant(texte(fiche, './/p[@class="prix"]')),
        "etat": texte(fiche, './/p[@class="etat"]').partition(":")[2].strip(),
        "partenaire": (vendeur.xpath(".//a/@href").get() or "").rstrip("/").rpartition("/")[2],
        "ville": ville[1] if ville else "",
        "description": texte(fiche, './/p[@class="description"]'),
        "nb_photos": 1 + int(suite) if suite and suite.isdigit() else 1,
        "isbn_jsonld": ld.get("isbn"),
        "reference_jsonld": ld.get("sku"),
        "prix_jsonld": offre.get("price"),
        "devise_jsonld": offre.get("priceCurrency"),
        "photos": photos,
    }


def partenaire(page: HtmlResponse) -> dict:
    bloc = page.xpath('//section[contains(concat(" ", @class, " "), " partenaire ")]')
    adresse = texte(bloc, './/p[@class="adresse"]')
    nombre = re.search(r"\d+", texte(bloc, './/p[@class="nb-annonces"]'))
    depuis = re.search(r"\d{4}-\d{2}-\d{2}", texte(bloc, './/p[@class="depuis"]'))
    return {
        "id": bloc.xpath("@data-id").get(),
        "slug": page.url.rstrip("/").rpartition("/")[2],
        "url": page.url,
        "nom": texte(bloc, ".//h1"),
        "adresse": adresse,
        "ville": adresse.rpartition(",")[2].strip(),
        "depuis": depuis[0] if depuis else None,
        "nb_annonces": int(nombre[0]) if nombre else None,
        "photos": photos_srcset(page, bloc.xpath(".//img")),
    }
