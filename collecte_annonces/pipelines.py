"""Validation, puis écriture en base."""

import logging
from datetime import date

from pydantic import ValidationError
from scrapy.exceptions import DropItem

from vigie import base, config

from .items import AnnonceItem, ControleItem, PartenaireItem
from .modeles import Annonce, Partenaire

journal = logging.getLogger("vigie.annonces")
MODELES = {AnnonceItem: Annonce, PartenaireItem: Partenaire}


class _AvecBase:
    @classmethod
    def from_crawler(cls, crawler):
        pipeline = cls()
        pipeline.crawler = crawler
        return pipeline

    def open_spider(self):
        reglages = self.crawler.settings.get("VIGIE_CONFIG") or config.charger()
        self.connexion = base.ouvrir(reglages.base)

    def close_spider(self):
        self.connexion.close()


class ValidationPipeline(_AvecBase):
    """Remplace les valeurs brutes par un objet validé, ou journalise le rejet."""

    def process_item(self, item):
        modele = MODELES.get(type(item))
        if modele is None:
            return item
        try:
            valide = modele.model_validate(item.brut)
        except ValidationError as erreur:
            motif = " ; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'fiche'} : {e['msg']}" for e in erreur.errors())
            journal.warning("rejet de %s : %s", item.url, motif)
            base.noter_rejet(self.connexion, date.today().isoformat(), item.url, motif)
            self.crawler.stats.inc_value(f"vigie/rejets/{modele.__name__}")
            raise DropItem(f"rejet : {item.url}") from erreur
        base.lever_rejet(self.connexion, date.today().isoformat(), item.url)
        return valide


class SqlitePipeline(_AvecBase):
    def open_spider(self):
        super().open_spider()
        self.debut = base.maintenant()

    def process_item(self, item):
        jour = date.today().isoformat()
        if isinstance(item, ControleItem):
            base.noter_controle(self.connexion, item.chemin, item.jeton, jour, item.source)
        elif isinstance(item, Annonce):
            if item.prix_jsonld not in (None, item.prix):
                journal.warning("%s : prix %s dans la page, %s dans le JSON-LD",
                                item.id, item.prix, item.prix_jsonld)
            base.noter_annonce(self.connexion, item.model_dump(mode="json"), jour)
            self.crawler.stats.inc_value("vigie/annonces")
        elif isinstance(item, Partenaire):
            base.noter_partenaire(self.connexion, item.model_dump(mode="json"))
            self.crawler.stats.inc_value("vigie/partenaires")
        return item

    def close_spider(self):
        lire = self.crawler.stats.get_value
        annoncees = lire("vigie/annoncees")
        collectees = lire("vigie/annonces", 0)
        rejets = lire("vigie/rejets/Annonce", 0)
        erreurs = lire("vigie/erreurs", 0)
        # Complète : toutes les annonces du site ont été vues, sans erreur.
        complete = erreurs == 0 and annoncees is not None and collectees + rejets == annoncees
        base.noter_collecte(self.connexion, date.today().isoformat(), self.debut,
                            annoncees, collectees, rejets, erreurs, complete)
        journal.log(logging.INFO if complete else logging.ERROR,
                    "collecte %s : %s annoncées, %d collectées, %d rejetées, %d erreurs",
                    "complète" if complete else "INCOMPLÈTE",
                    annoncees, collectees, rejets, erreurs)
        super().close_spider()
