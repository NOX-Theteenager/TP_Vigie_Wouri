#!/usr/bin/env bash
# Exécution quotidienne de la Vigie : collecte, contrôle, sauvegarde, purge, rotation.
# Toute étape en échec déclenche une alerte, et la suite continue.
#
#   VIGIE_COMMANDE   commande de collecte (par défaut, la mission 2 ; la mission 6 la remplacera)
#   VIGIE_PYTHON     interpréteur Python (par défaut : .venv, puis ../.venv-linux, puis python3)
#   VIGIE_LOGS       dossier des journaux (par défaut : logs/)
#   ALERTE_WEBHOOK_URL  adresse facultative qui reçoit aussi l'alerte (POST JSON)
set -uo pipefail

PROJET="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJET"

if [[ -n "${VIGIE_PYTHON:-}" ]]; then PY="$VIGIE_PYTHON"
elif [[ -x .venv/bin/python ]]; then PY=.venv/bin/python
elif [[ -x ../.venv-linux/bin/python ]]; then PY=../.venv-linux/bin/python
else PY=python3; fi
COMMANDE="${VIGIE_COMMANDE:-$PY -m scrapy crawl annonces}"
LOGS="${VIGIE_LOGS:-$PROJET/logs}"
mkdir -p "$LOGS"
JOURNAL="$LOGS/vigie-quotidien.log"
ALERTES="$LOGS/alertes.log"
ECHECS=0

horodatage() { date -Iseconds; }

alerter() {
    ECHECS=$((ECHECS + 1))
    local message="[$(horodatage)] ALERTE Vigie : $1"
    echo "$message" | tee -a "$ALERTES" >&2
    if [[ -n "${ALERTE_WEBHOOK_URL:-}" ]]; then
        curl -fsS -m 10 -X POST -H "Content-Type: application/json" \
            --data-binary "{\"text\": \"$(printf '%s' "$message" | sed 's/["\\]/\\&/g')\"}" \
            "$ALERTE_WEBHOOK_URL" >/dev/null 2>&1 || echo "[$(horodatage)] webhook injoignable" >> "$ALERTES"
    fi
}

etape() {  # etape NOM COMMANDE... : journalise, alerte en cas d'échec, continue
    local nom="$1"; shift
    echo "=== $(horodatage) début : $nom" >> "$JOURNAL"
    if "$@" >> "$JOURNAL" 2>&1; then
        echo "=== $(horodatage) fin : $nom" >> "$JOURNAL"
    else
        alerter "échec de l'étape « $nom » (code $?), voir $JOURNAL"
    fi
}

etape "collecte" bash -c "$COMMANDE"
etape "contrôle de la collecte" "$PY" -m vigie.asi controler
etape "sauvegarde de la base" "$PY" -m vigie.asi sauvegarder
etape "purge" "$PY" -m vigie.asi purger --appliquer

# Rotation des journaux, sans droits root : état et configuration propres au projet.
sed "s|@LOGS@|$LOGS|" config/logrotate-vigie-asi > "$LOGS/.logrotate.conf"
etape "rotation des journaux" logrotate -s "$LOGS/.logrotate.etat" "$LOGS/.logrotate.conf"

exit $(( ECHECS > 0 ))
