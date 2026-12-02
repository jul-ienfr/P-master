"""Backend Win32 : palier 1 de l'échelle d'injection (spec 021).

Comportement **strictement identique** à l'historique
(``SetCursorPos`` / ``mouse_event`` / ``keybd_event``) : ce module ne change
aucun timing, aucun appel système, seulement l'emplacement du code.

Point d'injection des tests : la suite existante remplace ``win32api`` et
``win32con`` sur le module ``src.bot.action_controller``
(``monkeypatch.setattr("src.bot.action_controller.win32api", ...)``). Pour ne
rien casser, ces deux modules sont résolus **à l'appel**, en priorité depuis
``src.bot.action_controller`` quand il est chargé, sinon depuis ce module.
C'est volontairement le seul point de compatibilité avec les tests historiques.
"""

from __future__ import annotations

import asyncio
import logging
import sys

import win32api
import win32con

logger = logging.getLogger(__name__)

_HOST_MODULE = "src.bot.action_controller"


def _win32api():
    module = sys.modules.get(_HOST_MODULE)
    if module is not None and hasattr(module, "win32api"):
        return module.win32api
    return win32api


def _win32con():
    module = sys.modules.get(_HOST_MODULE)
    if module is not None and hasattr(module, "win32con"):
        return module.win32con
    return win32con


class Win32Backend:
    """Encapsulation des appels Win32 — déplacement pur, aucun changement de timing."""

    async def move_to(self, x: int, y: int) -> None:
        _win32api().SetCursorPos((int(x), int(y)))

    async def press(self, vk: int) -> None:
        _win32api().keybd_event(int(vk), 0, 0, 0)

    async def release(self, vk: int) -> None:
        _win32api().keybd_event(int(vk), 0, _win32con().KEYEVENTF_KEYUP, 0)

    async def get_cursor_pos(self) -> tuple[int, int]:
        return _win32api().GetCursorPos()

    async def mouse_down_abs(self, abs_x: int, abs_y: int) -> None:
        w32con = _win32con()
        _win32api().mouse_event(
            w32con.MOUSEEVENTF_ABSOLUTE | w32con.MOUSEEVENTF_LEFTDOWN,
            int(abs_x),
            int(abs_y),
            0,
            0,
        )

    async def mouse_up_abs(self, abs_x: int, abs_y: int) -> None:
        w32con = _win32con()
        _win32api().mouse_event(
            w32con.MOUSEEVENTF_ABSOLUTE | w32con.MOUSEEVENTF_LEFTUP,
            int(abs_x),
            int(abs_y),
            0,
            0,
        )

    async def type_char(self, ch: str) -> bool:
        """Frappe complète d'un caractère, shift-state de VkKeyScanEx géré."""
        api, con = _win32api(), _win32con()
        try:
            scan = int(api.VkKeyScanEx(ch, api.GetKeyboardLayout()))
        except Exception:
            scan = -1
        if scan == -1:
            logger.warning("SEND_TEXT | caractere non mappe sur ce layout : %r", ch)
            return False
        vk_code = scan & 0xFF
        needs_shift = bool((scan >> 8) & 0x01)
        if needs_shift:
            await self.press(con.VK_SHIFT)
        await self.press(vk_code)
        # Maintien naturel minimal de la touche.
        await asyncio.sleep(0.01)
        await self.release(vk_code)
        if needs_shift:
            await self.release(con.VK_SHIFT)
        return True
