"""Signals between PLCs (stations) that are not wired to each other yet.

While role1 and role2 run as separate ladders (separate GX Simulator2 instances, see drivers/multi.py),
the bridge carries the handoff between them. Each rule reads the snapshot and writes through the engine's
write queue, like everything else that writes to a PLC.

    [[link]]                       # keep a copy: role2 may run while role1 runs
    mirror = { to = "M2699", from = "M2000" }

    [[link]]                       # role1 tester 1 sends a cell to the merge belt -> role2 receives its grade
    when = "M2403"                 # rising edge (prefix "!" for falling)
    set = { D2561 = "D2405" }      # device <- device (or a number)
    pulse = "M2544"                # then 0 -> 1 -> 0
    pulse_ms = 300
    skip_zero = true               # do nothing if a copied value is 0 (e.g. a cell left over from the
                                   # previous run, never measured)

This replaces the grade hand-in that plc/role2/Zone2BridgeV2.cs did (D2561 + M2544 pulse). It belongs in
the PLC once the ladders are merged; the rules make the dependency explicit until then.
"""
from __future__ import annotations

import logging
import threading
import time

from .core import Engine, Link, Priority
from .devices import Device

log = logging.getLogger("bridge.links")


class Rule:
    def __init__(self, cfg: dict):
        self.mirror = None
        if "mirror" in cfg:
            self.mirror = (Device.parse(cfg["mirror"]["to"]), Device.parse(cfg["mirror"]["from"]))
            return
        when = cfg["when"]
        self.falling = when.startswith("!")
        self.when = Device.parse(when.lstrip("!"))
        self.set: dict[Device, Device | int] = {}
        for to, src in cfg.get("set", {}).items():
            self.set[Device.parse(to)] = int(src) if isinstance(src, int) else Device.parse(str(src))
        self.pulse = Device.parse(cfg["pulse"]) if cfg.get("pulse") else None
        self.pulse_s = float(cfg.get("pulse_ms", 300)) / 1000
        self.skip_zero = bool(cfg.get("skip_zero", False))
        self.skipped = 0
        self.prev: bool | None = None
        self.fired = 0

    def devices(self) -> set[Device]:
        if self.mirror:
            return set(self.mirror)
        out = {self.when} | set(self.set) | {s for s in self.set.values() if isinstance(s, Device)}
        return out | ({self.pulse} if self.pulse else set())


class LinkRunner:
    def __init__(self, engine: Engine, rules: list[dict], rework: dict | None = None,
                 grade_id: dict | None = None, lanes: dict | None = None):
        self.engine = engine
        self.rules = [Rule(r) for r in rules]
        from .rework import ReworkTracker
        self.rework = ReworkTracker(rework) if rework and rework.get("enabled") else None
        from .grade_id import GradeRouter
        self.grade_id = (GradeRouter(grade_id, self.rework)
                         if grade_id and grade_id.get("enabled") else None)
        from .lanes import LaneTracker
        self.lanes = (LaneTracker(lanes, self.grade_id, self.rework)
                      if lanes and lanes.get("enabled") and self.grade_id else None)
        self._stop = threading.Event()

    def devices(self) -> set[Device]:
        out: set[Device] = set()
        for r in self.rules:
            out |= r.devices()
        if self.rework:
            out |= self.rework.devices()
        if self.grade_id:
            out |= self.grade_id.devices()
        if self.lanes:
            out |= self.lanes.devices()
        return out

    def step(self) -> None:
        if self.rework:
            self.rework.step(self.engine)
        if self.grade_id:
            self.grade_id.step(self.engine)
        if self.lanes:
            self.lanes.step(self.engine)
        snap = self.engine.snapshot
        if snap.link is not Link.ONLINE:
            return
        raw = snap.raw
        for r in self.rules:
            if r.mirror:
                to, src = r.mirror
                if src in raw and raw.get(to) != raw[src]:
                    self.engine.write(str(to), [raw[src]], Priority.COMMAND, "link:mirror")
                continue
            if r.when not in raw:
                continue
            now = bool(raw[r.when]) != r.falling
            if r.prev is False and now:
                values = {to: (src if isinstance(src, int) else raw.get(src, 0)) for to, src in r.set.items()}
                if r.skip_zero and any(v == 0 for v in values.values()):
                    r.skipped += 1
                    log.warning("link %s skipped: zero value %s", r.when, {str(k): v for k, v in values.items()})
                    r.prev = now
                    continue
                r.fired += 1
                threading.Thread(target=self._fire, args=(r, values), daemon=True).start()
            r.prev = now

    def _fire(self, r: Rule, values: dict[Device, int]) -> None:
        reqs = [self.engine.write(str(to), [v], Priority.COMMAND, f"link:{r.when}") for to, v in values.items()]
        for q in reqs:
            q.done.wait(2)
        if r.pulse:
            on = self.engine.write(str(r.pulse), [1], Priority.COMMAND, f"link:{r.when}")
            on.done.wait(2)
            time.sleep(r.pulse_s)
            self.engine.write(str(r.pulse), [0], Priority.COMMAND, f"link:{r.when}")
        log.info("link %s -> %s%s", r.when, {str(k): v for k, v in values.items()},
                 f" + pulse {r.pulse}" if r.pulse else "")

    def status(self) -> list[dict]:
        rules = [{"mirror": [str(d) for d in r.mirror]} if r.mirror else
                {"when": ("!" if r.falling else "") + str(r.when), "fired": r.fired, "skipped": r.skipped}
                for r in self.rules]
        return (rules + ([self.rework.status()] if self.rework else [])
                + ([self.grade_id.status()] if self.grade_id else [])
                + ([self.lanes.status()] if self.lanes else []))

    def start(self) -> None:
        def loop():
            rev = 0
            while not self._stop.is_set():
                snap = self.engine.wait_for(rev, timeout=0.5)
                if snap.revision != rev:
                    rev = snap.revision
                    try:
                        self.step()
                    except Exception:
                        log.exception("link step failed")
        threading.Thread(target=loop, name="links", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
