"""Génère le corpus de parité pour la spec 020 (validateurs d'état).

Le corpus est produit depuis les méthodes **`_*_python`** uniquement : ce sont
les références figées. Passer par les méthodes publiques photographierait
l'implémentation Rust dès qu'elle délègue, et la falsification deviendrait
aveugle — c'est exactement l'erreur rencontrée pendant la spec 019.

Usage :
    python scripts/build_state_parity_corpus.py
"""

from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.sanity_checker import ActionIntent, SanityChecker  # noqa: E402

OUTPUT = ROOT / "tests" / "fixtures" / "state_parity_corpus.json"

ACTIONS = ["CALL", "CHECK", "FOLD", "BET", "RAISE", "ALLIN_50", "RAISE_HALF", "bet_75", ""]
BET_SIZES = [None, 0.0, 2.5]
HERO_CARDS = [(), ("Ah", "Kd"), ("Ah",)]
BOARDS = [(), ("Ah", "Kd", "2c"), ("Ah", "Kd", "2c", "7s")]
POTS = [0.0, 3.0, -1.0, 250000.0, "abc"]
STREETS = ["PREFLOP", "FLOP", "TURN", "IDLE"]
LEGAL_SETS = [[], ["CALL"], ["CHECK", "BET"], ["FOLD", "CALL", "RAISE"], ["FOLD"]]
IN_HANDS = [True, False]
CONFIDENCES = [0.9, 0.44, 0.45, 0.0]
COORD_SETS = [{}, {"CALL": (1, 2)}, {"BET_BOX": (3, 4), "BET_BTN": (5, 6)}]


def build_gate_cases(checker: SanityChecker) -> list[dict]:
    cases = []
    # Corpus complet combinatoire trop large : on échantillonne de façon
    # déterministe en faisant varier un axe à la fois autour d'un cas sain.
    healthy = {
        "action": "CALL",
        "bet_size": None,
        "hero_cards": ["Ah", "Kd"],
        "board": [],
        "pot": 3.0,
        "street": "PREFLOP",
        "legal_actions": ["CALL", "FOLD"],
        "in_hand": True,
        "state_confidence": 0.9,
        "coords": {"CALL": (1, 2)},
    }

    def add(**overrides):
        case = dict(healthy)
        case.update(overrides)
        intent = ActionIntent(
            action=case["action"],
            bet_size=case["bet_size"],
            source="corpus",
        )
        tracker_state = {
            "hero_cards": case["hero_cards"],
            "board": case["board"],
            "pot": case["pot"],
            "street": case["street"],
            "legal_actions": case["legal_actions"],
            "in_hand": case["in_hand"],
            "state_confidence": case["state_confidence"],
        }
        codes = checker._gate_python(intent, tracker_state, case["coords"])
        cases.append(
            {
                "action": case["action"],
                "bet_size": case["bet_size"],
                "hero_cards": list(case["hero_cards"]),
                "board": list(case["board"]),
                "pot": case["pot"] if isinstance(case["pot"], (int, float)) else None,
                "street": case["street"],
                "legal_actions": list(case["legal_actions"]),
                "in_hand": case["in_hand"],
                "state_confidence": case["state_confidence"],
                "coords": dict.fromkeys(case["coords"], True),
                "expected_codes": codes,
            }
        )

    for action in ACTIONS:
        for bet_size in BET_SIZES:
            add(action=action, bet_size=bet_size)
    for hero_cards in HERO_CARDS:
        add(hero_cards=list(hero_cards))
    for board in BOARDS:
        add(board=list(board))
    for pot in POTS:
        add(pot=pot)
    for street in STREETS:
        add(street=street)
    for legal in LEGAL_SETS:
        add(legal_actions=list(legal))
    for in_hand in IN_HANDS:
        add(in_hand=in_hand)
    for confidence in CONFIDENCES:
        add(state_confidence=confidence)
    for coords in COORD_SETS:
        add(coords=coords)
    # Cas sains de référence.
    add()
    return cases


STATE_CASES = [
    # (board, street, hero_cards, legal_actions, action_buttons, pot, confidence)
    ((), "PREFLOP", ("Ah", "Kd"), ("CALL",), ("call_button",), 3.0, 0.9),
    (("Ah", "Kd", "2c"), "FLOP", ("Qs", "Qh"), ("CHECK",), ("check_button",), 10.0, 0.9),
    (("Ah", "Kd"), "FLOP", ("Qs", "Qh"), (), (), 10.0, 0.9),
    (("Ah", "Kd", "2c"), "PREFLOP", ("Qs", "Qh"), (), (), 10.0, 0.9),
    (("Ah", "Kd", "2c"), "FLOP", ("Qs",), (), (), 10.0, 0.9),
    (("Ah", "Kd", "2c"), "FLOP", (), (), (), 0.0, 0.9),
    (("Ah", "Kd", "2c"), "FLOP", (), (), (), -5.0, 0.9),
    ((), "IDLE", (), ("CALL",), (), 1.0, 0.9),
    ((), "PREFLOP", (), (), (), 1.0, 0.5),
    (("Ah", "Kd", "2c"), "FLOP", (), (), (), 10.0, 0.0),
]


