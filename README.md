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
    python -m vigie.commons               # mission 4 : images des annonces et de Commons
    python -m vigie.lecture               # mission 5 : prix lu sur les captures (Tesseract)
    python -m vigie.evaluation_ocr        # volet IA : mesures sur reference.csv
    python -m vigie.espace journal        # cybersécurité : journal du 14 novembre
    python -m vigie.securite gps          # cybersécurité : photos avec position GPS
    python -m vigie.securite robot logs/acces-2026-11-14.log   # cybersécurité : robot
    python -m vigie.securite nettoyer IMAGE -o DOSSIER          # cybersécurité : métadonnées
    python -m vigie.asi mesurer           # ASI : fichiers, 304, volume économisé
    scripts/run_asi_quotidien.sh          # ASI : exécution planifiée, sauvegarde, purge, alerte
    python -m vigie.vision                # section 6 : lecture par un modèle local
    python -m vigie.pieges                # section 6 : textes destinés au modèle
    python -m vigie.comparaison           # section 6 : tableau modèle / OCR



## Documentation

- [docs/mission1.md](docs/mission1.md) : module de collecte responsable
- [docs/mission2.md](docs/mission2.md) : collecte des annonces avec Scrapy
- [docs/mission3.md](docs/mission3.md) : rendu dynamique et captures
- [docs/mission4.md](docs/mission4.md) : téléchargement asynchrone d'images, empreintes/EXIF et Wikimedia Commons
- [docs/mission5.md](docs/mission5.md) : lecture des captures et volet IA
- [docs/cybersecurite.md](docs/cybersecurite.md) : volet cybersécurité (GPS/EXIF, purge métadonnées et détection de robot)
- [docs/asi.md](docs/asi.md) : volet ASI (stockage/durées, gains 304, miniatures, purge, sauvegarde, rotation logs et cron)
- [resultats.md](resultats.md) : mesures et tableaux demandés
- [journal_de_bord.md](journal_de_bord.md) : qui a fait quoi
- [docs/section6.md](docs/section6.md) : modèle de vision local (facultatif)
