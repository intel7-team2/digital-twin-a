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
    if backend == "mx":
        from .mx import MxDriver
        return MxDriver(**cfg.get("mx", {}))
    if backend == "multi":
        from .multi import MultiDriver
        return MultiDriver(cfg.get("route", []), cfg.get("broadcast"))
    raise ValueError(f"unknown PLC backend {backend!r} (mem, modbus, mx, multi; mc/pymcprotocol comes in B7)")


__all__ = ["DriverError", "PlcDriver", "make_driver"]
