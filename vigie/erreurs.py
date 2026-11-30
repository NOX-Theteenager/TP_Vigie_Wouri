"""Erreurs du module de collecte."""


class ErreurCollecte(Exception):
    """Base de toutes les erreurs de collecte."""


class HoteInconnu(ErreurCollecte):
    """L'adresse n'appartient à aucune des deux sources."""


class AdresseInterdite(ErreurCollecte):
    """Le robots.txt interdit cette adresse : elle n'a pas été demandée."""


class EchecDefinitif(ErreurCollecte):
    """Toujours en erreur après le nombre maximal d'essais."""


class AttenteTropLongue(ErreurCollecte):
    """Le serveur demande une attente trop longue : on abandonne sans insister."""
