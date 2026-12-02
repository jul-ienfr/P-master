"""Fabrique de backends : un palier, une décision, aucun repli (spec 021).

``build_backend`` est le **seul** point de construction utilisé par le runtime.
Il applique la règle fail-closed : un palier inconnu, non implémenté ou non
disponible sur la machine lève une erreur explicite, jamais un repli silencieux
vers Win32.
"""

from __future__ import annotations

import logging

from src.bot.input.backends.sendinput import SendInputBackend
from src.bot.input.backends.win32 import Win32Backend
from src.bot.input.contract import (
    BACKEND_SENDINPUT,
    BACKEND_WIN32,
    BackendUnavailableError,
    InputBackend,
    validate_backend_name,
)

logger = logging.getLogger(__name__)


def build_backend(name: object = None) -> InputBackend:
    """Construit le backend du palier demandé (``input_backend`` de la config)."""
    backend_name = validate_backend_name(name)
    if backend_name == BACKEND_WIN32:
        return Win32Backend()
    if backend_name == BACKEND_SENDINPUT:
        backend = SendInputBackend()
        if not backend.available:
            raise BackendUnavailableError(
                "input_backend='sendinput' : user32.SendInput est indisponible "
                "sur cette machine (Windows requis)."
            )
        return backend
    # ``validate_backend_name`` a déjà refusé tous les autres paliers.
    raise BackendUnavailableError(f"aucune fabrique pour le palier '{backend_name}'")
