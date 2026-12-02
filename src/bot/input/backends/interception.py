"""Backend Interception : palier 3, pilote filtre noyau (spec 021, Phase 6).

Transitoire : sert à valider la chaîne, le keymap et la latence avant que la
carte RP2040 soit disponible. Jamais le chemin par défaut.

## Propriété de sûreté : on n'absorbe jamais les entrées physiques

L'API Interception (``interception.dll``, projet oblibenin) fonctionne par
*contextes* : un contexte auquel on pose un filtre reçoit les événements du
périphérique — et, ce faisant, les **retire** du flux. Si le code oublie de les
réinjecter, le clavier et la souris de l'utilisateur cessent de fonctionner.

Ce backend n'appelle donc **jamais** ``interception_set_filter`` : il crée un
contexte uniquement pour appeler ``interception_send``, qui injecte un
événement dans la pile du pilote comme s'il venait du périphérique. Aucun
événement physique n'est consommé, il n'y a donc rien à réinjecter et aucun
risque de blocage.

## Niveau

Le pilote filtre s'installe sous les hooks user-mode (``WH_KEYBOARD_LL``,
``WH_MOUSE_LL``) et sous le marqueur ``LLKHF_INJECTED``. Les événements envoyés
n'ont pas ``INTERCEPTION_KEY_INJECTED``. Cela reste du noyau : un driver qui
demande explicitement l'origine des événements peut encore les distinguer.

## Prérequis

Le pilote doit être installé avant le boot (``install-interception.exe
/install``, puis redémarrage) et ``interception.dll`` doit être sur le chemin de
recherche de la DLL. Les deux sont vérifiés à la construction ; leur absence
produit une erreur explicite, jamais un repli.
"""

from __future__ import annotations

import asyncio
import ctypes
import ctypes.wintypes as wintypes
import logging
import os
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

INTERCEPTION_KEYBOARD = 0
INTERCEPTION_MOUSE = 1

# États clavier.
KEY_UP = 0x01
KEY_E0 = 0x02
KEY_E1 = 0x04

# États souris (bitfield du même champ ``state``).
MOUSE_LEFT_DOWN = 0x001
MOUSE_LEFT_UP = 0x002
MOUSE_RIGHT_DOWN = 0x004
MOUSE_RIGHT_UP = 0x008
MOUSE_MIDDLE_DOWN = 0x010
MOUSE_MIDDLE_UP = 0x020
MOUSE_WHEEL = 0x400
MOUSE_HWHEEL = 0x800

# Drapeaux souris.
MOUSE_MOVE_ABSOLUTE = 0x01
MOUSE_VIRTUAL_DESKTOP = 0x02

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

#: Touches à préfixe E0 (flèches, Inser, Suppr, touches Windows, pavé).
_EXTENDED_VK = frozenset(
    {
        0x21,
        0x22,
        0x23,
        0x24,
        0x25,
        0x26,
        0x27,
        0x28,
        0x2D,
        0x2E,
        0x2C,
        0x5B,
        0x5C,
        0x5D,
        0x6F,
        0x90,
        0xA3,
        0xA5,
    }
)
#: Touches à préfixe E1 (Pause).
_E1_VK = frozenset({0x13})


class InterceptionKeyStroke(ctypes.Structure):
    _fields_ = [("code", wintypes.USHORT), ("state", wintypes.USHORT)]


class InterceptionMouseStroke(ctypes.Structure):
    _fields_ = [
        ("state", wintypes.USHORT),
        ("flags", wintypes.USHORT),
        ("rolling", wintypes.SHORT),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("information", wintypes.DWORD),
    ]


class _StrokeUnion(ctypes.Union):
    _fields_ = [("key", InterceptionKeyStroke), ("mouse", InterceptionMouseStroke)]


def find_interception_dll() -> str | None:
    """Cherche ``interception.dll`` à côté de l'exécutable et sur le PATH."""
    for folder in (os.getcwd(), os.path.dirname(os.path.abspath(__file__))):
        candidate = os.path.join(folder, "interception.dll")
        if os.path.isfile(candidate):
            return candidate
    return None


def _load_dll():
    path = find_interception_dll()
    try:
        if path:
            return ctypes.WinDLL(path)
        return ctypes.WinDLL("interception")
    except (AttributeError, OSError):
        return None


