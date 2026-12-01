"""MC5 physical-ID replacement tracking, adapted from Zone2BridgeV2.cs.

This restores identity registers only. It does not invent remeasurement results,
inject grades, or control the MC5 emitter. Reset with an empty scene after restart.
"""
from __future__ import annotations

from collections import deque

from .core import Link, Priority
from .devices import Device


class ReworkTracker:
    def __init__(self, cfg: dict):
        self.entry = Device.parse(cfg.get("entry", "D2031"))
        self.exit = Device.parse(cfg.get("exit", "D2032"))
        self.reset = Device.parse(cfg.get("reset", "X10E2"))
        self.result = Device.parse(cfg.get("result", "D2579"))
        if self.entry.bank != "D" or self.exit.bank != "D" or self.result.bank != "D":
            raise ValueError("rework entry, exit and result must be D registers")
        self.capacity = int(cfg.get("capacity", 128))
        if not 1 <= self.capacity <= 65535:
            raise ValueError("rework capacity must be 1..65535")
        self.queue: deque[int] = deque()
        self.identities: dict[int, int] = {}
        self.attempts: dict[int, int] = {}
        self.previous: tuple[int, int, bool] | None = None
        self.desired: dict[Device, int] = {}
        self.blocked: str | None = None
        self.entries = self.exits = self.unmatched = 0

    def devices(self) -> set[Device]:
        return {self.entry, self.exit, self.reset} | {
            Device("D", self.result.index + i) for i in range(5)}

    def _set(self, offset: int, value: int) -> None:
        self.desired[Device("D", self.result.index + offset)] = value

    def step(self, engine) -> None:
        snap = engine.snapshot
        if snap.link is not Link.ONLINE:
            if self.previous is not None:
                self.blocked = "LINK_LOST_RESET_REQUIRED"
            return
        raw = snap.raw
        if any(d not in raw for d in (self.entry, self.exit, self.reset)):
            return
        current = (raw[self.entry], raw[self.exit], bool(raw[self.reset]))
        before = self.previous
        self.previous = current
        entry, exit_id, resetting = current
        if resetting:
            if before is None or not before[2]:
                self.queue.clear()
                self.identities.clear()
                self.attempts.clear()
                self.blocked = None
                self.entries = self.exits = self.unmatched = 0
                for i in range(5):
                    self._set(i, 0)
        elif before is not None and not self.blocked:
            if entry > 0 and entry != before[0]:
                if len(self.queue) >= self.capacity:
                    self.blocked = "QUEUE_FULL_RESET_REQUIRED"
                else:
                    original = self.identities.get(entry, entry)
                    self.queue.append(original)
                    self.entries += 1
                    self._set(0, original)
                    self._set(4, len(self.queue))
            if exit_id > 0 and exit_id != before[1] and not self.blocked:
                if not self.queue:
                    self.unmatched += 1
                    self.blocked = "UNMATCHED_EXIT_RESET_REQUIRED"
                else:
                    original = self.queue.popleft()
                    attempt = self.attempts.get(original, 0) + 1
                    if attempt > 65535:
                        self.blocked = "ATTEMPT_OVERFLOW_RESET_REQUIRED"
                        return
                    self.identities[exit_id] = original
                    self.attempts[original] = attempt
                    self.exits += 1
                    for offset, value in enumerate((original, exit_id, attempt), start=1):
                        self._set(offset, value)
                    self._set(4, len(self.queue))
        # Retry idempotent register values until a subsequent PLC snapshot agrees.
        # Never bypass the engine's single writer or touch the grade/strobe devices.
        if not self.blocked:
            for device, value in self.desired.items():
                if raw.get(device) != value:
                    engine.write(str(device), [value], Priority.COMMAND, "link:rework")

    def status(self) -> dict:
        return {"rework": True, "queued": len(self.queue), "entries": self.entries,
                "exits": self.exits, "unmatched": self.unmatched, "blocked": self.blocked}
