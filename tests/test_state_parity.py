"""Parité Rust ↔ Python des validateurs d'état et de la porte d'action (spec 020).

Trois chemins sont comparés au corpus figé :

- le **natif** (extension Rust) ;
- le **repli Python** ;
- et, pour la porte, le formateur de motifs (le Rust renvoie des codes, le
  Python doit produire exactement les mêmes messages et contextes).

Falsification (SC-004) : modifier un seuil dans `src/state_validation.rs` fait
échouer les tests ci-dessous.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot import sanity_checker as sanity_module  # noqa: E402
from src.bot.runtime_types import CanonicalTableState  # noqa: E402
from src.bot.sanity_checker import ActionIntent, SanityChecker  # noqa: E402
from src.runtime.poker_state_validator import PokerStateValidator  # noqa: E402

CORPUS = json.loads(
    (ROOT / "tests" / "fixtures" / "state_parity_corpus.json").read_text(encoding="utf-8")
)
NATIVE_AVAILABLE = sanity_module._native_state_validation_available()
MAX_POT = CORPUS["max_pot_allowed"]

requires_native = pytest.mark.skipif(not NATIVE_AVAILABLE, reason="extension native absente")


def _coords_present(case: dict) -> list[str]:
    return [key for key, value in (case.get("coords") or {}).items() if value]


# --------------------------------------------------------------------------- #
# Porte d'action
# --------------------------------------------------------------------------- #


@requires_native
@pytest.mark.parametrize("case", CORPUS["gate"], ids=lambda c: f"{c['action']}|{c['street']}")
def test_gate_native_matches_corpus(case):
    codes = list(
        sanity_module._native_state.strategy_action_gate(
            case["action"],
            case["bet_size"],
            len(case["hero_cards"]),
            list(case["board"]),
            case["pot"],
            case["street"],
            list(case["legal_actions"]),
            case["in_hand"],
            case["state_confidence"],
            MAX_POT,
            _coords_present(case),
        )
    )
    assert codes == case["expected_codes"], (
        f"divergence native porte: action={case['action']} street={case['street']}"
    )


@pytest.mark.parametrize("case", CORPUS["gate"], ids=lambda c: f"{c['action']}|{c['street']}")
def test_gate_python_fallback_matches_corpus(case):
    checker = SanityChecker()
    tracker_state = {
        "hero_cards": case["hero_cards"],
        "board": case["board"],
        "pot": case["pot"] if case["pot"] is not None else "abc",
        "street": case["street"],
        "legal_actions": case["legal_actions"],
        "in_hand": case["in_hand"],
        "state_confidence": case["state_confidence"],
    }
    coords = dict.fromkeys(_coords_present(case), (1, 1))
    intent = ActionIntent(action=case["action"], bet_size=case["bet_size"])
    assert checker._gate_python(intent, tracker_state, coords) == case["expected_codes"]


def test_gate_public_method_agrees_with_codes():
    """La méthode publique doit produire les mêmes motifs que le repli."""
    checker = SanityChecker()
    divergences = []
    for case in CORPUS["gate"]:
        tracker_state = {
            "hero_cards": case["hero_cards"],
            "board": case["board"],
            "pot": case["pot"] if case["pot"] is not None else "abc",
            "street": case["street"],
            "legal_actions": case["legal_actions"],
            "in_hand": case["in_hand"],
            "state_confidence": case["state_confidence"],
        }
        coords = dict.fromkeys(_coords_present(case), (1, 1))
        result = checker.evaluate_action_gate(
            ActionIntent(action=case["action"], bet_size=case["bet_size"]),
            tracker_state,
            coords,
        )
        actual = [reason.code for reason in result.reasons]
        if actual != case["expected_codes"]:
            divergences.append((case["action"], case["street"], actual, case["expected_codes"]))
        if result.allowed != (not case["expected_codes"]):
            divergences.append(("allowed", case["action"], result.allowed))
    assert not divergences, divergences[:3]


# --------------------------------------------------------------------------- #
# Validation d'état
# --------------------------------------------------------------------------- #


def _state_from_case(case: dict) -> CanonicalTableState:
    return CanonicalTableState(
        spot_id="parity",
        street=case["street"],
        pot=case["pot"],
        board=tuple(case["board"]),
        hero_cards=tuple(case["hero_cards"]),
        legal_actions=tuple(case["legal_actions"]),
        action_buttons=tuple(case["action_buttons"]),
        state_confidence=case["state_confidence"],
    )


@requires_native
@pytest.mark.parametrize("case", CORPUS["validator"], ids=lambda c: c["street"])
def test_validator_native_matches_corpus(case):
    result = list(
        sanity_module._native_state.strategy_validate_state(
            len(case["board"]),
            case["street"],
            len(case["hero_cards"]),
            case["pot"],
            len(case["legal_actions"]),
            len(case["action_buttons"]),
            case["state_confidence"],
        )
    )
    assert result[0] == case["expected_state"]
    assert list(result[1:]) == case["expected_reasons"]


@pytest.mark.parametrize("case", CORPUS["validator"], ids=lambda c: c["street"])
def test_validator_python_fallback_matches_corpus(case):
    label, reasons = PokerStateValidator()._validate_python(_state_from_case(case))
    assert label == case["expected_state"]
    assert list(reasons) == case["expected_reasons"]


def test_validator_public_method_agrees():
    divergences = []
    for case in CORPUS["validator"]:
        result = PokerStateValidator().validate(_state_from_case(case))
        if (
            result.state != case["expected_state"]
            or list(result.reasons) != case["expected_reasons"]
        ):
            divergences.append((case["street"], result.state, case["expected_state"]))
    assert not divergences, divergences[:3]


# --------------------------------------------------------------------------- #
# Règles pures
# --------------------------------------------------------------------------- #


@requires_native
@pytest.mark.parametrize("case", CORPUS["helpers"]["new_hand_pot"])
def test_new_hand_pot_native(case):
    assert (
        sanity_module._native_state.strategy_is_possible_new_hand_pot(
            case["old_pot"], case["new_pot"]
        )
        == case["expected"]
    )


@pytest.mark.parametrize("case", CORPUS["helpers"]["new_hand_pot"])
def test_new_hand_pot_python(case):
    assert (
        SanityChecker()._is_possible_new_hand_pot_python(case["old_pot"], case["new_pot"])
        == case["expected"]
    )


@requires_native
@pytest.mark.parametrize("case", CORPUS["helpers"]["board_reset"])
def test_board_reset_native(case):
    assert (
        sanity_module._native_state.strategy_is_possible_board_reset(
            case["old_board"], case["new_board"]
        )
        == case["expected"]
    )


@pytest.mark.parametrize("case", CORPUS["helpers"]["board_reset"])
def test_board_reset_python(case):
    assert (
        SanityChecker()._is_possible_board_reset_python(case["old_board"], case["new_board"])
        == case["expected"]
    )


@requires_native
@pytest.mark.parametrize("case", CORPUS["helpers"]["same_hand"])
def test_same_hand_native(case):
    assert (
        sanity_module._native_state.strategy_is_same_hand_board_transition(
            case["old_board"], case["new_board"]
        )
        == case["expected"]
    )


@pytest.mark.parametrize("case", CORPUS["helpers"]["same_hand"])
def test_same_hand_python(case):
    assert (
        SanityChecker()._is_same_hand_board_transition_python(case["old_board"], case["new_board"])
        == case["expected"]
    )


@requires_native
@pytest.mark.parametrize("case", CORPUS["helpers"]["multiframe"])
def test_multiframe_native(case):
    assert (
        sanity_module._native_state.strategy_requires_multiframe_confirm(
            case["current_street"],
            case["candidate_street"],
            case["current_board"],
            case["new_board"],
        )
        == case["expected"]
    )


@pytest.mark.parametrize("case", CORPUS["helpers"]["multiframe"])
def test_multiframe_python(case):
    assert (
        SanityChecker()._requires_multiframe_python(
            case["current_street"],
            case["candidate_street"],
            case["current_board"],
            case["new_board"],
        )
        == case["expected"]
    )


@requires_native
@pytest.mark.parametrize("case", CORPUS["helpers"]["stack_drop"])
def test_stack_drop_native(case):
    assert (
        sanity_module._native_state.strategy_is_suspect_stack_drop(
            case["current_stack"], case["clean_stack"], case["pot"]
        )
        == case["expected"]
    )


@pytest.mark.parametrize("case", CORPUS["helpers"]["stack_drop"])
def test_stack_drop_python(case):
    assert (
        SanityChecker()._is_suspect_stack_drop_python(
            case["current_stack"], case["clean_stack"], case["pot"]
        )
        == case["expected"]
    )


@requires_native
@pytest.mark.parametrize("case", CORPUS["helpers"]["board_cards"])
def test_board_cards_native(case):
    assert (
        list(
            sanity_module._native_state.strategy_validate_board_cards(case["stage"], case["cards"])
        )
        == case["expected"]
    )


@pytest.mark.parametrize("case", CORPUS["helpers"]["board_cards"])
def test_board_cards_python(case):
    assert (
        SanityChecker()._validate_board_cards_python(case["stage"], case["cards"])
        == case["expected"]
    )


@requires_native
@pytest.mark.parametrize("case", CORPUS["helpers"]["coords"])
def test_coordinates_native(case):
    assert (
        list(sanity_module._native_state.strategy_required_coordinates(case["action"]))
        == case["expected"]
    )


@pytest.mark.parametrize("case", CORPUS["helpers"]["coords"])
def test_coordinates_python(case):
    assert SanityChecker()._required_coordinates_python(case["action"]) == case["expected"]


# --------------------------------------------------------------------------- #
# Couverture du corpus
# --------------------------------------------------------------------------- #


def test_corpus_covers_spec_edge_cases():
    codes = {code for case in CORPUS["gate"] for code in case["expected_codes"]}
    assert "LOW_STATE_CONFIDENCE" in codes
    assert "ILLEGAL_ACTION" in codes
    assert "BET_SIZE_MISSING" in codes
    assert "MISSING_COORDINATES" in codes
    assert "STATE_INCOHERENT" in codes
    assert "POT_UNCERTAIN" in codes
    labels = {case["expected_state"] for case in CORPUS["validator"]}
    assert {"fully_valid", "soft_invalid", "hard_invalid"} <= labels