class InterceptionBackend:
    """Palier 3 : injection par ``interception_send``, sans filtrage."""

    def __init__(self, dll=None, *, strict: bool = True) -> None:
        self._dll = dll if dll is not None else _load_dll()
        self._context = None
        self._lock = threading.Lock()
        self._sent = 0
        self._keys_down: set[int] = set()
        self._button_mask = 0
        self._cursor = (0, 0)
        self._strict = bool(strict)
        if self._dll is not None:
            self._declare()

    # --- Chargement -------------------------------------------------------
    def _declare(self) -> None:
        dll = self._dll
        try:
            dll.interception_create_context.restype = ctypes.c_void_p
            dll.interception_create_context.argtypes = []
            dll.interception_destroy_context.argtypes = [ctypes.c_void_p]
            dll.interception_send.argtypes = [
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.POINTER(_StrokeUnion),
                ctypes.c_uint,
            ]
            dll.interception_send.restype = ctypes.c_uint
        except AttributeError:
            # Faux pilote de test : les signatures ne sont pas modifiables, et
            # n'ont pas besoin de l'être pour vérifier le comportement.
            logger.debug("INPUT_INTERCEPTION | signatures non applicables (double de test)")

    def _open(self) -> None:
        """Crée le contexte d'envoi. **Aucun filtre n'est posé** (voir module)."""
        if self._context is not None:
            return
        if self._dll is None:
            raise InputBackendError(
                "palier 'interception' indisponible : interception.dll introuvable. "
                "Installer le pilote (install-interception.exe /install) puis redemarrer, "
                "et placer interception.dll a cote de l'executable."
            )
        context = self._dll.interception_create_context()
        if not context:
            raise InputBackendError(
                "palier 'interception' indisponible : le pilote n'a pas cree de contexte "
                "(pilote non installe, ou service arrete)."
            )
        self._context = context
        logger.info("INPUT_INTERCEPTION | contexte cree (aucun filtre : entree physique intacte)")

    @property
    def available(self) -> bool:
        if self._dll is None:
            return False
        try:
            self._open()
        except InputBackendError:
            return False
        return True

    def health(self) -> BackendHealth:
        if self._dll is None:
            return BackendHealth(status=STATUS_UNAVAILABLE, detail="interception.dll introuvable")
        if self._context is None:
            return BackendHealth(
                status=STATUS_UNAVAILABLE, detail="contexte non ouvert (pilote absent ?)"
            )
        return BackendHealth(status=STATUS_OK, detail=f"interception {self._sent} evenements")

    # --- Envoi ------------------------------------------------------------
    def _send(self, device: int, strokes: list) -> None:
        self._open()
        array = (_StrokeUnion * len(strokes))()
        for index, stroke in enumerate(strokes):
            if device == INTERCEPTION_KEYBOARD:
                array[index].key = stroke
            else:
                array[index].mouse = stroke
        with self._lock:
            sent = int(self._dll.interception_send(self._context, device, array, len(strokes)))
        if sent != len(strokes):
            raise InputBackendError(
                f"interception_send incomplet : {sent}/{len(strokes)} evenements"
            )
        self._sent += sent

    def _scan_code(self, vk: int) -> int:
        """Code de scan matériel d'un code virtuel (0 si non mappé)."""
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            return int(user32.MapVirtualKeyW(int(vk), 0)) & 0xFF
        except Exception:
            return 0

    def _key_state(self, vk: int, down: bool) -> int:
        state = 0 if down else KEY_UP
        if vk in _EXTENDED_VK:
            state |= KEY_E0
        elif vk in _E1_VK:
            state |= KEY_E1
        return state

    def _key_stroke(self, vk: int, down: bool) -> InterceptionKeyStroke:
        scan = self._scan_code(vk)
        if not scan:
            raise InputBackendError(f"touche sans code de scan : 0x{int(vk):02X}")
        return InterceptionKeyStroke(scan, self._key_state(vk, down))

    def _absolute(self, x: int, y: int) -> tuple[int, int]:
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            left = int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
            top = int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
            width = max(1, int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)))
            height = max(1, int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)))
        except Exception:
            left, top, width, height = 0, 0, 1920, 1080
        rel_x = int(round((int(x) - left) * 65535 / max(1, width - 1)))
        rel_y = int(round((int(y) - top) * 65535 / max(1, height - 1)))
        return rel_x, rel_y

    def _mouse_move(self, x: int, y: int) -> InterceptionMouseStroke:
        rel_x, rel_y = self._absolute(x, y)
        return InterceptionMouseStroke(
            state=0,
            flags=MOUSE_MOVE_ABSOLUTE | MOUSE_VIRTUAL_DESKTOP,
            rolling=0,
            x=rel_x,
            y=rel_y,
            information=0,
        )

    # --- Contrat v1 -------------------------------------------------------
    async def move_to(self, x: int, y: int) -> None:
        self._cursor = (int(x), int(y))
        self._send(INTERCEPTION_MOUSE, [self._mouse_move(x, y)])

    async def press(self, vk: int) -> None:
        self._keys_down.add(int(vk))
        self._send(INTERCEPTION_KEYBOARD, [self._key_stroke(vk, down=True)])

    async def release(self, vk: int) -> None:
        self._keys_down.discard(int(vk))
        self._send(INTERCEPTION_KEYBOARD, [self._key_stroke(vk, down=False)])

    async def type_char(self, ch: str) -> bool:
        """Frappe par scan code : dépend du layout **de la cible**, donc pour un
        caractère non ASCII ou hors layout, préférer le palier HID ou la frappe
        par ``VkKeyScanEx`` côté appelant."""
        try:
            import win32api  # noqa: PLC0415 - dépendance Windows du palier 1
        except ImportError:
            return False
        try:
            scan = int(win32api.VkKeyScanEx(ch, win32api.GetKeyboardLayout()))
        except Exception:
            return False
        if scan == -1:
            return False
        vk = scan & 0xFF
        shifted = bool((scan >> 8) & 0x01)
        if shifted:
            await self.press(0x10)  # Shift
        await self.press(vk)
        await self.release(vk)
        if shifted:
            await self.release(0x10)
        return True

    # --- Contrat v2 -------------------------------------------------------
    async def button(self, mask: int, down: bool) -> None:
        states = {
            BUTTON_LEFT: (MOUSE_LEFT_DOWN, MOUSE_LEFT_UP),
            BUTTON_RIGHT: (MOUSE_RIGHT_DOWN, MOUSE_RIGHT_UP),
            BUTTON_MIDDLE: (MOUSE_MIDDLE_DOWN, MOUSE_MIDDLE_UP),
        }.get(int(mask))
        if states is None:
            raise InputBackendError(f"bouton inconnu : {mask}")
        if down:
            self._button_mask |= int(mask)
        else:
            self._button_mask &= ~int(mask)
        stroke = InterceptionMouseStroke(
            state=states[0] if down else states[1],
            flags=0,
            rolling=0,
            x=0,
            y=0,
            information=0,
        )
        self._send(INTERCEPTION_MOUSE, [stroke])

    async def mouse_down_abs(self, abs_x: int, abs_y: int) -> None:
        screen_x, screen_y = self._from_absolute(abs_x, abs_y)
        self._send(
            INTERCEPTION_MOUSE,
            [self._mouse_move(screen_x, screen_y), self._button_stroke(BUTTON_LEFT, True)],
        )

    async def mouse_up_abs(self, abs_x: int, abs_y: int) -> None:
        self._send(INTERCEPTION_MOUSE, [self._button_stroke(BUTTON_LEFT, False)])

    def _button_stroke(self, mask: int, down: bool) -> InterceptionMouseStroke:
        states = {
            BUTTON_LEFT: (MOUSE_LEFT_DOWN, MOUSE_LEFT_UP),
            BUTTON_RIGHT: (MOUSE_RIGHT_DOWN, MOUSE_RIGHT_UP),
            BUTTON_MIDDLE: (MOUSE_MIDDLE_DOWN, MOUSE_MIDDLE_UP),
        }[mask]
        return InterceptionMouseStroke(
            state=states[0] if down else states[1],
            flags=0,
            rolling=0,
            x=0,
            y=0,
            information=0,
        )

    def _from_absolute(self, abs_x: int, abs_y: int) -> tuple[int, int]:
        """Le contrat v1 fournit des coordonnées 0–65535 sur l'écran principal."""
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            width = max(1, int(user32.GetSystemMetrics(0)))
            height = max(1, int(user32.GetSystemMetrics(1)))
        except Exception:
            width, height = 1920, 1080
        return int(int(abs_x) * (width - 1) / 65535), int(int(abs_y) * (height - 1) / 65535)

    async def get_cursor_pos(self) -> tuple[int, int]:
        return self._cursor

    async def flush(self) -> None:
        await asyncio.sleep(0)

    async def close(self) -> None:
        """Relâche ce qui est encore enfoncé, puis détruit le contexte."""
        if self._context is not None:
            try:
                for vk in sorted(self._keys_down):
                    self._send(INTERCEPTION_KEYBOARD, [self._key_stroke(vk, down=False)])
                if self._button_mask:
                    self._send(INTERCEPTION_MOUSE, [self._button_stroke(BUTTON_LEFT, False)])
            except InputBackendError:
                pass
            finally:
                self._keys_down.clear()
                self._button_mask = 0
                if self._dll is not None:
                    self._dll.interception_destroy_context(self._context)
                self._context = None
