"""Transports hôte ↔ carte RP2040 (spec 021, Phase 4).

Trois transports, un seul protocole :

- ``SerialTransport`` : port COM USB (pyserial), flux COBS + délimiteur zéro ;
- ``RawHidTransport`` : collection *vendor-defined* (64 octets par rapport), ni
  pilote ni port COM à installer ;
- ``UdpTransport`` : réseau, pour une cible VM ou distante (D1).

Chaque transport expose la même interface minimale (``send``, ``poll``,
``close``), et ``discover`` essaie les trois canaux dans l'ordre pour une carte
présente, sans présumer du transport (D1 : les trois topologies doivent rester
possibles). Un transport qui se déconnecte doit **lever** : le backend passera
en ``unavailable`` et la porte bloquera l'action, sans repli.

Les dépendances matérielles (``serial``, ``hid``) sont importées paresseusement :
le module reste importable et testable sans matériel ni paquets installés.
"""

from __future__ import annotations

import logging
import socket
import time
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from src.bot.input import protocol as proto

logger = logging.getLogger(__name__)

DEFAULT_BAUDRATE = 1_000_000
DEFAULT_UDP_PORT = 50_501
DEFAULT_ACK_TIMEOUT_S = 0.05
DEFAULT_RETRIES = 3
HID_REPORT_SIZE = 64
VENDOR_USAGE_PAGE = 0xFF00


class TransportError(RuntimeError):
    """Lien rompu ou carte injoignable : le backend devient indisponible."""


@runtime_checkable
class Transport(Protocol):
    name: str

    def send(self, frame: proto.Frame) -> None: ...
    def poll(self) -> list[proto.Frame]: ...
    def close(self) -> None: ...


def _import_serial():
    try:
        import serial  # noqa: PLC0415 - import paresseux volontaire
    except ImportError as error:  # pragma: no cover - dépend de la machine
        raise TransportError(
            "pyserial absent : installer 'pyserial' pour le transport série"
        ) from error
    return serial


def _import_hid():
    try:
        import hid  # noqa: PLC0415 - import paresseux volontaire
    except ImportError as error:  # pragma: no cover - dépend de la machine
        raise TransportError(
            "hidapi absent : installer 'hidapi' pour le transport HID brut"
        ) from error
    return hid


@dataclass
class SerialTransport:
    """Port COM : trames COBS encadrées par un zéro."""

    port: str
    baudrate: int = DEFAULT_BAUDRATE
    timeout_s: float = DEFAULT_ACK_TIMEOUT_S
    name: str = "serial"
    _serial: object | None = field(default=None, repr=False)
    _decoder: proto.StreamDecoder = field(default_factory=proto.StreamDecoder, repr=False)

    def open(self) -> SerialTransport:
        serial = _import_serial()
        try:
            self._serial = serial.Serial(self.port, self.baudrate, timeout=self.timeout_s)
        except Exception as error:  # pragma: no cover - matériel
            raise TransportError(f"ouverture du port {self.port} impossible : {error}") from error
        return self

    def send(self, frame: proto.Frame) -> None:
        if self._serial is None:
            raise TransportError("transport série non ouvert")
        try:
            self._serial.write(frame.encode_framed())
            self._serial.flush()
        except Exception as error:  # pragma: no cover - matériel
            raise TransportError(f"écriture série impossible : {error}") from error

    def poll(self) -> list[proto.Frame]:
        if self._serial is None:
            return []
        try:
            chunk = self._serial.read(max(1, self._serial.in_waiting or 1))
        except Exception as error:  # pragma: no cover - matériel
            raise TransportError(f"lecture série impossible : {error}") from error
        frames = []
        for raw in self._decoder.feed(chunk):
            frames.append(proto.Frame.decode(raw))
        return frames

    def close(self) -> None:
        if self._serial is not None:
            try:
                self._serial.close()
            finally:
                self._serial = None


