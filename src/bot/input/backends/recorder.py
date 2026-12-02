"""RecorderBackend : enregistre les primitives du contrat pour les tests.

Sert à deux usages (spec 021, Phase 1) :

- tests unitaires : vérifier qu'un call-site émet exactement la suite de
  primitives attendue, sans toucher au bureau ;
- rejeu : capturer une séquence réelle puis la rejouer dans un test.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from src.bot.input.contract import STATUS_OK, BackendHealth


@dataclass
class RecordedCall:
    method: str
    args: list = field(default_factory=list)


class RecorderBackend:
    """Backend d'injection factice, enregistre chaque primitive (contrat v1)."""

    def __init__(self) -> None:
        self.calls: list[RecordedCall] = []
        self._cursor = (0, 0)

    async def move_to(self, x: int, y: int) -> None:
        self._cursor = (int(x), int(y))
        self.calls.append(RecordedCall("move_to", [int(x), int(y)]))

    async def move_rel(self, dx: int, dy: int) -> None:
        cursor_x, cursor_y = self._cursor
        self._cursor = (cursor_x + int(dx), cursor_y + int(dy))
        self.calls.append(RecordedCall("move_rel", [int(dx), int(dy)]))

    async def press(self, vk: int) -> None:
        self.calls.append(RecordedCall("press", [int(vk)]))

    async def release(self, vk: int) -> None:
        self.calls.append(RecordedCall("release", [int(vk)]))

    async def type_char(self, ch: str) -> bool:
        self.calls.append(RecordedCall("type_char", [str(ch)]))
        return True

    async def get_cursor_pos(self) -> tuple[int, int]:
        return self._cursor

    async def mouse_down_abs(self, abs_x: int, abs_y: int) -> None:
        self.calls.append(RecordedCall("mouse_down_abs", [int(abs_x), int(abs_y)]))

    async def mouse_up_abs(self, abs_x: int, abs_y: int) -> None:
        self.calls.append(RecordedCall("mouse_up_abs", [int(abs_x), int(abs_y)]))

    def health(self) -> BackendHealth:
        return BackendHealth(status=STATUS_OK, detail="recorder")

    # --- Rejeu ------------------------------------------------------------
    def names(self) -> list[str]:
        """Suite des méthodes appelées, dans l'ordre."""
        return [call.method for call in self.calls]

    def to_dict(self) -> dict:
        return {"version": 1, "calls": [asdict(call) for call in self.calls]}

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return target

    @classmethod
    def from_dict(cls, payload: dict) -> RecorderBackend:
        recorder = cls()
        for raw_call in payload.get("calls", []):
            recorder.calls.append(
                RecordedCall(str(raw_call["method"]), list(raw_call.get("args") or []))
            )
        return recorder

    @classmethod
    def load(cls, path: str | Path) -> RecorderBackend:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    async def replay(self, target) -> None:
        """Rejoue la séquence enregistrée sur un autre backend."""
        for call in self.calls:
            method = getattr(target, call.method, None)
            if method is None:
                raise AttributeError(f"backend cible sans méthode '{call.method}'")
            result = method(*call.args)
            if hasattr(result, "__await__"):
                await result
