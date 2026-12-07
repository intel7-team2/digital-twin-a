"""MC5 physical-ID replacement tracking, adapted from Zone2BridgeV2.cs.

This restores identity registers only. It does not invent remeasurement results,
inject grades, or control the MC5 emitter. Reset with an empty scene after restart.
"""
from __future__ import annotations

from collections import deque
import json
import os
from pathlib import Path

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
        # (n, original, new physical ID, attempt) per MC5 exit; n counts up for the bridge's lifetime so
        # readers (grade_id remeasure pairing) can tell which exits they have already seen.
        self.exit_total = 0
        self.exit_log: deque[tuple[int, int, int, int]] = deque(maxlen=256)
        self.resets = 0  # operator resets; physical IDs may start again after one
        self.state_path = Path(cfg["state_path"]) if cfg.get("state_path") else None
        self.storage_error: str | None = None
        self.restored = False
        self._saved = None
        if self.state_path and self.state_path.exists():
            self._restore()

    def _contract(self):
        return [str(d) for d in (self.entry, self.exit, self.reset, self.result)] + [self.capacity]

    def _restore(self):
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if data["version"] != 1 or data["contract"] != self._contract():
                raise ValueError("state contract mismatch")
            def word(value):
                if type(value) is not int or not 1 <= value <= 65535:
                    raise ValueError("invalid identity/attempt")
                return value
            queue = deque(word(v) for v in data["queue"])
            if len(queue) > self.capacity:
                raise ValueError("saved queue exceeds capacity")
            identities = {word(int(k)): word(v) for k, v in data["identities"].items()}
            attempts = {word(int(k)): word(v) for k, v in data["attempts"].items()}
            counters = [data[k] for k in ("entries", "exits", "unmatched")]
            if any(type(v) is not int or v < 0 for v in counters):
                raise ValueError("invalid counters")
            self.queue, self.identities, self.attempts = queue, identities, attempts
            self.entries, self.exits, self.unmatched = counters
            resets = data.get("resets", 0)
            if type(resets) is not int or resets < 0:
                raise ValueError("invalid resets")
            self.resets = resets
            self.restored = True
            # Physical IDs may be reused after a scene/CPU reset; a matching
            # register value cannot prove that the same physical scene survived.
            self.blocked = "RESTART_RECONCILIATION_REQUIRED"
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            self.storage_error = type(exc).__name__
            self.blocked = "STATE_INVALID_RESET_REQUIRED"

    def _persist(self):
        if self.state_path is None or self.storage_error:
            return
        data = {"version": 1, "contract": self._contract(), "queue": list(self.queue),
                "identities": self.identities, "attempts": self.attempts,
                "entries": self.entries, "exits": self.exits, "unmatched": self.unmatched,
                "resets": self.resets, "blocked": self.blocked}
        encoded = json.dumps(data, sort_keys=True)
        if encoded == self._saved:
            return
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
            with temporary.open("w", encoding="utf-8") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.state_path)
            self._saved = encoded
        except OSError as exc:
            self.storage_error = type(exc).__name__
            self.blocked = "STATE_WRITE_FAILED_RESET_REQUIRED"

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
                self._persist()
            return
        raw = snap.raw
        if any(d not in raw for d in (self.entry, self.exit, self.reset)):
            return
        current = (raw[self.entry], raw[self.exit], bool(raw[self.reset]))
        before = self.previous
        self.previous = current
        entry, exit_id, resetting = current
        if resetting:
            # A reset level left ON across a restart is not a new operator action.
            if ((before is None and not (self.restored or self.storage_error))
                    or (before is not None and not before[2])):
                self.queue.clear()
                self.identities.clear()
                self.attempts.clear()
                self.blocked = None
                self.storage_error = None
                self.restored = False
                self.entries = self.exits = self.unmatched = 0
                self.resets += 1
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
                    # A part leaving MC5 that never passed the entry while we watched (scene start puts
                    # parts there, or it entered before a reset). With an empty queue it cannot shift
                    # any other cell's mapping, so count it and keep tracking; it gets no identity.
                    self.unmatched += 1
                else:
                    original = self.queue.popleft()
                    attempt = self.attempts.get(original, 0) + 1
                    if attempt > 65535:
                        self.blocked = "ATTEMPT_OVERFLOW_RESET_REQUIRED"
                        self._persist()
                        return
                    self.identities[exit_id] = original
                    self.attempts[original] = attempt
                    self.exits += 1
                    self.exit_total += 1
                    self.exit_log.append((self.exit_total, original, exit_id, attempt))
                    for offset, value in enumerate((original, exit_id, attempt), start=1):
                        self._set(offset, value)
                    self._set(4, len(self.queue))
        # Save identity changes before publishing the corresponding PLC registers.
        self._persist()
        # Retry idempotent register values until a subsequent PLC snapshot agrees.
        # Never bypass the engine's single writer or touch the grade/strobe devices.
        if not self.blocked:
            for device, value in self.desired.items():
                if raw.get(device) != value:
                    engine.write(str(device), [value], Priority.COMMAND, "link:rework")

    def status(self) -> dict:
        return {"rework": True, "queued": len(self.queue), "entries": self.entries,
                "exits": self.exits, "unmatched": self.unmatched, "blocked": self.blocked,
                "persistent": self.state_path is not None, "restored": self.restored,
                "storage_error": self.storage_error}
