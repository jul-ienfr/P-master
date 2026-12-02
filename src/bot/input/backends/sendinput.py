"""Backend SendInput : palier 2 de l'échelle d'injection (spec 021).

Remplace ``mouse_event`` / ``keybd_event`` par ``SendInput`` :

- **lot atomique** : les événements d'une même image de mouvement partent en
  un seul appel, ce qui rend la cadence indépendante de l'ordonnanceur entre
  deux appels système ;
- **scan codes** (``KEYEVENTF_SCANCODE``) plutôt que codes virtuels : la
  disposition clavier est appliquée par la cible, comme pour un vrai clavier ;
- **coordonnées absolues normalisées** sur le bureau virtuel entier
  (``MOUSEEVENTF_VIRTUALDESK``), pas seulement l'écran principal ;
- **touches étendues** (flèches, Inser, Suppr…) marquées
  ``KEYEVENTF_EXTENDEDKEY``.

Le marqueur ``LLMHF_INJECTED`` subsiste : ``SendInput`` reste un appel
user-mode. Ce palier ne prétend donc pas être matériel ; il supprime la gigue
et prépare la comparaison chiffrée avec le palier HID.

La mémoire des ``INPUT`` est allouée hors du GC Python (``SendInput`` copie le
tableau pendant l'appel) et les appels sont sérialisés par un verrou, car
``SendInput`` insère dans une file globale partagée par le processus.
"""

from __future__ import annotations

import asyncio
import ctypes
import ctypes.wintypes as wintypes
import logging
import threading

from src.bot.input.contract import (
    BUTTON_LEFT,
    BUTTON_MIDDLE,
    BUTTON_RIGHT,
    STATUS_OK,
    STATUS_UNAVAILABLE,
    BackendHealth,
    InputBackendError,
)

logger = logging.getLogger(__name__)

# --- Constantes Win32 (user32) ------------------------------------------------
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_UNICODE = 0x0004

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
SM_SWAPBUTTON = 23

ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

#: Touches étendues (E0) les plus courantes ; le reste est traité en standard.
_EXTENDED_VK = frozenset(
    {
        0x21,  # PRIOR / Page Up
        0x22,  # NEXT / Page Down
        0x23,  # END
        0x24,  # HOME
        0x25,  # LEFT
        0x26,  # UP
        0x27,  # RIGHT
        0x28,  # DOWN
        0x2D,  # INSERT
        0x2E,  # DELETE
        0x5B,  # LWIN
        0x5C,  # RWIN
        0x5D,  # APPS
        0x90,  # NUMLOCK
        0x2C,  # SNAPSHOT
        0x6F,  # DIVIDE (pavé numérique)
    }
)


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _make_user32():
    """Charge user32 et déclare ``SendInput`` (retourne None hors Windows)."""
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
    except (AttributeError, OSError):
        return None
    user32.SendInput.argtypes = [
        wintypes.UINT,
        ctypes.POINTER(INPUT),
        ctypes.c_int,
    ]
    user32.SendInput.restype = wintypes.UINT
    return user32


