"""PLC drivers. The engine only knows `PlcDriver`; pick one in the config (`[plc] backend`)."""
from __future__ import annotations

from .base import DriverError, PlcDriver


def make_driver(cfg: dict) -> PlcDriver:
    backend = cfg.get("backend", "mem")
    if backend == "mem":
        from .mem import MemoryDriver
        return MemoryDriver()
    if backend == "modbus":
        from .modbus import ModbusDriver
        return ModbusDriver(**cfg.get("modbus", {}))
    raise ValueError(f"unknown PLC backend {backend!r} (mem, modbus; mx and mc come in B6/B7)")


__all__ = ["DriverError", "PlcDriver", "make_driver"]
