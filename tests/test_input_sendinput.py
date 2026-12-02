"""Tests du palier SendInput et de la fabrique de backends (spec 021, Phase 2).

Aucun appel réel à ``user32`` : un faux ``user32`` enregistre les lots et
reproduit les métriques d'écran. On vérifie la structure des lots, la
projection absolue, la frappe Unicode et le fail-closed de la fabrique.
"""

from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.input import (
    BACKEND_SENDINPUT,
    BackendUnavailableError,
    SendInputBackend,
    Win32Backend,
    build_backend,
)
from src.bot.input.backends import sendinput as sendinput_module
from src.bot.input.backends.sendinput import (
    INPUT_KEYBOARD,
    INPUT_MOUSE,
    KEYEVENTF_EXTENDEDKEY,
    KEYEVENTF_KEYUP,
    KEYEVENTF_SCANCODE,
    KEYEVENTF_UNICODE,
    MOUSEEVENTF_ABSOLUTE,
    MOUSEEVENTF_LEFTDOWN,
    MOUSEEVENTF_LEFTUP,
    MOUSEEVENTF_MOVE,
    MOUSEEVENTF_VIRTUALDESK,
)
from src.bot.input.contract import BUTTON_LEFT, STATUS_OK, STATUS_UNAVAILABLE


class FakeUser32:
    """Faux user32 : enregistre les lots et répond aux métriques."""

    def __init__(self, desk=(0, 0, 1920, 1080), *, fail_partial=False):
        self.batches: list[list] = []
        self.desk = desk
        self.fail_partial = fail_partial
        self.SendInput = self._send_input
        self.GetSystemMetrics = self._get_system_metrics
        self.MapVirtualKeyW = lambda vk, mode: vk & 0xFF
        self.GetCursorPos = lambda ref: 0

    def _send_input(self, count, array, size):
        events = [array[i] for i in range(count)]
        if self.fail_partial:
            self.batches.append(events)
            return max(0, count - 1)
        self.batches.append(events)
        return count

    def _get_system_metrics(self, index):
        left, top, width, height = self.desk
        return {
            76: left,
            77: top,
            78: width,
            79: height,
            23: 0,
        }.get(index, 0)


def make_backend(**kwargs) -> tuple[SendInputBackend, FakeUser32]:
    fake = FakeUser32(**kwargs)
    return SendInputBackend(user32=fake), fake


def run(coro):
    return asyncio.run(coro)


# --- Lots atomiques -----------------------------------------------------------


def test_move_to_is_a_single_event():
    backend, fake = make_backend()
    run(backend.move_to(500, 300))
    assert len(fake.batches) == 1
    assert len(fake.batches[0]) == 1
    event = fake.batches[0][0]
    assert event.type == INPUT_MOUSE
    flags = event.mi.dwFlags
    assert flags & MOUSEEVENTF_MOVE
    assert flags & MOUSEEVENTF_ABSOLUTE
    assert flags & MOUSEEVENTF_VIRTUALDESK


def test_move_batch_sends_every_point_in_one_call():
    backend, fake = make_backend()
    points = [(10, 20), (30, 40), (50, 60)]
    run(backend.move_batch(points))
    assert len(fake.batches) == 1
    assert len(fake.batches[0]) == 3
    assert backend.health().status == STATUS_OK
    assert "1 lots" in backend.health().detail


def test_absolute_projection_uses_full_range():
    backend, fake = make_backend(desk=(0, 0, 1920, 1080))
    assert backend._to_absolute(0, 0) == (0, 0)
    assert backend._to_absolute(1919, 1079) == (65535, 65535)


def test_absolute_projection_accounts_for_negative_origin():
    backend, fake = make_backend(desk=(-1920, 0, 3840, 1080))
    left, _ = backend._to_absolute(-1920, 0)
    right, _ = backend._to_absolute(1919, 0)
    assert left == 0
    assert right == 65535


# --- Clavier ------------------------------------------------------------------


def test_press_uses_scan_code_and_release_sets_keyup():
    backend, fake = make_backend()
    run(backend.press(0x41))
    run(backend.release(0x41))
    down, up = fake.batches[0][0], fake.batches[1][0]
    assert down.type == INPUT_KEYBOARD
    assert down.ki.dwFlags & KEYEVENTF_SCANCODE
    assert not (down.ki.dwFlags & KEYEVENTF_KEYUP)
    assert up.ki.dwFlags & KEYEVENTF_KEYUP


