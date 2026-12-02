"""Tests du contrat d'injection d'entrées (spec 021, Phase 1).

Vérifient que le contrat, la validation de palier et le backend enregistreur
se comportent comme la spec l'exige, sans toucher au bureau.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.input import (
    BACKEND_HID,
    BACKEND_INTERCEPTION,
    BACKEND_SENDINPUT,
    BACKEND_WIN32,
    IMPLEMENTED_BACKENDS,
    KNOWN_BACKENDS,
    BackendHealth,
    InputBackend,
    InputBackendV2,
    Win32Backend,
    build_backend,
    normalize_backend_name,
    validate_backend_name,
)
from src.bot.input.backends.recorder import RecordedCall, RecorderBackend
from src.bot.input.contract import (
    BUTTON_LEFT,
    STATUS_OK,
    STATUS_UNAVAILABLE,
    BackendUnavailableError,
)

# --- Validation des paliers ---------------------------------------------------


def test_default_backend_is_win32():
    assert validate_backend_name(None) == BACKEND_WIN32
    assert validate_backend_name("") == BACKEND_WIN32


def test_backend_names_are_case_and_space_insensitive():
    assert normalize_backend_name("  HID ") == BACKEND_HID
    assert validate_backend_name(" WIN32 ") == BACKEND_WIN32


@pytest.mark.parametrize("name", [BACKEND_INTERCEPTION])
def test_unimplemented_backends_are_refused_without_fallback(name):
    with pytest.raises(ValueError) as excinfo:
        validate_backend_name(name)
    message = str(excinfo.value)
    assert name in message
    assert "docs/hid_bridge.md" in message


def test_unknown_backend_lists_known_paliers():
    with pytest.raises(ValueError) as excinfo:
        validate_backend_name("serial-magic")
    message = str(excinfo.value)
    assert "serial-magic" in message
    for known in KNOWN_BACKENDS:
        assert known in message


def test_implemented_paliers_are_win32_sendinput_and_hid():
    assert IMPLEMENTED_BACKENDS == (BACKEND_WIN32, BACKEND_SENDINPUT, BACKEND_HID)


def test_hid_accepted_by_validation_but_needs_channels_at_build():
    """Le palier 'hid' est accepté par la validation, mais la fabrique refuse
    sans canal configuré : jamais de découverte implicite."""
    assert validate_backend_name(BACKEND_HID) == BACKEND_HID
    with pytest.raises(Exception, match="aucun canal"):
        build_backend(BACKEND_HID, {})


# --- Contrats -----------------------------------------------------------------


def test_win32_backend_satisfies_v1_contract():
    backend = Win32Backend()
    assert isinstance(backend, InputBackend)


def test_v2_contract_extends_v1():
    for method in ("move_to", "press", "release", "type_char"):
        assert hasattr(InputBackendV2, method)
    for method in ("move_abs", "move_rel", "button", "key", "flush", "health", "close"):
        assert hasattr(InputBackendV2, method)


def test_health_usability():
    assert BackendHealth(status=STATUS_OK).usable is True
    assert BackendHealth(status=STATUS_UNAVAILABLE).usable is False


def test_backend_unavailable_is_an_input_backend_error():
    assert issubclass(BackendUnavailableError, RuntimeError)


# --- RecorderBackend ----------------------------------------------------------


def test_recorder_records_v1_primitives_in_order():
    recorder = RecorderBackend()

    async def scenario():
        await recorder.move_to(10, 20)
        await recorder.press(0x0D)
        await recorder.release(0x0D)
        await recorder.type_char("A")

    asyncio.run(scenario())
    assert recorder.names() == ["move_to", "press", "release", "type_char"]
    assert recorder.calls[0].args == [10, 20]


def test_recorder_tracks_cursor_and_buttons():
    recorder = RecorderBackend()

    async def scenario():
        await recorder.move_to(640, 480)
        assert await recorder.get_cursor_pos() == (640, 480)
        await recorder.mouse_down_abs(100, 200)
        await recorder.mouse_up_abs(100, 200)

    asyncio.run(scenario())
    assert recorder.names() == ["move_to", "mouse_down_abs", "mouse_up_abs"]


def test_recorder_roundtrip_through_json(tmp_path):
    recorder = RecorderBackend()

    async def scenario():
        await recorder.move_to(5, 6)
        await recorder.type_char("7")

    asyncio.run(scenario())
    path = recorder.save(tmp_path / "calls.json")
    reloaded = RecorderBackend.load(path)
    assert reloaded.names() == recorder.names()
    assert reloaded.calls == recorder.calls


def test_recorder_replays_onto_another_backend():
    source = RecorderBackend()
    target = RecorderBackend()

    async def scenario():
        await source.move_to(1, 2)
        await source.press(0x41)
        await source.replay(target)

    asyncio.run(scenario())
    assert target.names() == ["move_to", "press"]
    assert target.calls[0].args == [1, 2]


def test_recorder_replay_rejects_missing_method():
    source = RecorderBackend()
    source.calls.append(RecordedCall("impossible", []))

    class Empty:
        pass

    with pytest.raises(AttributeError, match="impossible"):
        asyncio.run(source.replay(Empty()))


def test_recorder_health_is_ok():
    assert RecorderBackend().health().status == STATUS_OK


def test_button_mask_left():
    assert BUTTON_LEFT == 0x01
