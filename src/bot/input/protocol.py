"""Protocole binaire hôte ↔ firmware (spec 021, Phase 3).

Une seule définition, partagée par l'hôte Python, le simulateur de firmware et
le firmware C (qui doit reproduire exactement ces règles).

Trame, boutisme petit :

```text
0    2  magic    0x504B ("PK")
2    1  version  1
3    1  type
4    2  seq
6    2  len      longueur du payload
8    N  payload
8+N  2  crc16    CRC16-CCITT sur version..payload
```

Sur série, les trames sont encadrées par COBS + octet zéro ; sur un rapport
HID brut ou un datagramme UDP, la trame est envoyée nue.

Règles de sûreté :

- toute trame dont le CRC ne correspond pas est rejetée en **entier** (jamais
  d'exécution partielle) ;
- les commandes non idempotentes (``MOVE_ABS``, ``BUTTON``, ``KEY``, ``MACRO``)
  sont dédupliquées par ``seq`` côté firmware : une retransmission ne produit
  jamais un second clic ;
- ``RESET`` relâche toutes les touches et tous les boutons, sans condition.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

MAGIC = 0x504B
VERSION = 1

HEADER = struct.Struct("<HBBHH")
CRC = struct.Struct("<H")
HEADER_SIZE = HEADER.size  # 8
MIN_FRAME = HEADER_SIZE + CRC.size  # 10

# --- Types de trame -----------------------------------------------------------
TYPE_HELLO = 0x01
TYPE_MOVE_ABS = 0x02
TYPE_MOVE_REL = 0x03
TYPE_BUTTON = 0x04
TYPE_KEY = 0x05
TYPE_MACRO = 0x07
TYPE_PING = 0x08
TYPE_RESET = 0x09
TYPE_ACK = 0x0A
TYPE_NACK = 0x0B
TYPE_STATS = 0x0C

TYPE_NAMES = {
    TYPE_HELLO: "HELLO",
    TYPE_MOVE_ABS: "MOVE_ABS",
    TYPE_MOVE_REL: "MOVE_REL",
    TYPE_BUTTON: "BUTTON",
    TYPE_KEY: "KEY",
    TYPE_MACRO: "MACRO",
    TYPE_PING: "PING",
    TYPE_RESET: "RESET",
    TYPE_ACK: "ACK",
    TYPE_NACK: "NACK",
    TYPE_STATS: "STATS",
}

#: Commandes dédupliquées par séquence : rejouer la même ne doit rien refaire.
NON_IDEMPOTENT = frozenset(
    {TYPE_MOVE_ABS, TYPE_MOVE_REL, TYPE_BUTTON, TYPE_KEY, TYPE_MACRO, TYPE_RESET}
)

# --- Codes de NACK ------------------------------------------------------------
NACK_BAD_CRC = 1
NACK_UNKNOWN_TYPE = 2
NACK_BAD_PAYLOAD = 3
NACK_EMERGENCY_STOP = 4
NACK_BUSY = 5

NACK_REASONS = {
    NACK_BAD_CRC: "crc",
    NACK_UNKNOWN_TYPE: "type inconnu",
    NACK_BAD_PAYLOAD: "payload invalide",
    NACK_EMERGENCY_STOP: "arret d'urgence",
    NACK_BUSY: "tampon plein",
}

# --- Types de pas de macro ----------------------------------------------------
STEP_MOVE_ABS = 0
STEP_MOVE_REL = 1
STEP_BUTTON = 2
STEP_KEY = 3
STEP_PAUSE = 4

STEP_NAMES = {
    STEP_MOVE_ABS: "move_abs",
    STEP_MOVE_REL: "move_rel",
    STEP_BUTTON: "button",
    STEP_KEY: "key",
    STEP_PAUSE: "pause",
}

MACRO_COUNT = struct.Struct("<H")
MACRO_STEP = struct.Struct("<BBHH")
MACRO_STEP_SIZE = MACRO_STEP.size  # 6

MAX_PAYLOAD = 4096


class FrameError(ValueError):
    """Trame rejetée : trop courte, mauvais magic, version ou CRC."""

    def __init__(self, reason: str, nack_code: int = NACK_BAD_PAYLOAD) -> None:
        super().__init__(reason)
        self.reason = reason
        self.nack_code = nack_code


# --- CRC ----------------------------------------------------------------------
def crc16_ccitt(data: bytes, crc: int = 0xFFFF) -> int:
    """CRC16-CCITT (poly 0x1021, init 0xFFFF), sans table."""
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


# --- COBS ---------------------------------------------------------------------
def cobs_encode(data: bytes) -> bytes:
    """Encodage COBS : aucun octet nul dans la sortie (délimiteur sûr)."""
    out = bytearray()
    index = 0
    code_index = 0
    out.append(0)  # place réservée pour le code
    code = 1
    for byte in data:
        if byte == 0:
            out[code_index] = code
            code_index = len(out)
            out.append(0)
            code = 1
        else:
            out.append(byte)
            code += 1
            if code == 0xFF:
                out[code_index] = code
                code_index = len(out)
                out.append(0)
                code = 1
        index += 1
    out[code_index] = code
    return bytes(out)


def cobs_decode(data: bytes) -> bytes:
    """Décodage COBS ; lève ``FrameError`` si l'encodage est incohérent."""
    out = bytearray()
    index = 0
    length = len(data)
    while index < length:
        code = data[index]
        if code == 0:
            raise FrameError("COBS : octet nul interdit dans un bloc", NACK_BAD_CRC)
        index += 1
        end = index + code - 1
        if end > length:
            raise FrameError("COBS : bloc tronqué", NACK_BAD_CRC)
        out.extend(data[index:end])
        index = end
        if code != 0xFF and index < length:
            out.append(0)
    return bytes(out)


