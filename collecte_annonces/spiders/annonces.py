"""Parcours : liste paginée -> fiches ; liste des partenaires -> pages partenaires."""

import re
from urllib.parse import urlsplit

import scrapy
from scrapy.exceptions import CloseSpider

from vigie import config

from .. import extraction
from ..items import AnnonceItem, ControleItem, PartenaireItem


class AnnoncesSpider(scrapy.Spider):
    name = "annonces"

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        spider = super().from_crawler(crawler, *args, **kwargs)
        spider.reglages = crawler.settings.get("VIGIE_CONFIG") or config.charger()
        spider.allowed_domains = [urlsplit(spider.reglages.url_wouri).hostname]
        return spider

    async def start(self):
        site = self.reglages.url_wouri
        yield self.demander(site + "/annonces/", self.parse_liste)
        yield self.demander(site + "/partenaires/", self.parse_partenaires)

    def demander(self, url, suite):
        return scrapy.Request(url, callback=suite, errback=self.echec)

    def parse_liste(self, response):
        yield self.controle(response)
        total = re.search(r"(\d+)\s+annonces", extraction.texte(response, '//p[@class="resultats"]'))
        if total:
            self.crawler.stats.set_value("vigie/annoncees", int(total[1]))
        for lien in response.xpath('//li[contains(@class, "carte")]//h2/a/@href').getall():
            yield self.demander(response.urljoin(lien), self.parse_annonce)
        # La pagination est suivie : le nombre de pages n'est jamais supposé.
        if suivante := response.xpath('//a[@rel="next"]/@href').get():
            yield self.demander(response.urljoin(suivante), self.parse_liste)

    def parse_annonce(self, response):
        yield self.controle(response)
        yield AnnonceItem(extraction.annonce(response), response.url)
        # Le filtre de doublons de Scrapy évite de redemander une page déjà vue.
        lien = response.xpath('//article//p[@class="vendeur"]/a/@href').get()
        if lien:
            yield self.demander(response.urljoin(lien), self.parse_partenaire)

    def parse_partenaires(self, response):
        yield self.controle(response)
        for lien in response.xpath('//ul[contains(@class, "partenaires")]//a/@href').getall():
            yield self.demander(response.urljoin(lien), self.parse_partenaire)

    def parse_partenaire(self, response):
        yield self.controle(response)
        yield PartenaireItem(extraction.partenaire(response), response.url)

    def controle(self, response):
        jeton, groupe = extraction.jeton(response)
        if groupe and groupe != self.reglages.groupe:
            self.logger.error("le site sert le groupe %s, .env indique %s",
                              groupe, self.reglages.groupe)
            raise CloseSpider("groupe_different")
        if not jeton:
            self.logger.warning("pas de jeton de contrôle : %s", response.url)
            self.crawler.stats.inc_value("vigie/sans_jeton")
            return None  # Scrapy ignore None
        adresse = urlsplit(response.url)
        chemin = adresse.path + (f"?{adresse.query}" if adresse.query else "")
        return ControleItem(chemin, jeton, "html")

    def echec(self, failure):
        self.crawler.stats.inc_value("vigie/erreurs")
        self.logger.error("%s : %r", failure.request.url, failure.value)
