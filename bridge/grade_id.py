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
whose grade is unknown (never measured, or a rework return without a re-measurement) gets
`unknown_grade` (default 9 = NG) and is counted, never silently guessed from order.

Re-measurement (12/7 contract, docs/role2/remeasure-contract.md): the role2 ladder measures each cell
entering the MC5 loop (X1104 falling, same rules as role1) into D2590 voltage / D2591 IR / D2592 grade
and then increments D2588. The cell leaves MC5 under a new part ID; at that exit (ReworkTracker) the
oldest measurement not yet used is given to the original ID, so the cell's next pass at D2030 gets the
new grade. An exit with no measurement before it stays unknown (NG) and is counted as `rm_missing`.

    [grade_id]
    enabled = true
    vision = "D2030"           # role2 upper vision, all-ID mode
    grade_to = "D2561"
    strobe = "M2544"
    pulse_ms = 300
    unknown_grade = 9
    capacity = 256
    exits = [ { discharge = "M2403", id = "D2400", grade = "D2405" }, ... ]
    remeasure = { seq = "D2588", voltage = "D2590", ir = "D2591", grade = "D2592" }   # optional
"""
from __future__ import annotations

from collections import OrderedDict, deque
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
        # measured = "!X1042": take D24n5 at measurement end (tester Is Busy falling) and use it at the
        # discharge, first in first out. The tester overwrites D24n5 when the next measurement starts,
        # which can happen while the cell still waits at the exit; reading it at the discharge then
        # hands role2 the NEXT cell's grade (12/7 run 9: NG and re-measure cells packed as A/B/C).
        self.measured: dict[Device, tuple[Device, bool]] = {}
        for e in cfg["exits"]:
            if e.get("measured"):
                self.measured[Device.parse(e["discharge"])] = (Device.parse(e["measured"].lstrip("!")),
                                                               e["measured"].startswith("!"))
        self.latched: dict[Device, deque[int]] = {d: deque(maxlen=4) for d in self.measured}
        self.latch_prev: dict[Device, bool] = {}
        self.latch_missing = 0
        self.rework = rework
        self.grades: OrderedDict[int, int] = OrderedDict()   # original cell ID -> grade, oldest first
        self.prev: dict[Device, int] = {}
        # exit vision ID that has not been discharged yet: the vision can read 0 at the discharge edge
        # (cell already moving, or reading between frames). One cell waits at an exit at a time, so the
        # last non-zero ID not yet used is that cell. Counted as `id_held`.
        self.held: dict[Device, tuple[int, bool]] = {}   # id register -> (last non-zero ID, used)
        self.id_held = 0
        self.last_vision: int | None = None
        self.registered = self.routed = self.unknown = self.no_id = self.evicted = 0
        self.last: dict | None = None
        rm = cfg.get("remeasure")
        self.rm = ({k: Device.parse(rm[k]) for k in ("seq", "voltage", "ir", "grade")}
                   if rm and rework is not None else None)
        self.rm_last_seq: int | None = None
        self.rm_waiting: deque[dict] = deque(maxlen=16)   # measured at MC5 entry, exit not seen yet
        self.rm_exits_seen = rework.exit_total if self.rm else 0
        self.rm_resets = getattr(rework, "resets", 0)
        self.rm_measured = self.rm_paired = self.rm_missing = self.rm_dropped = 0
        self.rm_returning: OrderedDict[int, dict] = OrderedDict()
        self.rm_return_evicted = 0
        self.events: deque[dict] = deque(maxlen=256)     # re-measurements for the collector (cell.test_end)
        # every hand-in to role2: (n, original ID, grade, grade was known, at) for the lane tracker
        self.route_total = 0
        self.routes: deque[tuple[int, int, int, bool, float]] = deque(maxlen=256)
        self._lock = threading.Lock()   # pulses run in threads; keep D2561/M2544 pairs apart

    def devices(self) -> set[Device]:
        out = {self.vision, self.grade_to, self.strobe} | set((self.rm or {}).values())
        for d, i, g in self.exits:
            out |= {d, i, g}
        out |= {m for m, _ in self.measured.values()}
        return out

    def _remember(self, cell: int, grade: int) -> None:
        self.grades.pop(cell, None)
        self.grades[cell] = grade
        self.registered += 1
        while len(self.grades) > self.capacity:
            self.grades.popitem(last=False)
            self.evicted += 1

    def _remeasure(self, snap) -> None:
        raw, rm, rw = snap.raw, self.rm, self.rework
        if rw.resets != self.rm_resets:        # operator reset: part IDs and the loop start over
            self.rm_resets = rw.resets
            self.rm_waiting.clear()
            self.rm_returning.clear()
        if rm["seq"] in raw:
            seq = raw[rm["seq"]]
            # seq back to 0 = role2 cleared its D25xx block (line stop), not a measurement
            if self.rm_last_seq is not None and seq and seq != self.rm_last_seq:
                grade = raw.get(rm["grade"], 0)
                if grade:
                    if len(self.rm_waiting) == self.rm_waiting.maxlen:
                        self.rm_dropped += 1
                    self.rm_waiting.append({"voltage": raw.get(rm["voltage"], 0), "ir": raw.get(rm["ir"], 0),
                                            "grade": grade, "at": snap.at})
                    self.rm_measured += 1
            self.rm_last_seq = seq
        for n, original, physical, attempt in list(rw.exit_log):
            if n <= self.rm_exits_seen:
                continue
            self.rm_exits_seen = n
            self.rm_returning[physical] = {"original": original, "physical": physical, "exit_at": snap.at}
            if len(self.rm_returning) > self.capacity:
                self.rm_returning.popitem(last=False)
                self.rm_return_evicted += 1
            if not self.rm_waiting:
                self.rm_missing += 1
                log.warning("MC5 exit %s (original %s) without a re-measurement -> unknown grade", physical, original)
                continue
            m = self.rm_waiting.popleft()
            self._remember(original, m["grade"])
            self.rm_paired += 1
            self.events.append({"original": original, "physical": physical, "attempt": attempt + 1, **m})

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
            if discharge in self.measured:
                mdev, falling = self.measured[discharge]
                if mdev in raw:
                    held_now = bool(raw[mdev]) != falling
                    if self.latch_prev.get(discharge) is False and held_now:
                        self.latched[discharge].append(raw.get(grade_dev, 0))
                    self.latch_prev[discharge] = held_now
            seen_id = raw.get(id_dev, 0)
            if seen_id and self.held.get(id_dev, (0, True))[0] != seen_id:
                self.held[id_dev] = (seen_id, False)
            now = int(bool(raw[discharge]))
            if self.prev.get(discharge) == 0 and now:
                cell, grade = seen_id, raw.get(grade_dev, 0)
                if discharge in self.measured:
                    if self.latched[discharge]:
                        grade = self.latched[discharge].popleft()
                    else:   # no measurement end seen (bridge started mid-cycle): not guessed
                        grade = 0
                        self.latch_missing += 1
                held, used = self.held.get(id_dev, (0, True))
                if not cell and held and not used:
                    cell = held
                    self.id_held += 1
                    log.info("discharge %s: vision read 0, using held id %s", discharge, held)
                if cell and cell == held:
                    self.held[id_dev] = (held, True)
                if not cell or not grade:
                    self.no_id += 1
                    log.warning("discharge %s without id/grade (id=%s grade=%s)", discharge, cell, grade)
                else:
                    self._remember(cell, grade)
            self.prev[discharge] = now
        if self.rm:
            self._remeasure(snap)
        if self.vision not in raw:
            return
        seen = raw[self.vision]
        before, self.last_vision = self.last_vision, seen
        if before is None or not seen or seen == before:
            return
        self.rm_returning.pop(seen, None)
        original = self._original(seen)
        grade = self.grades.pop(original, None)
        known = grade is not None
        if not known:
            self.unknown += 1
            grade = self.unknown_grade
            log.warning("vision id %s (original %s) has no grade -> %s", seen, original, grade)
        else:
            self.routed += 1
        self.route_total += 1
        self.routes.append((self.route_total, original, grade, known, snap.at))
        self.last = {"id": seen, "original": original, "grade": grade}
        threading.Thread(target=self._fire, args=(engine, grade), daemon=True).start()

    def _fire(self, engine, grade: int) -> None:
        with self._lock:
            engine.write(str(self.grade_to), [grade], Priority.COMMAND, "link:grade_id").done.wait(2)
            engine.write(str(self.strobe), [1], Priority.COMMAND, "link:grade_id").done.wait(2)
            time.sleep(self.pulse_s)
            engine.write(str(self.strobe), [0], Priority.COMMAND, "link:grade_id").done.wait(2)

    def status(self) -> dict:
        returning = self.rm_returning.copy()
        return {"grade_id": True, "pending": len(self.grades), "registered": self.registered,
                "routed": self.routed, "unknown": self.unknown, "no_id": self.no_id, "id_held": self.id_held, "latch_missing": self.latch_missing,
                "evicted": self.evicted, "last": self.last,
                **({"remeasure": {"measured": self.rm_measured, "paired": self.rm_paired,
                                  "waiting": len(self.rm_waiting), "missing": self.rm_missing,
                                  "dropped": self.rm_dropped, "return_pending": len(returning),
                                  "return_evicted": self.rm_return_evicted,
                                  "oldest_returns": list(returning.values())[:8]}} if self.rm else {})}
