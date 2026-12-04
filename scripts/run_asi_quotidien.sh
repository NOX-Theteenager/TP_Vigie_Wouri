#!/usr/bin/env bash
set -euo pipefail

PROJET_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJET_DIR"

mkdir -p logs sauvegardes
LOG_FILE="logs/asi.log"
ALERTE_LOG="logs/alertes.log"

alerter() {
    local message="$1"
    local ts
    ts="$(date -Iseconds)"
    echo "[$ts] ALERTE ASI : $message" \vert{} tee -a "$ALERTE_LOG" >&2
    if [[ -n "${ALERTE_WEBHOOK_URL:-}" ]]; then
        curl -fsS -X POST -H "Content-Type: application/json" \
            -d "{\"text\":\"[Vigie Wouri ASI] $message\"}" \
            "$ALERTE_WEBHOOK_URL" >/dev/null 2>&1 || true
    fi
}

trap 'alerter "Échec de la tâche ASI (ligne $LINENO) à $(date -Iseconds)"' ERR

{
    echo "=== Démarrage ASI : $(date -Iseconds) ==="
    if [[ -x ".venv/bin/python" ]]; then
        .venv/bin/python -m vigie.asi --sauvegarder
    else
        python3 -m vigie.asi --sauvegarder
    fi
    echo "=== Fin OK ASI : $(date -Iseconds) ==="
} >> "$LOG_FILE" 2>&1