def build_validator_cases() -> list[dict]:
    cases = []
    for board, street, hero_cards, legal, buttons, pot, confidence in STATE_CASES:
        from src.bot.runtime_types import CanonicalTableState
        from src.runtime.poker_state_validator import PokerStateValidator

        state = CanonicalTableState(
            spot_id="corpus",
            street=street,
            pot=pot,
            board=board,
            hero_cards=hero_cards,
            legal_actions=legal,
            action_buttons=buttons,
            state_confidence=confidence,
        )
        label, reasons = PokerStateValidator()._validate_python(state)
        cases.append(
            {
                "board": list(board),
                "street": street,
                "hero_cards": list(hero_cards),
                "legal_actions": list(legal),
                "action_buttons": list(buttons),
                "pot": pot,
                "state_confidence": confidence,
                "expected_state": label,
                "expected_reasons": list(reasons),
            }
        )
    return cases


def build_helper_cases(checker: SanityChecker) -> dict:
    new_hand = []
    for old in (0.0, -1.0, 100.0, 5.0):
        for new in (0.0, 3.0, 5.0, 6.0, 100.0):
            new_hand.append(
                {
                    "old_pot": old,
                    "new_pot": new,
                    "expected": checker._is_possible_new_hand_pot_python(old, new),
                }
            )

    board_reset = []
    same_hand = []
    boards = [(), ("Ah",), ("Ah", "Kd", "2c"), ("Ah", "Kd", "2c", "7s")]
    for old, new in itertools.product(boards, boards):
        board_reset.append(
            {
                "old_board": list(old),
                "new_board": list(new),
                "expected": checker._is_possible_board_reset_python(old, new),
            }
        )
        same_hand.append(
            {
                "old_board": list(old),
                "new_board": list(new),
                "expected": checker._is_same_hand_board_transition_python(old, new),
            }
        )

    multiframe = []
    for current in ("IDLE", "PREFLOP", "FLOP", "TURN", "RIVER", "SHOWDOWN"):
        for candidate in ("FLOP", "TURN", "RIVER", "SHOWDOWN"):
            for old, new in itertools.product(boards, boards):
                multiframe.append(
                    {
                        "current_street": current,
                        "candidate_street": candidate,
                        "current_board": list(old),
                        "new_board": list(new),
                        "expected": checker._requires_multiframe_python(
                            current, candidate, old, new
                        ),
                    }
                )

    stack_drop = []
    for current, clean, pot in itertools.product(
        (0.0, 100.0, 1000.0), (-5.0, 0.0, 50.0, 100.0, 200.0), (0.0, 10.0, 500.0)
    ):
        stack_drop.append(
            {
                "current_stack": current,
                "clean_stack": clean,
                "pot": pot,
                "expected": checker._is_suspect_stack_drop_python(current, clean, pot),
            }
        )

    board_cards = []
    cards = ["Ah", "Kd", "2c", "7s", "9d"]
    for stage in ("IDLE", "PREFLOP", "FLOP", "TURN", "RIVER", "SHOWDOWN"):
        for count in range(0, 6):
            subset = cards[:count]
            board_cards.append(
                {
                    "stage": stage,
                    "cards": list(subset),
                    "expected": list(checker._validate_board_cards_python(stage, subset)),
                }
            )

    coords = []
    for action in (
        "FOLD",
        "CALL",
        "CHECK",
        "BET",
        "RAISE",
        "RAISE_HALF",
        "RAISE_POT",
        "ALL_IN",
        "ALLIN_50",
        "",
        "call",
    ):
        coords.append(
            {"action": action, "expected": list(checker._required_coordinates_python(action))}
        )

    return {
        "new_hand_pot": new_hand,
        "board_reset": board_reset,
        "same_hand": same_hand,
        "multiframe": multiframe,
        "stack_drop": stack_drop,
        "board_cards": board_cards,
        "coords": coords,
    }


def main() -> int:
    checker = SanityChecker()
    corpus = {
        "kind": "state_parity_corpus",
        "schema_version": 1,
        "max_pot_allowed": checker.max_pot_allowed,
        "gate": build_gate_cases(checker),
        "validator": build_validator_cases(),
        "helpers": build_helper_cases(checker),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(corpus, indent=1, sort_keys=True), encoding="utf-8")
    helpers = corpus["helpers"]
    print(
        f"corpus écrit: {OUTPUT}\n"
        f"  porte: {len(corpus['gate'])} cas\n"
        f"  validateur: {len(corpus['validator'])} cas\n"
        f"  règles: {sum(len(v) for v in helpers.values())} cas "
        f"({', '.join(f'{k}={len(v)}' for k, v in helpers.items())})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
