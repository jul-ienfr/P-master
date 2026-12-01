"""Tests du disjoncteur de session branché dans la boucle runtime (spec 016).

Ces tests vérifient le raccord, pas le moteur : le calcul des limites est
couvert par `tests/test_bankroll.py`. Ici on prouve que la boucle alimente le
`SessionManager` avec des valeurs réelles et s'arrête proprement quand une
limite est franchie.
"""

import asyncio
import sys
import types
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.session_manager import SessionManager
from src.runtime.loop import RuntimeLoop

FRAME = np.zeros((40, 60, 3), dtype=np.uint8)


class FakeDB:
    def __init__(self):
        self.connected = False
        self.closed = False

    async def connect(self):
        self.connected = True

    async def close(self):
        self.closed = True


class OneFrameCamera:
    """Rend une frame puis s'arrête, sauf si la boucle s'arrête avant."""

    def __init__(self):
        self.controller = None
        self.started = False
        self.stopped = False
        self.frames_served = 0

    def start(self, region=None, hwnd=None):
        self.started = True

    def stop(self):
        self.stopped = True

    def get_latest_frame(self):
        self.frames_served += 1
        if self.frames_served > 1:
            if self.controller is not None:
                self.controller.is_running = False
            return None
        return FRAME


def _hero(current_stack=100.0):
    return types.SimpleNamespace(is_hero=True, current_stack=current_stack, has_button=False)


def _make_controller(session_manager, hero_stack=100.0, events=None, big_blind=2):
    events = events if events is not None else []
    tracker = types.SimpleNamespace(
        players={"hero": _hero(hero_stack)},
        update_from_vision=None,
        current_hand_actions=[],
        hero_cards=[],
        get_effective_stack=lambda: hero_stack,
    )

    async def _update_from_vision(_payload):
        return None

    tracker.update_from_vision = _update_from_vision

    canonical_state = types.SimpleNamespace(
        hero_cards=("Ah", "Kd"),
        legal_actions=("CHECK", "BET"),
        street="PREFLOP",
        spot_id="live:PREFLOP:session-test",
        pot=1.5,
        board=(),
        players=(),
        action_buttons=(),
        state_confidence=0.9,
        metadata={},
        to_dict=lambda: {"street": "PREFLOP"},
        to_tracker_payload=lambda: {"street": "PREFLOP"},
    )

    async def _run_decision_gate_flow(**_kwargs):
        return {"gate_result": types.SimpleNamespace(allowed=True)}

    async def _process_frame(_frame):
        return types.SimpleNamespace(action_buttons=[], hero_cards=[])

    action_controller = types.SimpleNamespace(
        hwnd=None,
        profile=None,
        resolve_big_blind=lambda: big_blind,
    )

    controller = types.SimpleNamespace(
        db=FakeDB(),
        camera=OneFrameCamera(),
        action_controller=action_controller,
        runtime_api_port=8005,
        is_running=False,
        _publish_runtime_bridge_state=lambda force=False: None,
        _start_runtime_api_process=lambda: None,
        _stop_runtime_api_process=lambda: None,
        _push_runtime_event=lambda kind, message, **context: events.append(
            (kind, message, context)
        ),
        _persist_runtime_metrics_snapshot=lambda force=False: None,
        _refresh_capture_region=lambda force=False: (0, 0, 100, 100),
        _set_loop_stage=lambda stage, publish=False: None,
        _process_bridge_commands=lambda: None,
        _operator_action_mode=lambda: "ready",
        _process_frame=_process_frame,
        _convert_state_for_tracker=lambda state, frame: canonical_state,
        _build_resolved_runtime_state=lambda state: canonical_state,
        _handle_stale_live_frame=lambda canonical_state, frame_age_s: None,
        _build_gate_tracker_snapshot=lambda canonical_state: {"street": "FLOP"},
        _resolve_live_decision_context=lambda canonical_state: (
            types.SimpleNamespace(name="villain", has_button=False),
            50.0,
        ),
        _run_decision_gate_flow=_run_decision_gate_flow,
        _clear_live_decision_summary=lambda canonical_state: None,
        _clear_live_execution_guard=lambda: None,
        tracker=tracker,
        _build_tracker_snapshot=lambda tracker_data: {"street": "FLOP"},
        _record_runtime_transition=lambda snapshot: None,
        _log_loop_timing=lambda **kwargs: None,
        _max_live_frame_age_s=1.0,
        _log_live_details=lambda canonical_state, state: None,
        _push_incident=lambda *a, **k: events.append(("incident", a, k)),
        _get_live_loop_sleep_interval=lambda actionable_spot: 0.0,
        last_tracker_snapshot={},
        last_canonical_spot_snapshot=None,
        pixel_probe=None,
        observation_dataset=None,
        hitl=None,
        _debounce_state_hash=None,
        _debounce_start_time=0.0,
        _live_debounce_stable_window_s=0.0,
        frame_pipeline=types.SimpleNamespace(_read_live_pot_fast=lambda frame, pot_box: {}),
        session_manager=session_manager,
    )
    controller.camera.controller = controller
    return controller


