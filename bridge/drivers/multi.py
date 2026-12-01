"""Several PLCs behind one bridge: each device range goes to the PLC that owns it.

For the merged 2A line while each role still has its own ladder (role1 on GX Simulator2 A, role2 on B, ...):

    [plc]
    backend = "multi"
    broadcast = ["M2252-M2255"]          # written to every PLC (heartbeat, Running/Paused/Reset), read from the first

    [[plc.route]]
    name = "role1"
    backend = "mx"
    mx = { target = "simulator2", cpu = "Q03UDE", simulator = 1 }
    devices = ["X1000-X10FF", "Y1000-Y10FF", "M2000-M2499", "D2300-D2499"]

    [[plc.route]]
    name = "role2"
    ...

A device no route claims goes to the first route. Blocks the engine plans may span routes; they are split
here, so the engine still sees one PLC. If any PLC fails the whole read fails (the link goes OFFLINE), which
is the safe answer for a line whose stations depend on each other.
"""
from __future__ import annotations

from ..devices import Device
from .base import DriverError, PlcDriver


def parse_ranges(items: list[str]) -> list[tuple[str, int, int]]:
    out = []
    for item in items:
        first, _, last = item.partition("-")
        a = Device.parse(first)
        b = Device.parse(last) if last else a
        if a.bank != b.bank or b.index < a.index:
            raise ValueError(f"bad device range {item!r}")
        out.append((a.bank, a.index, b.index))
    return out


class MultiDriver:
    def __init__(self, routes: list[dict], broadcast: list[str] | None = None, make=None):
        if not routes:
            raise ValueError("[plc] backend = multi needs at least one [[plc.route]]")
        from . import make_driver
        make = make or make_driver
        self.names = [r.get("name", f"plc{i + 1}") for i, r in enumerate(routes)]
        self.drivers: list[PlcDriver] = [make({k: v for k, v in r.items() if k not in ("name", "devices", "address_map")})
                                         for r in routes]
        self.ranges = [parse_ranges(r.get("devices", [])) for r in routes]
        self.broadcast = parse_ranges(broadcast or [])
        self.maps = []
        for route in routes:
            mappings = []
            for span, local in route.get("address_map", {}).items():
                bank, lo, hi = parse_ranges([span])[0]
                target = Device.parse(local)
                if target.bank != bank:
                    raise ValueError("address_map must preserve the device bank")
                if any(b == bank and lo <= h and l <= hi for b, l, h, _ in mappings):
                    raise ValueError(f"overlapping address_map range {span}")
                mappings.append((bank, lo, hi, target.index - lo))
            self.maps.append(mappings)

    def _local(self, route: int, bank: str, index: int) -> int:
        for b, lo, hi, offset in self.maps[route]:
            if b == bank and lo <= index <= hi:
                return index + offset
        return index

    def _owner(self, bank: str, index: int) -> int:
        for i, ranges in enumerate(self.ranges):
            if any(b == bank and lo <= index <= hi for b, lo, hi in ranges):
                return i
        return 0

    def _is_broadcast(self, bank: str, index: int) -> bool:
        return any(b == bank and lo <= index <= hi for b, lo, hi in self.broadcast)

    def _segments(self, bank: str, start: int, count: int) -> list[tuple[int, int, int]]:
        """(route, start, count) runs in address order."""
        segs: list[list[int]] = []
        for i in range(count):
            owner = self._owner(bank, start + i)
            # Split at mapping and broadcast boundaries as well as ownership boundaries.
            if (segs and segs[-1][0] == owner
                    and self._local(owner, bank, start+i) == self._local(owner, bank, start+i-1) + 1
                    and self._is_broadcast(bank, start+i) == self._is_broadcast(bank, start+i-1)):
                segs[-1][2] += 1
            else:
                segs.append([owner, start + i, 1])
        return [tuple(s) for s in segs]

    def read(self, bank: str, start: int, count: int) -> list[int]:
        out: list[int] = []
        for route, s, n in self._segments(bank, start, count):
            try:
                out += self.drivers[route].read(bank, self._local(route, bank, s), n)
            except DriverError as e:
                raise DriverError(f"{self.names[route]}: {e}") from e
        return out

    def read_blocks(self, blocks: list[tuple[str, int, int]]) -> list[list[int]]:
        """Split every block by route, then one read_blocks call per PLC (one MX call each)."""
        per_route: dict[int, list[tuple[str, int, int]]] = {}
        where = []  # per block: list of (route, index in that route's list)
        for bank, start, count in blocks:
            parts = []
            for route, s, n in self._segments(bank, start, count):
                per_route.setdefault(route, []).append((bank, self._local(route, bank, s), n))
                parts.append((route, len(per_route[route]) - 1))
            where.append(parts)
        got: dict[int, list[list[int]]] = {}
        for route, segs in per_route.items():
            d = self.drivers[route]
            try:
                got[route] = d.read_blocks(segs) if hasattr(d, "read_blocks") else [d.read(*b) for b in segs]
            except DriverError as e:
                raise DriverError(f"{self.names[route]}: {e}") from e
        return [sum((got[r][i] for r, i in parts), []) for parts in where]

    def write_many(self, items: list[tuple[str, int, list[int]]]) -> None:
        """Group the writes per PLC (order kept), one call per PLC when the driver can."""
        per_route: dict[int, list[tuple[str, int, list[int]]]] = {}
        for bank, start, values in items:
            for route, s, n in self._segments(bank, start, len(values)):
                chunk = values[s - start:s - start + n]
                targets = range(len(self.drivers)) if self._is_broadcast(bank, s) else [route]
                for t in targets:
                    # A broadcast can cross a map boundary on any destination route.
                    for j, value in enumerate(chunk):
                        local = self._local(t, bank, s+j)
                        target_writes = per_route.setdefault(t, [])
                        if (target_writes and target_writes[-1][0] == bank
                                and target_writes[-1][1] + len(target_writes[-1][2]) == local):
                            target_writes[-1][2].append(value)
                        else:
                            target_writes.append((bank, local, [value]))
        for route, writes in per_route.items():
            d = self.drivers[route]
            try:
                if hasattr(d, "write_many"):
                    d.write_many(writes)
                else:
                    for w in writes:
                        d.write(*w)
            except DriverError as e:
                raise DriverError(f"{self.names[route]}: {e}") from e

    def write(self, bank: str, start: int, values: list[int]) -> None:
        self.write_many([(bank, start, values)])

    def close(self) -> None:
        for d in self.drivers:
            d.close()
