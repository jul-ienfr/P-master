"""Asservissement de position en mode relatif (spec 021, T034).

Le mode relatif (`move_rel`) est le seul qui fonctionne en **topologie
distante** (machine séparée) et sur les configurations multi-écran où la plage
absolue HID ne correspond pas à la géométrie réelle : la carte bouge le curseur
d'un delta, et personne ne connaît la position absolue résultante.

L'idée est donc de fermer la boucle sur un **signal observable** — la position
du curseur relue dans la capture — au lieu de supposer que le delta demandé est
le delta obtenu. Un facteur d'échelle (DPI, écran, latence du lien) est absorbé
par un gain < 1 que l'asservissement rattrape en quelques itérations.

Ce module ne dépend d'aucune capture : l'observateur et le déplacement sont
injectés. Il est donc testable sur un écran simulé, ce que fait
`tests/test_input_servoing.py`.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol


class PositionObserver(Protocol):
    """Relit la position du curseur (dans la capture), ou ``None`` si illisible."""

    def __call__(self) -> tuple[int, int] | None:  # pragma: no cover - interface
        ...


class RelativeMover(Protocol):
    """Déplace le curseur d'un delta relatif."""  # noqa: D401

    def __call__(self, dx: int, dy: int) -> None:  # pragma: no cover - interface
        ...


class AsyncRelativeMover(Protocol):
    """Déplace le curseur d'un delta relatif, en attendant l'effet."""  # noqa: D401

    def __call__(self, dx: int, dy: int):  # pragma: no cover - interface
        ...


@dataclass(frozen=True)
class ServoResult:
    """Issue d'une boucle : position atteinte, ou raison de l'échec."""

    converged: bool
    iterations: int
    final_error_px: float
    steps: tuple[tuple[int, int], ...]
    reason: str = ""


@dataclass(frozen=True)
class ServoConfig:
    """Paramètres de la boucle d'asservissement."""

    tolerance_px: float = 6.0
    max_iterations: int = 8
    gain: float = 0.7
    max_step_px: int = 400
    min_step_px: int = 1

    def __post_init__(self) -> None:
        if self.tolerance_px < 0:
            raise ValueError("tolerance_px doit être >= 0")
        if self.max_iterations < 1:
            raise ValueError("max_iterations doit être >= 1")
        if not 0.0 < self.gain <= 1.0:
            raise ValueError("gain doit être dans ]0, 1]")
        if self.max_step_px < 1:
            raise ValueError("max_step_px doit être >= 1")


@dataclass(frozen=True)
class ServoDecision:
    """Décision pour une observation donnée : soit on a fini, soit on bouge."""

    done: bool
    reason: str
    step: tuple[int, int] | None
    error_px: float
    observed: tuple[int, int] | None = None


def _clamp_step(value: float, limit: int) -> int:
    """Borne un pas, sans le réduire à zéro quand il reste utile."""
    rounded = int(round(value))
    if rounded > limit:
        return limit
    if rounded < -limit:
        return -limit
    return rounded


