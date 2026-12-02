"""Backend HID hôte : palier 4, périphérique USB réel (spec 021, Phase 4).

Assemble les briques déjà testées sans matériel :

- ``protocol`` : trames, macros horodatées, séquence ;
- ``transport`` : série / HID brut / UDP, avec redécouverte ;
- ``calibration`` : projection écran → plage HID, refus si périmée ;
- ``keymap`` : texte → usages HID selon le layout de la cible.

Règles de sûreté :

- **aucun repli** : un lien rompu rend le backend ``unavailable`` et lève ;
  la porte d'action bloquera, elle ne cliquera pas ailleurs ;
- **relâchement systématique** avant toute erreur : touches et boutons actifs
  sont envoyés en release, sinon le watchdog du firmware s'en charge ;
- **numéro de séquence monotone** sur les commandes non idempotentes, pour que
  la déduplication du firmware fonctionne ;
- ``type_text`` refuse **avant envoi** un caractère absent du keymap.
"""

from __future__ import annotations

import asyncio
import logging
import time

from src.bot.input import protocol as proto
from src.bot.input.calibration import Calibration
from src.bot.input.contract import (
    BUTTON_LEFT,
    STATUS_DEGRADED,
    STATUS_OK,
    STATUS_UNAVAILABLE,
    BackendHealth,
    InputBackendError,
)
from src.bot.input.keymap import Keymap, KeymapError
from src.bot.input.transport import Transport, TransportError

logger = logging.getLogger(__name__)


