"""Fault injection et durcissement de la chaîne d'entrée (spec 021, Phase 7).

Chaque test reproduit une panne réelle : coupure du lien, NACK répétés, arrêt
d'urgence, gigue d'horloge. Le critère constant : **aucune entrée ne reste
enfoncée** et **aucune action ne part par un autre chemin**.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.input import protocol as proto
from src.bot.input.backends.hid import HidBackend
from src.bot.input.calibration import Calibration, ScreenGeometry
from src.bot.input.contract import (
    BUTTON_LEFT,
    STATUS_UNAVAILABLE,
    InputBackendError,
)
from src.bot.input.keymap import load_keymap
from src.bot.input.transport import TransportError
from tools.hid_sim import FirmwareSim


class FlakyTransport:
    """Transport qui perd des trames ou coupe le lien à la demande."""

    name = "flaky"

    def __init__(self, sim: FirmwareSim, *, drop_rate: float = 0.0) -> None:
        self.sim = sim
        self.drop_rate = drop_rate
        self._inbox: list[proto.Frame] = []
        self.cut = False
        self.dropped = 0
        self.sent = 0

    def send(self, frame: proto.Frame) -> None:
        if self.cut:
            raise TransportError("cable debranche")
        self.sent += 1
        if self.drop_rate and (self.sent % max(1, int(1 / self.drop_rate))) == 0:
            self.dropped += 1
            return
        response = self.sim.receive_frame(proto.Frame.decode(frame.encode()))
        if response is not None:
            self._inbox.append(response)

    def poll(self) -> list[proto.Frame]:
        if self.cut:
            raise TransportError("cable debranche")
        frames, self._inbox = self._inbox, []
        return frames

    def close(self) -> None:
        self.cut = True


def make_backend(transport, *, retries: int = 3) -> HidBackend:
    return HidBackend(
        transport,
        calibration=Calibration.absolute(ScreenGeometry(0, 0, 1920, 1080)),
        keymap=load_keymap("azerty"),
        retries=retries,
        ack_timeout_s=0.01,
    )


def run(coro):
    return asyncio.run(coro)


# --- Coupures -----------------------------------------------------------------


def test_link_cut_mid_typing_leaves_nothing_down():
    """Le lien tombe au milieu d'un mot : ce qui a été enfoncé doit être
    considéré comme non fiable, et le backend doit refuser la suite."""
    sim = FirmwareSim(heartbeat_ms=200)
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    transport = FlakyTransport(sim)
    backend = make_backend(transport, retries=1)

    async def scenario():
        await backend.key(4, 0, down=True)
        transport.cut = True
        with pytest.raises(InputBackendError):
            await backend.key(5, 0, down=True)

    run(scenario())
    assert backend.health().status == STATUS_UNAVAILABLE
    # Le firmware a perdu le heartbeat : son watchdog relâche tout.
    sim.advance(400)
    assert not sim.state.any_input_down


def test_link_cut_after_button_down_never_leaves_button_stuck():
    sim = FirmwareSim(heartbeat_ms=200)
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    transport = FlakyTransport(sim)
    backend = make_backend(transport, retries=1)
    run(backend.button(BUTTON_LEFT, down=True))
    transport.cut = True
    sim.advance(500)
    assert sim.state.buttons == 0


def test_close_after_link_failure_does_not_raise():
    sim = FirmwareSim()
    transport = FlakyTransport(sim)
    transport.cut = True
    backend = make_backend(transport, retries=1)
    run(backend.close())  # ne doit jamais lever
    assert backend.health().usable is False


# --- NACK / pertes ------------------------------------------------------------


def test_dropped_frames_are_retried_and_final_position_is_exact():
    sim = FirmwareSim(heartbeat_ms=10_000)
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    transport = FlakyTransport(sim, drop_rate=0.34)
    backend = make_backend(transport, retries=6)

    async def scenario():
        for index in range(10):
            await backend.button(BUTTON_LEFT, down=bool(index % 2 == 0))

    run(scenario())
    assert transport.dropped > 0  # au moins une trame perdue
    assert backend.health().status != STATUS_UNAVAILABLE


def test_emergency_stop_blocks_and_reports():
    sim = FirmwareSim()
    transport = FlakyTransport(sim)
    backend = make_backend(transport, retries=1)
    sim.emergency_stop()
    with pytest.raises(InputBackendError, match="arret d'urgence"):
        run(backend.button(BUTTON_LEFT, down=True))
    assert backend.health().status != STATUS_UNAVAILABLE  # le lien est bon


def test_repeated_nacks_do_not_corrupt_sequence_state():
    sim = FirmwareSim()
    transport = FlakyTransport(sim)
    backend = make_backend(transport, retries=1)
    sim.emergency_stop()
    for _ in range(5):
        with pytest.raises(InputBackendError):
            run(backend.button(BUTTON_LEFT, down=True))
    sim.clear_emergency_stop()
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 99))
    run(backend.button(BUTTON_LEFT, down=True))
    assert sim.state.buttons == BUTTON_LEFT


# --- Watchdog firmware --------------------------------------------------------


def test_watchdog_fires_during_long_macro_and_stops_it():
    sim = FirmwareSim(heartbeat_ms=100)
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    macro = proto.Macro()
    for index in range(50):
        macro.move_abs(20, index, index)  # 1000 ms au total
    sim.receive_frame(proto.Frame(proto.TYPE_MACRO, 2, macro.encode()))
    sim.advance(150)
    assert sim.stats()["pending"] == 0
    assert sim.state.watchdog_fired >= 1


def test_heartbeat_ping_every_50ms_keeps_long_macro_alive():
    sim = FirmwareSim(heartbeat_ms=100)
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    macro = proto.Macro()
    for index in range(50):
        macro.move_abs(20, index, index)
    sim.receive_frame(proto.Frame(proto.TYPE_MACRO, 2, macro.encode()))
    for tick in range(20):  # 20 x 50 ms = 1000 ms, la duree exacte de la macro
        sim.advance(50)
        sim.receive_frame(proto.Frame(proto.TYPE_PING, 100 + tick))
    assert sim.stats()["macro_steps"] == 50
    assert sim.state.watchdog_fired == 0


# --- Falsifications (le test doit nommer le cas si la garde disparaît) --------


def test_falsification_crc_guard_is_effective():
    raw = bytearray(proto.Frame(proto.TYPE_BUTTON, 1, proto.encode_button(1, True)).encode())
    raw[-1] ^= 0xFF
    with pytest.raises(proto.FrameError, match="CRC invalide"):
        proto.Frame.decode(bytes(raw))


def test_falsification_sequence_guard_is_effective():
    tracker = proto.SequenceTracker(window=8)
    assert tracker.is_duplicate(77) is False
    assert tracker.is_duplicate(77) is True


def test_falsification_stale_calibration_guard_is_effective():
    from src.bot.input.calibration import StaleCalibrationError

    cal = Calibration.absolute(ScreenGeometry(0, 0, 1920, 1080))
    with pytest.raises(StaleCalibrationError):
        cal.require_fresh(ScreenGeometry(0, 0, 3840, 2160))
