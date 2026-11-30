"""MELSEC communication protocol (MC), 3E frame, binary code: the server side the HMI talks to.

GP-Pro EX / WinGP is set up with the "Mitsubishi Electric Q/QnA Series Ethernet" style driver and sees
the bridge as a Q CPU. Only what an HMI needs is implemented:

    0401  batch read     sub 0000 (word units) / 0001 (bit units)
    1401  batch write    sub 0000 / 0001
    0403  random read    sub 0000 (words and double words)
    1402  random write   sub 0000 (words, double words) / 0001 (bits)
    0101  read CPU model

Anything else gets end code C059 (command not supported). Request and response layouts follow the
MELSEC Communication Protocol Reference Manual (SH-080008), 3E frame, binary.
Standard library only.
"""
from __future__ import annotations

import socket
import socketserver
import struct
import threading
from typing import Protocol

from .devices import Device, is_bit_bank

# binary device codes (SH-080008, QnA-compatible 3E)
DEVICE_CODES = {
    "SM": 0x91, "SD": 0xA9, "X": 0x9C, "Y": 0x9D, "M": 0x90, "L": 0x92, "F": 0x93,
    "B": 0xA0, "D": 0xA8, "W": 0xB4, "R": 0xAF, "ZR": 0xB0,
}
CODE_BANKS = {v: k for k, v in DEVICE_CODES.items()}

# end codes
OK = 0x0000
ERR_NOT_SUPPORTED = 0xC059      # command / subcommand not supported
ERR_DEVICE = 0xC056             # device outside what the bridge publishes / accepts
ERR_COUNT = 0xC051              # point count out of range
ERR_REQUEST = 0xC05C            # malformed request
ERR_WRITE_REFUSED = 0xC05B      # write to a device the HMI may not write (MC: "cannot write")
ERR_STALE = 0xCEE1              # bridge-specific: PLC link down or data too old (HMI shows comm error)

MAX_WORDS = 960
MAX_BITS = 7168
MAX_RANDOM = 192


class McError(Exception):
    def __init__(self, code: int, message: str = ""):
        super().__init__(message or f"MC end code {code:04X}")
        self.code = code


class McModel(Protocol):
    """What the MC server exposes. Values are raw PLC values (bits 0/1, words 0..65535)."""

    def read(self, device: Device, count: int, bit_units: bool) -> list[int]: ...
    def write(self, device: Device, values: list[int], bit_units: bool) -> None: ...


def encode_device(d: Device) -> bytes:
    return struct.pack("<I", d.index)[:3] + bytes([DEVICE_CODES[d.bank]])


def decode_device(b: bytes) -> Device:
    index = b[0] | (b[1] << 8) | (b[2] << 16)
    code = b[3]
    if code not in CODE_BANKS:
        raise McError(ERR_DEVICE, f"unknown device code {code:02X}")
    return Device(CODE_BANKS[code], index)