def test_session_limits_initialise_bankroll_and_big_blind_from_runtime_state():
    """La session est amorcée avec le stack du héros et la BB résolue par le site."""
    session_manager = SessionManager()
    assert session_manager.starting_bankroll == 0.0

    controller = _make_controller(session_manager, hero_stack=250.0, big_blind=5)
    asyncio.run(RuntimeLoop(controller, session_manager=session_manager).run())

    assert session_manager.starting_bankroll == 250.0
    assert session_manager.current_bankroll == 250.0
    assert session_manager.big_blind_amount == 5.0


def test_session_limits_trigger_stop_loss_and_shutdown():
    """Un stop-loss franchi arrête la boucle et pousse un événement dédié."""
    events = []
    session_manager = SessionManager(stop_loss_buyins=3.0)
    # Bankroll de départ 100, BB 1 → 1 cave = 100. Un stack héros de 50 = −0.5 cave.
    # On force la limite basse pour un test déterministe : −0.4 cave.
    session_manager.limits = type(session_manager.limits)(
        max_hours=session_manager.limits.max_hours,
        stop_loss_buyins=0.4,
        stop_win_buyins=session_manager.limits.stop_win_buyins,
        max_hands_per_day=session_manager.limits.max_hands_per_day,
    )

    controller = _make_controller(session_manager, hero_stack=50.0, events=events, big_blind=1)
    runtime_loop = RuntimeLoop(controller, session_manager=session_manager)
    # Le premier frame amorce la session à 50 ; on simule une perte ensuite.
    session_manager.initialize_session(100.0, 1.0)
    session_manager.update_bankroll_from_state(50.0, 1.0)

    asyncio.run(runtime_loop.run())

    assert session_manager.is_active is False
    assert "Stop-Loss" in session_manager.shutdown_reason
    assert controller.is_running is False
    assert any(
        kind == "lifecycle" and message == "session_stopped" for kind, message, _context in events
    )


def test_session_limits_trigger_on_session_duration():
    """La durée de session est mesurée depuis l'horloge du SessionManager."""
    session_manager = SessionManager()
    session_manager.initialize_session(100.0, 1.0)
    session_manager.start_time = datetime.now() - timedelta(hours=5)

    controller = _make_controller(session_manager, hero_stack=100.0, big_blind=1)
    asyncio.run(RuntimeLoop(controller, session_manager=session_manager).run())

    assert session_manager.is_active is False
    assert "Durée de session" in session_manager.shutdown_reason
    assert controller.is_running is False


def test_session_limits_stay_quiet_within_thresholds():
    """Sous les seuils, la boucle n'arrête rien et la session reste active."""
    session_manager = SessionManager()
    controller = _make_controller(session_manager, hero_stack=100.0, big_blind=2)

    asyncio.run(RuntimeLoop(controller, session_manager=session_manager).run())

    assert session_manager.is_active is True
    assert session_manager.shutdown_reason == ""


def test_check_session_limits_without_session_manager_is_a_noop():
    """Sans SessionManager (rejeux, tests de boucle), le hook ne lève pas."""
    controller = types.SimpleNamespace()
    runtime_loop = RuntimeLoop(controller, session_manager=None)

    assert runtime_loop._check_session_limits() is False
