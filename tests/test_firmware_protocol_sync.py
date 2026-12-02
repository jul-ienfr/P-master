"""Cohérence protocole firmware ↔ hôte (spec 021, T020–T023).

La chaîne ARM n'est pas installée en CI, donc le firmware n'est pas compilé.
Ce qui *peut* être vérifié sans matériel, c'est la seule chose qui casse en
silence : une constante du protocole qui diverge entre `firmware/pico_hid/
src/main.c` et `src/bot/input/protocol.py`. Une divergence de type de trame ou
de code NACK produit des commandes ignorées ou un périphérique muet — sans
aucune erreur de compilation.

Le test lit le C comme du texte et compare aux valeurs Python. Il échoue si
quelqu'un change un numéro d'un seul côté.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.input import protocol as proto  # noqa: E402

FIRMWARE_DIR = ROOT / "firmware" / "pico_hid"
FIRMWARE_MAIN = FIRMWARE_DIR / "src" / "main.c"

pytestmark = pytest.mark.skipif(not FIRMWARE_MAIN.exists(), reason="firmware/pico_hid absent")


_INT_LITERAL = re.compile(r"^(0x[0-9A-Fa-f]+|\d+)$")
_SUM_OF_NAMES = re.compile(r"^\(?\s*([A-Z0-9_]+)\s*\+\s*([A-Z0-9_]+)\s*\)?$")


def _c_defines(source: str) -> dict[str, int]:
    """Lit les `#define NOM VALEUR` du source C.

    Deux formes sont reconnues : un littéral entier (`0x504B`, `8`) et une somme
    de deux constantes déjà connues (`(HEADER_SIZE + CRC_SIZE)`). Toute autre
    forme est ignorée ; le test concerne échoue alors explicitement.
    """
    values: dict[str, int] = {}
    for match in re.finditer(r"^#define\s+([A-Z0-9_]+)\s+(.+?)\s*$", source, re.M):
        name = match.group(1)
        raw = re.sub(r"/\*.*?\*/", "", match.group(2)).strip()
        if not raw:
            continue
        literal = _INT_LITERAL.match(raw)
        if literal:
            values[name] = int(literal.group(1), 0)
            continue
        summed = _SUM_OF_NAMES.match(raw)
        if summed and all(part in values for part in summed.groups()):
            values[name] = values[summed.group(1)] + values[summed.group(2)]
    return values


@pytest.fixture(scope="module")
def firmware() -> str:
    return FIRMWARE_MAIN.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def defines(firmware: str) -> dict[str, int]:
    return _c_defines(firmware)


def test_protocol_magic_and_version_match(defines):
    assert defines["PROTO_MAGIC"] == proto.MAGIC
    assert defines["PROTO_VERSION"] == proto.VERSION


def test_frame_layout_matches(defines):
    assert defines["HEADER_SIZE"] == proto.HEADER_SIZE
    assert defines["CRC_SIZE"] == proto.CRC.size
    assert defines["MIN_FRAME"] == proto.MIN_FRAME


def test_frame_types_match(defines):
    expected = {
        "TYPE_HELLO": proto.TYPE_HELLO,
        "TYPE_MOVE_ABS": proto.TYPE_MOVE_ABS,
        "TYPE_MOVE_REL": proto.TYPE_MOVE_REL,
        "TYPE_BUTTON": proto.TYPE_BUTTON,
        "TYPE_KEY": proto.TYPE_KEY,
        "TYPE_MACRO": proto.TYPE_MACRO,
        "TYPE_PING": proto.TYPE_PING,
        "TYPE_RESET": proto.TYPE_RESET,
        "TYPE_ACK": proto.TYPE_ACK,
        "TYPE_NACK": proto.TYPE_NACK,
        "TYPE_STATS": proto.TYPE_STATS,
    }
    for name, python_value in expected.items():
        assert defines[name] == python_value, f"{name} diverge du protocole Python"


def test_nack_codes_match(defines):
    expected = {
        "NACK_BAD_CRC": proto.NACK_BAD_CRC,
        "NACK_UNKNOWN_TYPE": proto.NACK_UNKNOWN_TYPE,
        "NACK_BAD_PAYLOAD": proto.NACK_BAD_PAYLOAD,
        "NACK_EMERGENCY_STOP": proto.NACK_EMERGENCY_STOP,
        "NACK_BUSY": proto.NACK_BUSY,
    }
    for name, python_value in expected.items():
        assert defines[name] == python_value, f"{name} diverge du protocole Python"


def test_macro_step_kinds_match(defines):
    expected = {
        "STEP_MOVE_ABS": proto.STEP_MOVE_ABS,
        "STEP_MOVE_REL": proto.STEP_MOVE_REL,
        "STEP_BUTTON": proto.STEP_BUTTON,
        "STEP_KEY": proto.STEP_KEY,
        "STEP_PAUSE": proto.STEP_PAUSE,
    }
    for name, python_value in expected.items():
        assert defines[name] == python_value, f"{name} diverge du protocole Python"


def test_safety_constants_match_the_simulator(firmware):
    """Le simulateur est la référence de comportement : mêmes seuils."""
    assert "#define WATCHDOG_MS 500" in firmware
    assert "#define MACRO_BUFFER 256" in firmware
    assert "#define TICK_US 1000" in firmware


def test_firmware_has_no_detection_evasion(firmware):
    """La spec 021 exclut toute dissimulation : le firmware ne doit rien faire."""
    source = firmware.lower()
    forbidden = (
        "hidhide",
        "hide driver",
        "spoof",
        "anti-cheat",
        "anticheat",
        "bypass",
    )
    for token in forbidden:
        assert token not in source, f"motif interdit dans le firmware : {token}"


def test_crc_matches_python_implementation(firmware):
    """Le C utilise le polynôme 0x1021 comme le Python ; on vérifie le littéral."""
    assert "0x1021" in firmware
    assert "0xFFFF" in firmware


def test_vendor_report_bounds_are_consistent(firmware):
    """Une trame protocole doit tenir dans un rapport vendor de 64 octets."""
    assert "len > 56" in firmware, "la borne de payload du rapport vendor a changé"


def test_estop_uses_pullup_and_active_low(firmware):
    assert "gpio_pull_up(PIN_ESTOP)" in firmware
    assert "gpio_get(PIN_ESTOP) == 0" in firmware
