"""Tests de l'asservissement relatif (spec 021, T034).

Tout est vérifié sur un écran **simulé** : aucun bureau, aucune capture, aucun
matériel. C'est ce qui rend la propriété mesurable en CI — l'asservissement est
précisément la partie qui doit être juste avant d'exister en topologie distante.
"""

from __future__ import annotations

import asyncio
import dataclasses
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.input.servoing import (  # noqa: E402
    RelativeServo,
    ServoConfig,
    ServoResult,
    converged_within,
    make_scaled_screen,
)


def test_converges_when_the_screen_applies_the_delta_exactly():
    observe, move_rel, log = make_scaled_screen((0, 0))
    servo = RelativeServo(ServoConfig(gain=1.0, tolerance_px=1.0))

    result = servo.converge(observe, move_rel, (100, 60))

    assert result.converged is True
    assert result.final_error_px <= 1.0
    assert len(log) >= 1


def test_converges_despite_a_scale_factor():
    """Un facteur 0.5 doit être rattrapé : c'est le cas DPI / lien distant."""
    observe, move_rel, _log = make_scaled_screen((0, 0), scale=0.5)
    servo = RelativeServo(ServoConfig(gain=0.7, tolerance_px=4.0, max_iterations=12))

    result = servo.converge(observe, move_rel, (200, 100))

    assert result.converged is True, result
    assert converged_within(result, 4.0)


def test_absorbs_capture_latency():
    """Une capture en retard d'une frame ne doit pas faire osciller la boucle."""
    observe, move_rel, _log = make_scaled_screen((0, 0), scale=0.8, latency_frames=1)
    servo = RelativeServo(ServoConfig(gain=0.6, tolerance_px=6.0, max_iterations=15))

    result = servo.converge(observe, move_rel, (150, 150))

    assert result.converged is True, result


def test_gives_up_when_the_cursor_does_not_move():
    """Curseur insensible : la boucle doit sortir, pas tourner sans fin."""
    servo = RelativeServo(ServoConfig(tolerance_px=2.0, max_iterations=5))
    calls = {"n": 0}

    def observe():
        calls["n"] += 1
        return (0, 0)

    def move_rel(dx, dy):
        return None

    result = servo.converge(observe, move_rel, (500, 500))

    assert result.converged is False
    assert result.iterations <= 5
    assert calls["n"] <= 6  # une observation par itération, plus la sortie


def test_reports_unreadable_position():
    servo = RelativeServo()

    def observe():
        return None

    result = servo.converge(observe, lambda dx, dy: None, (10, 10))

    assert result.converged is False
    assert result.reason == "position_illisible"
    assert result.iterations == 0


def test_exhausts_iterations_and_says_so():
    """Cible hors d'atteinte avec un gain minuscule : échec explicite nommé."""
    observe, move_rel, _log = make_scaled_screen((0, 0))
    servo = RelativeServo(ServoConfig(gain=0.01, tolerance_px=0.5, max_iterations=3))

    result = servo.converge(observe, move_rel, (10_000, 10_000))

    assert result.converged is False
    assert result.reason == "iterations_epuisees"
    assert result.iterations == 3


def test_steps_are_bounded():
    observe, move_rel, log = make_scaled_screen((0, 0))
    servo = RelativeServo(ServoConfig(gain=1.0, max_step_px=50, tolerance_px=1.0))

    servo.converge(observe, move_rel, (1000, 0))

    assert log
    assert all(abs(dx) <= 50 and abs(dy) <= 50 for dx, dy in log)


def test_negative_origin_multi_screen():
    """Un écran à origine négative (config multi-écran) se traite par deltas."""
    observe, move_rel, _log = make_scaled_screen((-1920, -300))
    servo = RelativeServo(ServoConfig(gain=1.0, tolerance_px=2.0))

    result = servo.converge(observe, move_rel, (-1800, -250))

    assert result.converged is True
    assert converged_within(result, 2.0)


def test_async_loop_agrees_with_sync_loop():
    """Les deux boucles partagent `decide` : elles ne peuvent pas diverger.

    La boucle asynchrone est celle du runtime ; si elle divergeait de la
    synchrone (celle des tests purs), le comportement réel ne serait plus
    celui qu'on a vérifié.
    """
    servo = RelativeServo(ServoConfig(gain=0.7, tolerance_px=4.0, max_iterations=12))

    observe_sync, move_sync, _ = make_scaled_screen((0, 0), scale=0.5)
    sync_result = servo.converge(observe_sync, move_sync, (200, 100))

    observe_async, move_async, _ = make_scaled_screen((0, 0), scale=0.5)

    async def run_async():
        async def mover(dx, dy):
            move_async(dx, dy)

        return await servo.converge_async(observe_async, mover, (200, 100))

    async_result = asyncio.run(run_async())

    assert async_result.converged == sync_result.converged
    assert async_result.steps == sync_result.steps
    assert async_result.reason == sync_result.reason


def test_async_loop_reports_the_same_failures():
    servo = RelativeServo(ServoConfig(gain=0.01, tolerance_px=0.5, max_iterations=3))
    observe, move, _ = make_scaled_screen((0, 0))

    async def run_async():
        async def mover(dx, dy):
            move(dx, dy)

        return await servo.converge_async(observe, mover, (10_000, 10_000))

    result = asyncio.run(run_async())

    assert result.converged is False
    assert result.reason == "iterations_epuisees"


def test_config_rejects_invalid_values():
    with pytest.raises(ValueError):
        ServoConfig(gain=0.0)
    with pytest.raises(ValueError):
        ServoConfig(gain=1.5)
    with pytest.raises(ValueError):
        ServoConfig(max_iterations=0)
    with pytest.raises(ValueError):
        ServoConfig(tolerance_px=-1)


def test_result_is_immutable_and_self_describing():
    observe, move_rel, _log = make_scaled_screen((0, 0))
    result = RelativeServo().converge(observe, move_rel, (50, 50))

    assert isinstance(result, ServoResult)
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.converged = True  # type: ignore[misc]
