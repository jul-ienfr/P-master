"""Table caractère → usage HID (page 0x07) pour un layout de **cible** (spec 021).

Le firmware reste agnostique : il reçoit des usages HID et la cible applique
son propre layout clavier. Consequence : le mapping n'utilise **jamais**
``VkKeyScanEx`` de l'hôte, qui décrit un autre clavier que celui de la cible.

Un keymap est un fichier JSON :

```json
{
  "name": "azerty-fr",
  "description": "AZERTY français",
  "keys": {
    "1": {"usage": 30, "mods": 1},
    "a": {"usage": 20, "mods": 0}
  }
}
```

``usage`` est l'usage HID (page 0x07), ``mods`` un masque (1 = Shift gauche,
2 = Ctrl gauche, 4 = Alt gauche, 8 = GUI gauche). Un caractère absent du
keymap est **refusé explicitement** : jamais de substitution approximative.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from src.bot.input.contract import (
    MOD_LEFT_ALT,
    MOD_LEFT_CTRL,
    MOD_LEFT_GUI,
    MOD_LEFT_SHIFT,
)

logger = logging.getLogger(__name__)

#: Répertoire des keymaps versionnés.
KEYMAP_DIR = Path(__file__).resolve().parents[3] / "config" / "keymaps"

KEYMAP_AZERTY = "azerty"
KEYMAP_QWERTY = "qwerty"


class KeymapError(ValueError):
    """Keymap illisible ou caractère non mappé : l'action doit être refusée."""


@dataclass(frozen=True)
class KeyStroke:
    """Usage HID et modificateurs à envoyer pour un caractère."""

    usage: int
    mods: int = 0


@dataclass
class Keymap:
    name: str
    keys: dict[str, KeyStroke] = field(default_factory=dict)
    description: str = ""

    def __len__(self) -> int:
        return len(self.keys)

    def __contains__(self, char: str) -> bool:
        return char in self.keys

    def stroke(self, char: str) -> KeyStroke:
        """Retourne la frappe du caractère, ou lève ``KeymapError``."""
        try:
            return self.keys[char]
        except KeyError:
            raise KeymapError(
                f"caractere {char!r} absent du keymap '{self.name}' : action refusee "
                "(aucune substitution approximative)"
            ) from None

    def can_type(self, text: str) -> bool:
        return all(char in self.keys for char in text)

    def encode_text(self, text: str) -> list[tuple[KeyStroke, bool]]:
        """Suite ``(frappe, est_relachement)`` : mods, touche down, touche up,
        mods relâchés — dans un ordre stable et testable."""
        events: list[tuple[KeyStroke, bool]] = []
        for char in text:
            stroke = self.stroke(char)
            events.append((KeyStroke(stroke.usage, stroke.mods), True))
            events.append((stroke, False))
        return events

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "keys": {
                char: {"usage": stroke.usage, "mods": stroke.mods}
                for char, stroke in sorted(self.keys.items())
            },
        }


@dataclass(frozen=True)
class ModifierState:
    """État des modificateurs à envoyer autour d'une frappe."""

    mask: int = 0

    @property
    def shift(self) -> bool:
        return bool(self.mask & MOD_LEFT_SHIFT)

    @property
    def ctrl(self) -> bool:
        return bool(self.mask & MOD_LEFT_CTRL)

    @property
    def alt(self) -> bool:
        return bool(self.mask & MOD_LEFT_ALT)

    @property
    def gui(self) -> bool:
        return bool(self.mask & MOD_LEFT_GUI)


def parse_keymap(payload: dict, *, source: str = "<dict>") -> Keymap:
    """Construit un keymap depuis un dict ; lève ``KeymapError`` si invalide."""
    if not isinstance(payload, dict):
        raise KeymapError(f"keymap {source} : objet JSON attendu")
    name = str(payload.get("name") or Path(source).stem or "keymap")
    raw_keys = payload.get("keys")
    if not isinstance(raw_keys, dict) or not raw_keys:
        raise KeymapError(f"keymap '{name}' : table 'keys' vide ou absente")

    keys: dict[str, KeyStroke] = {}
    for char, raw in raw_keys.items():
        if not isinstance(char, str) or len(char) != 1:
            raise KeymapError(f"keymap '{name}' : cle {char!r} invalide (1 caractere attendu)")
        if isinstance(raw, int):
            raw = {"usage": raw, "mods": 0}
        if not isinstance(raw, dict):
            raise KeymapError(f"keymap '{name}' : entree {char!r} invalide")
        try:
            usage = int(raw["usage"])
            mods = int(raw.get("mods", 0))
        except (KeyError, TypeError, ValueError):
            raise KeymapError(f"keymap '{name}' : entree {char!r} sans usage entier") from None
        if not 0 <= usage <= 0xFF:
            raise KeymapError(f"keymap '{name}' : usage hors 0-255 pour {char!r}")
        if not 0 <= mods <= 0xFF:
            raise KeymapError(f"keymap '{name}' : mods hors 0-255 pour {char!r}")
        keys[char] = KeyStroke(usage, mods)
    return Keymap(name=name, keys=keys, description=str(payload.get("description") or ""))


def load_keymap(name_or_path: str | Path) -> Keymap:
    """Charge un keymap par nom (``azerty``) ou par chemin de fichier."""
    candidate = Path(str(name_or_path))
    if candidate.suffix.lower() == ".json" or candidate.is_absolute():
        path = candidate
    else:
        path = KEYMAP_DIR / f"{name_or_path}.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise KeymapError(f"keymap introuvable : {path}") from None
    except json.JSONDecodeError as error:
        raise KeymapError(f"keymap {path} : JSON invalide ({error})") from None
    return parse_keymap(payload, source=str(path))
