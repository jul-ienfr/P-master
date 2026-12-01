"""Génère le corpus de parité Rust ↔ Python pour la spec 019.

Le corpus photographie le comportement Python **actuel** : il est écrit une
fois, depuis les implémentations de référence, puis figé. Un changement de
formule côté Rust ou côté Python doit le faire échouer — c'est le but.

Usage :
    python scripts/build_strategy_parity_corpus.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.decision_maker import DecisionMaker  # noqa: E402
from src.bot.range_updater import BayesianRangeUpdater  # noqa: E402

OUTPUT = ROOT / "tests" / "fixtures" / "strategy_parity_corpus.json"

BASE_RANGES = [
    "AA, KK, 72o, 83o, AKs",
    "AA, KK",
    "AA, T9o, 76s, 72o",
    "22+, A2s+, K9s+, QTs+, JTs, T9s, 98s, 87s, 76s, 65s, ATo+",
    "",
    "QQ",
]

ACTION_HISTORIES = [
    [],
    [{"action": "RAISE"}],
    [{"action": "CALL"}],
    [{"action": "CHECK"}],
    [{"action": "FOLD"}],
    [{"action": "BET_50"}],
    [{"action": "ALL_IN"}],
    [{"action": "LIMP"}],
    [{"action": "RAISE"}, {"action": "CALL"}],
    [{"action": "BET_75"}, {"action": "RAISE"}, {"action": "CHECK"}],
    [{"action": "UNKNOWN_ACTION"}],
    [{"action": ""}],
    [{"player": "V", "action": "3BET"}],
]

STREETS = [None, 0, 1, 2, 3]
TEXTURES = [None, "DRY", "dry", "WET"]
MIN_WEIGHTS = [0.35, 0.0, 1.0, 10.0]
BOARD_TIGHTENING = [True, False]

# Seuils de suppression choisis pour **exposer les coefficients** : un poids
# final proche de 1 rend une variation de coefficient visible dans la sortie.
# Sans ces seuils, 0.25 et 0.26 donnent la même range (les deux sous 0.35) et
# la falsification d'un coefficient passerait inaperçue.
SENSITIVE_MIN_WEIGHTS = [
    0.24,
    0.251,
    0.255,
    0.26,
    0.27,  # encadre 0.25 (agressif faible)
    0.28,
    0.69,
    0.71,  # encadre 0.7 (agressif moyen)
    0.79,
    0.81,  # encadre 0.8 (passif faible)
    0.89,
    0.91,  # encadre 0.9 (passif fort, faible-passif moyen)
    1.09,
    1.11,  # encadre 1.1 (faible-passif faible)
    1.19,
    1.21,
    1.29,
    1.31,  # encadre 1.3 (agressif fort)
]


def build_range_cases() -> list[dict]:
    cases = []
    for base in BASE_RANGES:
        for history in ACTION_HISTORIES:
            for street in STREETS:
                for texture in TEXTURES:
                    updater = BayesianRangeUpdater()
                    expected = updater._update_python(
                        base, history, street=street, board_texture=texture
                    )
                    cases.append(
                        {
                            "base_range": base,
                            "action_history": history,
                            "street": street,
                            "board_texture": texture,
                            "min_weight": 0.35,
                            "board_tightening": True,
                            "expected": expected,
                        }
                    )
    # Variantes de coefficients du constructeur — seuils serrés pour que
    # chaque coefficient soit observable dans la sortie (falsification SC-004).
    # Le combo faible n'est conservé qu'avec une seule action : c'est le cas
    # qui rend le coefficient de cette action lisible dans la sortie.
    coefficient_bases = [
        ("AA, 72o", [{"action": "RAISE"}]),
        ("AA, 83o", [{"action": "CALL"}]),
        ("AA, 72o", [{"action": "CHECK"}]),
        ("AA, KK", [{"action": "RAISE"}]),
        ("AA", [{"action": "CALL"}]),
        ("72o", [{"action": "CHECK"}]),
        ("AKs, 72o", [{"action": "RAISE"}]),
    ]
    for min_weight in MIN_WEIGHTS + SENSITIVE_MIN_WEIGHTS:
        for tightening in BOARD_TIGHTENING:
            for base, history in coefficient_bases:
                updater = BayesianRangeUpdater(min_weight=min_weight, board_tightening=tightening)
                expected = updater._update_python(base, history)
                cases.append(
                    {
                        "base_range": base,
                        "action_history": history,
                        "street": None,
                        "board_texture": None,
                        "min_weight": min_weight,
                        "board_tightening": tightening,
                        "expected": expected,
                    }
                )
    return cases


def _policy_probe() -> DecisionMaker:
    """Instance minimale : les deux méthodes testées n'utilisent presque aucun état.

    `_select_exploit_action` consulte `rl_agent` et `enable_validated_rl` pour
    décider d'un override RL ; on fixe les deux explicitement plutôt que de
    dépendre de l'état d'un constructeur complet.
    """
    maker = object.__new__(DecisionMaker)
    maker.rl_agent = None
    maker.enable_validated_rl = False
    return maker


LEGAL_SETS = [
    ["FOLD", "CALL", "RAISE", "CHECK"],
    ["FOLD", "CHECK"],
    ["FOLD", "CALL"],
    ["FOLD", "CALL", "BET", "RAISE", "ALL_IN"],
    ["CHECK", "BET"],
    ["FOLD", "ALL_IN"],
    # Variantes non canoniques : le Python renvoie l'action légale d'origine
    # (`BET_50`), pas sa forme normalisée (`BET`). Sans ces cas, un portage qui
    # renverrait la forme normalisée passerait la parité à tort.
    ["FOLD", "CALL", "BET_50", "RAISE_3X"],
    ["FOLD", "ALL_IN_JAM", "CALL_ANY"],
    ["fold", "call", "bet_75"],
]

ACTION_NAMES = [
    "ALLIN_50",
    "ALL_IN",
    "allin",
    "BET_50",
    "BET_75",
    "RAISE_3X",
    "CHECK",
    "CALL",
    "FOLD",
    "CHECK_BACK",
    "",
    None,
]

PROFILES = [
    {},
    {"deviation_cap": 0.0, "exploit_confidence": 0.0},
    {"deviation_cap": 0.05, "exploit_confidence": 0.9},
    {"deviation_cap": 0.2, "exploit_confidence": 0.1},
    {"deviation_cap": 0.2, "exploit_confidence": 0.5},
    {"deviation_cap": 0.4, "exploit_confidence": 0.9},
]

EV_SETS = [
    None,
    {},
    {"CHECK": 1.0, "BET": 1.02},
    {"CHECK": 1.0, "BET": 1.5},
    {"CALL": 0.5, "RAISE": 2.0, "FOLD": -1.0},
]

RL_ACTIONS = [None, "", "CALL", "RAISE", "BET"]


def build_policy_cases() -> dict:
    maker = _policy_probe()

    normalize_cases = []
    for action_name in ACTION_NAMES:
        for legal in LEGAL_SETS:
            expected = maker._normalize_solver_action(action_name, list(legal))
            normalize_cases.append(
                {
                    "action_name": action_name,
                    "legal_actions": list(legal),
                    "expected": expected,
                }
            )

    select_cases = []
    for legal in LEGAL_SETS:
        # gto_action doit figurer dans les EV pour exercer la déviation.
        for gto in [legal[0], legal[1]]:
            for rl in RL_ACTIONS:
                if rl and rl not in legal:
                    continue
                for profile in PROFILES:
                    for evs in EV_SETS:
                        action, source = maker._select_exploit_action(
                            list(legal), gto, rl, dict(profile), evs
                        )
                        select_cases.append(
                            {
                                "legal_actions": list(legal),
                                "gto_action": gto,
                                "rl_action_name": rl,
                                "structured_profile": dict(profile),
                                "ev_by_action": None if evs is None else dict(evs),
                                "expected_action": action,
                                "expected_source": source,
                            }
                        )
    return {"normalize": normalize_cases, "select": select_cases}


def main() -> int:
    corpus = {
        "kind": "strategy_parity_corpus",
        "schema_version": 1,
        "range_cases": build_range_cases(),
        "policy": build_policy_cases(),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(corpus, indent=1, sort_keys=True), encoding="utf-8")
    print(
        f"corpus écrit: {OUTPUT} "
        f"({len(corpus['range_cases'])} cas de range, "
        f"{len(corpus['policy']['normalize'])} normalisations, "
        f"{len(corpus['policy']['select'])} sélections)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
