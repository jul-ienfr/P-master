"""Branchement de l'asservissement dans le contrôleur (spec 021, T034).

Ces tests vérifient le **raccord**, pas la boucle (couverte par
`tests/test_input_servoing.py`) : le contrôleur doit exiger `move_rel`, et le
déplacement doit réellement passer par le backend injecté.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.action_controller import ActionController
from src.bot.input.backends.recorder import RecorderBackend
from src.bot.input.servoing import ServoConfig


class _NoRelativeBackend:
    """Backend qui n'expose pas ``move_rel`` : doit être refusé."""

    async def move_to(self, x, y):
        pass


def _controller(backend) -> ActionController:
    controller = object.__new__(ActionController)
    controller.backend = backend
    controller.window_title = ""
    controller.site_profiles = {}
    controller.profile = None
    return controller


def test_controller_refuses_a_backend_without_move_rel():
    controller = _controller(_NoRelativeBackend())

    with pytest.raises(TypeError, match="move_rel"):
        asyncio.run(controller.move_relative_to(10, 10, lambda: (0, 0)))


def test_controller_drives_the_injected_backend():
    backend = RecorderBackend()
    controller = _controller(backend)

    # Écran simulé : chaque observation voit la position que le backend a
    # accumulée. Le backend réel étant asynchrone, on laisse la boucle tourner
    # entre deux observations.
    def observe():
        return backend._cursor

    async def scenario():
        result = await controller.move_relative_to(
            30, 20, observe, config=ServoConfig(gain=1.0, tolerance_px=1.0)
        )
        # Laisse les tâches move_rel planifiées s'exécuter.
        for _ in range(20):
            await asyncio.sleep(0)
            if result.converged and backend._cursor == (30, 20):
                break
        return result

    result = asyncio.run(scenario())

    moved = [call for call in backend.calls if call.method == "move_rel"]
    assert moved, "aucun déplacement relatif enregistré"
    assert backend._cursor == (30, 20)
    assert result.converged is True
