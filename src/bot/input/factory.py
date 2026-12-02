"""Fabrique de backends : un palier, une décision, aucun repli (spec 021).

``build_backend`` est le **seul** point de construction utilisé par le runtime.
Il applique la règle fail-closed : un palier inconnu, non implémenté ou non
disponible sur la machine lève une erreur explicite, jamais un repli silencieux
vers Win32.

Le palier ``hid`` exige une configuration matérielle (canaux de découverte,
calibration, keymap). Sans elle, le backend est construit **non ouvert** :
``HidBackend`` lève à la première action et la porte bloque. C'est volontaire —
on ne devine jamais l'adresse d'une carte.
"""

from __future__ import annotations

import logging
from pathlib import Path

from src.bot.input.backends.hid import HidBackend
from src.bot.input.backends.interception import InterceptionBackend
from src.bot.input.backends.sendinput import SendInputBackend
from src.bot.input.backends.win32 import Win32Backend
from src.bot.input.calibration import Calibration, ScreenGeometry
from src.bot.input.contract import (
    BACKEND_HID,
    BACKEND_INTERCEPTION,
    BACKEND_SENDINPUT,
    BACKEND_WIN32,
    BackendUnavailableError,
    InputBackend,
    validate_backend_name,
)
from src.bot.input.keymap import KEYMAP_DIR, KeymapError, load_keymap
from src.bot.input.transport import discover

logger = logging.getLogger(__name__)

#: Nom de transport demandé par la config → clé de canal correspondante.
_TRANSPORT_CHANNELS = {
    "serial": "serial_ports",
    "hidraw": "hid_ids",
    "udp": "udp_target",
}


def build_backend(name: object = None, settings: dict | None = None) -> InputBackend:
    """Construit le backend du palier demandé (``input_backend`` de la config).

    ``settings`` est la table ``bot.input`` : transport, canaux, keymap,
    fichier de calibration. Ignorée pour les paliers 1 et 2.
    """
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
    if backend_name == BACKEND_INTERCEPTION:
        backend = InterceptionBackend()
        if not backend.available:
            raise BackendUnavailableError(
                "input_backend='interception' : pilote ou interception.dll introuvable. "
                "Installer le pilote (install-interception.exe /install), redemarrer, "
                "et placer interception.dll a cote de l'executable."
            )
        return backend
    if backend_name == BACKEND_HID:
        return _build_hid(settings or {})
    # ``validate_backend_name`` a déjà refusé tous les autres paliers.
    raise BackendUnavailableError(f"aucune fabrique pour le palier '{backend_name}'")


def _build_hid(settings: dict) -> HidBackend:
    transport = settings.get("transport") or "auto"
    channels = _parse_channels(settings)
    if not channels:
        raise BackendUnavailableError(
            "input_backend='hid' : aucun canal configure "
            "(bot.input.serial_ports / hid_ids / udp_target). "
            "Aucune decouverte implicite n'est tentee."
        )
    if transport != "auto" and transport not in _TRANSPORT_CHANNELS:
        raise BackendUnavailableError(
            f"input_backend='hid' : transport inconnu '{transport}' "
            f"(attendu : 'auto', {', '.join(sorted(_TRANSPORT_CHANNELS))})"
        )
    if transport != "auto":
        channels = {
            key: value for key, value in channels.items() if key == _TRANSPORT_CHANNELS[transport]
        }
    transport_obj, journal = discover(**_channels_to_kwargs(channels))
    if transport_obj is None:
        raise BackendUnavailableError(
            "input_backend='hid' : aucune carte RP2040 ne repond sur les canaux configures. "
            + " | ".join(journal)
        )
    logger.info("INPUT_HID | carte joignable : %s", " | ".join(journal))

    calibration = _load_calibration(settings)
    keymap = None
    keymap_name = str(settings.get("keymap") or "").strip()
    if keymap_name:
        try:
            keymap = load_keymap(
                KEYMAP_DIR / f"{keymap_name}.json"
                if not keymap_name.endswith(".json")
                else keymap_name
            )
        except KeymapError as error:
            raise BackendUnavailableError(f"keymap HID illisible : {error}") from error
    return HidBackend(transport_obj, calibration=calibration, keymap=keymap)


def _parse_channels(settings: dict) -> dict:
    channels: dict = {}
    serial_ports = settings.get("serial_ports")
    if serial_ports:
        channels["serial_ports"] = [str(port) for port in serial_ports]
    hid_ids = settings.get("hid_ids") or settings.get("usb_ids")
    if hid_ids:
        parsed = []
        for entry in hid_ids:
            if isinstance(entry, str) and ":" in entry:
                vid, pid = entry.split(":", 1)
                parsed.append((int(vid, 16), int(pid, 16)))
            elif isinstance(entry, (list, tuple)) and len(entry) == 2:
                parsed.append((int(entry[0]), int(entry[1])))
        channels["hid_ids"] = parsed
    udp_target = settings.get("udp_target")
    if udp_target:
        if isinstance(udp_target, str) and ":" in udp_target:
            host, port = udp_target.rsplit(":", 1)
            channels["udp_target"] = (host, int(port))
        elif isinstance(udp_target, (list, tuple)) and len(udp_target) == 2:
            channels["udp_target"] = (str(udp_target[0]), int(udp_target[1]))
    return channels


def _channels_to_kwargs(channels: dict) -> dict:
    return {
        "serial_ports": channels.get("serial_ports"),
        "hid_ids": channels.get("hid_ids"),
        "udp_target": channels.get("udp_target"),
    }


def _load_calibration(settings: dict) -> Calibration | None:
    path = settings.get("calibration_path")
    if path:
        calibration = Calibration.load(Path(path))
        if calibration is not None:
            return calibration
    # Repli déterministe : résolution principale, projection absolue. Suffisant
    # en mono-écran ; une géométrie différente doit passer par une calibration
    # enregistrée, sinon ``require_fresh`` refusera les actions.
    geometry = settings.get("screen_geometry")
    if isinstance(geometry, dict):
        return Calibration.absolute(ScreenGeometry(**geometry))
    return None
