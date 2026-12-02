"""Simulateur de firmware RP2040 (spec 021, Phase 3).

Reproduit le comportement que le firmware C devra avoir, sans matériel :

- reçoit des trames (binaires, COBS ou pas) et les décode avec le même module
  de protocole que l'hôte ;
- **rejoue les macros à cadence fixe** sur une horloge virtuelle de 1 ms, ce qui
  permet de mesurer la gigue et le respect des ``dt_ms`` sans carte ;
- relâche tout sur ``RESET``, sur arrêt d'urgence et après ``heartbeat_ms``
  sans ``PING`` (watchdog) ;
- déduplique les commandes non idempotentes par séquence.

L'horloge est injectée (``clock``) : en test on avance le temps pas à pas, en
usage interactif on peut brancher ``time.monotonic``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from src.bot.input import protocol as proto

logger = logging.getLogger(__name__)

TICK_MS = 1
DEFAULT_BUFFER = 256
DEFAULT_HEARTBEAT_MS = 500


@dataclass
class _PendingStep:
    at_ms: int
    step: proto.MacroStep


@dataclass
class FirmwareState:
    """État observable du firmware simulé, pour les tests et les métriques."""

    cursor: tuple[int, int] = (0, 0)
    buttons: int = 0
    keys_down: set[int] = field(default_factory=set)
    mods_down: int = 0
    now_ms: int = 0
    received: int = 0
    duplicates: int = 0
    nacks: int = 0
    resets: int = 0
    watchdog_fired: int = 0
    macro_steps_executed: int = 0
    macro_late_ms: list[int] = field(default_factory=list)
    last_ping_ms: int = 0
    emergency_stop: bool = False

    @property
    def any_input_down(self) -> bool:
        return bool(self.buttons or self.keys_down or self.mods_down)


class FirmwareSim:
    """Firmware simulé : même contrat que le futur firmware C."""

    def __init__(
        self,
        *,
        heartbeat_ms: int = DEFAULT_HEARTBEAT_MS,
        buffer: int = DEFAULT_BUFFER,
        start_ms: int = 0,
    ) -> None:
        self.heartbeat_ms = int(heartbeat_ms)
        self.buffer = int(buffer)
        self.state = FirmwareState(now_ms=int(start_ms), last_ping_ms=int(start_ms))
        self._seq = proto.SequenceTracker()
        self._pending: list[_PendingStep] = []
        self._decoder = proto.StreamDecoder()
        self._outbox: list[proto.Frame] = []

    # --- Horloge ----------------------------------------------------------
    def advance(self, ms: int) -> list[proto.MacroStep]:
        """Avance l'horloge virtuelle et exécute les pas dus, à l'échéance."""
        executed: list[proto.MacroStep] = []
        target = self.state.now_ms + max(0, int(ms))
        while self._pending and self._pending[0].at_ms <= target:
            due = self._pending.pop(0)
            self.state.now_ms = max(self.state.now_ms, due.at_ms)
            self._apply(due.step)
            self.state.macro_steps_executed += 1
            self.state.macro_late_ms.append(max(0, self.state.now_ms - due.at_ms))
            executed.append(due.step)
        self.state.now_ms = target
        self._check_watchdog()
        return executed

    # --- Réception --------------------------------------------------------
    def feed_bytes(self, chunk: bytes) -> list[proto.Frame]:
        """Flux série : COBS + délimiteur zéro."""
        frames = []
        for raw in self._decoder.feed(chunk):
            frames.append(self.receive_raw(raw))
        return frames

    def receive_frame(self, frame: proto.Frame) -> proto.Frame | None:
        """Reçoit une trame déjà décodée ; retourne la réponse éventuelle."""
        return self._handle(frame)

    def receive_raw(self, raw: bytes) -> proto.Frame:
        """Décode puis traite une trame nue ; retourne l'ACK ou le NACK."""
        try:
            frame = proto.Frame.decode(raw)
        except proto.FrameError as error:
            self.state.nacks += 1
            return proto.Frame(proto.TYPE_NACK, 0, proto.encode_nack(0, error.nack_code))
        response = self._handle(frame)
        assert response is not None  # toutes les commandes répondent
        return response

    # --- Traitement -------------------------------------------------------
    def _handle(self, frame: proto.Frame) -> proto.Frame | None:
        self.state.received += 1
        if frame.type == proto.TYPE_PING:
            self.state.last_ping_ms = self.state.now_ms
            return proto.Frame(proto.TYPE_ACK, frame.seq)
        if self.state.emergency_stop and frame.type in proto.NON_IDEMPOTENT:
            self.state.nacks += 1
            return proto.Frame(
                proto.TYPE_NACK, frame.seq, proto.encode_nack(frame.seq, proto.NACK_EMERGENCY_STOP)
            )
        if frame.type in proto.NON_IDEMPOTENT and self._seq.is_duplicate(frame.seq):
            self.state.duplicates += 1
            return proto.Frame(proto.TYPE_ACK, frame.seq)
        try:
            self._execute(frame)
        except proto.FrameError as error:
            self.state.nacks += 1
            return proto.Frame(
                proto.TYPE_NACK, frame.seq, proto.encode_nack(frame.seq, error.nack_code)
            )
        return proto.Frame(proto.TYPE_ACK, frame.seq)

    def _execute(self, frame: proto.Frame) -> None:
        ftype = frame.type
        if ftype == proto.TYPE_MOVE_ABS:
            x, y = proto.decode_move_abs(frame.payload)
            self.state.cursor = self._clamp_abs(x, y)
        elif ftype == proto.TYPE_MOVE_REL:
            dx, dy = proto.decode_move_rel(frame.payload)
            x, y = self.state.cursor
            self.state.cursor = (x + dx, y + dy)
        elif ftype == proto.TYPE_BUTTON:
            mask, down = proto.decode_button(frame.payload)
            self.state.buttons = (
                (self.state.buttons | mask) if down else (self.state.buttons & ~mask)
            )
        elif ftype == proto.TYPE_KEY:
            usage, modifiers, down = proto.decode_key(frame.payload)
            if down:
                self.state.keys_down.add(usage)
                self.state.mods_down |= modifiers
            else:
                self.state.keys_down.discard(usage)
                self.state.mods_down &= ~modifiers
        elif ftype == proto.TYPE_MACRO:
            macro = proto.Macro.decode(frame.payload)
            self._schedule(macro)
        elif ftype == proto.TYPE_RESET:
            self.release_all()
        elif ftype in (proto.TYPE_HELLO, proto.TYPE_ACK, proto.TYPE_NACK, proto.TYPE_STATS):
            return
        else:
            raise proto.FrameError(f"type non executable : {ftype}", proto.NACK_UNKNOWN_TYPE)

    def _schedule(self, macro: proto.Macro) -> None:
        if len(self._pending) + len(macro.steps) > self.buffer:
            raise proto.FrameError("tampon de macro plein", proto.NACK_BUSY)
        at = self.state.now_ms
        for step in macro.steps:
            at += max(0, int(step.dt_ms))
            self._pending.append(_PendingStep(at, step))
        self._pending.sort(key=lambda pending: pending.at_ms)

    @staticmethod
    def _clamp_abs(x: int, y: int) -> tuple[int, int]:
        return (max(0, min(32767, int(x))), max(0, min(32767, int(y))))

    def _apply(self, step: proto.MacroStep) -> None:
        if step.kind == proto.STEP_MOVE_ABS:
            self.state.cursor = self._clamp_abs(step.a, step.b)
        elif step.kind == proto.STEP_MOVE_REL:
            dx = self._signed16(step.a)
            dy = self._signed16(step.b)
            x, y = self.state.cursor
            self.state.cursor = (x + dx, y + dy)
        elif step.kind == proto.STEP_BUTTON:
            mask, down = step.a & 0xFF, bool(step.b)
            self.state.buttons = (
                (self.state.buttons | mask) if down else (self.state.buttons & ~mask)
            )
        elif step.kind == proto.STEP_KEY:
            usage = step.a & 0xFF
            modifiers = (step.a >> 8) & 0xFF
            if step.b:
                self.state.keys_down.add(usage)
                self.state.mods_down |= modifiers
            else:
                self.state.keys_down.discard(usage)
                self.state.mods_down &= ~modifiers
        elif step.kind == proto.STEP_PAUSE:
            return

    @staticmethod
    def _signed16(value: int) -> int:
        value &= 0xFFFF
        return value - 0x10000 if value & 0x8000 else value

    # --- Sûreté -----------------------------------------------------------
    def release_all(self) -> None:
        """Relâche touches, modificateurs et boutons — idempotent."""
        self.state.keys_down.clear()
        self.state.mods_down = 0
        self.state.buttons = 0
        self.state.resets += 1

    def _check_watchdog(self) -> None:
        if self.state.now_ms - self.state.last_ping_ms > self.heartbeat_ms:
            if self.state.any_input_down or self._pending:
                self.release_all()
                self._pending.clear()
                self.state.watchdog_fired += 1

    def emergency_stop(self) -> None:
        """Arrêt d'urgence : tout est relâché et aucune commande ne passe plus."""
        self.state.emergency_stop = True
        self.release_all()
        self._pending.clear()
        self._decoder.reset()

    def clear_emergency_stop(self) -> None:
        self.state.emergency_stop = False

    # --- Télémétrie -------------------------------------------------------
    def stats(self) -> dict:
        late = self.state.macro_late_ms
        return {
            "received": self.state.received,
            "duplicates": self.state.duplicates,
            "nacks": self.state.nacks,
            "resets": self.state.resets,
            "watchdog_fired": self.state.watchdog_fired,
            "macro_steps": self.state.macro_steps_executed,
            "macro_late_max_ms": max(late) if late else 0,
            "macro_late_p95_ms": _percentile(late, 0.95),
            "pending": len(self._pending),
            "cursor": self.state.cursor,
            "buttons": self.state.buttons,
            "keys_down": sorted(self.state.keys_down),
        }


def _percentile(values: list[int], q: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return int(ordered[index])