@dataclass
class RawHidTransport:
    """Collection vendor-defined : un rapport de 64 octets par trame.

    La trame est préfixée de sa longueur sur deux octets et complétée en zéros ;
    l'octet 0 du rapport est le numéro de rapport (toujours 0).
    """

    vendor_id: int
    product_id: int
    usage_page: int = VENDOR_USAGE_PAGE
    name: str = "hidraw"
    _device: object | None = field(default=None, repr=False)

    def open(self) -> RawHidTransport:
        hid = _import_hid()
        try:
            device = hid.device()
            device.open(self.vendor_id, self.product_id)
            device.set_nonblocking(0)
        except Exception as error:  # pragma: no cover - matériel
            raise TransportError(
                f"carte HID {self.vendor_id:04X}:{self.product_id:04X} introuvable : {error}"
            ) from error
        self._device = device
        return self

    def send(self, frame: proto.Frame) -> None:
        if self._device is None:
            raise TransportError("transport HID non ouvert")
        raw = frame.encode()
        if len(raw) + 3 > HID_REPORT_SIZE:
            raise TransportError(f"trame trop longue pour un rapport HID : {len(raw)} octets")
        report = bytes([0, len(raw) & 0xFF, (len(raw) >> 8) & 0xFF]) + raw
        report += bytes(HID_REPORT_SIZE - len(report))
        try:
            self._device.write(report)
        except Exception as error:  # pragma: no cover - matériel
            raise TransportError(f"écriture HID impossible : {error}") from error

    def poll(self) -> list[proto.Frame]:
        if self._device is None:
            return []
        try:
            report = self._device.read(
                HID_REPORT_SIZE, timeout_ms=int(DEFAULT_ACK_TIMEOUT_S * 1000)
            )
        except Exception as error:  # pragma: no cover - matériel
            raise TransportError(f"lecture HID impossible : {error}") from error
        if not report:
            return []
        length = int(report[1]) | (int(report[2]) << 8)
        if not 0 < length <= HID_REPORT_SIZE - 3:
            return []
        return [proto.Frame.decode(bytes(report[3 : 3 + length]))]

    def close(self) -> None:
        if self._device is not None:
            try:
                self._device.close()
            finally:
                self._device = None


@dataclass
class UdpTransport:
    """Datagrammes UDP : trame nue, une par datagramme, ACK en retour."""

    host: str
    port: int = DEFAULT_UDP_PORT
    timeout_s: float = 1.0
    name: str = "udp"
    _socket: socket.socket | None = field(default=None, repr=False)

    def open(self) -> UdpTransport:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(self.timeout_s)
            sock.connect((self.host, self.port))
        except OSError as error:  # pragma: no cover - réseau
            raise TransportError(
                f"ouverture UDP vers {self.host}:{self.port} impossible : {error}"
            ) from error
        self._socket = sock
        return self

    def send(self, frame: proto.Frame) -> None:
        if self._socket is None:
            raise TransportError("transport UDP non ouvert")
        try:
            self._socket.send(frame.encode())
        except OSError as error:  # pragma: no cover - réseau
            raise TransportError(f"envoi UDP impossible : {error}") from error

    def poll(self) -> list[proto.Frame]:
        if self._socket is None:
            return []
        try:
            raw = self._socket.recv(proto.MAX_PAYLOAD + proto.MIN_FRAME)
        except TimeoutError:
            return []
        except OSError as error:  # pragma: no cover - réseau
            raise TransportError(f"réception UDP impossible : {error}") from error
        return [proto.Frame.decode(raw)]

    def close(self) -> None:
        if self._socket is not None:
            try:
                self._socket.close()
            finally:
                self._socket = None


def discover(
    *,
    serial_ports: list[str] | None = None,
    hid_ids: list[tuple[int, int]] | None = None,
    udp_target: tuple[str, int] | None = None,
    opener=None,
) -> tuple[Transport | None, list[str]]:
    """Essaie les trois canaux et retourne le premier qui répond au ``PING``.

    ``opener`` permet aux tests de remplacer la construction réelle. Retourne
    ``(transport, journal)`` ; ``(None, journal)`` si aucun canal ne répond.
    """
    attempts = []
    if serial_ports:
        for port in serial_ports:
            attempts.append(lambda port=port: SerialTransport(port).open())
    if hid_ids:
        for vid, pid in hid_ids:
            attempts.append(lambda vid=vid, pid=pid: RawHidTransport(vid, pid).open())
    if udp_target:
        host, port = udp_target
        attempts.append(lambda host=host, port=port: UdpTransport(host, port).open())

    open_fn = opener or (lambda factory: factory())
    journal: list[str] = []
    for index, attempt in enumerate(attempts):
        transport = None
        try:
            transport = open_fn(attempt)
            ack = _handshake(transport)
            if ack:
                journal.append(f"canal {index} : {transport.name} -> PONG")
                return transport, journal
            journal.append(f"canal {index} : {transport.name} -> pas de PONG")
        except (TransportError, proto.FrameError) as error:
            journal.append(f"canal {index} : {error}")
        if transport is not None:
            transport.close()
    return None, journal


def _handshake(transport: Transport, timeout_s: float = DEFAULT_ACK_TIMEOUT_S) -> bool:
    """Envoie un ``PING`` et attend un ``ACK`` dans le délai."""
    transport.send(proto.Frame(proto.TYPE_PING, 0))
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            frames = transport.poll()
        except proto.FrameError:
            frames = []
        if any(frame.type == proto.TYPE_ACK for frame in frames):
            return True
    return False
