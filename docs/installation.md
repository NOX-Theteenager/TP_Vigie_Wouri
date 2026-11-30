# Guide complet : missions 1 à 3

Ce guide part d'une machine vide et mène à la fin de la mission 3. Suivez les étapes dans
l'ordre. Chaque commande est commentée et suivie du résultat attendu : **si vous n'obtenez
pas ce résultat, ne passez pas à la suite**, allez à la section [En cas de problème](#en-cas-de-problème).

| Étape | Temps de travail | Attente |
|---|---|---|
| [0. Préparer la machine](#étape-0--préparer-la-machine) | 5 min | téléchargements |
| [1. Récupérer le code](#étape-1--récupérer-le-code) | 5 min | téléchargements |
| [2. Lancer le site](#étape-2--lancer-le-site) | 3 min | |
| [3. Configurer](#étape-3--configurer) | 2 min | |
| [Mission 1](#mission-1--le-module-de-collecte) | 20 min | |
| [Mission 2](#mission-2--les-annonces) | 20 min | 3 min |
| [Mission 3](#mission-3--les-captures) | 20 min | 10 min |
| [Vérification finale](#vérification-finale) | 5 min | |

**Pour aller vite :** les collectes sont lentes parce que le site impose 1 seconde entre deux
requêtes. Lancez la collecte, et lisez le code de la mission pendant qu'elle tourne.
**Ne lancez jamais deux collectes en même temps** : chacune respecterait le délai de son
côté, donc le site recevrait deux fois trop de requêtes.

Le guide est testé sous Ubuntu 24.04. Sous Windows, installez WSL (`wsl --install -d Ubuntu-24.04`
dans PowerShell, en administrateur) et faites tout dans le terminal Ubuntu.

---

## Étape 0 : préparer la machine

```bash
# Outils système : Python, Git, curl, et la police utilisée par le site.
# Sans la police DejaVu, les images et les captures n'auraient pas le même aspect.
sudo apt update
sudo apt install -y python3 python3-venv git curl fonts-dejavu

# Version de Python : il faut au moins 3.12.
python3 --version
```

Attendu : `Python 3.12.x` ou plus.

```bash
# Votre identité Git. Les commits sont évalués par membre : mettez VOTRE nom et
# l'adresse de VOTRE compte GitHub. À faire une seule fois.
git config --global user.name  "Votre Nom"
git config --global user.email "votre.adresse@exemple.com"
```

Remplacez les deux valeurs.

---

## Étape 1 : récupérer le code

Le dépôt est privé : acceptez d'abord l'invitation reçue par courriel de GitHub.

```bash
# Se placer dans un dossier de travail.
mkdir -p ~/tp && cd ~/tp

# Copier le dépôt. Git demande votre compte GitHub ; le mot de passe attendu est un
# jeton d'accès (GitHub > Settings > Developer settings > Personal access tokens).
git clone https://github.com/NOX-Theteenager/TP_Vigie_Wouri.git
cd TP_Vigie_Wouri

# Créer votre branche : personne ne travaille directement sur main.
git switch -c prenom
```

Remplacez `prenom`.

```bash
# Environnement virtuel : les bibliothèques du projet restent dans .venv.
python3 -m venv .venv

# L'activer. À REFAIRE dans chaque nouveau terminal : (.venv) apparaît dans l'invite.
source .venv/bin/activate

# Installer les bibliothèques, aux versions exactes du projet.
pip install -r requirements.txt

# Télécharger le navigateur de la mission 3, version sans fenêtre (environ 290 Mo une fois
# installée). Le mot de passe peut être demandé, pour les bibliothèques système.
playwright install --with-deps --only-shell chromium

# Tout vérifier SANS le site : 153 tests.
python -m pytest -q
```

Attendu : `153 passed`. Le code fonctionne sur votre machine.

---

## Étape 2 : lancer le site

Le site n'est pas dans le dépôt, il est fourni par l'enseignant. Mettez-le dans un
**autre dossier** : la Vigie n'a pas le droit de lire ses fichiers.

Ouvrez un **second terminal**, qui restera ouvert :

```bash
# Décompresser l'archive de l'enseignant dans ~/tp/site, puis :
cd ~/tp/site

# Réutiliser l'environnement du projet et ajouter ce dont le site a besoin.
source ~/tp/TP_Vigie_Wouri/.venv/bin/activate
pip install aiohttp pillow

# Code du groupe : les données du site en dépendent.
echo "WOURI_GROUPE=G02" > groupe.env

# Lancer le site. Le terminal reste occupé : c'est normal. Ctrl+C pour l'arrêter.
python serveur.py
```

Dans le **premier terminal** :

```bash
# Lire les règles du site.
curl http://127.0.0.1:8000/robots.txt
```

Attendu : `Disallow: /recherche`, `Disallow: /images/originaux/` et `Crawl-delay: 1`.
Retenez ces règles, toute la mission 1 consiste à les respecter.

---

## Étape 3 : configurer

```bash
cd ~/tp/TP_Vigie_Wouri
source .venv/bin/activate

# Copier le modèle. .env contient un mot de passe : Git l'ignore.
cp .env.example .env

# Le compléter.
nano .env
```

Contenu attendu :

```
WOURI_GROUPE=G02
WOURI_URL=http://127.0.0.1:8000
WOURI_IDENTIFIANT=
WOURI_MOT_DE_PASSE=mot de passe donné par le LISEZMOI du site
CONTACT_COURRIEL=votre adresse réelle
VIGIE_BASE=locale.sqlite3
VIGIE_CAPTURES=captures
```

- `WOURI_IDENTIFIANT` reste **vide** : le code du groupe est alors utilisé.
- `VIGIE_BASE=locale.sqlite3` : votre base de travail, ignorée par Git. Ne modifiez pas
  `vigie.sqlite3`, la base du dépôt : elle cite des captures que vous n'avez pas, et Git ne sait
  pas fusionner deux bases.

```bash
# Contrôler que Git ignore bien vos fichiers personnels : 4 lignes attendues.
git check-ignore .env locale.sqlite3 captures/x .venv

# Contrôler que la configuration est lue (le mot de passe n'est jamais affiché).
python -c "from vigie import config; print(config.charger())"
```

Attendu : une ligne `Config(groupe='G02', …, identifiant='G02', …)`.

---

## Mission 1 : le module de collecte

**But :** une seule porte de sortie, la classe `Collecteur`, par laquelle passe toute la Vigie.
Si un composant ne peut sortir que par là, il ne peut oublier aucune règle.

### Comprendre (15 min)

Lisez dans cet ordre :

| Ordre | Fichier | Question à laquelle vous devez savoir répondre |
|---|---|---|
| 1 | `vigie/config.py` | Que se passe-t-il si le courriel manque ? |
| 2 | `vigie/sources.py` | Pourquoi `http://127.0.0.1:9000` est-il refusé ? |
| 3 | `vigie/robots.py` | Pourquoi tester deux formes de la même adresse ? |
| 4 | `vigie/debit.py` | Pourquoi `while` et non `if` dans `place()` ? |
| 5 | `vigie/collecte.py` | Dans quel ordre s'emboîtent `requete`, `flux`, `verifier`, `_avec_essais`, `_un_essai` ? |

Le détail est dans [mission1.md](mission1.md).

### Exécuter

```bash
# Les deux preuves exigées par le sujet : adresse interdite jamais demandée,
# réponse 429 qui retarde la requête suivante.
python -m pytest -v -k "interdite or 429"
```

Attendu : `10 passed`.

```bash
# Une requête permise. Regardez l'heure : robots.txt d'abord, la page 1 s après.
python -m vigie.sonde /annonces/
```

Attendu : `200 text/html`, puis deux requêtes envoyées.

```bash
# Une adresse interdite.
python -m vigie.sonde '/recherche?q=x'
```

Attendu : `AdresseInterdite`, et **une seule** requête envoyée, robots.txt.

```bash
# Le résultat de la mission : une ligne par requête réellement envoyée.
python -m sqlite3 locale.sqlite3 "SELECT * FROM requetes"
```

Attendu : 3 lignes (deux `robots.txt`, une `/annonces/`). `/recherche` n'y est pas.

### Expérimenter

Cassez une règle et regardez quel test le voit. `git restore` remet le fichier en état.

```bash
# 1. Ne plus consulter le robots.txt.
sed -i 's/if not acces.robots.autorise(url):/if False:/' vigie/collecte.py
python -m pytest -q tests/test_collecte.py      # attendu : 5 failed
git restore vigie/collecte.py

# 2. Attendre 1 s au lieu de 5 après un 429 sans Retry-After.
sed -i 's/ATTENTE_MIN = 5.0/ATTENTE_MIN = 1.0/' vigie/debit.py
python -m pytest -q tests/test_debit.py tests/test_collecte.py   # attendu : 3 failed
git restore vigie/debit.py

# 3. Quatre requêtes simultanées vers Commons : le programme refuse de démarrer.
sed -i 's/simultanees=MAX_COMMONS,/simultanees=4,/' vigie/sources.py
python -m pytest -q tests/test_collecte.py      # attendu : 29 failed
git restore vigie/sources.py
```

### S'évaluer

<details><summary>Pourquoi un 429 suspend-il toute la source ?</summary>
La limite vise le client, pas une adresse : continuer ailleurs prolongerait le blocage.
</details>
<details><summary>Pourquoi ne pas laisser httpx2 suivre les redirections ?</summary>
Il demanderait la nouvelle adresse sans la comparer au robots.txt.
</details>
<details><summary>Pourquoi ne pas rejouer un POST coupé ?</summary>
Le serveur l'a peut-être déjà traité.
</details>
<details><summary>Pourquoi ignorer le robots.txt de Wikimedia ?</summary>
Il vise les robots d'indexation. L'API a sa propre politique (section 3.2 du sujet).
</details>
<details><summary>Comment tester une attente de 12 s sans attendre ?</summary>
L'horloge et le sommeil sont des paramètres : dans les tests, dormir avance un compteur.
</details>

---

## Mission 2 : les annonces

**But :** parcourir le site avec Scrapy, valider chaque annonce, tout enregistrer sans doublon.

### Exécuter (lancez, puis lisez pendant l'attente)

```bash
# Collecte complète : 3 minutes.
scrapy crawl annonces
```

Attendu, vers la fin : `collecte complète : 147 annoncées, 147 collectées, 0 rejetées, 0 erreurs`.

### Comprendre (pendant les 3 minutes, puis 10 min)

| Ordre | Fichier | Question à laquelle vous devez savoir répondre |
|---|---|---|
| 1 | `collecte_annonces/spiders/annonces.py` | Comment le spider sait-il qu'il a atteint la dernière page ? |
| 2 | `collecte_annonces/telechargeur.py` | Qui décide quoi demander ? Qui décide quand ? |
| 3 | `collecte_annonces/settings.py` | Pourquoi `RETRY_ENABLED = False` ? |
| 4 | `collecte_annonces/extraction.py` | Que rend-elle si la page est fausse ? |
| 5 | `collecte_annonces/modeles.py` | Quels cas sont rejetés ? Et un prix JSON-LD différent ? |
| 6 | `collecte_annonces/pipelines.py` | Où va un rejet ? |

Le détail est dans [mission2.md](mission2.md).

### Vérifier

```bash
# Bilan du jour : les deux nombres 147, puis rejets 0, erreurs 0 et complete 1.
python -m sqlite3 locale.sqlite3 "SELECT * FROM collectes"

# Quelques annonces.
python -m sqlite3 locale.sqlite3 "SELECT id, titre, prix, etat FROM annonces_actuelles ORDER BY id LIMIT 5"

# Photos par taille : 147 pour 400, 800 et 1200 pixels.
python -m sqlite3 locale.sqlite3 "SELECT largeur, count(*) FROM photos GROUP BY largeur"

# Jetons de contrôle : 170, vérifiés en soutenance.
python -m sqlite3 locale.sqlite3 "SELECT source, count(*) FROM controles GROUP BY source"

# Rejets : aucun attendu pour G02.
python -m sqlite3 locale.sqlite3 "SELECT * FROM rejets"

# Contre-vérification : chaque partenaire annonce autant d'annonces que nous en avons.
# Les deux nombres de chaque ligne doivent être égaux.
python -m sqlite3 locale.sqlite3 "SELECT p.nom, p.nb_annonces, count(a.id) FROM partenaires p LEFT JOIN annonces_actuelles a ON a.partenaire = p.slug GROUP BY p.id"
```

### Expérimenter

```bash
# 1. Ne plus accepter l'état « usé » : des fiches correctes sont rejetées.
sed -i 's/Literal\["neuf", "bon état", "usé"\]/Literal["neuf", "bon état"]/' collecte_annonces/modeles.py
python -m pytest -q tests/test_extraction.py    # attendu : 4 failed
git restore collecte_annonces/modeles.py

# 2. Casser la pagination : seule la première page est lue.
sed -i 's|rel="next"|rel="suivant"|' collecte_annonces/spiders/annonces.py
python -m pytest -q tests/test_spider.py        # attendu : 5 failed
git restore collecte_annonces/spiders/annonces.py
```

### S'évaluer

<details><summary>Pourquoi la clé (id, jour) ?</summary>
Pas de doublon le même jour, et un historique des prix d'un jour à l'autre.
</details>
<details><summary>Pourquoi 3 photos par annonce seulement ?</summary>
La galerie est chargée par JavaScript : c'est la mission 3. nb_photos dit combien en attendre.
</details>
<details><summary>Pourquoi un prix JSON-LD différent n'est-il pas un rejet ?</summary>
C'est un écart que la Vigie doit signaler. Un ISBN différent, lui, est un rejet.
</details>
<details><summary>Pourquoi ne pas décoder l'attribut data-v des bandeaux ?</summary>
Le prix doit être lu visuellement. Décoder ressemblerait à un contournement, éliminatoire.
</details>
<details><summary>À quoi sert collectes.complete ?</summary>
À ne pas prendre une panne pour des annonces retirées, lors de la purge.
</details>

---

## Mission 3 : les captures

**But :** voir chaque fiche comme l'acheteur, la capturer, et relever les statistiques de
l'espace partenaire. La mission 2 doit être faite : elle fournit les adresses.

### Exécuter

```bash
# Essai sur trois annonces : un bandeau (A0003) et des galeries (A0001, A0011). 15 s.
python -m vigie.captures A0001 A0003 A0011
```

Attendu : `3 captures sur 3 annonces, échecs : []`. Ouvrez `captures/`, puis le dossier du
jour, et regardez A0003 : le bandeau jaune doit être visible.

```bash
# Toutes les annonces : 9 à 10 minutes. Lisez le code pendant ce temps.
python -m vigie.captures
```

Attendu : `147 captures sur 147 annonces, échecs : []`.

```bash
# Statistiques de l'espace partenaire : 10 secondes. Après la fin des captures.
python -m vigie.espace
```

Attendu : `147 annonces, statistiques du …`.

### Comprendre (pendant les captures)

| Ordre | Fichier | Question à laquelle vous devez savoir répondre |
|---|---|---|
| 1 | `vigie/navigateur.py` | Pourquoi intercepter les requêtes de Chromium ? |
| 2 | `vigie/captures.py` | Comment sait-on que la galerie est complète ? |
| 3 | `vigie/espace.py` | D'où vient l'adresse de l'API ? |
| 4 | `tests/test_captures.py` | Comment prouver que le défilement est nécessaire ? |

Le détail est dans [mission3.md](mission3.md).

### Vérifier

```bash
# Nombre de captures : 147.
python -m sqlite3 locale.sqlite3 "SELECT count(*) FROM captures"

# Photos : 915 (441 avant), les galeries s'ajoutent.
python -m sqlite3 locale.sqlite3 "SELECT count(*) FROM photos"

# Galeries incomplètes : aucune ligne attendue.
python -m sqlite3 locale.sqlite3 "SELECT a.id FROM annonces_actuelles a JOIN photos p ON p.annonce = a.id GROUP BY a.id HAVING count(*) <> 3 * a.nb_photos"

# Jetons : 105 de source api, 172 de source html.
python -m sqlite3 locale.sqlite3 "SELECT source, count(*) FROM controles GROUP BY source"

# Les cinq annonces les plus vendues.
python -m sqlite3 locale.sqlite3 "SELECT annonce, vues, ventes FROM statistiques ORDER BY ventes DESC LIMIT 5"
```

### Expérimenter

```bash
# 1. Capturer deux fois plus petit : la taille attendue n'est plus la bonne.
sed -i 's/^ECHELLE = 2/ECHELLE = 1/' vigie/navigateur.py
python -m pytest -q tests/test_captures.py      # attendu : 1 failed
git restore vigie/navigateur.py

# 2. Rejouer l'API sans X-Requested-With : le site refuse.
sed -i 's/if n == "x-requested-with"/if False/' vigie/espace.py
python -m pytest -q tests/test_captures.py      # attendu : 3 failed
git restore vigie/espace.py
```

### S'évaluer

<details><summary>Pourquoi attendre data-nb plutôt que dormir 3 s ?</summary>
Une durée est trop courte ou trop longue ; une condition est exacte.
</details>
<details><summary>Pourquoi un facteur d'échelle de 2 ?</summary>
Le texte est deux fois plus grand en pixels, ce qui aide l'OCR.
</details>
<details><summary>Pourquoi refuser une capture quand une photo est cassée ?</summary>
Elle ne montrerait pas ce que voit l'acheteur et ferait croire à un écart.
</details>
<details><summary>Pourquoi l'empreinte d'une capture change-t-elle le lendemain ?</summary>
Le jeton visuel affiché dépend de la date.
</details>
<details><summary>Pourquoi fermer le navigateur avant de rejouer l'API ?</summary>
Pour montrer qu'un simple client HTTP suffit, avec la session et l'en-tête observés.
</details>

---

## Vérification finale

```bash
# 1. Les tests passent : 153 passed.
python -m pytest -q

# 2. Aucun doublon : relancer la mission 2 (3 min), puis compter. Toujours 147.
scrapy crawl annonces
python -m sqlite3 locale.sqlite3 "SELECT count(*) FROM annonces WHERE jour = date('now', 'localtime')"

# 3. Aucune adresse interdite demandée : 0.
python -m sqlite3 locale.sqlite3 "SELECT count(*) FROM requetes WHERE url LIKE '%/recherche%' OR url LIKE '%originaux%'"

# 4. Statuts reçus : surtout 200, un 302 (la connexion) par relevé des statistiques.
python -m sqlite3 locale.sqlite3 "SELECT statut, count(*) FROM requetes GROUP BY statut"

# 5. Rien de modifié par erreur : aucun fichier listé.
git status --short
```

Si les cinq points sont bons, les missions 1 à 3 sont terminées chez vous.

## Répéter la soutenance

L'enseignant donnera un nouveau code, sur une base vide. Entraînez-vous avec `G00`, le mode
entraînement. **N'utilisez jamais le code d'un autre groupe : c'est éliminatoire.**

```bash
# Terminal du site : Ctrl+C, puis relancer avec l'autre code.
WOURI_GROUPE=G00 python serveur.py
```

```bash
# Terminal du projet : ces variables passent avant .env, qui n'est pas modifié.
export WOURI_GROUPE=G00 VIGIE_BASE=/tmp/repetition.sqlite3 VIGIE_CAPTURES=/tmp/captures_repetition

scrapy crawl annonces          # attendu : 146 annonces sur 146
python -m vigie.captures       # 9 à 10 min
python -m vigie.espace

# Revenir à la configuration normale, et nettoyer.
unset WOURI_GROUPE VIGIE_BASE VIGIE_CAPTURES
rm -rf /tmp/repetition.sqlite3 /tmp/captures_repetition
```

Relancez ensuite le site avec `python serveur.py` (G02).

## Commiter son propre travail

Exécuter ce guide ne produit rien à commiter. Commitez **votre** travail (missions
suivantes, tests, documentation), sur **votre** branche :

```bash
git status                       # regarder ce qui a changé
git add chemin/du/fichier        # nommer les fichiers ; éviter « git add . »
git commit -m "Mission X : ce qui a été fait"
git push -u origin prenom        # puis ouvrir une pull request vers main sur GitHub
```

Ne commitez pas pendant qu'une collecte tourne. Jamais de `.env`, d'images ni de captures.

## En cas de problème

| Message ou symptôme | Cause | Solution |
|---|---|---|
| `command not found: scrapy` ou `No module named …` | environnement non activé | `source .venv/bin/activate` |
| `ConfigInvalide` | `.env` absent ou incomplet | refaire l'étape 3 |
| `robots.txt illisible`, après 1 min 15 d'attente | site arrêté | refaire l'étape 2 |
| `address already in use` au lancement du site | un site tourne déjà sur le port 8000 | `ss -ltnp \| grep 8000`, puis arrêter ce programme |
| `le site sert le groupe …, .env indique …` | codes différents | mettre le même code dans `groupe.env` et `.env`, relancer le site |
| `aucune annonce à capturer` | mission 2 pas faite, ou autre base | `scrapy crawl annonces`, vérifier `VIGIE_BASE` |
| `compte « … » refusé` | identifiants faux | `WOURI_IDENTIFIANT` vide, mot de passe du LISEZMOI |
| `Executable doesn't exist` | Chromium absent | `playwright install --only-shell chromium` |
| `collecte INCOMPLÈTE` | des pages ont échoué | lire les lignes `ERROR`, relancer |
| La collecte semble lente | 1 s entre deux requêtes, imposée | normal, ne pas la contourner |
| Moins de 915 photos | captures non finies | relancer `python -m vigie.captures` |

Repartir de zéro :

```bash
# Efface VOTRE base et VOS captures, pas le code.
rm -rf locale.sqlite3 locale.sqlite3-shm locale.sqlite3-wal captures
```
