"""Tests du protocole binaire, du keymap et du simulateur de firmware (spec 021 P3).

Aucun matériel : le simulateur rejoue les macros sur une horloge virtuelle.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.input import protocol as proto
from src.bot.input.keymap import (
    KeymapError,
    load_keymap,
    parse_keymap,
)
from tools.hid_sim import FirmwareSim

# --- CRC ----------------------------------------------------------------------


def test_crc16_known_vector():
    # "123456789" -> 0x29B1 (vecteur de référence CRC-16/CCITT-FALSE).
    assert proto.crc16_ccitt(b"123456789") == 0x29B1


def test_crc_changes_with_any_byte():
    base = proto.crc16_ccitt(b"hello")
    for index in range(5):
        mutated = bytearray(b"hello")
        mutated[index] ^= 0x01
        assert proto.crc16_ccitt(bytes(mutated)) != base


# --- COBS ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [b"", b"a", b"abc", b"\x00", b"a\x00b", b"\x00\x00\x00", bytes(range(256))[:200]],
)
def test_cobs_roundtrip_and_no_zero_bytes(payload):
    encoded = proto.cobs_encode(payload)
    assert b"\x00" not in encoded
    assert proto.cobs_decode(encoded) == payload


def test_cobs_rejects_truncated_block():
    with pytest.raises(proto.FrameError):
        proto.cobs_decode(b"\x05ab")


# --- Trames -------------------------------------------------------------------


def test_frame_roundtrip():
    frame = proto.Frame(proto.TYPE_MOVE_ABS, seq=7, payload=proto.encode_move_abs(1000, 2000))
    decoded = proto.Frame.decode(frame.encode())
    assert decoded.type == proto.TYPE_MOVE_ABS
    assert decoded.seq == 7
    assert proto.decode_move_abs(decoded.payload) == (1000, 2000)


def test_frame_roundtrip_through_cobs_framing():
    frame = proto.Frame(proto.TYPE_PING, seq=3)
    stream = frame.encode_framed()
    assert stream.endswith(b"\x00")
    decoder = proto.StreamDecoder()
    raws = decoder.feed(stream)
    assert len(raws) == 1
    assert proto.Frame.decode(raws[0]).type == proto.TYPE_PING


def test_bad_crc_rejected_whole_frame():
    raw = bytearray(proto.Frame(proto.TYPE_BUTTON, 1, proto.encode_button(1, True)).encode())
    raw[proto.HEADER_SIZE] ^= 0xFF  # corrompt le payload
    with pytest.raises(proto.FrameError) as excinfo:
        proto.Frame.decode(bytes(raw))
    assert "CRC invalide" in str(excinfo.value)
    assert excinfo.value.nack_code == proto.NACK_BAD_CRC


def test_truncated_frame_rejected():
    raw = proto.Frame(proto.TYPE_PING, 1).encode()[:-1]
    with pytest.raises(proto.FrameError):
        proto.Frame.decode(raw)


def test_wrong_magic_rejected():
    raw = bytearray(proto.Frame(proto.TYPE_PING, 1).encode())
    raw[0] = 0x00
    with pytest.raises(proto.FrameError):
        proto.Frame.decode(bytes(raw))


def test_unknown_type_rejected():
    body = proto.HEADER.pack(proto.MAGIC, 1, 0x7F, 0, 0)
    raw = body + proto.CRC.pack(proto.crc16_ccitt(body[2:]))
    with pytest.raises(proto.FrameError) as excinfo:
        proto.Frame.decode(raw)
    assert excinfo.value.nack_code == proto.NACK_UNKNOWN_TYPE


def test_payload_encoders_roundtrip():
    assert proto.decode_move_rel(proto.encode_move_rel(-300, 400)) == (-300, 400)
    assert proto.decode_button(proto.encode_button(0x01, True)) == (0x01, True)
    assert proto.decode_key(proto.encode_key(4, 1, False)) == (4, 1, False)
    assert proto.decode_nack(proto.encode_nack(9, proto.NACK_BUSY)) == (9, proto.NACK_BUSY)


# --- Macros -------------------------------------------------------------------


def test_macro_roundtrip_preserves_order_and_timing():
    macro = (
        proto.Macro()
        .move_abs(0, 100, 200)
        .move_abs(16, 110, 210)
        .button(10, 1, True)
        .pause(20)
        .button(5, 1, False)
    )
    decoded = proto.Macro.decode(macro.encode())
    assert [step.kind for step in decoded.steps] == [step.kind for step in macro.steps]
    assert [step.dt_ms for step in decoded.steps] == [0, 16, 10, 20, 5]
    assert decoded.duration_ms == 51


def test_macro_rejects_truncated_payload():
    macro = proto.Macro().move_abs(0, 1, 2)
    payload = macro.encode()[:-1]
    with pytest.raises(proto.FrameError):
        proto.Macro.decode(payload)


def test_macro_rejects_unknown_step_kind():
    bad = proto.MACRO_COUNT.pack(1) + proto.MACRO_STEP.pack(0, 0x7F, 0, 0)
    with pytest.raises(proto.FrameError):
        proto.Macro.decode(bad)


# --- Séquence -----------------------------------------------------------------


def test_sequence_tracker_deduplicates_within_window():
    tracker = proto.SequenceTracker(window=4)
    assert tracker.is_duplicate(10) is False
    assert tracker.is_duplicate(10) is True
    assert tracker.is_duplicate(11) is False
    assert tracker.is_duplicate(10) is True


def test_sequence_tracker_zero_is_never_duplicate():
    tracker = proto.SequenceTracker()
    assert tracker.is_duplicate(0) is False
    assert tracker.is_duplicate(0) is False


def test_sequence_tracker_forgets_outside_window():
    tracker = proto.SequenceTracker(window=1)
    assert tracker.is_duplicate(5) is False
    for seq in (6, 7, 8):
        tracker.is_duplicate(seq)
    assert tracker.is_duplicate(5) is False


# --- Firmware simulé ----------------------------------------------------------


def make_sim() -> FirmwareSim:
    return FirmwareSim(heartbeat_ms=500)


def test_firmware_applies_move_and_button():
    sim = make_sim()
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    sim.receive_frame(proto.Frame(proto.TYPE_MOVE_ABS, 2, proto.encode_move_abs(1234, 567)))
    sim.receive_frame(proto.Frame(proto.TYPE_BUTTON, 3, proto.encode_button(1, True)))
    assert sim.state.cursor == (1234, 567)
    assert sim.state.buttons == 1


def test_macro_replays_on_virtual_clock_with_no_lateness():
    sim = make_sim()
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    macro = proto.Macro()
    for step in range(60):
        macro.move_abs(7, 100 + step, 200 + step)  # 60 pas de 7 ms
    sim.receive_frame(proto.Frame(proto.TYPE_MACRO, 2, macro.encode()))

    executed = 0
    for _ in range(21):  # 21 ticks de 20 ms = 420 ms (60 pas x 7 ms)
        executed += len(sim.advance(20))

    assert executed == 60
    assert sim.state.cursor == (159, 259)
    assert max(sim.state.macro_late_ms) <= 1
    assert sim.stats()["macro_late_p95_ms"] <= 1


def test_macro_final_position_is_exact_even_if_ticks_are_coarse():
    sim = make_sim()
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    macro = proto.Macro().move_abs(0, 10, 10).move_abs(300, 900, 800)
    sim.receive_frame(proto.Frame(proto.TYPE_MACRO, 2, macro.encode()))
    sim.advance(1000)  # un seul tick très large
    assert sim.state.cursor == (900, 800)


def test_duplicate_macro_is_acked_but_not_replayed():
    sim = make_sim()
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 0))
    macro = proto.Macro().move_abs(0, 50, 50)
    frame = proto.Frame(proto.TYPE_MACRO, 42, macro.encode())
    first = sim.receive_frame(frame)
    second = sim.receive_frame(frame)
    assert first.type == proto.TYPE_ACK
    assert second.type == proto.TYPE_ACK
    assert sim.stats()["duplicates"] == 1
    assert sim.stats()["pending"] == 1  # planifié une seule fois


def test_reset_releases_everything():
    sim = make_sim()
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    sim.receive_frame(proto.Frame(proto.TYPE_KEY, 2, proto.encode_key(4, 1, True)))
    sim.receive_frame(proto.Frame(proto.TYPE_BUTTON, 3, proto.encode_button(1, True)))
    assert sim.state.any_input_down
    sim.receive_frame(proto.Frame(proto.TYPE_RESET, 4))
    assert not sim.state.any_input_down


def test_watchdog_releases_after_silence():
    sim = make_sim()
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    sim.receive_frame(proto.Frame(proto.TYPE_KEY, 2, proto.encode_key(4, 0, True)))
    sim.advance(400)
    assert sim.state.any_input_down  # heartbeat encore frais
    sim.advance(200)
    assert not sim.state.any_input_down
    assert sim.state.watchdog_fired == 1


def test_watchdog_clears_pending_macro():
    sim = make_sim()
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    macro = proto.Macro().move_abs(0, 1, 1).move_abs(4000, 9, 9)
    sim.receive_frame(proto.Frame(proto.TYPE_MACRO, 2, macro.encode()))
    sim.advance(600)
    assert sim.stats()["pending"] == 0


def test_emergency_stop_refuses_commands_until_cleared():
    sim = make_sim()
    sim.emergency_stop()
    nack = sim.receive_frame(proto.Frame(proto.TYPE_BUTTON, 5, proto.encode_button(1, True)))
    assert nack.type == proto.TYPE_NACK
    assert proto.decode_nack(nack.payload)[1] == proto.NACK_EMERGENCY_STOP
    sim.clear_emergency_stop()
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 6))
    ack = sim.receive_frame(proto.Frame(proto.TYPE_BUTTON, 7, proto.encode_button(1, True)))
    assert ack.type == proto.TYPE_ACK


def test_bad_crc_returns_nack_bad_crc():
    sim = make_sim()
    raw = bytearray(proto.Frame(proto.TYPE_BUTTON, 1, proto.encode_button(1, True)).encode())
    raw[-1] ^= 0xFF
    response = sim.receive_raw(bytes(raw))
    assert response.type == proto.TYPE_NACK
    assert proto.decode_nack(response.payload)[1] == proto.NACK_BAD_CRC


def test_stream_feed_handles_split_chunks():
    sim = make_sim()
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    stream = proto.Frame(proto.TYPE_MOVE_ABS, 2, proto.encode_move_abs(10, 20)).encode_framed()
    for cut in range(0, len(stream), 3):
        sim.feed_bytes(stream[cut : cut + 3])
    assert sim.state.cursor == (10, 20)


def test_buffer_overflow_is_nacked():
    sim = FirmwareSim(buffer=4, heartbeat_ms=500)
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    macro = proto.Macro()
    for index in range(10):
        macro.move_abs(1, index, index)
    nack = sim.receive_frame(proto.Frame(proto.TYPE_MACRO, 2, macro.encode()))
    assert nack.type == proto.TYPE_NACK
    assert proto.decode_nack(nack.payload)[1] == proto.NACK_BUSY


# --- Keymap -------------------------------------------------------------------


def test_azerty_keymap_loads_and_maps_digits():
    keymap = load_keymap("azerty")
    assert len(keymap) > 80
    # AZERTY : "1" est la touche & (usage 30) sans shift ; "0" est à-shift.
    assert keymap.stroke("1") == type(keymap.stroke("1"))(30, 0)
    assert keymap.stroke("0").mods == 1


def test_azerty_and_qwerty_differ_on_a():
    azerty = load_keymap("azerty")
    qwerty = load_keymap("qwerty")
    assert azerty.stroke("a").usage == qwerty.stroke("q").usage
    assert qwerty.stroke("a").usage == 4


def test_decimal_separator_maps_correctly():
    keymap = load_keymap("azerty")
    assert keymap.stroke(",").usage == 16  # virgule
    assert keymap.stroke(".").mods == 1  # point = shift + point-virgule


def test_unknown_char_is_refused_explicitly():
    keymap = load_keymap("qwerty")
    with pytest.raises(KeymapError, match="aucune substitution"):
        keymap.stroke("é")


def test_can_type_reports_full_coverage():
    keymap = load_keymap("qwerty")
    assert keymap.can_type("raise 1200")
    assert keymap.can_type("é") is False


def test_encode_text_emits_down_then_up():
    keymap = load_keymap("qwerty")
    events = keymap.encode_text("ab")
    assert len(events) == 4
    assert events[0][1] is True and events[1][1] is False
    assert events[0][0] == events[1][0]


def test_keymap_roundtrip_to_dict():
    keymap = load_keymap("azerty")
    reparsed = parse_keymap(keymap.to_dict())
    assert reparsed.keys == keymap.keys


def test_invalid_keymap_payloads_are_rejected():
    with pytest.raises(KeymapError):
        parse_keymap([])
    with pytest.raises(KeymapError):
        parse_keymap({"name": "x", "keys": {}})
    with pytest.raises(KeymapError):
        parse_keymap({"name": "x", "keys": {"ab": {"usage": 1}}})
    with pytest.raises(KeymapError):
        parse_keymap({"name": "x", "keys": {"a": {"usage": 999}}})
    with pytest.raises(KeymapError):
        parse_keymap({"name": "x", "keys": {"a": {"nousage": 1}}})


def test_missing_keymap_file_is_reported():
    with pytest.raises(KeymapError, match="introuvable"):
        load_keymap("cherokee")


def test_keymap_files_are_valid_json():
    for path in Path(ROOT, "config", "keymaps").glob("*.json"):
        json.loads(path.read_text(encoding="utf-8"))
