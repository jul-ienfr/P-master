"""Parité Rust ↔ Python des calculs stratégiques portés (spec 019).

Deux chemins sont comparés au corpus figé `strategy_parity_corpus.json` :

- le **natif** (extension Rust) ;
- le **repli Python**, exercé directement.

Les deux doivent être identiques au corpus. C'est ce qui autorise à garder le
repli : il ne peut pas diverger sans faire échouer ce fichier.

Falsification (SC-004) : modifier un coefficient dans `src/range_update.rs` ou
une règle dans `src/action_policy.rs` fait échouer les tests ci-dessous.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot import range_updater as range_updater_module  # noqa: E402
from src.bot.decision_maker import DecisionMaker  # noqa: E402
from src.bot.range_updater import BayesianRangeUpdater  # noqa: E402

CORPUS_PATH = ROOT / "tests" / "fixtures" / "strategy_parity_corpus.json"
CORPUS = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))

NATIVE_AVAILABLE = range_updater_module.NATIVE_RANGE_UPDATE_AVAILABLE


def _policy_probe() -> DecisionMaker:
    maker = object.__new__(DecisionMaker)
    maker.rl_agent = None
    maker.enable_validated_rl = False
    return maker


def _range_id(case: dict) -> str:
    return (
        f"{case['base_range'][:16] or '<vide>'}"
        f"|{len(case['action_history'])}"
        f"|{case['street']}"
        f"|{case['board_texture']}"
    )


# --------------------------------------------------------------------------- #
# Range : natif et repli
# --------------------------------------------------------------------------- #


@pytest.mark.skipif(not NATIVE_AVAILABLE, reason="extension native absente")
@pytest.mark.parametrize("case", CORPUS["range_cases"], ids=_range_id)
def test_range_native_matches_corpus(case):
    updater = BayesianRangeUpdater(
        min_weight=case["min_weight"], board_tightening=case["board_tightening"]
    )
    result = updater.update(
        case["base_range"],
        case["action_history"],
        street=case["street"],
        board_texture=case["board_texture"],
    )
    assert result == case["expected"], (
        f"divergence native: {case['base_range']!r} "
        f"actions={case['action_history']} street={case['street']}"
    )


@pytest.mark.parametrize("case", CORPUS["range_cases"], ids=_range_id)
def test_range_python_fallback_matches_corpus(case):
    """Le repli doit être identique au corpus — sinon il n'est pas un repli."""
    updater = BayesianRangeUpdater(
        min_weight=case["min_weight"], board_tightening=case["board_tightening"]
    )
    result = updater._update_python(
        case["base_range"],
        case["action_history"],
        street=case["street"],
        board_texture=case["board_texture"],
    )
    assert result == case["expected"], (
        f"divergence repli: {case['base_range']!r} "
        f"actions={case['action_history']} street={case['street']}"
    )


# --------------------------------------------------------------------------- #
# Politique d'action
# --------------------------------------------------------------------------- #


def test_normalize_action_matches_corpus():
    maker = _policy_probe()
    divergences = []
    for case in CORPUS["policy"]["normalize"]:
        result = maker._normalize_solver_action(case["action_name"], list(case["legal_actions"]))
        if result != case["expected"]:
            divergences.append((case, result))
    assert not divergences, divergences[:3]


def test_select_action_matches_corpus():
    maker = _policy_probe()
    divergences = []
    for case in CORPUS["policy"]["select"]:
        action, source = maker._select_exploit_action(
            list(case["legal_actions"]),
            case["gto_action"],
            case["rl_action_name"],
            dict(case["structured_profile"]),
            dict(case["ev_by_action"]) if case["ev_by_action"] is not None else None,
        )
        if action != case["expected_action"] or source != case["expected_source"]:
            divergences.append((case, action, source))
    assert not divergences, divergences[:3]


# --------------------------------------------------------------------------- #
# Couverture du corpus : les cas limites de la spec sont présents
# --------------------------------------------------------------------------- #


def test_corpus_covers_spec_edge_cases():
    bases = {case["base_range"] for case in CORPUS["range_cases"]}
    assert "" in bases, "range vide absente du corpus"
    assert any("+" in base for base in bases), "suffixe + absent du corpus"
    assert any(case["street"] is None for case in CORPUS["range_cases"]), "street nul absent"
    assert any(case["min_weight"] > 1 for case in CORPUS["range_cases"]), "min_weight > 1 absent"
    assert any(
        case["action_history"] and case["action_history"][0].get("action") == "FOLD"
        for case in CORPUS["range_cases"]
    ), "action FOLD absente"
    normalized_names = {case["action_name"] for case in CORPUS["policy"]["normalize"]}
    assert None in normalized_names and "" in normalized_names
    assert "ALLIN_50" in normalized_names, "protection all-in absente du corpus"


def test_native_functions_are_present_when_available():
    if not NATIVE_AVAILABLE:
        pytest.skip("extension native absente")
    import postflop_solver_py as native

    assert hasattr(native, "strategy_update_range")
    assert hasattr(native, "strategy_normalize_action")
    assert hasattr(native, "strategy_select_action")