class SendInputBackend:
    """Palier 2 : injection par lots atomiques ``SendInput``."""

    def __init__(self, user32=None, *, extended_vk: frozenset[int] | None = None) -> None:
        self._user32 = user32 if user32 is not None else _make_user32()
        self._extended_vk = extended_vk if extended_vk is not None else _EXTENDED_VK
        self._lock = threading.Lock()
        self._buttons_down = 0
        self._keys_down: set[int] = set()
        self._cursor = (0, 0)
        self._sent_batches = 0
        self._sent_events = 0

    # --- Capacités --------------------------------------------------------
    @property
    def available(self) -> bool:
        return self._user32 is not None

    def health(self) -> BackendHealth:
        if not self.available:
            return BackendHealth(status=STATUS_UNAVAILABLE, detail="user32.SendInput indisponible")
        return BackendHealth(
            status=STATUS_OK,
            detail=f"sendinput {self._sent_batches} lots / {self._sent_events} evenements",
        )

    # --- Bas niveau -------------------------------------------------------
    def _require_user32(self):
        """Garde fail-closed : jamais d'accès à user32 absent."""
        if self._user32 is None:
            raise InputBackendError("SendInput indisponible sur cette machine (Windows requis)")
        return self._user32

    def _send(self, events: list[INPUT]) -> None:
        """Envoie un lot ; lève si Windows en refuse une partie."""
        if not events:
            return
        user32 = self._require_user32()
        array = (INPUT * len(events))(*events)
        with self._lock:
            sent = int(user32.SendInput(len(events), array, ctypes.sizeof(INPUT)))
        if sent != len(events):
            last_error = ctypes.get_last_error()
            raise InputBackendError(
                f"SendInput incomplet : {sent}/{len(events)} evenements (erreur {last_error})"
            )
        self._sent_batches += 1
        self._sent_events += sent

    def _virtual_desk(self) -> tuple[int, int, int, int]:
        get_metrics = self._require_user32().GetSystemMetrics
        return (
            int(get_metrics(SM_XVIRTUALSCREEN)),
            int(get_metrics(SM_YVIRTUALSCREEN)),
            int(get_metrics(SM_CXVIRTUALSCREEN)),
            int(get_metrics(SM_CYVIRTUALSCREEN)),
        )

    def _to_absolute(self, x: int, y: int) -> tuple[int, int]:
        """Projette des pixels écran sur la plage absolue du bureau virtuel."""
        left, top, width, height = self._virtual_desk()
        width = max(1, width)
        height = max(1, height)
        rel_x = int(round((int(x) - left) * 65535 / max(1, width - 1)))
        rel_y = int(round((int(y) - top) * 65535 / max(1, height - 1)))
        return rel_x, rel_y

    @staticmethod
    def _mouse_event(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> INPUT:
        event = INPUT(type=INPUT_MOUSE)
        event.mi = MOUSEINPUT(dx, dy, data, flags, 0, 0)
        return event

    def _key_event(self, vk: int, down: bool) -> INPUT:
        """Construit une frappe : scan code prioritaire, VK en repli."""
        vk = int(vk)
        scan = int(self._user32.MapVirtualKeyW(vk, 0)) if self._user32 is not None else 0
        flags = 0
        if not down:
            flags |= KEYEVENTF_KEYUP
        if scan:
            flags |= KEYEVENTF_SCANCODE
        if vk in self._extended_vk:
            flags |= KEYEVENTF_EXTENDEDKEY
        event = INPUT(type=INPUT_KEYBOARD)
        event.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
        return event

    # --- Contrat v1 -------------------------------------------------------
    async def move_to(self, x: int, y: int) -> None:
        """Mouvement absolu en **un seul** événement (pas de téléportation
        distincte : le curseur saute à la destination en une image)."""
        rel_x, rel_y = self._to_absolute(x, y)
        self._cursor = (int(x), int(y))
        self._send(
            [
                self._mouse_event(
                    MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
                    rel_x,
                    rel_y,
                )
            ]
        )

    async def move_batch(self, points: list[tuple[int, int]]) -> None:
        """Envoie **toute** une courbe en un seul appel : la cadence ne dépend
        plus du nombre d'appels système, seulement du rendu côté cible."""
        if not points:
            return
        events = []
        for x, y in points:
            rel_x, rel_y = self._to_absolute(x, y)
            events.append(
                self._mouse_event(
                    MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
                    rel_x,
                    rel_y,
                )
            )
        self._cursor = (int(points[-1][0]), int(points[-1][1]))
        self._send(events)

    async def move_rel(self, dx: int, dy: int) -> None:
        """Déplacement **relatif** (sans ``MOUSEEVENTF_ABSOLUTE``).

        Utilisé par l'asservissement (spec 021, T034) : le delta est appliqué
        par le système, sans conversion en coordonnées absolues du bureau
        virtuel — donc indépendant de la géométrie multi-écran.
        """
        cursor_x, cursor_y = self._cursor
        self._cursor = (cursor_x + int(dx), cursor_y + int(dy))
        self._send([self._mouse_event(MOUSEEVENTF_MOVE, int(dx), int(dy))])

    async def press(self, vk: int) -> None:
        self._keys_down.add(int(vk))
        self._send([self._key_event(vk, down=True)])

    async def release(self, vk: int) -> None:
        self._keys_down.discard(int(vk))
        self._send([self._key_event(vk, down=False)])

    async def type_char(self, ch: str) -> bool:
        """Frappe un caractère par son point de code Unicode (``VK_PACKET``).

        Indépendant de la disposition clavier : la cible reçoit le caractère
        exact, y compris sur un layout AZERTY depuis un hôte QWERTY.
        """
        if len(ch) != 1:
            return False
        code = ord(ch)
        down = INPUT(type=INPUT_KEYBOARD)
        down.ki = KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0)
        up = INPUT(type=INPUT_KEYBOARD)
        up.ki = KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
        self._send([down, up])
        return True

    # --- Boutons et curseur ----------------------------------------------
    # Attention : ``mouse_down_abs``/``mouse_up_abs`` reçoivent des coordonnées
    # DÉJÀ normalisées (0–65535 sur l'écran principal), comme le faisait
    # ``mouse_event`` historique — pas des pixels. Ne pas appliquer
    # ``MOUSEEVENTF_VIRTUALDESK`` ici, sinon la plage serait réinterprétée sur
    # le bureau virtuel entier et le clic atterrirait ailleurs.
    async def mouse_down_abs(self, abs_x: int, abs_y: int) -> None:
        self._buttons_down |= BUTTON_LEFT
        self._send(
            [
                self._mouse_event(
                    MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE,
                    int(abs_x),
                    int(abs_y),
                ),
                self._mouse_event(MOUSEEVENTF_LEFTDOWN),
            ]
        )

    async def mouse_up_abs(self, abs_x: int, abs_y: int) -> None:
        self._buttons_down &= ~BUTTON_LEFT
        self._send(
            [
                self._mouse_event(
                    MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE,
                    int(abs_x),
                    int(abs_y),
                ),
                self._mouse_event(MOUSEEVENTF_LEFTUP),
            ]
        )

    async def button(self, mask: int, down: bool) -> None:
        flags = {
            BUTTON_LEFT: (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
            BUTTON_RIGHT: (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
            BUTTON_MIDDLE: (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
        }.get(int(mask))
        if flags is None:
            raise InputBackendError(f"bouton inconnu : {mask}")
        if down:
            self._buttons_down |= int(mask)
        else:
            self._buttons_down &= ~int(mask)
        self._send([self._mouse_event(flags[0] if down else flags[1])])

    async def get_cursor_pos(self) -> tuple[int, int]:
        point = wintypes.POINT()
        if self._user32 is not None and self._user32.GetCursorPos(ctypes.byref(point)):
            self._cursor = (int(point.x), int(point.y))
        return self._cursor

    async def flush(self) -> None:
        """Aucun tampon côté backend : le lot est déjà parti."""
        await asyncio.sleep(0)

    async def close(self) -> None:
        """Relâche tout ce qui serait encore enfoncé (fail-closed)."""
        events = []
        for vk in sorted(self._keys_down):
            events.append(self._key_event(vk, down=False))
        if self._buttons_down:
            events.append(self._mouse_event(MOUSEEVENTF_LEFTUP))
        self._keys_down.clear()
        self._buttons_down = 0
        if events:
            self._send(events)