class RelativeServo:
    """Asservit la position du curseur sur une cible observée.

    L'objet est sans état : `decide` est une fonction pure de l'observation, et
    `converge` (synchrone) / `converge_async` (attend chaque déplacement) ne
    font que la répéter. Un asservissement qui garderait un état interne
    deviendrait faux après un changement d'écran — c'est pourquoi il n'en a pas.

    Les deux boucles partagent `decide` : la version asynchrone ne peut donc
    pas diverger de la synchrone, ce qu'un test vérifie.
    """

    def __init__(self, config: ServoConfig | None = None) -> None:
        self.config = config or ServoConfig()

    def plan_step(self, observed: tuple[int, int], target: tuple[int, int]) -> tuple[int, int]:
        """Pas relatif à appliquer, borné et amorti par le gain."""
        dx = (target[0] - observed[0]) * self.config.gain
        dy = (target[1] - observed[1]) * self.config.gain
        return (
            _clamp_step(dx, self.config.max_step_px),
            _clamp_step(dy, self.config.max_step_px),
        )

    @staticmethod
    def error(observed: tuple[int, int], target: tuple[int, int]) -> float:
        return math.hypot(target[0] - observed[0], target[1] - observed[1])

    def decide(self, observed: tuple[int, int] | None, target: tuple[int, int]) -> ServoDecision:
        """Une étape de décision : observer, comparer, décider de bouger ou non."""
        if observed is None:
            return ServoDecision(True, "position_illisible", None, float("inf"), None)

        error_px = self.error(observed, target)
        if error_px <= self.config.tolerance_px:
            return ServoDecision(True, "", None, error_px, observed)

        step = self.plan_step(observed, target)
        if abs(step[0]) < self.config.min_step_px and abs(step[1]) < self.config.min_step_px:
            # Cible hors de portée du pas minimal : insister ne servirait à rien.
            return ServoDecision(True, "pas_minimal_atteint", None, error_px, observed)

        return ServoDecision(False, "", step, error_px, observed)

    def converge(
        self,
        observe: PositionObserver,
        move_rel: RelativeMover,
        target: tuple[int, int],
    ) -> ServoResult:
        """Boucle synchrone : observer → corriger → observer, jusqu'à tolérance.

        Le déplacement est appliqué **avant** l'observation suivante : c'est
        l'appelant qui garantit que `move_rel` a pris effet (backend synchrone,
        ou test à écran simulé sain).
        """
        steps: list[tuple[int, int]] = []
        final_error = float("inf")
        reason = "iterations_epuisees"

        for _ in range(self.config.max_iterations):
            decision = self.decide(observe(), target)
            final_error = decision.error_px
            if decision.done:
                reason = decision.reason
                break
            assert decision.step is not None
            move_rel(*decision.step)
            steps.append(decision.step)

        return ServoResult(
            converged=bool(not reason),
            iterations=len(steps),
            final_error_px=final_error,
            steps=tuple(steps),
            reason=reason,
        )

    async def converge_async(
        self,
        observe: PositionObserver,
        move_rel: AsyncRelativeMover,
        target: tuple[int, int],
    ) -> ServoResult:
        """Boucle asynchrone : **attend** l'effet de chaque pas avant d'observer.

        Un backend réel est asynchrone. Planifier le déplacement sans l'attendre
        ferait observer une position périmée à chaque tour : la boucle
        empilerait alors ses pas et dépasserait la cible. C'est le
        renseignement que ce test a apporté — la boucle ouverte est un défaut,
        pas une optimisation.
        """
        steps: list[tuple[int, int]] = []
        final_error = float("inf")
        reason = "iterations_epuisees"

        for _ in range(self.config.max_iterations):
            decision = self.decide(observe(), target)
            final_error = decision.error_px
            if decision.done:
                reason = decision.reason
                break
            assert decision.step is not None
            await move_rel(*decision.step)
            steps.append(decision.step)

        return ServoResult(
            converged=bool(not reason),
            iterations=len(steps),
            final_error_px=final_error,
            steps=tuple(steps),
            reason=reason,
        )


def converged_within(result: ServoResult, tolerance_px: float) -> bool:
    """Vérifie qu'un résultat a réellement atteint la tolérance demandée."""
    return bool(result.converged and result.final_error_px <= tolerance_px)


def make_scaled_screen(
    start: tuple[int, int],
    scale: float = 1.0,
    latency_frames: int = 0,
) -> tuple[Callable[[], tuple[int, int]], Callable[[int, int], None], list[tuple[int, int]]]:
    """Écran simulé : renvoie ``(observer, mover, journal_des_pas)``.

    ``scale`` modélise un facteur d'échelle entre le delta demandé et le delta
    obtenu (DPI, topologie distante). ``latency_frames`` modélise une capture en
    retard : la position n'est visible qu'après N observations. Ces deux défauts
    sont exactement ceux que l'asservissement doit absorber.

    Sert aux tests et à l'étalonnage hors matériel.
    """
    state: dict[str, object] = {"pos": start, "queue": [], "log": []}
    log: list[tuple[int, int]] = state["log"]  # type: ignore[assignment]

    def observe() -> tuple[int, int]:
        queue = state["queue"]
        current = state["pos"]
        assert isinstance(current, tuple)
        queue.append(current)  # type: ignore[union-attr]
        if latency_frames > 0 and len(queue) > latency_frames:  # type: ignore[arg-type]
            stale = queue.pop(0)  # type: ignore[union-attr]
            return stale  # type: ignore[return-value]
        return current  # type: ignore[return-value]

    def mover(dx: int, dy: int) -> None:
        pos = state["pos"]
        assert isinstance(pos, tuple)
        x = int(round(pos[0] + dx * scale))
        y = int(round(pos[1] + dy * scale))
        state["pos"] = (x, y)
        log.append((dx, dy))

    return observe, mover, log
