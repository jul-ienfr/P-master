from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from src.bot.runtime_types import CanonicalTableState

try:  # spec 020 — la classification vit en Rust ; repli Python conservé
    import postflop_solver_py as _native_state

    _NATIVE_STATE_AVAILABLE = hasattr(_native_state, "strategy_validate_state")
except ImportError:  # pragma: no cover - dépend du build maturin
    _native_state = None
    _NATIVE_STATE_AVAILABLE = False

logger = logging.getLogger(__name__)


def _native_state_validation_available() -> bool:
    return _NATIVE_STATE_AVAILABLE and _native_state is not None


@dataclass(frozen=True)
class PokerStateValidationResult:
    state: str
    reasons: tuple[str, ...]
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "reasons": list(self.reasons),
            "metadata": dict(self.metadata),
        }


class PokerStateValidator:
    def validate(self, canonical_state: CanonicalTableState) -> PokerStateValidationResult:
        """Classifie l'état canonique (spec 020).

        Le calcul vit en Rust ; le Python forme le résultat et ses métadonnées.
        """
        board = tuple(canonical_state.board or ())
        hero_cards = tuple(canonical_state.hero_cards or ())
        legal_actions = tuple(canonical_state.legal_actions or ())
        pot = float(canonical_state.pot or 0.0)
        street = str(canonical_state.street or "IDLE")

        decision = None
        if _native_state_validation_available():
            try:
                decision = list(
                    _native_state.strategy_validate_state(
                        len(board),
                        street,
                        len(hero_cards),
                        pot,
                        len(legal_actions),
                        len(canonical_state.action_buttons or ()),
                        float(canonical_state.state_confidence or 0.0),
                    )
                )
            except Exception as exc:  # pragma: no cover - défense en profondeur
                logger.warning("Validation d'état native indisponible, repli : %s", exc)
                decision = None
        if decision is None:
            state, reasons = self._validate_python(canonical_state)
        else:
            state, reasons = decision[0], tuple(decision[1:])

        return PokerStateValidationResult(
            state=state,
            reasons=tuple(reasons),
            metadata={
                "street": street,
                "board_count": len(board),
                "hero_cards_count": len(hero_cards),
                "pot": pot,
                "legal_action_count": len(legal_actions),
            },
        )

    def _validate_python(self, canonical_state: CanonicalTableState) -> tuple:
        """Repli Python — sémantique identique au module Rust."""
        reasons: list[str] = []
        board = tuple(canonical_state.board or ())
        hero_cards = tuple(canonical_state.hero_cards or ())
        legal_actions = tuple(canonical_state.legal_actions or ())
        pot = float(canonical_state.pot or 0.0)
        street = str(canonical_state.street or "IDLE")

        if len(board) not in (0, 3, 4, 5):
            reasons.append("board_count_invalid")

        expected_street = {0: "PREFLOP", 3: "FLOP", 4: "TURN", 5: "RIVER"}.get(len(board))
        if expected_street and street not in {expected_street, "SHOWDOWN", "IDLE"}:
            reasons.append("street_board_mismatch")

        if hero_cards and len(hero_cards) != 2:
            reasons.append("hero_cards_unconfirmed")

        if board and pot <= 0.0:
            reasons.append("missing_postflop_pot")

        if pot < 0.0:
            reasons.append("negative_pot")

        if legal_actions and not canonical_state.action_buttons:
            reasons.append("legal_actions_without_buttons")

        if any(
            reason
            in {
                "board_count_invalid",
                "street_board_mismatch",
                "hero_cards_unconfirmed",
                "negative_pot",
            }
            for reason in reasons
        ):
            state = "hard_invalid"
        elif reasons:
            state = "soft_invalid"
        elif float(canonical_state.state_confidence or 0.0) < 0.6:
            state = "degraded_valid"
        else:
            state = "fully_valid"

        return state, reasons
