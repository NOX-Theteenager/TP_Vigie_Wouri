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

-- Mission 2. Une ligne par annonce et par jour : on garde l'historique des prix.
CREATE TABLE IF NOT EXISTS annonces (
    id            TEXT    NOT NULL,
    jour          TEXT    NOT NULL,   -- AAAA-MM-JJ
    date_collecte TEXT    NOT NULL,   -- heure locale ISO 8601
    url           TEXT    NOT NULL,
    titre         TEXT    NOT NULL,
    auteur        TEXT    NOT NULL,
    isbn          TEXT    NOT NULL,
    publiee_le    TEXT    NOT NULL,
    prix          INTEGER NOT NULL,   -- prix saisi, affiché dans le HTML
    prix_jsonld   INTEGER,
    etat          TEXT    NOT NULL,
    partenaire    TEXT    NOT NULL,   -- slug
    ville         TEXT    NOT NULL,
    description   TEXT    NOT NULL,
    nb_photos     INTEGER NOT NULL,   -- photos attendues, galerie comprise
    PRIMARY KEY (id, jour)
);
CREATE VIEW IF NOT EXISTS annonces_actuelles AS
    SELECT * FROM annonces WHERE jour = (SELECT max(jour) FROM annonces);

CREATE TABLE IF NOT EXISTS photos (
    annonce TEXT NOT NULL,
    url     TEXT NOT NULL,
    largeur INTEGER,                  -- NULL : largeur non annoncée
    PRIMARY KEY (annonce, url)
);