# --- Trame --------------------------------------------------------------------
@dataclass
class Frame:
    type: int
    seq: int = 0
    payload: bytes = b""
    version: int = VERSION

    @property
    def name(self) -> str:
        return TYPE_NAMES.get(self.type, f"0x{self.type:02X}")

    def encode(self) -> bytes:
        """Sérialise la trame complète (en-tête + payload + CRC)."""
        if len(self.payload) > MAX_PAYLOAD:
            raise FrameError(f"payload trop long : {len(self.payload)} > {MAX_PAYLOAD}")
        body = HEADER.pack(
            MAGIC, int(self.version), int(self.type), int(self.seq) & 0xFFFF, len(self.payload)
        )
        body += self.payload
        return body + CRC.pack(crc16_ccitt(body[2:]))

    def encode_framed(self) -> bytes:
        """Trame + COBS + délimiteur zéro (transport série)."""
        return cobs_encode(self.encode()) + b"\x00"

    @classmethod
    def decode(cls, raw: bytes) -> Frame:
        """Décode une trame nue ; lève ``FrameError`` avec le code NACK adapté."""
        if len(raw) < MIN_FRAME:
            raise FrameError(f"trame trop courte : {len(raw)} < {MIN_FRAME}", NACK_BAD_PAYLOAD)
        magic, version, ftype, seq, length = HEADER.unpack_from(raw, 0)
        if magic != MAGIC:
            raise FrameError(f"magic invalide : 0x{magic:04X}", NACK_BAD_PAYLOAD)
        if version != VERSION:
            raise FrameError(f"version non supportee : {version}", NACK_BAD_PAYLOAD)
        if length > MAX_PAYLOAD:
            raise FrameError(f"longueur annoncee invalide : {length}", NACK_BAD_PAYLOAD)
        expected = HEADER_SIZE + length + CRC.size
        if len(raw) != expected:
            raise FrameError(f"longueur incoherente : {len(raw)} != {expected}", NACK_BAD_PAYLOAD)
        body = raw[: HEADER_SIZE + length]
        (crc_received,) = CRC.unpack_from(raw, HEADER_SIZE + length)
        if crc_received != crc16_ccitt(body[2:]):
            raise FrameError("CRC invalide", NACK_BAD_CRC)
        if ftype not in TYPE_NAMES:
            raise FrameError(f"type inconnu : 0x{ftype:02X}", NACK_UNKNOWN_TYPE)
        return cls(
            type=ftype, seq=seq, payload=raw[HEADER_SIZE : HEADER_SIZE + length], version=version
        )


