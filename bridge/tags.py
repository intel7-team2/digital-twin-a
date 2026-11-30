"""Tag table: one name per PLC device, loaded from the config file.

The tag table is the single source for addresses. HMI io-map, collector mailbox and live field
names are derived from it, so an address change touches one file.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .devices import Device

KINDS = {"bit": 1, "word": 1, "int": 1, "dword": 2}
WRITERS = {"plc", "bridge", "fio"}


@dataclass(frozen=True)
class Tag:
    name: str
    device: Device
    kind: str = "bit"
    writer: str = "plc"  # who owns the device (interface.md: one writer per range)
    label: str = ""
    unit: str = ""
    scale: float = 1.0  # display value = raw * scale

    @property
    def words(self) -> int:
        return KINDS[self.kind]

    def decode(self, raw: dict[Device, int]) -> int | float | bool | None:
        d = self.device
        if self.kind == "bit":
            v = raw.get(d)
            return None if v is None else bool(v)
        lo = raw.get(d)
        if lo is None:
            return None
        if self.kind == "word":
            v = lo
        elif self.kind == "int":
            v = lo - 0x10000 if lo >= 0x8000 else lo
        else:  # dword, low word first (MELSEC 32-bit)
            hi = raw.get(d.offset(1))
            if hi is None:
                return None
            v = lo | (hi << 16)
        return v * self.scale if self.scale != 1.0 else v

    def encode(self, value: int | bool) -> list[int]:
        if self.kind == "bit":
            return [1 if value else 0]
        v = int(round(value / self.scale)) if self.scale != 1.0 else int(value)
        if self.kind == "word":
            if not 0 <= v <= 0xFFFF:
                raise ValueError(f"{self.name}: {v} out of 0..65535")
            return [v]
        if self.kind == "int":
            if not -0x8000 <= v <= 0x7FFF:
                raise ValueError(f"{self.name}: {v} out of int16")
            return [v & 0xFFFF]
        if not 0 <= v <= 0xFFFFFFFF:
            raise ValueError(f"{self.name}: {v} out of uint32")
        return [v & 0xFFFF, v >> 16]


@dataclass
class TagTable:
    tags: list[Tag]
    by_name: dict[str, Tag] = field(init=False)

    def __post_init__(self):
        self.by_name = {}
        for t in self.tags:
            if t.name in self.by_name:
                raise ValueError(f"duplicate tag name {t.name}")
            if t.kind not in KINDS:
                raise ValueError(f"{t.name}: kind must be one of {sorted(KINDS)}")
            if t.writer not in WRITERS:
                raise ValueError(f"{t.name}: writer must be one of {sorted(WRITERS)}")
            if (t.kind == "bit") != t.device.is_bit:
                raise ValueError(f"{t.name}: kind {t.kind} does not match device {t.device}")
            self.by_name[t.name] = t

    @classmethod
    def from_config(cls, rows: list[dict]) -> "TagTable":
        tags = []
        for r in rows:
            r = dict(r)
            tags.append(Tag(name=r.pop("name"), device=Device.parse(r.pop("device")), **r))
        return cls(tags)

    def __getitem__(self, name: str) -> Tag:
        return self.by_name[name]

    def __contains__(self, name: object) -> bool:
        return name in self.by_name

    def __iter__(self):
        return iter(self.tags)

    def devices(self) -> set[Device]:
        out = set()
        for t in self.tags:
            for i in range(t.words):
                out.add(t.device.offset(i))
        return out


def plan_blocks(devices: set[Device], max_gap: int = 16, max_bits: int = 1024,
                max_words: int = 120) -> list[tuple[str, int, int]]:
    """Group devices into (bank, start, count) reads. Small gaps are read through to save round trips."""
    blocks: list[tuple[str, int, int]] = []
    by_bank: dict[str, list[int]] = {}
    for d in devices:
        by_bank.setdefault(d.bank, []).append(d.index)
    for bank in sorted(by_bank):
        limit = max_bits if Device(bank, 0).is_bit else max_words
        idx = sorted(by_bank[bank])
        start = prev = idx[0]
        for i in idx[1:]:
            if i - prev > max_gap or i - start + 1 > limit:
                blocks.append((bank, start, prev - start + 1))
                start = i
            prev = i
        blocks.append((bank, start, prev - start + 1))
    return blocks
