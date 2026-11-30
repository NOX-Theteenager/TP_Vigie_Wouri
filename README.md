# Vigie Wouri Marketplace

Plateforme de surveillance de la place de marché Wouri : collecte des annonces
et des images, captures des pages, lecture du prix affiché, rapport.
TP de groupe, KEYCE M1, 2026-2027.

## Installation

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    cp .env.example .env      # puis compléter

Guide complet, site et données compris : [docs/installation.md](docs/installation.md)

## Utilisation

    python -m pytest                      # tests, sans le site
    python -m vigie.sonde /annonces/      # une requête passant par le module de collecte
    scrapy crawl annonces                 # mission 2 : annonces, photos, partenaires
    python -m vigie.captures              # mission 3 : captures des fiches
    python -m vigie.espace                # mission 3 : statistiques partenaire



## Documentation

- [docs/mission1.md](docs/mission1.md) : module de collecte responsable
- [docs/mission2.md](docs/mission2.md) : collecte des annonces avec Scrapy
- [docs/mission3.md](docs/mission3.md) : rendu dynamique et captures
- [docs/mission4.md](docs/mission4.md) : téléchargement asynchrone d'images, empreintes/EXIF et Wikimedia Commons
- [docs/cybersecurite.md](docs/cybersecurite.md) : volet cybersécurité (GPS/EXIF, purge métadonnées et détection de robot)
- [docs/asi.md](docs/asi.md) : volet ASI (stockage/durées, gains 304, miniatures, purge, sauvegarde, rotation logs et cron)
- [docs/mission5.md](docs/mission5.md) : lecture OCR Tesseract, table verifications, reference.csv et doublons perceptuels
- [docs/mission6.md](docs/mission6.md) : lancement unifié, tolérance aux pannes, idempotence quotidienne et rapport
