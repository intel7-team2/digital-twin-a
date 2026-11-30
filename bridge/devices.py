"""MELSEC device addresses ("M2000", "D2100", "X1F").

Only what the bridge needs: bank + index, bit or word. X, Y, B, W are hexadecimal on MELSEC.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

BIT_BANKS = {"M", "L", "F", "SM", "X", "Y", "B"}
WORD_BANKS = {"D", "W", "R", "SD", "ZR"}
HEX_BANKS = {"X", "Y", "B", "W"}

_PATTERN = re.compile(r"^(SM|SD|ZR|[MLFXYBDWR])([0-9A-F]+)$")


def is_bit_bank(bank: str) -> bool:
    if bank in BIT_BANKS:
        return True
    if bank in WORD_BANKS:
        return False
    raise ValueError(f"unknown device bank {bank!r}")


@dataclass(frozen=True, order=True)
class Device:
    bank: str
    index: int

    @classmethod
    def parse(cls, text: str) -> "Device":
        m = _PATTERN.match(text.strip().upper())
        if not m:
            raise ValueError(f"invalid device {text!r}")
        bank, num = m.groups()
        index = int(num, 16 if bank in HEX_BANKS else 10)
        is_bit_bank(bank)
        return cls(bank, index)

    @property
    def is_bit(self) -> bool:
        return is_bit_bank(self.bank)

    def offset(self, n: int) -> "Device":
        return Device(self.bank, self.index + n)

    def __str__(self) -> str:
        if self.bank in HEX_BANKS:
            return f"{self.bank}{self.index:X}"
        return f"{self.bank}{self.index}"