class HidBackend:
    """Palier 4 : pilote une carte RP2040 par le protocole ``PK``."""

    def __init__(
        self,
        transport: Transport,
        *,
        calibration: Calibration | None = None,
        keymap: Keymap | None = None,
        ack_timeout_s: float = 0.05,
        retries: int = 3,
    ) -> None:
        self._transport = transport
        self._calibration = calibration
        self._keymap = keymap
        self._ack_timeout_s = float(ack_timeout_s)
        self._retries = max(1, int(retries))
        self._seq = 0
        self._status = STATUS_OK
        self._detail = ""
        self._pending_keys: set[tuple[int, int]] = set()  # (usage, mods)
        self._button_mask = 0
        self._last_pixel: tuple[int, int] = (0, 0)
        self._latencies_ms: list[float] = []
        self._sent = 0
        self._nacks = 0

    # --- État -------------------------------------------------------------
    @property
    def name(self) -> str:
        return f"hid/{self._transport.name}"

    def health(self) -> BackendHealth:
        return BackendHealth(
            status=self._status,
            detail=self._detail
            or f"{self._sent} trames sur {getattr(self._transport, 'name', '?')}",
            latency_ms_p50=_percentile(self._latencies_ms, 0.50),
            latency_ms_p95=_percentile(self._latencies_ms, 0.95),
            latency_ms_p99=_percentile(self._latencies_ms, 0.99),
        )

    def _fail(self, detail: str) -> None:
        self._status = STATUS_UNAVAILABLE
        self._detail = detail

    def _require_usable(self) -> None:
        if self._status == STATUS_UNAVAILABLE:
            raise InputBackendError(f"backend HID indisponible : {self._detail}")

    # --- Séquence / échange ----------------------------------------------
    def _next_seq(self) -> int:
        self._seq = (self._seq % 0xFFFF) + 1
        return self._seq

    def _exchange(self, frame: proto.Frame) -> proto.Frame:
        """Envoie une trame et attend son ACK/NACK, avec retry borné."""
        last_error = ""
        for _attempt in range(self._retries):
            started = time.monotonic()
            try:
                self._transport.send(frame)
            except TransportError as error:
                last_error = str(error)
                continue
            deadline = started + self._ack_timeout_s
            while time.monotonic() < deadline:
                try:
                    frames = self._transport.poll()
                except (TransportError, proto.FrameError) as error:
                    last_error = str(error)
                    frames = []
                for response in frames:
                    if response.seq == frame.seq and response.type in (
                        proto.TYPE_ACK,
                        proto.TYPE_NACK,
                    ):
                        self._latencies_ms.append((time.monotonic() - started) * 1000.0)
                        if len(self._latencies_ms) > 512:
                            del self._latencies_ms[:256]
                        self._sent += 1
                        if response.type == proto.TYPE_NACK:
                            self._nacks += 1
                        return response
                time.sleep(0.001)
        self._fail(f"pas d'ACK apres {self._retries} tentatives ({last_error or 'timeout'})")
        raise InputBackendError(self._detail)

    def _command(self, ftype: int, payload: bytes = b"") -> None:
        """Commande sans effet idempotent attendu : NACK explicite = erreur."""
        self._require_usable()
        frame = proto.Frame(ftype, self._next_seq(), payload)
        response = self._exchange(frame)
        if response.type == proto.TYPE_NACK:
            _, code = proto.decode_nack(response.payload)
            raise InputBackendError(
                f"firmware a refuse {frame.name} : {proto.NACK_REASONS.get(code, code)}"
            )

    # --- Contrat v1 (écrasé, coordonnées en pixels écran) -----------------
    def _project(self, x: int, y: int) -> tuple[int, int]:
        if self._calibration is None:
            raise InputBackendError("aucune calibration HID : action refusee")
        return self._calibration.to_hid(int(x), int(y))

    async def move_to(self, x: int, y: int) -> None:
        """Déplacement absolu (pixels écran → plage HID)."""
        hid_x, hid_y = self._project(x, y)
        self._last_pixel = (int(x), int(y))
        self._command(proto.TYPE_MOVE_ABS, proto.encode_move_abs(hid_x, hid_y))

    async def move_batch(self, points: list[tuple[int, int]]) -> None:
        """Envoie toute une courbe en **une macro** : cadence fixe côté carte."""
        if not points:
            return
        macro = proto.Macro()
        first = True
        previous_ms = 0
        for index, (x, y) in enumerate(points):
            hid_x, hid_y = self._project(x, y)
            # Cadence cible : 60 Hz si l'appelant n'a pas fourni d'horodatage.
            target_ms = int(index * 1000 / 60)
            dt = 0 if first else max(0, min(255, target_ms - previous_ms))
            macro.move_abs(dt, hid_x, hid_y)
            previous_ms += dt
            first = False
        self._command(proto.TYPE_MACRO, macro.encode())

    async def press(self, vk: int) -> None:
        await self.key(int(vk), 0, down=True)

    async def release(self, vk: int) -> None:
        await self.key(int(vk), 0, down=False)

    async def type_char(self, ch: str) -> bool:
        return await self.type_text(ch)

    # --- Contrat v2 -------------------------------------------------------
    async def move_abs(self, screen_x: int, screen_y: int) -> None:
        await self.move_to(screen_x, screen_y)

    async def move_rel(self, dx: int, dy: int) -> None:
        self._command(proto.TYPE_MOVE_REL, proto.encode_move_rel(int(dx), int(dy)))

    async def button(self, mask: int, down: bool) -> None:
        self._command(proto.TYPE_BUTTON, proto.encode_button(int(mask), down))
        if down:
            self._button_mask |= int(mask)
        else:
            self._button_mask &= ~int(mask)

    async def key(self, usage: int, modifiers: int, down: bool) -> None:
        self._command(proto.TYPE_KEY, proto.encode_key(int(usage), int(modifiers), down))
        pair = (int(usage), int(modifiers))
        if down:
            self._pending_keys.add(pair)
        else:
            self._pending_keys.discard(pair)

    async def type_text(self, text: str) -> bool:
        """Frappe un texte selon le keymap de la cible ; refuse avant envoi."""
        if self._keymap is None:
            raise InputBackendError("aucun keymap HID : frappe refusee")
        missing = [char for char in text if not self._keymap.can_type(char)]
        if missing:
            raise KeymapError(
                f"caracteres absents du keymap '{self._keymap.name}' : {''.join(missing)!r} "
                "— action refusee avant envoi"
            )
        for char in text:
            stroke = self._keymap.stroke(char)
            await self.key(stroke.usage, stroke.mods, down=True)
            await self.key(stroke.usage, stroke.mods, down=False)
        return True

    async def mouse_down_abs(self, abs_x: int, abs_y: int) -> None:
        """Compatibilité Win32 : coordonnées déjà projetées en HID logique ? Non.

        ``ActionController`` fournit des pixels écran dans ce contrat v1 ; on
        projette donc comme ``move_to`` pour rester cohérent.
        """
        await self.move_to(int(abs_x), int(abs_y))
        await self.button(BUTTON_LEFT, down=True)

    async def mouse_up_abs(self, abs_x: int, abs_y: int) -> None:
        await self.button(BUTTON_LEFT, down=False)

    async def get_cursor_pos(self) -> tuple[int, int]:
        """Dernière position projetée connue (le firmware ne la renvoie pas)."""
        return self._last_pixel

    async def flush(self) -> None:
        await asyncio.sleep(0)

    async def close(self) -> None:
        """Relâche tout ce qui est encore enfoncé, puis ferme le lien."""
        if self._status != STATUS_UNAVAILABLE:
            try:
                for usage, modifiers in list(self._pending_keys):
                    await self.key(usage, modifiers, down=False)
                if self._button_mask:
                    await self.button(self._button_mask, down=False)
            except InputBackendError:
                pass
        try:
            self._transport.close()
        except Exception:  # pragma: no cover - fermeture best effort
            pass
        self._status = STATUS_UNAVAILABLE
        self._detail = "ferme"

    # --- Diagnostics ------------------------------------------------------
    def degraded(self, detail: str) -> None:
        """Marque le backend dégradé (latence haute) sans le couper."""
        self._status = STATUS_DEGRADED
        self._detail = detail


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return round(float(ordered[index]), 3)
