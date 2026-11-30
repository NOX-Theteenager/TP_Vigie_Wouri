"""Réglages Scrapy. Le débit, les essais et l'identité relèvent de la mission 1."""

BOT_NAME = "vigie"
SPIDER_MODULES = ["collecte_annonces.spiders"]

# Toute requête passe par le Collecteur de la mission 1.
DOWNLOAD_HANDLERS = {
    "http": "collecte_annonces.telechargeur.TelechargeurVigie",
    "https": "collecte_annonces.telechargeur.TelechargeurVigie",
}

# Fonctions de Scrapy remplacées par celles du Collecteur : les garder en double
# fausserait les délais et le contrôle des redirections.
RETRY_ENABLED = False
REDIRECT_ENABLED = False
COMPRESSION_ENABLED = False
COOKIES_ENABLED = False

# Seconde protection ; le Collecteur applique déjà le robots.txt.
ROBOTSTXT_OBEY = True
ROBOTSTXT_USER_AGENT = "VigieWouri"

ITEM_PIPELINES = {
    "collecte_annonces.pipelines.ValidationPipeline": 100,
    "collecte_annonces.pipelines.SqlitePipeline": 200,
}

# Pas de port de contrôle ouvert pendant la collecte.
TELNETCONSOLE_ENABLED = False
REMOTE_CONTROL_ENABLED = False
LOG_LEVEL = "INFO"

# Remplacés dans les tests : configuration et faux réseau.
VIGIE_CONFIG = None
VIGIE_TRANSPORT = None
