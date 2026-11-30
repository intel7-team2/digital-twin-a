"""In-memory PLC for tests. `fail = True` makes every call raise, like a pulled cable."""
from __future__ import annotations

import threading

from ..devices import Device
from .base import DriverError


class MemoryDriver:
    def __init__(self):
        self.mem: dict[Device, int] = {}
        self.lock = threading.Lock()
        self.fail = False
        self.writes: list[tuple[str, int, list[int]]] = []

    def _check(self):
        if self.fail:
            raise DriverError("memory driver set to fail")

    def read(self, bank: str, start: int, count: int) -> list[int]:
        self._check()
        with self.lock:
            return [self.mem.get(Device(bank, start + i), 0) for i in range(count)]

    def write(self, bank: str, start: int, values: list[int]) -> None:
        self._check()
        with self.lock:
            self.writes.append((bank, start, list(values)))
            for i, v in enumerate(values):
                self.mem[Device(bank, start + i)] = int(v)

    def poke(self, device: str, value: int) -> None:
        """Test helper: what the PLC program would do."""
        with self.lock:
            self.mem[Device.parse(device)] = int(value)

    def close(self) -> None:
        pass
