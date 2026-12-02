"""Export public du paquet : contrat, backends et fabrique (spec 021)."""

from __future__ import annotations

from src.bot.input.backends.recorder import RecorderBackend
from src.bot.input.backends.sendinput import SendInputBackend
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
from src.bot.input.factory import build_backend
from src.bot.input.servoing import (
    RelativeServo,
    ServoConfig,
    ServoResult,
    converged_within,
    make_scaled_screen,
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
    "RecorderBackend",
    "RelativeServo",
    "SendInputBackend",
    "ServoConfig",
    "ServoResult",
    "Win32Backend",
    "build_backend",
    "converged_within",
    "make_scaled_screen",
    "normalize_backend_name",
    "validate_backend_name",
]
