"""Grade hand-in by cell ID instead of by discharge order.

Before: when a role1 tester discharged a cell (M24n3 rising) the bridge wrote that tester's grade to
role2 at once (D2561 + M2544). Role2 queues grades in arrival order, so one overtaking cell between the
tester and the role2 sorter gave every following cell the wrong grade.

Now:
    1. a vision sensor in "all ID" mode over each tester exit puts the waiting cell's Factory I/O part
       ID into D24n0 (role1 "cell ID" word, previously unused);
    2. when the tester discharges (M24n3 rising) the bridge remembers {ID: grade (D24n5)};
    3. when the role2 upper vision (D2030) reads a new ID, the bridge looks the grade up and only then
       writes D2561 and pulses M2544 - the moment role2's own C# bridge used to inject grades.

Rework returns carry a new physical ID; the ReworkTracker maps it back to the original ID. A cell
whose grade is unknown (never measured, or a rework return without a new measurement contract) gets
`unknown_grade` (default 9 = NG) and is counted, never silently guessed from order.

    [grade_id]
    enabled = true
    vision = "D2030"           # role2 upper vision, all-ID mode
    grade_to = "D2561"
    strobe = "M2544"
    pulse_ms = 300
    unknown_grade = 9
    capacity = 256
    exits = [ { discharge = "M2403", id = "D2400", grade = "D2405" }, ... ]
"""
from __future__ import annotations

from collections import OrderedDict
import logging
import threading
import time

from .core import Link, Priority
from .devices import Device

log = logging.getLogger("bridge.grade_id")


class GradeRouter:
    def __init__(self, cfg: dict, rework=None):
        self.vision = Device.parse(cfg.get("vision", "D2030"))
        self.grade_to = Device.parse(cfg.get("grade_to", "D2561"))
        self.strobe = Device.parse(cfg.get("strobe", "M2544"))
        self.pulse_s = float(cfg.get("pulse_ms", 300)) / 1000
        self.unknown_grade = int(cfg.get("unknown_grade", 9))
        self.capacity = int(cfg.get("capacity", 256))
        self.exits = [(Device.parse(e["discharge"]), Device.parse(e["id"]), Device.parse(e["grade"]))
                      for e in cfg["exits"]]
        self.rework = rework
        self.grades: OrderedDict[int, int] = OrderedDict()   # original cell ID -> grade, oldest first
        self.prev: dict[Device, int] = {}
        self.last_vision: int | None = None
        self.registered = self.routed = self.unknown = self.no_id = self.evicted = 0
        self.last: dict | None = None
        self._lock = threading.Lock()   # pulses run in threads; keep D2561/M2544 pairs apart

    def devices(self) -> set[Device]:
        out = {self.vision, self.grade_to, self.strobe}
        for d, i, g in self.exits:
            out |= {d, i, g}
        return out

    def _original(self, phys: int) -> int:
        if self.rework is not None:
            return self.rework.identities.get(phys, phys)
        return phys

    def step(self, engine) -> None:
        snap = engine.snapshot
        if snap.link is not Link.ONLINE:
            return
        raw = snap.raw
        for discharge, id_dev, grade_dev in self.exits:
            if discharge not in raw:
                continue
            now = int(bool(raw[discharge]))
            if self.prev.get(discharge) == 0 and now:
                cell, grade = raw.get(id_dev, 0), raw.get(grade_dev, 0)
                if not cell or not grade:
                    self.no_id += 1
                    log.warning("discharge %s without id/grade (id=%s grade=%s)", discharge, cell, grade)
                else:
                    self.grades.pop(cell, None)
                    self.grades[cell] = grade
                    self.registered += 1
                    while len(self.grades) > self.capacity:
                        self.grades.popitem(last=False)
                        self.evicted += 1
            self.prev[discharge] = now
        if self.vision not in raw:
            return
        seen = raw[self.vision]
        before, self.last_vision = self.last_vision, seen
        if before is None or not seen or seen == before:
            return
        original = self._original(seen)
        grade = self.grades.pop(original, None)
        if grade is None:
            self.unknown += 1
            grade = self.unknown_grade
            log.warning("vision id %s (original %s) has no grade -> %s", seen, original, grade)
        else:
            self.routed += 1
        self.last = {"id": seen, "original": original, "grade": grade}
        threading.Thread(target=self._fire, args=(engine, grade), daemon=True).start()

    def _fire(self, engine, grade: int) -> None:
        with self._lock:
            engine.write(str(self.grade_to), [grade], Priority.COMMAND, "link:grade_id").done.wait(2)
            engine.write(str(self.strobe), [1], Priority.COMMAND, "link:grade_id").done.wait(2)
            time.sleep(self.pulse_s)
            engine.write(str(self.strobe), [0], Priority.COMMAND, "link:grade_id").done.wait(2)

    def status(self) -> dict:
        return {"grade_id": True, "pending": len(self.grades), "registered": self.registered,
                "routed": self.routed, "unknown": self.unknown, "no_id": self.no_id,
                "evicted": self.evicted, "last": self.last}
