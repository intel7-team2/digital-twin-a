"""Modbus TCP driver: the bridge as Modbus client.

Used against the line_v0 simulated PLC (`bridge.sim.ladder_plc`) and, later, a real MELSEC Q with a
MODBUS/TCP module. The device map says which Modbus table holds which bank and at what offset:
coil address = M n - offset, holding register address = D n - offset.
"""
from __future__ import annotations

from ..devices import is_bit_bank
from ..modbus_proto import MAX_READ_BITS, MAX_READ_REGS, MAX_WRITE_BITS, MAX_WRITE_REGS, ModbusClient, ModbusError
from .base import DriverError


class ModbusDriver:
    def __init__(self, host: str = "127.0.0.1", port: int = 502, unit: int = 1, timeout_s: float = 1.0,
                 coils: str = "M", coil_offset: int = 0, holding: str = "D", holding_offset: int = 0):
        self.client = ModbusClient(host, port, unit, timeout_s)
        self.map = {coils: ("coil", coil_offset), holding: ("hr", holding_offset)}

    def _where(self, bank: str, start: int) -> tuple[str, int]:
        if bank not in self.map:
            raise DriverError(f"bank {bank} is not mapped to a Modbus table")
        table, offset = self.map[bank]
        address = start - offset
        if address < 0:
            raise DriverError(f"{bank}{start} is below the mapped range (offset {offset})")
        return table, address

    def read(self, bank: str, start: int, count: int) -> list[int]:
        table, address = self._where(bank, start)
        out: list[int] = []
        step = MAX_READ_BITS if table == "coil" else MAX_READ_REGS
        try:
            for off in range(0, count, step):
                n = min(step, count - off)
                if table == "coil":
                    out += self.client.read_bits(1, address + off, n)
                else:
                    out += self.client.read_regs(3, address + off, n)
        except (OSError, EOFError, ModbusError) as e:
            raise DriverError(f"read {bank}{start}x{count}: {e}") from e
        return out

    def write(self, bank: str, start: int, values: list[int]) -> None:
        table, address = self._where(bank, start)
        if is_bit_bank(bank) != (table == "coil"):
            raise DriverError(f"{bank} mapped to the wrong table")
        step = MAX_WRITE_BITS if table == "coil" else MAX_WRITE_REGS
        try:
            for off in range(0, len(values), step):
                chunk = values[off:off + step]
                if table == "coil":
                    self.client.write_coils(address + off, chunk)
                else:
                    self.client.write_registers(address + off, chunk)
        except (OSError, EOFError, ModbusError) as e:
            raise DriverError(f"write {bank}{start}x{len(values)}: {e}") from e

    def close(self) -> None:
        self.client.close()
