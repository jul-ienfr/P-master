"""Build a deterministic end-to-end replay corpus from offline source artifacts.

Each run emits committed JSON fixtures in tests/fixtures/end_to_end_replay/ and a
local-only run_manifest.json in tmp_path when called from tests. The script is
re-runnable with stable ordering and no timestamps in the committed payloads.

Source mapping (audit §6.3 / plan §Source Mapping):
- frame source: frame_pipeline.TestFramePipeline._build_state / live_detections[0]
  -> committed synthetic 640x360 BGR frame bytes (PNG) + deterministic detections
- turn states: decision_replay_validated_rl + decision_replay_fallback_low_confidence
  -> CanonicalTableState-like replay fixtures
- expected action: decision engine replay on the built state
- action points: bbox center of actionable button for the expected action kind
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


SCHEMA_VERSION = 1
DEFAULT_OUTPUT = ROOT / "tests" / "fixtures" / "end_to_end_replay"
SOURCE_FIXTURES = ROOT / "tests" / "fixtures"


@dataclass(frozen=True)
class FrameSource:
    frame_id: str
    frame_png_b64: str
    frame_sha256: str
    shape: tuple[int, int, int]
    detections: list[dict[str, Any]]
    origin: str


def _stable_json(obj: Any) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _bgr(color: tuple[int, int, int]) -> tuple[int, int, int]:
    return color


def _put_text(img: np.ndarray, text: str, xy: tuple[int, int], scale: float = 0.55) -> None:
    cv2.putText(img, text, xy, cv2.FONT_HERSHEY_SIMPLEX, scale, _bgr((240, 240, 240)), 1, cv2.LINE_AA)


def _draw_card(img: np.ndarray, bbox: tuple[int, int, int, int], label: str) -> None:
    x1, y1, x2, y2 = bbox
    cv2.rectangle(img, (x1, y1), (x2, y2), _bgr((245, 245, 245)), -1)
    cv2.rectangle(img, (x1, y1), (x2, y2), _bgr((40, 40, 40)), 1)
    _put_text(img, label, (x1 + 4, y1 + 22), 0.55)


def _draw_button(img: np.ndarray, bbox: tuple[int, int, int, int], label: str) -> None:
    x1, y1, x2, y2 = bbox
    cv2.rectangle(img, (x1, y1), (x2, y2), _bgr((70, 130, 80)), -1)
    cv2.rectangle(img, (x1, y1), (x2, y2), _bgr((20, 60, 30)), 1)
    _put_text(img, label, (x1 + 8, y1 + 24), 0.6)


def _build_nominal_frame() -> FrameSource:
    """Synthetic frame mirroring FramePipeline nominal test layout."""
    h, w = 360, 640
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:] = _bgr((35, 90, 45))  # felt
    cv2.rectangle(img, (20, 20), (620, 340), _bgr((60, 120, 70)), 2)

    detections: list[dict[str, Any]] = []

    def det(name: str, bbox: tuple[int, int, int, int], conf: float = 0.99, extra: dict[str, Any] | None = None) -> None:
        row = {"name": name, "bbox": [int(v) for v in bbox], "confidence": float(conf)}
        if extra:
            row.update(extra)
        detections.append(row)

    # Hero cards
    _draw_card(img, (280, 250, 320, 305), "Ah")
    _draw_card(img, (330, 250, 370, 305), "Kd")
    det("hero_card", (280, 250, 320, 305), extra={"card": "Ah"})
    det("hero_card", (330, 250, 370, 305), extra={"card": "Kd"})

    # Board
    for label, bbox in [("2c", (180, 140, 220, 195)), ("7d", (230, 140, 270, 195)), ("Ts", (280, 140, 320, 195))]:
        _draw_card(img, bbox, label)
        det("board_card", bbox, extra={"card": label})

    # Pot
    det("pot", (300, 95, 360, 120), extra={"value": 12.5})

    # Action buttons
    for label, bbox in [("fold", (360, 300, 430, 335)), ("call", (440, 300, 510, 335)), ("raise", (520, 300, 600, 335))]:
        _draw_button(img, bbox, label.upper())
        det(label, bbox)

    # Stacks / dealer / active player markers
    det("hero_stack", (290, 310, 350, 330), 0.95, {"value": 100.0})
    det("stack", (80, 180, 140, 200), 0.95, {"value": 90.0})
    det("stack", (500, 180, 560, 200), 0.95, {"value": 110.0})
    det("dealer", (330, 220, 350, 235), 0.90)
    det("active_player", (440, 292, 455, 307), 0.85)

    ok, buf = cv2.imencode(".png", img)
    assert ok
    data = bytes(buf)
    return FrameSource(
        frame_id="nominal_flop",
        frame_png_b64=base64.b64encode(data).decode("ascii"),
        frame_sha256=_sha256_bytes(data),
        shape=(h, w, 3),
        detections=detections,
        origin="synthetic:mirrors test_frame_pipeline nominal layout",
    )


def _build_ambiguous_frame() -> FrameSource:
    """Frame with occluded/ambiguous hero signal - gate must not execute."""
    h, w = 360, 640
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:] = _bgr((35, 90, 45))
    cv2.rectangle(img, (20, 20), (620, 340), _bgr((60, 120, 70)), 2)

    detections: list[dict[str, Any]] = []

    def det(name: str, bbox: tuple[int, int, int, int], conf: float = 0.99, extra: dict[str, Any] | None = None) -> None:
        row = {"name": name, "bbox": [int(v) for v in bbox], "confidence": float(conf)}
        if extra:
            row.update(extra)
        detections.append(row)

    # Hero cards intentionally partial/low confidence
    _draw_card(img, (280, 250, 320, 305), "?")
    det("hero_card", (280, 250, 320, 305), 0.35, {"card": "Ah"})
    # second hero card missing

    # Board
    for label, bbox in [("2c", (180, 140, 220, 195)), ("7d", (230, 140, 270, 195)), ("Ts", (280, 140, 320, 195))]:
        _draw_card(img, bbox, label)
        det("board_card", bbox, extra={"card": label})

    det("pot", (300, 95, 360, 120), extra={"value": 12.5})
    for label, bbox in [("fold", (360, 300, 430, 335)), ("call", (440, 300, 510, 335)), ("raise", (520, 300, 600, 335))]:
        _draw_button(img, bbox, label.upper())
        det(label, bbox)
    det("hero_stack", (290, 310, 350, 330), 0.95, {"value": 100.0})
    det("stack", (80, 180, 140, 200), 0.95, {"value": 90.0})
    det("active_player", (440, 292, 455, 307), 0.85)

    ok, buf = cv2.imencode(".png", img)
    assert ok
    data = bytes(buf)
    return FrameSource(
        frame_id="ambiguous_hero_occluded",
        frame_png_b64=base64.b64encode(data).decode("ascii"),
        frame_sha256=_sha256_bytes(data),
        shape=(h, w, 3),
        detections=detections,
        origin="synthetic:ambiguous hero signal for gate-block case",
    )


def _build_partial_frame() -> FrameSource:
    """Frame missing required buttons - action layer must fail closed."""
    h, w = 360, 640
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:] = _bgr((35, 90, 45))

    detections: list[dict[str, Any]] = []

    def det(name: str, bbox: tuple[int, int, int, int], conf: float = 0.99, extra: dict[str, Any] | None = None) -> None:
        row = {"name": name, "bbox": [int(v) for v in bbox], "confidence": float(conf)}
        if extra:
            row.update(extra)
        detections.append(row)

    _draw_card(img, (280, 250, 320, 305), "Ah")
    _draw_card(img, (330, 250, 370, 305), "Kd")
    det("hero_card", (280, 250, 320, 305), extra={"card": "Ah"})
    det("hero_card", (330, 250, 370, 305), extra={"card": "Kd"})
    for label, bbox in [("2c", (180, 140, 220, 195)), ("7d", (230, 140, 270, 195)), ("Ts", (280, 140, 320, 195))]:
        _draw_card(img, bbox, label)
        det("board_card", bbox, extra={"card": label})
    det("pot", (300, 95, 360, 120), extra={"value": 12.5})
    # No action buttons on purpose
    det("hero_stack", (290, 310, 350, 330), 0.95, {"value": 100.0})
    det("active_player", (290, 292, 305, 307), 0.85)

    ok, buf = cv2.imencode(".png", img)
    assert ok
    data = bytes(buf)
    return FrameSource(
        frame_id="partial_no_action_buttons",
        frame_png_b64=base64.b64encode(data).decode("ascii"),
        frame_sha256=_sha256_bytes(data),
        shape=(h, w, 3),
        detections=detections,
        origin="synthetic:missing action buttons for fail-closed case",
    )


def _load_decision_replay(name: str) -> dict[str, Any]:
    return json.loads((SOURCE_FIXTURES / name).read_text(encoding="utf-8"))


def _canonical_state_for_nominal() -> dict[str, Any]:
    # Shape compatible with the runtime replay fixtures and gate flow.
    return {
        "spot_id": "replay:014:nominal_flop",
        "street": "FLOP",
        "pot": 12.5,
        "to_call": 2.0,
        "min_raise_to": 4.0,
        "max_raise_to": 100.0,
        "bb": 1.0,
        "hero_seat_id": "seat_0",
        "button_seat_id": "seat_1",
        "hero_cards": ["Ah", "Kd"],
        "board_cards": ["2c", "7d", "Ts"],
        "legal_actions": ["FOLD", "CALL", "RAISE"],
        "action_points": {
            "fold": [395, 317],
            "call": [475, 317],
            "raise": [560, 317],
        },
        "action_regions": {
            "fold": [360, 300, 430, 335],
            "call": [440, 300, 510, 335],
            "raise": [520, 300, 600, 335],
        },
        "players": [
            {
                "seat_id": "seat_0",
                "seat_index": 0,
                "stack": 100.0,
                "name": "Hero",
                "is_active": True,
                "has_folded": False,
                "is_hero": True,
                "has_button": False,
                "confidence": 1.0,
                "metadata": {},
            },
            {
                "seat_id": "seat_1",
                "seat_index": 1,
                "stack": 90.0,
                "name": "VillainBTN",
                "is_active": True,
                "has_folded": False,
                "is_hero": False,
                "has_button": True,
                "confidence": 1.0,
                "metadata": {},
            },
            {
                "seat_id": "seat_2",
                "seat_index": 2,
                "stack": 110.0,
                "name": "VillainBB",
                "is_active": True,
                "has_folded": False,
                "is_hero": False,
                "has_button": False,
                "confidence": 1.0,
                "metadata": {},
            },
        ],
    }


def _canonical_state_for_fallback() -> dict[str, Any]:
    replay = _load_decision_replay("decision_replay_fallback_low_confidence.json")
    req = replay.get("request", {})
    hero = req.get("hero_hand", "AhKd")
    hero_cards = [hero[i : i + 2] for i in range(0, len(hero), 2)] if isinstance(hero, str) else list(hero)
    board = list(req.get("board", []))
    legal = [str(a).upper() for a in req.get("legal_actions", ["FOLD", "CALL", "BET"])]
    # Normalize to action kinds the controller understands.
    action_points = {}
    action_regions = {}
    if "CHECK" in legal or "CALL" in legal:
        action_points["check"] = [475, 317]
        action_regions["check"] = [440, 300, 510, 335]
    if "FOLD" in legal:
        action_points["fold"] = [395, 317]
        action_regions["fold"] = [360, 300, 430, 335]
    if "BET" in legal or "RAISE" in legal:
        action_points["raise"] = [560, 317]
        action_regions["raise"] = [520, 300, 600, 335]
    return {
        "spot_id": "replay:014:fallback_low_confidence",
        "street": "FLOP" if len(board) == 3 else "TURN" if len(board) == 4 else "RIVER" if len(board) >= 5 else "PREFLOP",
        "pot": float(req.get("pot", 5.5)),
        "to_call": 0.0,
        "min_raise_to": 1.0,
        "max_raise_to": float(req.get("effective_stack", 96.0)),
        "bb": 1.0,
        "hero_seat_id": "seat_0",
        "button_seat_id": "seat_1",
        "hero_cards": hero_cards,
        "board_cards": board,
        "legal_actions": legal,
        "action_points": action_points,
        "action_regions": action_regions,
        "players": [
            {
                "seat_id": "seat_0",
                "seat_index": 0,
                "stack": float(req.get("effective_stack", 96.0)),
                "name": "Hero",
                "is_active": True,
                "has_folded": False,
                "is_hero": True,
                "has_button": False,
                "confidence": float(req.get("state_confidence", 0.42)),
                "metadata": {},
            },
            {
                "seat_id": "seat_1",
                "seat_index": 1,
                "stack": 90.0,
                "name": "Villain",
                "is_active": True,
                "has_folded": False,
                "is_hero": False,
                "has_button": True,
                "confidence": 1.0,
                "metadata": {},
            },
        ],
        "_source_replay_expected": replay.get("expected", {}),
    }


def _canonical_state_for_blocked() -> dict[str, Any]:
    base = _canonical_state_for_nominal()
    base = dict(base)
    base["spot_id"] = "replay:014:blocked_ambiguous"
    base["hero_cards"] = ["Ah"]  # ambiguous / incomplete
    base["legal_actions"] = ["FOLD", "CALL", "RAISE"]
    return base


def build_corpus() -> dict[str, Any]:
    nominal_frame = _build_nominal_frame()
    ambiguous_frame = _build_ambiguous_frame()
    partial_frame = _build_partial_frame()

    scenarios = [
        {
            "scenario_id": "nominal_raise",
            "kind": "nominal",
            "frame": nominal_frame.__dict__,
            "canonical_state": _canonical_state_for_nominal(),
            "gate": {
                "expected_allowed": True,
                "expected_reason": "replay_nominal",
            },
            "decision": {
                "expected_action": "RAISE",
                "expected_action_kind": "raise",
                "expected_amount_bb": 2.0,
                "source": "plan: deterministic offline decision expectation",
            },
            "action": {
                "should_execute": True,
                "expected_backend_calls": [
                    {"method": "move_to", "args": [560, 317]},
                ],
                "forbidden_real_side_effects": ["pyautogui", "SendInput", "network", "os_system"],
            },
        },
        {
            "scenario_id": "fallback_fold_low_confidence",
            "kind": "fallback",
            "frame": nominal_frame.__dict__,
            "canonical_state": _canonical_state_for_fallback(),
            "gate": {
                "expected_allowed": True,
                "expected_reason": "replay_fallback",
            },
            "decision": {
                "expected_action": "FOLD",
                "expected_action_kind": "fold",
                "expected_amount_bb": 0.0,
                "source": "tests/fixtures/decision_replay_fallback_low_confidence.json",
            },
            "action": {
                "should_execute": True,
                "expected_backend_calls": [
                    {"method": "move_to", "args": [395, 317]},
                ],
                "forbidden_real_side_effects": ["pyautogui", "SendInput", "network", "os_system"],
            },
        },
        {
            "scenario_id": "gate_blocked_ambiguous",
            "kind": "ambiguous",
            "frame": ambiguous_frame.__dict__,
            "canonical_state": _canonical_state_for_blocked(),
            "gate": {
                "expected_allowed": False,
                "expected_block_contains": "hero",
            },
            "decision": {
                "expected_action": None,
                "expected_action_kind": None,
                "source": "plan: ambiguous state must be blocked before action",
            },
            "action": {
                "should_execute": False,
                "expected_backend_calls": [],
                "forbidden_real_side_effects": ["pyautogui", "SendInput", "network", "os_system"],
            },
        },
        {
            "scenario_id": "partial_no_buttons_fail_closed",
            "kind": "partial",
            "frame": partial_frame.__dict__,
            "canonical_state": {
                **_canonical_state_for_nominal(),
                "spot_id": "replay:014:partial_no_buttons",
                "action_points": {},
                "action_regions": {},
                "legal_actions": ["FOLD", "CALL", "RAISE"],
            },
            "gate": {
                "expected_allowed": True,
                "expected_reason": "state_resolved_but_action_unavailable",
            },
            "decision": {
                "expected_action": "RAISE",
                "expected_action_kind": "raise",
                "expected_amount_bb": 2.0,
                "source": "plan: nominal decision, action layer must fail closed",
            },
            "action": {
                "should_execute": False,
                "expected_backend_calls": [],
                "forbidden_real_side_effects": ["pyautogui", "SendInput", "network", "os_system"],
            },
        },
    ]

    return {
        "schema_version": SCHEMA_VERSION,
        "suite_id": "end_to_end_replay_v1",
        "origin": "specs/014-end-to-end-replay",
        "scenarios": scenarios,
    }


def write_corpus(output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    corpus = build_corpus()
    # Write suite file
    suite_path = output_dir / "suite.json"
    suite_path.write_text(_stable_json(corpus), encoding="utf-8")
    # Write per-scenario files for easier debugging
    for scenario in corpus["scenarios"]:
        path = output_dir / f"{scenario['scenario_id']}.json"
        path.write_text(_stable_json(scenario), encoding="utf-8")
    try:
        suite_rel = str(suite_path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except Exception:
        suite_rel = str(suite_path)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "suite_path": suite_rel,
        "scenario_count": len(corpus["scenarios"]),
        "scenario_ids": [s["scenario_id"] for s in corpus["scenarios"]],
        "frame_sha256": {s["scenario_id"]: s["frame"]["frame_sha256"] for s in corpus["scenarios"]},
    }
    (output_dir / "manifest.json").write_text(_stable_json(manifest), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    manifest = write_corpus(args.output)
    print(_stable_json(manifest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
