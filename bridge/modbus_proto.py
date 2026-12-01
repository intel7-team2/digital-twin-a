"""Minimal Modbus TCP (MBAP) framing shared by the client driver and the two servers.

Standard library only. Function codes: 1, 2, 3, 4, 5, 6, 15, 16.
"""
from __future__ import annotations

import socket
import socketserver
import struct
import threading
from typing import Protocol

MAX_READ_BITS = 2000
MAX_READ_REGS = 125
MAX_WRITE_BITS = 1968
MAX_WRITE_REGS = 123


class ModbusError(RuntimeError):
    pass


def recv_exact(sock: socket.socket, n: int) -> bytes:
    data = b""
    while len(data) < n:
        part = sock.recv(n - len(data))
        if not part:
            raise EOFError("connection closed")
        data += part
    return data


def pack_bits(bits: list[int]) -> bytes:
    out = bytearray((len(bits) + 7) // 8)
    for i, b in enumerate(bits):
        if b:
            out[i // 8] |= 1 << (i % 8)
    return bytes(out)


def unpack_bits(data: bytes, count: int) -> list[int]:
    return [(data[i // 8] >> (i % 8)) & 1 for i in range(count)]


class DataModel(Protocol):
    """What a Modbus server exposes. Addresses are 0-based Modbus addresses."""

    def read_coils(self, address: int, count: int) -> list[int]: ...
    def read_discrete_inputs(self, address: int, count: int) -> list[int]: ...
    def read_holding_registers(self, address: int, count: int) -> list[int]: ...
    def read_input_registers(self, address: int, count: int) -> list[int]: ...
    def write_coils(self, address: int, values: list[int]) -> None: ...
    def write_registers(self, address: int, values: list[int]) -> None: ...
    def on_request(self) -> None: ...


def dispatch(model: DataModel, pdu: bytes) -> bytes:
    """One request PDU -> response PDU. Exceptions: 1 illegal function, 2 illegal address, 3 illegal value."""
    fc = pdu[0]
    try:
        if fc in (1, 2, 3, 4):
            address, count = struct.unpack(">HH", pdu[1:5])
            limit = MAX_READ_BITS if fc in (1, 2) else MAX_READ_REGS
            if not 1 <= count <= limit:
                return bytes([fc | 0x80, 3])
            if fc == 1:
                payload = pack_bits(model.read_coils(address, count))
            elif fc == 2:
                payload = pack_bits(model.read_discrete_inputs(address, count))
            elif fc == 3:
                payload = struct.pack(f">{count}H", *model.read_holding_registers(address, count))
            else:
                payload = struct.pack(f">{count}H", *model.read_input_registers(address, count))
            return bytes([fc, len(payload)]) + payload
        if fc == 5:
            address, value = struct.unpack(">HH", pdu[1:5])
            if value not in (0, 0xFF00):
                return bytes([fc | 0x80, 3])
            model.write_coils(address, [1 if value else 0])
            return pdu[:5]
        if fc == 6:
            address, value = struct.unpack(">HH", pdu[1:5])
            model.write_registers(address, [value])
            return pdu[:5]
        if fc == 15:
            address, count, nbytes = struct.unpack(">HHB", pdu[1:6])
            if not 1 <= count <= MAX_WRITE_BITS or nbytes != (count + 7) // 8 or len(pdu) != 6 + nbytes:
                return bytes([fc | 0x80, 3])
            model.write_coils(address, unpack_bits(pdu[6:], count))
            return pdu[:5]
        if fc == 16:
            address, count, nbytes = struct.unpack(">HHB", pdu[1:6])
            if not 1 <= count <= MAX_WRITE_REGS or nbytes != count * 2 or len(pdu) != 6 + nbytes:
                return bytes([fc | 0x80, 3])
            model.write_registers(address, list(struct.unpack(f">{count}H", pdu[6:])))
            return pdu[:5]
    except (IndexError, KeyError):
        return bytes([fc | 0x80, 2])
    except struct.error:
        return bytes([fc | 0x80, 3])
    return bytes([fc | 0x80, 1])


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        model: DataModel = self.server.model  # type: ignore[attr-defined]
        self.request.settimeout(self.server.idle_timeout_s)  # type: ignore[attr-defined]
        self.server.track(self.request, True)  # type: ignore[attr-defined]
        try:
            while True:
                tid, proto, length, unit = struct.unpack(">HHHB", recv_exact(self.request, 7))
                if proto != 0 or not 2 <= length <= 254:
                    return
                pdu = recv_exact(self.request, length - 1)
                response = dispatch(model, pdu)
                model.on_request()
                self.request.sendall(struct.pack(">HHHB", tid, 0, len(response) + 1, unit) + response)
                if hasattr(model, "response_sent"):
                    model.response_sent(pdu, response)
        except (EOFError, OSError):
            pass
        finally:
            self.server.track(self.request, False)  # type: ignore[attr-defined]
            if hasattr(model, "on_disconnect"):
                model.on_disconnect()


class ModbusServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = False  # a second bridge on the same port must fail loudly
    daemon_threads = True

    def __init__(self, host: str, port: int, model: DataModel, idle_timeout_s: float = 5.0):
        self.model = model
        self.idle_timeout_s = idle_timeout_s
        self._conns: set[socket.socket] = set()
        self._conns_lock = threading.Lock()
        super().__init__((host, port), _Handler)

    def track(self, sock: socket.socket, alive: bool) -> None:
        with self._conns_lock:
            (self._conns.add if alive else self._conns.discard)(sock)

    def start(self) -> threading.Thread:
        t = threading.Thread(target=self.serve_forever, name=f"modbus-server:{self.server_address[1]}", daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        """Stop listening and drop connected clients (like the PLC being switched off)."""
        self.shutdown()
        self.server_close()
        with self._conns_lock:
            conns = list(self._conns)
        for s in conns:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()


class ModbusClient:
    """Blocking Modbus TCP client. Not thread-safe: the bridge engine owns it from one thread."""

    def __init__(self, host: str, port: int, unit: int = 1, timeout_s: float = 1.0):
        self.host, self.port, self.unit, self.timeout_s = host, port, unit, timeout_s
        self.sock: socket.socket | None = None
        self.tid = 0

    def connect(self) -> None:
        if self.sock is None:
            s = socket.create_connection((self.host, self.port), timeout=self.timeout_s)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock = s

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            finally:
                self.sock = None

    def request(self, pdu: bytes) -> bytes:
        self.connect()
        assert self.sock is not None
        self.tid = (self.tid + 1) & 0xFFFF
        try:
            self.sock.sendall(struct.pack(">HHHB", self.tid, 0, len(pdu) + 1, self.unit) + pdu)
            tid, proto, length, _unit = struct.unpack(">HHHB", recv_exact(self.sock, 7))
            body = recv_exact(self.sock, length - 1)
        except (OSError, EOFError):
            self.close()
            raise
        if tid != self.tid or proto != 0:
            self.close()
            raise ModbusError(f"bad response header tid={tid} expected {self.tid}")
        if body[0] & 0x80:
            raise ModbusError(f"exception fc={body[0] & 0x7F} code={body[1]}")
        return body

    def read_bits(self, fc: int, address: int, count: int) -> list[int]:
        body = self.request(struct.pack(">BHH", fc, address, count))
        return unpack_bits(body[2:], count)

    def read_regs(self, fc: int, address: int, count: int) -> list[int]:
        body = self.request(struct.pack(">BHH", fc, address, count))
        return list(struct.unpack(f">{count}H", body[2:2 + count * 2]))

    def write_coils(self, address: int, values: list[int]) -> None:
        data = pack_bits(values)
        self.request(struct.pack(">BHHB", 15, address, len(values), len(data)) + data)

    def write_registers(self, address: int, values: list[int]) -> None:
        self.request(struct.pack(f">BHHB{len(values)}H", 16, address, len(values), len(values) * 2, *values))
