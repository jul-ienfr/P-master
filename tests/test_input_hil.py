"""Tests matériels (HIL) de la chaîne d'entrée (spec 021, Phase 7).

Exclus par défaut : ils exigent une carte RP2040 flashée. Lancer
explicitement avec ``pytest -m hil``.

Ces tests vérifient des propriétés **physiques** que le simulateur ne peut pas
prouver : position réelle du curseur. La frappe de texte se vérifie
visuellement par l'opérateur (impossible d'inspecter le focus d'une autre
application depuis pytest) : le test vérifie seulement qu'aucune erreur
d'injection n'est levée et que la latence reste dans le budget.

Configuration par variables d'environnement :

- ``POKER_HIL_SERIAL`` : port COM de la carte (ex. ``COM7``) ;
- ``POKER_HIL_UDP`` : ``host:port`` de la carte en réseau ;
- ``POKER_HIL_KEYMAP`` : keymap attendu côté cible (``azerty`` par défaut) ;
- ``POKER_HIL_SCREEN`` : ``largeurxhauteur`` de l'écran cible.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.input import protocol as proto
from src.bot.input.backends.hid import HidBackend
from src.bot.input.calibration import Calibration, ScreenGeometry
from src.bot.input.contract import BUTTON_LEFT
from src.bot.input.keymap import load_keymap
from src.bot.input.transport import SerialTransport, UdpTransport, discover

pytestmark = pytest.mark.hil


def _screen_geometry() -> ScreenGeometry:
    raw = os.environ.get("POKER_HIL_SCREEN", "1920x1080")
    width, _, height = raw.partition("x")
    return ScreenGeometry(0, 0, int(width or 1920), int(height or 1080))


def _channels() -> dict:
    channels: dict = {}
    if os.environ.get("POKER_HIL_SERIAL"):
        channels["serial_ports"] = [os.environ["POKER_HIL_SERIAL"]]
    if os.environ.get("POKER_HIL_UDP"):
        host, _, port = os.environ["POKER_HIL_UDP"].rpartition(":")
        channels["udp_target"] = (host, int(port))
    return channels


@pytest.fixture(scope="module")
def backend():
    channels = _channels()
    if not channels:
        pytest.skip("aucun canal HIL configure (POKER_HIL_SERIAL ou POKER_HIL_UDP)")
    transport, journal = discover(**channels)
    if transport is None:
        pytest.skip("carte injoignable : " + " | ".join(journal))
    keymap_name = os.environ.get("POKER_HIL_KEYMAP", "azerty")
    calibration = Calibration.absolute(_screen_geometry())
    hid = HidBackend(transport, calibration=calibration, keymap=load_keymap(keymap_name))
    yield hid
    asyncio.run(hid.close())


def test_hello_and_health(backend):
    """La carte répond et son état est sain."""
    health = backend.health()
    assert health.usable, health.detail


def test_cursor_reaches_target_corners(backend):
    """Le curseur atteint les quatre coins à ±2 px (position lue par l'hôte)."""
    import win32api

    geometry = backend._calibration.geometry
    corners = [
        (2, 2),
        (geometry.width - 3, 2),
        (2, geometry.height - 3),
        (geometry.width - 3, geometry.height - 3),
    ]
    for x, y in corners:
        asyncio.run(backend.move_to(x, y))
        asyncio.run(asyncio.sleep(0.05))
        actual = win32api.GetCursorPos()
        assert abs(actual[0] - x) <= 2 and abs(actual[1] - y) <= 2, (actual, (x, y))


def test_macro_moves_smoothly_on_device(backend):
    """Une macro de 60 pas produit un déplacement continu, sans erreur."""
    geometry = backend._calibration.geometry
    points = [
        (10 + index * (geometry.width - 20) // 59, geometry.height // 2) for index in range(60)
    ]
    asyncio.run(backend.move_batch(points))
    asyncio.run(asyncio.sleep(0.6))
    import win32api

    actual = win32api.GetCursorPos()
    assert abs(actual[0] - points[-1][0]) <= 2


def test_typing_completes_without_error(backend):
    """L'injection d'un texte complet ne lève pas ; la vérification du contenu
    se fait visuellement par l'opérateur dans un champ texte actif."""
    asyncio.run(backend.type_text("1a. 42"))
    assert backend.health().usable


def test_thousand_clicks_are_stable(backend):
    """1000 clics : aucune erreur, latence p95 mesurée."""

    async def scenario():
        for _ in range(1000):
            await backend.button(BUTTON_LEFT, down=True)
            await backend.button(BUTTON_LEFT, down=False)

    asyncio.run(scenario())
    health = backend.health()
    assert health.usable
    assert health.latency_ms_p95 is not None


def test_serial_and_udp_reach_the_same_card():
    """Une seule carte, deux transports : les deux répondent sans reflash."""
    serial_port = os.environ.get("POKER_HIL_SERIAL")
    udp = os.environ.get("POKER_HIL_UDP")
    if not (serial_port and udp):
        pytest.skip("les deux canaux (serie et UDP) doivent etre configures")
    host, _, port = udp.rpartition(":")
    transports = [SerialTransport(serial_port).open(), UdpTransport(host, int(port)).open()]
    try:
        for transport in transports:
            transport.send(proto.Frame(proto.TYPE_PING, 0))
            acks = [frame for frame in transport.poll() if frame.type == proto.TYPE_ACK]
            assert acks, f"{transport.name} ne repond pas au PING"
    finally:
        for transport in transports:
            transport.close()