# --- Payloads -----------------------------------------------------------------
def encode_move_abs(x: int, y: int) -> bytes:
    return struct.pack("<HH", int(x) & 0xFFFF, int(y) & 0xFFFF)


def decode_move_abs(payload: bytes) -> tuple[int, int]:
    if len(payload) != 4:
        raise FrameError(f"MOVE_ABS : 4 octets attendus, {len(payload)} recus", NACK_BAD_PAYLOAD)
    return struct.unpack("<HH", payload)


def encode_move_rel(dx: int, dy: int) -> bytes:
    return struct.pack("<hh", int(dx), int(dy))


def decode_move_rel(payload: bytes) -> tuple[int, int]:
    if len(payload) != 4:
        raise FrameError(f"MOVE_REL : 4 octets attendus, {len(payload)} recus", NACK_BAD_PAYLOAD)
    return struct.unpack("<hh", payload)


def encode_button(mask: int, down: bool) -> bytes:
    return struct.pack("<BB", int(mask) & 0xFF, 1 if down else 0)


def decode_button(payload: bytes) -> tuple[int, bool]:
    if len(payload) != 2:
        raise FrameError("BUTTON : 2 octets attendus", NACK_BAD_PAYLOAD)
    mask, state = struct.unpack("<BB", payload)
    return mask, bool(state)


def encode_key(usage: int, modifiers: int, down: bool) -> bytes:
    return struct.pack("<BBB", int(usage) & 0xFF, int(modifiers) & 0xFF, 1 if down else 0)


def decode_key(payload: bytes) -> tuple[int, int, bool]:
    if len(payload) != 3:
        raise FrameError("KEY : 3 octets attendus", NACK_BAD_PAYLOAD)
    usage, modifiers, state = struct.unpack("<BBB", payload)
    return usage, modifiers, bool(state)


def encode_nack(seq: int, code: int) -> bytes:
    return struct.pack("<HB", int(seq) & 0xFFFF, int(code) & 0xFF)


def decode_nack(payload: bytes) -> tuple[int, int]:
    if len(payload) != 3:
        raise FrameError("NACK : 3 octets attendus", NACK_BAD_PAYLOAD)
    return struct.unpack("<HB", payload)


# --- Macros -------------------------------------------------------------------
@dataclass(frozen=True)
class MacroStep:
    """Un pas de macro : ``dt_ms`` depuis le pas précédent, puis l'action."""

    dt_ms: int
    kind: int
    a: int = 0
    b: int = 0

    @property
    def name(self) -> str:
        return STEP_NAMES.get(self.kind, f"0x{self.kind:02X}")


