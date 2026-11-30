"""Base SQLite de la Vigie. Chaque mission y ajoute ses tables."""

import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS requetes (
    source   TEXT    NOT NULL,
    url      TEXT    NOT NULL,
    statut   INTEGER,            -- NULL : aucune réponse (erreur réseau)
    octets   INTEGER NOT NULL,   -- octets reçus sur le réseau
    duree_ms INTEGER NOT NULL,
    date     TEXT    NOT NULL    -- début de la requête, heure locale ISO 8601
);
CREATE INDEX IF NOT EXISTS requetes_date ON requetes (date);
"""


def ouvrir(chemin: Path | str) -> sqlite3.Connection:
    # isolation_level=None : chaque écriture est validée aussitôt.
    connexion = sqlite3.connect(chemin, isolation_level=None, timeout=30)
    # WAL : un composant peut lire pendant qu'un autre écrit.
    connexion.execute("PRAGMA journal_mode=WAL")
    connexion.executescript(SCHEMA)
    return connexion


def maintenant() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def noter_requete(connexion, source, url, statut, octets, duree_ms, date) -> None:
    connexion.execute(
        "INSERT INTO requetes (source, url, statut, octets, duree_ms, date)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (source, url, statut, octets, duree_ms, date),
    )
