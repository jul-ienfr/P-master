"""Tests du transport, de la calibration et du backend HID (spec 021 P4/P5).

Aucun matériel : un transport en mémoire fait tourner le simulateur de firmware
en boucle, ce qui exerce le vrai aller-retour trames → ACK.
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
from src.bot.input.calibration import (
    HID_MAX,
    Calibration,
    ScreenGeometry,
    StaleCalibrationError,
)
from src.bot.input.contract import (
    BUTTON_LEFT,
    STATUS_DEGRADED,
    STATUS_OK,
    STATUS_UNAVAILABLE,
    InputBackendError,
)
from src.bot.input.keymap import KeymapError, load_keymap
from src.bot.input.transport import (
    TransportError,
    UdpTransport,
    discover,
)
from tools.hid_sim import FirmwareSim


class MemoryTransport:
    """Transport en mémoire : chaque trame part au simulateur, les réponses
    reviennent dans la file de lecture. Reproduit le contrat réel."""

    name = "memory"

    def __init__(self, sim: FirmwareSim) -> None:
        self.sim = sim
        self._inbox: list[proto.Frame] = []
        self.sent: list[proto.Frame] = []
        self.closed = False

    def send(self, frame: proto.Frame) -> None:
        if self.closed:
            raise TransportError("lien ferme")
        self.sent.append(frame)
        response = self.sim.receive_frame(proto.Frame.decode(frame.encode()))
        if response is not None:
            self._inbox.append(response)

    def poll(self) -> list[proto.Frame]:
        if self.closed:
            raise TransportError("lien ferme")
        frames, self._inbox = self._inbox, []
        return frames

    def close(self) -> None:
        self.closed = True


class BrokenTransport(MemoryTransport):
    def send(self, frame: proto.Frame) -> None:
        raise TransportError("cable debranche")


def make_pair(*, keymap: bool = True) -> tuple[HidBackend, FirmwareSim, MemoryTransport]:
    sim = FirmwareSim(heartbeat_ms=500)
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    transport = MemoryTransport(sim)
    calibration = Calibration.absolute(ScreenGeometry(0, 0, 1920, 1080))
    kmap = load_keymap("azerty") if keymap else None
    return HidBackend(transport, calibration=calibration, keymap=kmap), sim, transport


def run(coro):
    return asyncio.run(coro)


# --- Calibration --------------------------------------------------------------


def test_absolute_projection_corners():
    cal = Calibration.absolute(ScreenGeometry(0, 0, 1920, 1080))
    assert cal.to_hid(0, 0) == (0, 0)
    assert cal.to_hid(1919, 1079) == (HID_MAX, HID_MAX)


def test_absolute_projection_offset_origin():
    cal = Calibration.absolute(ScreenGeometry(1920, 0, 1920, 1080))
    # Sur un second écran à droite, le pixel (1920, 0) est l'origine de cet écran.
    assert cal.to_hid(1920, 0) == (0, 0)


def test_projection_roundtrip_is_stable():
    cal = Calibration.absolute(ScreenGeometry(0, 0, 2560, 1440))
    for x, y in ((0, 0), (1280, 720), (2559, 1439), (300, 900)):
        hid = cal.to_hid(x, y)
        px = cal.to_pixels(*hid)
        assert abs(px[0] - x) <= 1 and abs(px[1] - y) <= 1


def test_affine_calibration_corrects_scale_and_offset():
    geometry = ScreenGeometry(0, 0, 1920, 1080)
    # Ancre réelle mesurée : (0,0)->(0,0), (1000,1000)->(18000,17000).
    cal = Calibration.from_anchors(geometry, [(0, 0, 0, 0), (1000, 1000, 18000, 17000)])
    assert cal.method == "affine"
    assert cal.to_hid(0, 0) == (0, 0)
    assert cal.max_error_hid() < 2


def test_affine_requires_two_anchors():
    with pytest.raises(ValueError):
        Calibration.from_anchors(ScreenGeometry(), [(0, 0, 0, 0)])


def test_affine_rejects_degenerate_anchors():
    with pytest.raises(ValueError, match="dégénérées"):
        Calibration.from_anchors(ScreenGeometry(), [(5, 0, 0, 0), (5, 10, 100, 100)])


def test_stale_calibration_is_detected_and_blocks():
    cal = Calibration.absolute(ScreenGeometry(0, 0, 1920, 1080))
    same = ScreenGeometry(0, 0, 1920, 1080, dpi=144)  # DPI seul : géométrie stable
    changed = ScreenGeometry(0, 0, 2560, 1440)
    assert cal.is_stale(same) is False
    cal.require_fresh(same)
    assert cal.is_stale(changed) is True
    with pytest.raises(StaleCalibrationError, match="recalibrer"):
        cal.require_fresh(changed)


def test_calibration_roundtrip_json(tmp_path):
    cal = Calibration.from_anchors(
        ScreenGeometry(0, 0, 1920, 1080), [(0, 0, 0, 0), (1000, 1000, 18000, 17000)]
    )
    path = cal.save(tmp_path / "calib.json")
    reloaded = Calibration.load(path)
    assert reloaded is not None
    assert reloaded.method == "affine"
    assert reloaded.to_hid(500, 500) == cal.to_hid(500, 500)
    assert reloaded.anchors == cal.anchors


def test_loading_missing_calibration_returns_none(tmp_path):
    assert Calibration.load(tmp_path / "absent.json") is None


# --- Backend HID : aller-retour complet ---------------------------------------


def test_move_to_projects_and_reaches_firmware():
    backend, sim, _ = make_pair()
    run(backend.move_to(960, 540))
    expected = Calibration.absolute(ScreenGeometry(0, 0, 1920, 1080)).to_hid(960, 540)
    assert sim.state.cursor == expected
    assert backend.health().status == STATUS_OK


def test_move_batch_sends_one_macro_with_all_points():
    backend, sim, transport = make_pair()
    points = [(100 + index * 10, 200 + index * 5) for index in range(30)]
    run(backend.move_batch(points))
    macros = [frame for frame in transport.sent if frame.type == proto.TYPE_MACRO]
    assert len(macros) == 1
    assert len(proto.Macro.decode(macros[0].payload).steps) == 30
    sim.advance(2000)
    cal = backend._calibration
    assert sim.state.cursor == cal.to_hid(*points[-1])


def test_type_text_uses_target_keymap():
    backend, sim, _ = make_pair()
    run(backend.type_text("1a"))
    assert sim.state.keys_down == set()  # tout relâché
    assert sim.stats()["received"] >= 4


def test_type_text_refuses_unknown_char_before_sending():
    backend, sim, transport = make_pair()
    sent_before = len(transport.sent)
    with pytest.raises(KeymapError, match="action refusee avant envoi"):
        run(backend.type_text("é"))
    assert len(transport.sent) == sent_before


def test_type_text_without_keymap_is_refused():
    backend, _, _ = make_pair(keymap=False)
    with pytest.raises(InputBackendError, match="keymap"):
        run(backend.type_text("a"))


def test_button_and_close_release_everything():
    backend, sim, _ = make_pair()
    run(backend.button(BUTTON_LEFT, down=True))
    assert sim.state.buttons == BUTTON_LEFT
    run(backend.key(4, 1, down=True))
    assert sim.state.keys_down == {4}
    run(backend.close())
    assert not sim.state.any_input_down


def test_missing_calibration_refuses_action():
    sim = FirmwareSim()
    transport = MemoryTransport(sim)
    backend = HidBackend(transport, calibration=None, keymap=None)
    with pytest.raises(InputBackendError, match="calibration"):
        run(backend.move_to(10, 10))


def test_broken_link_marks_backend_unavailable_and_raises():
    sim = FirmwareSim()
    backend = HidBackend(
        BrokenTransport(sim),
        calibration=Calibration.absolute(ScreenGeometry()),
        keymap=load_keymap("azerty"),
        retries=1,
        ack_timeout_s=0.01,
    )
    with pytest.raises(InputBackendError):
        run(backend.move_to(10, 10))
    health = backend.health()
    assert health.status == STATUS_UNAVAILABLE
    assert health.usable is False
    # Une fois indisponible, il refuse sans retenter.
    with pytest.raises(InputBackendError, match="indisponible"):
        run(backend.move_to(20, 20))


def test_sequence_is_monotonic_and_nonzero():
    backend, _, transport = make_pair()
    for index in range(5):
        run(backend.button(BUTTON_LEFT, down=bool(index % 2 == 0)))
    seqs = [frame.seq for frame in transport.sent if frame.type != proto.TYPE_PING]
    assert all(seq != 0 for seq in seqs)
    assert seqs == sorted(seqs)
    assert len(set(seqs)) == len(seqs)


def test_nack_from_firmware_raises():
    sim = FirmwareSim()
    sim.emergency_stop()
    transport = MemoryTransport(sim)
    backend = HidBackend(
        transport,
        calibration=Calibration.absolute(ScreenGeometry()),
        keymap=load_keymap("azerty"),
        retries=1,
        ack_timeout_s=0.05,
    )
    with pytest.raises(InputBackendError, match="arret d'urgence"):
        run(backend.button(BUTTON_LEFT, down=True))


def test_latency_metrics_are_published():
    backend, _, _ = make_pair()
    run(backend.button(BUTTON_LEFT, down=True))
    health = backend.health()
    assert health.latency_ms_p50 is not None
    assert health.latency_ms_p95 is not None
    assert health.latency_ms_p99 is not None


def test_degraded_status_keeps_backend_usable():
    backend, _, _ = make_pair()
    backend.degraded("latence reseau")
    health = backend.health()
    assert health.status == STATUS_DEGRADED
    assert health.usable is True


# --- Découverte ---------------------------------------------------------------


class _AlwaysAckTransport:
    name = "fake"

    def __init__(self) -> None:
        self.sent = []
        self.closed = False

    def send(self, frame):
        self.sent.append(frame)

    def poll(self):
        if self.sent:
            return [proto.Frame(proto.TYPE_ACK, self.sent[-1].seq)]
        return []

    def close(self):
        self.closed = True


def test_discover_returns_first_responding_channel():
    created = []

    def opener(factory):
        transport = _AlwaysAckTransport()
        created.append(transport)
        return transport

    transport, journal = discover(udp_target=("10.0.0.2", 50501), opener=opener)
    assert transport is not None
    assert transport.name == "fake"
    assert any("PONG" in line for line in journal)


def test_discover_reports_every_failed_channel():
    def opener(factory):
        raise TransportError("rien au bout du fil")

    transport, journal = discover(serial_ports=["COM9"], hid_ids=[(0x1209, 0x0001)], opener=opener)
    assert transport is None
    assert len(journal) == 2
    assert all("rien au bout du fil" in line for line in journal)


def test_udp_transport_send_requires_open():
    transport = UdpTransport("127.0.0.1", 9)
    with pytest.raises(TransportError, match="non ouvert"):
        transport.send(proto.Frame(proto.TYPE_PING, 1))
    assert transport.poll() == []
    transport.close()


def test_backend_satisfies_v2_contract():
    backend, _, _ = make_pair()
    for method in ("move_abs", "move_rel", "button", "key", "flush", "health", "close"):
        assert callable(getattr(backend, method))