@dataclass
class Macro:
    steps: list[MacroStep] = field(default_factory=list)

    def add(self, dt_ms: int, kind: int, a: int = 0, b: int = 0) -> Macro:
        self.steps.append(MacroStep(int(dt_ms), int(kind), int(a), int(b)))
        return self

    def move_abs(self, dt_ms: int, x: int, y: int) -> Macro:
        return self.add(dt_ms, STEP_MOVE_ABS, x, y)

    def move_rel(self, dt_ms: int, dx: int, dy: int) -> Macro:
        return self.add(dt_ms, STEP_MOVE_REL, dx & 0xFFFF, dy & 0xFFFF)

    def button(self, dt_ms: int, mask: int, down: bool) -> Macro:
        return self.add(dt_ms, STEP_BUTTON, mask, 1 if down else 0)

    def key(self, dt_ms: int, usage: int, modifiers: int, down: bool) -> Macro:
        return self.add(dt_ms, STEP_KEY, (modifiers << 8) | (usage & 0xFF), 1 if down else 0)

    def pause(self, dt_ms: int) -> Macro:
        return self.add(dt_ms, STEP_PAUSE)

    @property
    def duration_ms(self) -> int:
        return sum(max(0, step.dt_ms) for step in self.steps)

    def encode(self) -> bytes:
        if len(self.steps) > 0xFFFF:
            raise FrameError("macro trop longue")
        out = bytearray(MACRO_COUNT.pack(len(self.steps)))
        for step in self.steps:
            out += MACRO_STEP.pack(
                max(0, min(255, int(step.dt_ms))),
                int(step.kind) & 0xFF,
                int(step.a) & 0xFFFF,
                int(step.b) & 0xFFFF,
            )
        return bytes(out)

    @classmethod
    def decode(cls, payload: bytes) -> Macro:
        if len(payload) < MACRO_COUNT.size:
            raise FrameError("MACRO : en-tete manquant", NACK_BAD_PAYLOAD)
        (count,) = MACRO_COUNT.unpack_from(payload, 0)
        expected = MACRO_COUNT.size + count * MACRO_STEP_SIZE
        if len(payload) != expected:
            raise FrameError(
                f"MACRO : {expected} octets attendus pour {count} pas, {len(payload)} recus",
                NACK_BAD_PAYLOAD,
            )
        steps = []
        offset = MACRO_COUNT.size
        for _ in range(count):
            dt_ms, kind, a, b = MACRO_STEP.unpack_from(payload, offset)
            if kind not in STEP_NAMES:
                raise FrameError(f"MACRO : type de pas inconnu 0x{kind:02X}", NACK_BAD_PAYLOAD)
            steps.append(MacroStep(dt_ms, kind, a, b))
            offset += MACRO_STEP_SIZE
        return cls(steps)


# --- Décodage en flux ---------------------------------------------------------
class StreamDecoder:
    """Décode un flux COBS+délimiteur zéro (série) en trames.

    Les octets peuvent arriver en morceaux arbitraires. Une trame corrompue est
    signalée par ``FrameError`` et le flux continue à la trame suivante.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, chunk: bytes) -> list[bytes]:
        """Ajoute des octets, retourne les trames nues complètes décodées."""
        self._buffer.extend(chunk)
        frames: list[bytes] = []
        while True:
            try:
                end = self._buffer.index(0)
            except ValueError:
                break
            block = bytes(self._buffer[:end])
            del self._buffer[: end + 1]
            if not block:
                continue
            frames.append(cobs_decode(block))
        return frames

    def reset(self) -> None:
        self._buffer.clear()


# --- Séquence / déduplication -------------------------------------------------
class SequenceTracker:
    """Suivi de séquence côté firmware : la première vue passe, les autres non.

    Une trame retransmise (même ``seq``) doit être acquittée sans être rejouée.
    Un ``seq`` nul est considéré comme non suivi (commandes d'état).
    """

    def __init__(self, window: int = 32) -> None:
        self.window = max(1, int(window))
        self._seen: dict[int, int] = {}
        self._counter = 0

    def is_duplicate(self, seq: int) -> bool:
        if not seq:
            return False
        self._counter += 1
        previous = self._seen.get(int(seq))
        if previous is not None and self._counter - previous <= self.window:
            return True
        self._seen[int(seq)] = self._counter
        if len(self._seen) > 4 * self.window:
            self._seen = dict(sorted(self._seen.items(), key=lambda kv: kv[1])[-self.window :])
        return False

    def reset(self) -> None:
        self._seen.clear()
        self._counter = 0
