from __future__ import annotations

from typing import Protocol


class DriverError(RuntimeError):
    """Communication failed. The engine marks the link offline and reconnects."""


class PlcDriver(Protocol):
    """Block access to one PLC. Bits come back as 0/1, words as 0..65535.

    The engine calls these from a single thread, so drivers need not be thread-safe.
    """

    def read(self, bank: str, start: int, count: int) -> list[int]: ...

    def write(self, bank: str, start: int, values: list[int]) -> None: ...

    def close(self) -> None: ...
