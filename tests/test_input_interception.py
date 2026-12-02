"""Tests du palier Interception (spec 021, Phase 6).

Faux ``interception.dll`` : on vérifie surtout la **propriété de sûreté** — le
backend ne pose jamais de filtre (donc ne consomme jamais les entrées
physiques), et refuse explicitement sans pilote.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.input import BACKEND_INTERCEPTION, build_backend
from src.bot.input.backends import interception as module
from src.bot.input.backends.interception import (
    INTERCEPTION_KEYBOARD,
    INTERCEPTION_MOUSE,
    KEY_E0,
    KEY_UP,
    MOUSE_LEFT_DOWN,
    MOUSE_LEFT_UP,
    MOUSE_MOVE_ABSOLUTE,
    InterceptionBackend,
)
from src.bot.input.contract import (
    BUTTON_LEFT,
    STATUS_OK,
    STATUS_UNAVAILABLE,
    BackendUnavailableError,
    InputBackendError,
)


class FakeInterceptionDll:
    """Faux pilote : enregistre les envois et détecte tout appel à un filtre."""

    def __init__(self, *, context=0x1234) -> None:
        self.sent = []
        self.filters_set = 0
        self.contexts_destroyed = 0
        self._context = context
        self.interception_create_context = self._create
        self.interception_destroy_context = self._destroy
        self.interception_send = self._send
        # Toute utilisation de ces noms doit faire échouer le test : poser un
        # filtre retire les événements physiques du flux.
        self.interception_set_filter = self._forbidden
        self.interception_receive = self._forbidden

    def _create(self):
        return self._context

    def _destroy(self, context):
        self.contexts_destroyed += 1
        return None

    def _send(self, context, device, array, count):
        events = []
        for index in range(count):
            stroke = array[index]
            if device == INTERCEPTION_KEYBOARD:
                events.append(("key", stroke.key.code, stroke.key.state))
            else:
                events.append(
                    (
                        "mouse",
                        stroke.mouse.state,
                        stroke.mouse.flags,
                        stroke.mouse.x,
                        stroke.mouse.y,
                    )
                )
        self.sent.append((device, events))
        return count

    def _forbidden(self, *args, **kwargs):
        self.filters_set += 1
        raise AssertionError(
            "interception_set_filter interdit : consommerait les entrees physiques"
        )

    # --- Helpers de lecture ----------------------------------------------
    def keys(self):
        return [
            event
            for device, events in self.sent
            if device == INTERCEPTION_KEYBOARD
            for event in events
        ]

    def mice(self):
        return [
            event
            for device, events in self.sent
            if device == INTERCEPTION_MOUSE
            for event in events
        ]


def run(coro):
    return asyncio.run(coro)


def make_backend() -> tuple[InterceptionBackend, FakeInterceptionDll]:
    dll = FakeInterceptionDll()
    return InterceptionBackend(dll=dll), dll


# --- Sûreté -------------------------------------------------------------------


def test_never_sets_a_filter():
    backend, dll = make_backend()
    run(backend.move_to(100, 200))
    run(backend.press(0x41))
    run(backend.button(BUTTON_LEFT, True))
    assert dll.filters_set == 0


def test_missing_dll_is_unavailable_and_refused():
    backend = InterceptionBackend(dll=None)
    assert backend.available is False
    assert backend.health().status == STATUS_UNAVAILABLE
    with pytest.raises(InputBackendError, match="interception.dll introuvable"):
        run(backend.move_to(1, 1))


def test_null_context_is_refused():
    backend = InterceptionBackend(dll=FakeInterceptionDll(context=0))
    assert backend.available is False
    with pytest.raises(InputBackendError, match="contexte"):
        run(backend.press(0x41))


def test_factory_refuses_when_driver_absent(monkeypatch):
    monkeypatch.setattr(module, "_load_dll", lambda: None)
    with pytest.raises(BackendUnavailableError, match="install-interception"):
        build_backend(BACKEND_INTERCEPTION)


def test_factory_returns_backend_when_driver_present(monkeypatch):
    monkeypatch.setattr(module, "_load_dll", lambda: FakeInterceptionDll())
    backend = build_backend(BACKEND_INTERCEPTION)
    assert isinstance(backend, InterceptionBackend)


# --- Trames -------------------------------------------------------------------


def test_move_sends_absolute_virtual_desktop():
    backend, dll = make_backend()
    run(backend.move_to(500, 400))
    event = dll.mice()[0]
    assert event[1] == 0  # pas de bouton
    assert event[2] & MOUSE_MOVE_ABSOLUTE


def test_press_and_release_carry_scan_code_and_key_up():
    backend, dll = make_backend()
    run(backend.press(0x41))
    run(backend.release(0x41))
    down, up = dll.keys()
    assert down[1] != 0  # code de scan
    assert down[2] & KEY_UP == 0
    assert up[2] & KEY_UP


def test_extended_key_is_marked_e0():
    backend, dll = make_backend()
    run(backend.press(0x25))  # fleche gauche
    assert dll.keys()[0][2] & KEY_E0


def test_button_states():
    backend, dll = make_backend()
    run(backend.button(BUTTON_LEFT, True))
    run(backend.button(BUTTON_LEFT, False))
    assert dll.mice()[0][1] == MOUSE_LEFT_DOWN
    assert dll.mice()[1][1] == MOUSE_LEFT_UP


def test_close_releases_and_destroys_context():
    backend, dll = make_backend()
    run(backend.press(0x41))
    run(backend.button(BUTTON_LEFT, True))
    run(backend.close())
    keys = dll.keys()
    assert keys[-1][2] & KEY_UP  # touche relâchée
    assert dll.mice()[-1][1] == MOUSE_LEFT_UP
    assert dll.contexts_destroyed == 1


def test_partial_send_raises():
    dll = FakeInterceptionDll()
    dll.interception_send = lambda context, device, array, count: 0
    backend = InterceptionBackend(dll=dll)
    with pytest.raises(InputBackendError, match="incomplet"):
        run(backend.move_to(1, 1))


def test_health_ok_after_open():
    backend, _ = make_backend()
    run(backend.press(0x41))
    assert backend.health().status == STATUS_OK


def test_type_char_without_pywin32_returns_false(monkeypatch):
    backend, _ = make_backend()
    monkeypatch.setitem(sys.modules, "win32api", None)
    assert run(backend.type_char("a")) is False


def test_unknown_button_rejected():
    backend, _ = make_backend()
    with pytest.raises(InputBackendError, match="bouton inconnu"):
        run(backend.button(0x99, True))


def test_no_physical_event_is_ever_absorbed():
    """Test de propriété : pour chaque envoi, un seul aller vers interception_send,
    et zéro réception. Aucun événement du périphérique n'est lu ni retiré."""
    backend, dll = make_backend()
    run(backend.move_to(10, 10))
    run(backend.press(0x41))
    run(backend.release(0x41))
    assert len(dll.sent) == 3
    assert dll.filters_set == 0
    assert not hasattr(dll, "received")  # aucune réception dans le faux pilote