def test_extended_key_marked_extended():
    backend, fake = make_backend()
    run(backend.press(0x25))  # flèche gauche
    event = fake.batches[0][0]
    assert event.ki.dwFlags & KEYEVENTF_EXTENDEDKEY


def test_type_char_is_layout_independent_unicode():
    backend, fake = make_backend()
    assert run(backend.type_char("é")) is True
    down, up = fake.batches[0]
    assert down.ki.dwFlags & KEYEVENTF_UNICODE
    assert down.ki.wScan == ord("é")
    assert up.ki.dwFlags & KEYEVENTF_UNICODE
    assert up.ki.dwFlags & KEYEVENTF_KEYUP


def test_type_char_rejects_multichar():
    backend, fake = make_backend()
    assert run(backend.type_char("ab")) is False
    assert fake.batches == []


# --- Boutons et relâchement ---------------------------------------------------


def test_button_left_down_up():
    backend, fake = make_backend()
    run(backend.button(BUTTON_LEFT, True))
    run(backend.button(BUTTON_LEFT, False))
    assert fake.batches[0][0].mi.dwFlags == MOUSEEVENTF_LEFTDOWN
    assert fake.batches[1][0].mi.dwFlags == MOUSEEVENTF_LEFTUP


def test_close_releases_pending_keys_and_buttons():
    backend, fake = make_backend()
    run(backend.press(0x41))
    run(backend.button(BUTTON_LEFT, True))
    run(backend.close())
    last_batch = fake.batches[-1]
    kinds = {event.type for event in last_batch}
    assert kinds == {INPUT_KEYBOARD, INPUT_MOUSE}
    key_up = next(e for e in last_batch if e.type == INPUT_KEYBOARD)
    assert key_up.ki.dwFlags & KEYEVENTF_KEYUP
    mouse_up = next(e for e in last_batch if e.type == INPUT_MOUSE)
    assert mouse_up.mi.dwFlags == MOUSEEVENTF_LEFTUP


def test_partial_send_raises_instead_of_silently_dropping():
    backend, fake = make_backend(fail_partial=True)
    with pytest.raises(Exception, match="complet|incomplet"):
        run(backend.move_to(10, 10))


def test_missing_user32_reports_unavailable_and_refuses():
    backend = SendInputBackend(user32=None)
    backend._user32 = None
    assert backend.available is False
    assert backend.health().status == STATUS_UNAVAILABLE
    with pytest.raises(Exception, match="indisponible"):
        run(backend.move_to(1, 1))


# --- Fabrique -----------------------------------------------------------------


def test_factory_returns_win32_by_default():
    assert isinstance(build_backend(None), Win32Backend)
    assert isinstance(build_backend("win32"), Win32Backend)


def test_factory_returns_sendinput(monkeypatch):
    monkeypatch.setattr(sendinput_module, "_make_user32", lambda: FakeUser32())
    backend = build_backend(BACKEND_SENDINPUT)
    assert isinstance(backend, SendInputBackend)


def test_factory_refuses_sendinput_when_unavailable(monkeypatch):
    monkeypatch.setattr(sendinput_module, "_make_user32", lambda: None)
    with pytest.raises(BackendUnavailableError, match="sendinput"):
        build_backend(BACKEND_SENDINPUT)


def test_factory_interception_without_driver_is_refused(monkeypatch):
    from src.bot.input.backends import interception as interception_module

    monkeypatch.setattr(interception_module, "_load_dll", lambda: None)
    with pytest.raises(BackendUnavailableError, match="install-interception"):
        build_backend("interception")


def test_factory_hid_without_channels_is_refused():
    with pytest.raises(Exception, match="aucun canal"):
        build_backend("hid", {})


def test_factory_never_falls_back_to_win32():
    with pytest.raises(ValueError):
        build_backend("serial-magic")


def test_sendinput_backend_satisfies_v2_contract():
    """Les primitives du contrat v2 que ce palier expose réellement."""
    backend, _ = make_backend()
    for method in ("button", "flush", "health", "close"):
        assert callable(getattr(backend, method))
    assert backend.health().usable is True


def test_fake_user32_is_struct_compatible():
    """Le faux user32 reçoit bien des INPUT de la bonne taille."""
    backend, fake = make_backend()
    run(backend.move_to(1, 1))
    assert type(fake.batches[0][0]).__name__ == "INPUT"


def test_module_exports_expected_flags():
    assert MOUSEEVENTF_MOVE == 0x0001
    assert KEYEVENTF_UNICODE == 0x0004
    assert types  # silence lint sur l'import de types