def pack_nibbles(bits: list[int]) -> bytes:
    """Bit units: two points per byte, first point in the high nibble."""
    out = bytearray((len(bits) + 1) // 2)
    for i, b in enumerate(bits):
        if b:
            out[i // 2] |= 0x10 if i % 2 == 0 else 0x01
    return bytes(out)


def unpack_nibbles(data: bytes, count: int) -> list[int]:
    return [1 if (data[i // 2] & (0x10 if i % 2 == 0 else 0x01)) else 0 for i in range(count)]


def handle(model: McModel, command: int, sub: int, data: bytes) -> bytes:
    """One request body (after command/subcommand) -> response data. Raises McError."""
    try:
        if command == 0x0401 and sub in (0x0000, 0x0001):
            dev = decode_device(data[0:4])
            count = struct.unpack_from("<H", data, 4)[0]
            bits = sub == 0x0001
            if bits and not dev.is_bit:
                raise McError(ERR_DEVICE, "bit units on a word device")
            if not 1 <= count <= (MAX_BITS if bits else MAX_WORDS):
                raise McError(ERR_COUNT)
            values = model.read(dev, count, bits)
            return pack_nibbles(values) if bits else struct.pack(f"<{count}H", *values)

        if command == 0x1401 and sub in (0x0000, 0x0001):
            dev = decode_device(data[0:4])
            count = struct.unpack_from("<H", data, 4)[0]
            bits = sub == 0x0001
            if bits and not dev.is_bit:
                raise McError(ERR_DEVICE, "bit units on a word device")
            if not 1 <= count <= (MAX_BITS if bits else MAX_WORDS):
                raise McError(ERR_COUNT)
            body = data[6:]
            if bits:
                if len(body) != (count + 1) // 2:
                    raise McError(ERR_REQUEST, "bit data length")
                values = unpack_nibbles(body, count)
            else:
                if len(body) != count * 2:
                    raise McError(ERR_REQUEST, "word data length")
                values = list(struct.unpack(f"<{count}H", body))
            model.write(dev, values, bits)
            return b""

        if command == 0x0403 and sub == 0x0000:
            nw, nd = data[0], data[1]
            if not 1 <= nw + nd <= MAX_RANDOM or len(data) != 2 + 4 * (nw + nd):
                raise McError(ERR_COUNT)
            out = bytearray()
            for i in range(nw):
                out += struct.pack("<H", model.read(decode_device(data[2 + 4 * i:6 + 4 * i]), 1, False)[0])
            for i in range(nd):
                off = 2 + 4 * (nw + i)
                lo, hi = model.read(decode_device(data[off:off + 4]), 2, False)
                out += struct.pack("<HH", lo, hi)
            return bytes(out)

        if command == 0x1402 and sub == 0x0000:
            nw, nd = data[0], data[1]
            if not 1 <= nw + nd <= MAX_RANDOM or len(data) != 2 + 6 * nw + 8 * nd:
                raise McError(ERR_COUNT)
            off = 2
            for _ in range(nw):
                dev = decode_device(data[off:off + 4])
                model.write(dev, [struct.unpack_from("<H", data, off + 4)[0]], False)
                off += 6
            for _ in range(nd):
                dev = decode_device(data[off:off + 4])
                model.write(dev, list(struct.unpack_from("<HH", data, off + 4)), False)
                off += 8
            return b""

        if command == 0x1402 and sub == 0x0001:
            n = data[0]
            if not 1 <= n <= MAX_RANDOM or len(data) != 1 + 5 * n:
                raise McError(ERR_COUNT)
            for i in range(n):
                off = 1 + 5 * i
                dev = decode_device(data[off:off + 4])
                if not dev.is_bit:
                    raise McError(ERR_DEVICE, "bit write to a word device")
                model.write(dev, [1 if data[off + 4] else 0], True)
            return b""

        if command == 0x0101 and sub == 0x0000:
            return b"Q03UDECPU".ljust(16, b" ") + struct.pack("<H", 0x0268)
    except (IndexError, struct.error) as e:
        raise McError(ERR_REQUEST, f"malformed request: {e}") from e
    except ValueError as e:  # bad device bank etc.
        raise McError(ERR_DEVICE, str(e)) from e
    raise McError(ERR_NOT_SUPPORTED, f"command {command:04X} sub {sub:04X}")


def response(route: bytes, end_code: int, data: bytes = b"", command: int = 0, sub: int = 0) -> bytes:
    """route = network, PC, module I/O (2), station: echoed from the request."""
    if end_code == OK:
        body = struct.pack("<H", OK) + data
    else:  # error information: route + command + subcommand
        body = struct.pack("<H", end_code) + route + struct.pack("<HH", command, sub)
    return b"\xD0\x00" + route + struct.pack("<H", len(body)) + body


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    data = b""
    while len(data) < n:
        part = sock.recv(n - len(data))
        if not part:
            raise EOFError
        data += part
    return data


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        server: McServer = self.server  # type: ignore[assignment]
        self.request.settimeout(server.idle_timeout_s)
        self.request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        server.track(self.request, True)
        try:
            while True:
                head = _recv_exact(self.request, 9)
                if head[0:2] != b"\x50\x00":
                    return  # not a 3E binary request: drop the connection
                route = head[2:7]
                length = struct.unpack_from("<H", head, 7)[0]
                if not 6 <= length <= 8192:
                    return
                body = _recv_exact(self.request, length)
                command, sub = struct.unpack_from("<HH", body, 2)
                try:
                    data = handle(server.model, command, sub, body[6:])
                    out = response(route, OK, data)
                except McError as e:
                    server.on_error(command, sub, e)
                    out = response(route, e.code, command=command, sub=sub)
                server.requests += 1
                self.request.sendall(out)
        except (EOFError, OSError):
            pass
        finally:
            server.track(self.request, False)


class McServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, host: str, port: int, model: McModel, idle_timeout_s: float = 30.0):
        self.model = model
        self.idle_timeout_s = idle_timeout_s
        self.requests = 0
        self.errors: dict[int, int] = {}
        self._conns: set[socket.socket] = set()
        self._lock = threading.Lock()
        super().__init__((host, port), _Handler)

    def on_error(self, command: int, sub: int, e: McError) -> None:
        with self._lock:
            self.errors[e.code] = self.errors.get(e.code, 0) + 1

    def track(self, sock: socket.socket, alive: bool) -> None:
        with self._lock:
            (self._conns.add if alive else self._conns.discard)(sock)

    @property
    def clients(self) -> int:
        with self._lock:
            return len(self._conns)

    def start(self) -> threading.Thread:
        t = threading.Thread(target=self.serve_forever, name=f"mc-server:{self.server_address[1]}", daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        self.shutdown()
        self.server_close()
        with self._lock:
            conns = list(self._conns)
        for s in conns:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()


class McClient:
    """Minimal 3E binary client, for tests and tools (the PLC-side client in B7 will be pymcprotocol)."""

    def __init__(self, host: str, port: int, timeout_s: float = 2.0):
        self.sock = socket.create_connection((host, port), timeout=timeout_s)

    def close(self) -> None:
        self.sock.close()

    def request(self, command: int, sub: int, data: bytes = b"") -> bytes:
        body = struct.pack("<HHH", 0x0010, command, sub) + data  # monitoring timer 0x10 x 250 ms
        self.sock.sendall(b"\x50\x00\x00\xFF\xFF\x03\x00" + struct.pack("<H", len(body)) + body)
        head = _recv_exact(self.sock, 9)
        length = struct.unpack_from("<H", head, 7)[0]
        rest = _recv_exact(self.sock, length)
        code = struct.unpack_from("<H", rest, 0)[0]
        if code != OK:
            raise McError(code)
        return rest[2:]

    def read_words(self, device: str, count: int) -> list[int]:
        d = Device.parse(device)
        data = self.request(0x0401, 0x0000, encode_device(d) + struct.pack("<H", count))
        return list(struct.unpack(f"<{count}H", data))

    def read_bits(self, device: str, count: int) -> list[int]:
        d = Device.parse(device)
        data = self.request(0x0401, 0x0001, encode_device(d) + struct.pack("<H", count))
        return unpack_nibbles(data, count)

    def write_words(self, device: str, values: list[int]) -> None:
        d = Device.parse(device)
        self.request(0x1401, 0x0000, encode_device(d) + struct.pack(f"<H{len(values)}H", len(values), *values))

    def write_bits(self, device: str, values: list[int]) -> None:
        d = Device.parse(device)
        self.request(0x1401, 0x0001, encode_device(d) + struct.pack("<H", len(values)) + pack_nibbles(values))

    def random_read(self, words: list[str], dwords: list[str] = ()) -> tuple[list[int], list[int]]:
        devs = [Device.parse(x) for x in [*words, *dwords]]
        data = self.request(0x0403, 0x0000, bytes([len(words), len(dwords)]) + b"".join(map(encode_device, devs)))
        w = list(struct.unpack_from(f"<{len(words)}H", data, 0))
        d = list(struct.unpack_from(f"<{len(dwords)}I", data, 2 * len(words)))
        return w, d

    def random_write_bits(self, items: dict[str, int]) -> None:
        body = bytes([len(items)]) + b"".join(encode_device(Device.parse(k)) + bytes([1 if v else 0])
                                              for k, v in items.items())
        self.request(0x1402, 0x0001, body)


__all__ = ["McServer", "McClient", "McError", "McModel", "handle", "is_bit_bank"]