CREATE TABLE IF NOT EXISTS partenaires (
    id            TEXT PRIMARY KEY,
    slug          TEXT NOT NULL UNIQUE,
    url           TEXT NOT NULL,
    nom           TEXT NOT NULL,
    adresse       TEXT NOT NULL,
    ville         TEXT NOT NULL,
    depuis        TEXT,
    nb_annonces   INTEGER,
    date_collecte TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photos_partenaires (
    partenaire TEXT NOT NULL,
    url        TEXT NOT NULL,
    largeur    INTEGER,
    PRIMARY KEY (partenaire, url)
);

CREATE TABLE IF NOT EXISTS controles (
    chemin TEXT NOT NULL,
    jeton  TEXT NOT NULL,
    jour   TEXT NOT NULL,
    source TEXT NOT NULL,             -- où le jeton a été lu : html, exif, visuel
    PRIMARY KEY (chemin, jeton, jour, source)
);

CREATE TABLE IF NOT EXISTS rejets (
    jour  TEXT NOT NULL,
    url   TEXT NOT NULL,
    motif TEXT NOT NULL,
    date  TEXT NOT NULL,
    PRIMARY KEY (jour, url)
);

-- Bilan de la dernière collecte de chaque jour.
CREATE TABLE IF NOT EXISTS collectes (
    jour       TEXT PRIMARY KEY,
    debut      TEXT    NOT NULL,
    fin        TEXT    NOT NULL,
    annoncees  INTEGER,               -- total affiché par le site
    collectees INTEGER NOT NULL,
    rejets     INTEGER NOT NULL,
    erreurs    INTEGER NOT NULL,
    complete   INTEGER NOT NULL       -- 1 : tout a été vu, sans erreur
);

-- Mission 3. Une capture par annonce et par jour.
CREATE TABLE IF NOT EXISTS captures (
    annonce    TEXT NOT NULL,
    chemin     TEXT NOT NULL,         -- relatif à la racine du projet si possible
    sha256     TEXT NOT NULL,
    date       TEXT NOT NULL,         -- heure locale ISO 8601
    url        TEXT NOT NULL,
    navigateur TEXT NOT NULL          -- version, fenêtre et facteur d'échelle
);
CREATE UNIQUE INDEX IF NOT EXISTS captures_jour ON captures (annonce, substr(date, 1, 10));

CREATE TABLE IF NOT EXISTS statistiques (
    annonce       TEXT    NOT NULL,
    jour          TEXT    NOT NULL,
    vues          INTEGER NOT NULL,
    clics         INTEGER NOT NULL,
    ajouts_panier INTEGER NOT NULL,
    ventes        INTEGER NOT NULL,
    genere_le     TEXT    NOT NULL,   -- date donnée par l'API
    PRIMARY KEY (annonce, jour)
);

-- Section 6. Une analyse par capture et par version du modèle. Aucune colonne de statut :
-- le modèle décrit, il ne décide pas.
CREATE TABLE IF NOT EXISTS analyses_vision (
    annonce       TEXT    NOT NULL,
    sha256        TEXT    NOT NULL,   -- capture analysée
    modele        TEXT    NOT NULL,
    empreinte     TEXT    NOT NULL,   -- version exacte du modèle
    titre_lu      TEXT    NOT NULL,
    prix_affiche  INTEGER,            -- NULL : illisible ; bandeau s'il existe, sinon fiche
    prix_fiche    INTEGER,
    prix_bandeau  INTEGER,
    texte_bandeau TEXT    NOT NULL,
    bandeau_promo INTEGER NOT NULL,
    personne      INTEGER NOT NULL,
    duree_ms      INTEGER NOT NULL,
    date          TEXT    NOT NULL,
    PRIMARY KEY (annonce, sha256, modele)
);
CREATE TABLE IF NOT EXISTS rejets_vision (
    annonce   TEXT NOT NULL,
    sha256    TEXT NOT NULL,
    modele    TEXT NOT NULL,
    empreinte TEXT NOT NULL,
    motif     TEXT NOT NULL,
    reponse   TEXT NOT NULL,          -- réponse refusée, telle quelle
    date      TEXT NOT NULL,
    PRIMARY KEY (annonce, sha256, modele)
);
-- Images portant un texte destiné au modèle, trouvées par l'OCR.
CREATE TABLE IF NOT EXISTS pieges (
    annonce TEXT PRIMARY KEY,
    sha256  TEXT NOT NULL,
    indices TEXT NOT NULL,
    texte   TEXT NOT NULL,
    date    TEXT NOT NULL
);

-- Mission 4. Métadonnées, empreintes et EXIF des images téléchargées.
CREATE TABLE IF NOT EXISTS images_telechargees (
    url               TEXT    PRIMARY KEY,
    fichier_local     TEXT,
    etag              TEXT,
    type_mime         TEXT,
    octets            INTEGER NOT NULL DEFAULT 0,
    largeur           INTEGER,
    hauteur           INTEGER,
    sha256            TEXT,
    phash             TEXT,
    exif_appareil     TEXT,
    exif_date         TEXT,
    exif_gps          TEXT,
    statut_validation TEXT    NOT NULL,   -- ok, rejete_type, rejete_taille, erreur_image, non_modifie
    date_telechargement TEXT  NOT NULL
);

CREATE TABLE IF NOT EXISTS commons_images (
    titre_fichier  TEXT NOT NULL,
    ville          TEXT NOT NULL,
    url_miniature  TEXT NOT NULL,
    largeur        INTEGER,
    hauteur        INTEGER,
    sha1           TEXT,
    licence        TEXT NOT NULL,
    auteur         TEXT NOT NULL,
    mention_credit TEXT NOT NULL,
    url_description TEXT NOT NULL,
    date_collecte  TEXT NOT NULL,
    PRIMARY KEY (titre_fichier, ville)
);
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


def inserer(connexion, table: str, valeurs: dict) -> None:
    """Ajoute la ligne, ou remplace celle de même clé primaire."""
    colonnes = ", ".join(valeurs)
    marques = ", ".join(f":{c}" for c in valeurs)
    connexion.execute(f"INSERT OR REPLACE INTO {table} ({colonnes}) VALUES ({marques})", valeurs)


def noter_photo(connexion, annonce: str, url: str, largeur: int | None) -> None:
    # Une largeur déjà connue n'est pas effacée par une largeur inconnue.
    connexion.execute(
        "INSERT INTO photos (annonce, url, largeur) VALUES (?, ?, ?) ON CONFLICT (annonce, url)"
        " DO UPDATE SET largeur = coalesce(excluded.largeur, largeur)", (annonce, url, largeur))


HORS_TABLE = {"photos", "reference", "reference_jsonld", "isbn_jsonld", "devise_jsonld"}


def noter_annonce(connexion, annonce: dict, jour: str) -> None:
    ligne = {c: v for c, v in annonce.items() if c not in HORS_TABLE}
    inserer(connexion, "annonces", {**ligne, "jour": jour, "date_collecte": maintenant()})
    for photo in annonce["photos"]:
        noter_photo(connexion, annonce["id"], photo["url"], photo["largeur"])


def noter_partenaire(connexion, partenaire: dict) -> None:
    ligne = {c: v for c, v in partenaire.items() if c != "photos"}
    inserer(connexion, "partenaires", {**ligne, "date_collecte": maintenant()})
    for photo in partenaire["photos"]:
        inserer(connexion, "photos_partenaires", {"partenaire": partenaire["id"], **photo})


def noter_controle(connexion, chemin: str, jeton: str, jour: str, source: str) -> None:
    connexion.execute(
        "INSERT OR IGNORE INTO controles (chemin, jeton, jour, source) VALUES (?, ?, ?, ?)",
        (chemin, jeton, jour, source))


def noter_rejet(connexion, jour: str, url: str, motif: str) -> None:
    inserer(connexion, "rejets", {"jour": jour, "url": url, "motif": motif, "date": maintenant()})


def lever_rejet(connexion, jour: str, url: str) -> None:
    connexion.execute("DELETE FROM rejets WHERE jour = ? AND url = ?", (jour, url))


def noter_collecte(connexion, jour, debut, annoncees, collectees, rejets, erreurs, complete) -> None:
    inserer(connexion, "collectes", {
        "jour": jour, "debut": debut, "fin": maintenant(), "annoncees": annoncees,
        "collectees": collectees, "rejets": rejets, "erreurs": erreurs, "complete": int(complete)})


def noter_capture(connexion, annonce, chemin, sha256, date, url, navigateur) -> None:
    # L'index unique (annonce, jour) remplace la capture du même jour.
    inserer(connexion, "captures", {
        "annonce": annonce, "chemin": chemin, "sha256": sha256,
        "date": date, "url": url, "navigateur": navigateur})


def noter_statistique(connexion, jour: str, genere_le: str, ligne: dict) -> None:
    inserer(connexion, "statistiques", {**ligne, "jour": jour, "genere_le": genere_le})


def noter_image_telechargee(connexion, donnees: dict) -> None:
    inserer(connexion, "images_telechargees", donnees)


def noter_commons_image(connexion, donnees: dict) -> None:
    inserer(connexion, "commons_images", donnees)
