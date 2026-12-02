"""Contrat d'injection d'entrées et paliers disponibles (spec 021).

Paliers, du plus haut au plus bas :

- ``win32`` : ``SetCursorPos`` / ``mouse_event`` / ``keybd_event`` — palier 1,
  comportement historique, inchangé ;
- ``sendinput`` : ``SendInput`` en lot atomique avec scan codes — palier 2,
  implémenté (sans matériel) ;
- ``interception`` : pilote filtre noyau (``kbdclass``/``mouclass``) —
  palier 3, transitoire, **implémenté** (aucun filtrage, donc aucun risque de
  bloquer les entrées physiques) ;
- ``hid`` : périphérique USB réel (RP2040 + TinyUSB) — palier 4, **implémenté**
  (transport + protocole + calibration) ; voir ``docs/hid_bridge.md``.

Le contrat v1 (``move_to``, ``press``, ``release``, ``type_char``) reste le
minimum commun : les paliers suivants l'étendent via ``InputBackendV2`` sans
retirer aucune primitive, afin de ne casser aucun call-site ni test existant.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

logger = logging.getLogger(__name__)

BACKEND_WIN32 = "win32"
BACKEND_SENDINPUT = "sendinput"
BACKEND_INTERCEPTION = "interception"
BACKEND_HID = "hid"

#: Paliers connus, dans l'ordre de l'échelle (spec 021).
KNOWN_BACKENDS = (BACKEND_WIN32, BACKEND_SENDINPUT, BACKEND_INTERCEPTION, BACKEND_HID)

#: Paliers dont l'implémentation existe. Les autres sont refusés au boot.
IMPLEMENTED_BACKENDS = (
    BACKEND_WIN32,
    BACKEND_SENDINPUT,
    BACKEND_INTERCEPTION,
    BACKEND_HID,
)

STATUS_OK = "ok"
STATUS_DEGRADED = "degraded"
STATUS_UNAVAILABLE = "unavailable"

# Masques de boutons (identiques à l'usage HID : bit 0 gauche, bit 1 droit).
BUTTON_LEFT = 0x01
BUTTON_RIGHT = 0x02
BUTTON_MIDDLE = 0x04

MOD_NONE = 0x00
MOD_LEFT_SHIFT = 0x01
MOD_LEFT_CTRL = 0x02
MOD_LEFT_ALT = 0x04
MOD_LEFT_GUI = 0x08


class InputBackendError(RuntimeError):
    """Erreur d'injection : le palier a été refusé ou a échoué."""


class BackendUnavailableError(InputBackendError):
    """Le palier demandé n'est pas disponible sur cette machine.

    Fail-closed : l'appelant doit bloquer l'action, jamais retomber sur un
    autre palier (spec 021, FR-001).
    """


@dataclass(frozen=True)
class BackendHealth:
    """État d'un backend d'injection, publié aux métriques (FR-008)."""

    status: str = STATUS_OK
    detail: str = ""
    latency_ms_p50: float | None = None
    latency_ms_p95: float | None = None
    latency_ms_p99: float | None = None

    @property
    def usable(self) -> bool:
        return self.status != STATUS_UNAVAILABLE


@runtime_checkable
class InputBackend(Protocol):
    """Contrat v1 : le minimum que tout palier doit fournir.

    ``Win32Backend`` l'implémente aujourd'hui ; un backend HID matériel
    l'implémentera sans changer les call-sites.
    """

    async def move_to(self, x: int, y: int) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    async def press(self, vk: int) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    async def release(self, vk: int) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    async def type_char(self, ch: str) -> bool:  # pragma: no cover - interface
        raise NotImplementedError


@runtime_checkable
class InputBackendV2(InputBackend, Protocol):
    """Contrat cible des paliers 2 à 4 (spec 021).

    Non requis par les call-sites actuels : ``ActionController`` ne dépend que
    du contrat v1. Ces primitives existent pour que les backends matériels
    puissent exposer la macro horodatée, les boutons, les usages HID et la
    santé du lien sans changer d'interface.
    """

    async def move_abs(self, screen_x: int, screen_y: int) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    async def move_rel(self, dx: int, dy: int) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    async def button(self, mask: int, down: bool) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    async def key(self, usage: int, modifiers: int, down: bool) -> None:  # pragma: no cover
        raise NotImplementedError

    async def flush(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def health(self) -> BackendHealth:  # pragma: no cover - interface
        raise NotImplementedError

    async def close(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError


def normalize_backend_name(raw: object) -> str:
    """Normalise un nom de palier ; chaîne vide si absent."""
    if raw is None:
        return ""
    return str(raw).strip().lower()


def validate_backend_name(raw: object) -> str:
    """Valide un nom de palier et renvoie sa forme normalisée (fail-closed).

    Lève ``ValueError`` si le palier est inconnu **ou** connu mais non encore
    implémenté : jamais de repli silencieux sur un autre palier.
    """
    name = normalize_backend_name(raw) or BACKEND_WIN32
    if name not in KNOWN_BACKENDS:
        attendus = ", ".join(f"'{n}'" for n in KNOWN_BACKENDS)
        raise ValueError(
            f"bot.humanization.input_backend inconnu : '{name}' (attendu : {attendus})"
        )
    if name not in IMPLEMENTED_BACKENDS:
        raise ValueError(
            f"bot.humanization.input_backend='{name}' n'est pas encore implémenté : "
            "voir docs/hid_bridge.md pour le pont HID matériel (Arduino Pro Micro / KMBox) "
            "et specs/021-input-injection-bas-niveau pour l'échelle des paliers."
        )
    return name
