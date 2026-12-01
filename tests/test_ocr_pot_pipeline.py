"""Tests de non-régression de la chaîne OCR hybride (spec 017).

Deux défauts corrigés sont verrouillés ici :

- T009 : le repli de lecture du pot ne doit jamais accepter une valeur que le
  validateur rejette (il lisait auparavant le montant brut, sans consensus ni
  quarantaine, et pouvait écraser une valeur validée).
- T010 : `last_pot_value` doit être remis à zéro au changement de main, sinon
  le validateur anti-chute rejette le pot de blindes de la main suivante et le
  pot reste figé sur la main précédente.
"""

import sys
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.runtime.frame_pipeline import FramePipeline
from src.vision.models import DetectionResult, TableState


class _FakeOcrEngine:
    """Moteur OCR factice : renvoie un texte et une confiance fixes."""

    def __init__(self, value: float | None, confidence: float = 0.95, text: str | None = None):
        self.value = value
        self.confidence = confidence
        self.text = text if text is not None else ("" if value is None else str(int(value)))

    def read_and_parse_amount(self, crop):
        return self.value

    def get_metadata(self):
        return {
            "loaded_engines": ["rapidocr"],
            "selected_engine": "rapidocr",
            "selected_text": self.text,
            "selected_confidence": self.confidence,
        }


def _pipeline(controller_overrides):
    controller = types.SimpleNamespace(
        last_pot_value=0.0,
        last_pot_crop=None,
        _last_pot_ocr_at=0.0,
        **controller_overrides,
    )
    return FramePipeline(controller), controller


def _pot_state():
    return TableState(
        pots=[DetectionResult(class_name="pot_area", confidence=0.0, bbox=(40, 20, 80, 40))],
        metadata={"runtime_geometry": {"regions": {"pot": [30.0, 10.0, 90.0, 50.0]}}},
    )


def test_pot_fallback_rejects_a_value_the_validator_refuses():
    """T009 — une valeur incohérente (chute > 50 %) ne doit pas passer par le repli."""
    engine = _FakeOcrEngine(value=10.0, confidence=0.99, text="10")
    pipeline, controller = _pipeline(
        {
            "amount_ocr": engine,
            # La voie principale échoue : on force le repli.
            "numeric_reader": None,
            "_read_live_pot_fast": lambda frame, pot_box: None,
        }
    )
    # Pot de référence à 1000 : 10 est une chute implausible.
    controller.last_pot_value = 1000.0

    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    frame[:, ::2] = 255

    state = pipeline._try_update_cached_fast_pot(frame, _pot_state())

    # Le validateur rejette : le repli ne doit rien promouvoir.
    assert (
        "observed_pot_fast" not in state.metadata
        or float(state.metadata["observed_pot_fast"].get("value") or 0.0) != 10.0
    )


def test_pot_fallback_accepts_a_plausible_value_through_numeric_reader():
    """T009 — une valeur plausible passe, mais par NumericReader (consensus inclus)."""
    engine = _FakeOcrEngine(value=120.0, confidence=0.97, text="120")
    pipeline, controller = _pipeline(
        {
            "amount_ocr": engine,
            "numeric_reader": None,
            "_read_live_pot_fast": lambda frame, pot_box: None,
        }
    )
    controller.last_pot_value = 100.0

    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    frame[:, ::2] = 255

    state = pipeline._try_update_cached_fast_pot(frame, _pot_state())

    assert "observed_pot_fast" in state.metadata
    assert float(state.metadata["observed_pot_fast"]["value"]) == 120.0


def test_pot_fallback_never_uses_a_raw_read_without_validation():
    """T009 — sans NumericReader ni moteur, le repli ne fabrique aucune valeur."""
    pipeline, _controller = _pipeline(
        {
            "amount_ocr": None,
            "numeric_reader": None,
            "_read_live_pot_fast": lambda frame, pot_box: None,
        }
    )

    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    state = pipeline._try_update_cached_fast_pot(frame, _pot_state())

    assert "observed_pot_fast" not in state.metadata


def test_reset_for_new_hand_clears_last_pot_value():
    """T010 — le pot de la main précédente ne doit pas servir de référence."""
    from src.bot.table_tracker import TableTracker

    class _StubDB:
        async def record_observed_hand(self, *_args, **_kwargs):
            return None

        async def update_player_action(self, *_args, **_kwargs):
            return None

    controller = types.SimpleNamespace(last_pot_value=540.0, last_pot_crop="crop")
    tracker = TableTracker(_StubDB(), controller=controller)

    tracker.reset_for_new_hand()

    assert controller.last_pot_value == 0.0
    assert controller.last_pot_crop is None


def test_small_new_hand_pot_is_accepted_after_reset():
    """T010 — après reset, un petit pot de blindes n'est plus rejeté comme une chute."""
    from src.vision.numeric_validator import NumericValidator

    validator = NumericValidator()
    # Sans reset : 3 contre 540 est rejeté comme chute implausible.
    rejected = validator.validate_pot(540.0, 3.0)
    assert rejected.valid is False

    # Avec reset (previous = 0), la même valeur est acceptée.
    accepted = validator.validate_pot(0.0, 3.0)
    assert accepted.valid is True
