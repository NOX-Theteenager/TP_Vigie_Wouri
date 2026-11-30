# Démarrage pour un membre du groupe

Durée : environ 15 minutes, dont 12 à 13 d'attente (le site impose 1 s entre deux requêtes).

## 1. Le code

    git clone https://github.com/NOX-Theteenager/TP_Vigie_Wouri.git
    cd TP_Vigie_Wouri
    python3 -m venv .venv
    source .venv/bin/activate            # Windows : .venv\Scripts\activate
    pip install -r requirements.txt
    playwright install chromium          # Linux, si des bibliothèques manquent :
                                         # playwright install --with-deps chromium

Vérification, sans le site : `python -m pytest -q`

## 2. Le site

Le site n'est pas dans le dépôt. Le décompresser dans **un autre dossier**, à partir de
l'archive de l'enseignant, puis dans ce dossier :

    pip install aiohttp pillow
    echo "WOURI_GROUPE=G02" > groupe.env
    python serveur.py

Laisser ce terminal ouvert. Installer la police DejaVu (Linux : paquet
`fonts-dejavu`), sinon les images et les captures n'auront pas le même aspect.

## 3. La configuration

Dans le dossier du projet : `cp .env.example .env`, puis compléter :

    WOURI_GROUPE=G02
    WOURI_IDENTIFIANT=
    WOURI_MOT_DE_PASSE=...               # voir le LISEZMOI du site
    CONTACT_COURRIEL=...                 # votre adresse
    VIGIE_BASE=locale.sqlite3            # votre base de travail, voir plus bas

Laisser `WOURI_IDENTIFIANT` vide : le code du groupe est alors utilisé.

## 4. Les données

Dans cet ordre :

    scrapy crawl annonces                # 3 min : annonces, photos, jetons
    python -m vigie.captures             # 9 min : captures, photos de galerie
    python -m vigie.espace               # 10 s  : statistiques partenaire

Contrôle attendu pour G02 :

    python -m sqlite3 locale.sqlite3 "SELECT count(*) FROM annonces"   # 147
    python -m sqlite3 locale.sqlite3 "SELECT count(*) FROM photos"     # 915
    python -m sqlite3 locale.sqlite3 "SELECT count(*) FROM captures"   # 147

## Pourquoi une base à soi ?

- La base `vigie.sqlite3` du dépôt cite des captures qui ne sont pas dans le dépôt : les
  fichiers manqueraient chez vous.
- C'est un fichier binaire : si deux membres la commitent, Git ne sait pas fusionner.

Une seule personne commite `vigie.sqlite3`. Les autres la laissent telle quelle.

## Ce qui est identique d'une machine à l'autre

Annonces, prix et photos dépendent du code du groupe : mêmes données pour tous avec G02.
Les jetons dépendent aussi de la date. L'empreinte d'une capture dépend en plus de la
version de Chromium et des polices : ne pas la comparer entre deux machines.
