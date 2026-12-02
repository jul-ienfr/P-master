"""Export public du paquet : contrat et backend Win32 (spec 021, Phase 1)."""

from __future__ import annotations

from src.bot.input.backends.win32 import Win32Backend
from src.bot.input.contract import (
    BACKEND_HID,
    BACKEND_INTERCEPTION,
    BACKEND_SENDINPUT,
    BACKEND_WIN32,
    IMPLEMENTED_BACKENDS,
    KNOWN_BACKENDS,
    BackendHealth,
    BackendUnavailableError,
    InputBackend,
    InputBackendError,
    InputBackendV2,
    normalize_backend_name,
    validate_backend_name,
)

__all__ = [
    "BACKEND_HID",
    "BACKEND_INTERCEPTION",
    "BACKEND_SENDINPUT",
    "BACKEND_WIN32",
    "IMPLEMENTED_BACKENDS",
    "KNOWN_BACKENDS",
    "BackendHealth",
    "BackendUnavailableError",
    "InputBackend",
    "InputBackendError",
    "InputBackendV2",
    "Win32Backend",
    "normalize_backend_name",
    "validate_backend_name",
]
