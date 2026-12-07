"""Lane entry and pallet placing by cell ID, for cell.sorted / cell.packed (12/7).

The packout has no ID vision of its own (its D2030 vision is dropped in the team scene), so the bridge
follows each cell from the moment it knows the ID - role2's hand-in at D2030 (grade_id) - to the lane:

    1. grade_id hands grade g to role2 for original cell ID c. If g belongs to a lane, c joins that lane's
       queue and a `cell.sorted` event goes out at the lane station (2A-LA/LB/LC). A known NG goes out as
       `cell.sorted` at the NG station (2A-RJ2). Re-measure (5) goes to MC5 and is not a lane entry.
       A cell whose grade was unknown is NG on the line but has no DB cell yet, so no event.
    2. When that lane's robot releases a cell on the pallet (packout ladder "적재 Z 도착 흡착 해제", rising),
       the head of the lane queue is the placed cell: `cell.packed` at 2A-BOX with pallet "<lane>-<n>" and
       slot 1..4, counted per lane (battery-db schema/10_2a_lane_box.sql).

The queue is order-based inside one lane (single file belt between role2's pivot sorter and the robot).
A release with an empty queue is counted as `missing` and sends nothing. An operator rework reset clears
the queues (part IDs start again).

Lane pick vision (`vision = "D2603"`, 12/7): an all-ID vision just before each pick clamp. Every new ID it
reads joins that lane's `seen` list; a release takes the oldest seen ID instead of the queue head. Sorted
cells ahead of it in the queue were not seen at the pick point. They are counted as `lost` and recorded
as `cell.pick_missed`, so they no longer shift every later cell's ID. With nothing seen, the queue head
is used as before. If a skipped cell is later seen at packout, its packed event records the recovery.
A different actual lane is recorded on that event as `expected_lane`.

    [lanes]
    enabled = true
    ng_station = "2A-RJ2"
    slots = 4
    lanes = [ { name = "A", grade = 1, station = "2A-LA", placed = "M2828", vision = "D2603" }, ... ]
"""
from __future__ import annotations

from collections import OrderedDict, deque
import logging

from .core import Link
from .devices import Device

log = logging.getLogger("bridge.lanes")


class LaneTracker:
    ROUTE_HISTORY_LIMIT = 512

    def __init__(self, cfg: dict, grades, rework=None):
        self.grades = grades
        self.rework = rework
        self.ng_station = cfg.get("ng_station", "2A-RJ2")
        self.ng_grade = int(cfg.get("ng_grade", 9))
        self.slots = int(cfg.get("slots", 4))
        self.lanes = [{"name": str(l["name"]), "grade": int(l["grade"]), "station": l["station"],
                       "placed": Device.parse(l["placed"]),
                       "vision": Device.parse(l["vision"]) if l.get("vision") else None} for l in cfg["lanes"]]
        if len({l["grade"] for l in self.lanes}) != len(self.lanes):
            raise ValueError("[lanes]: one lane per grade")
        self.by_grade = {l["grade"]: l for l in self.lanes}
        self.queues: dict[str, deque[int]] = {l["name"]: deque(maxlen=64) for l in self.lanes}
        self.placed: dict[str, int] = {l["name"]: 0 for l in self.lanes}
        self.prev: dict[Device, int] = {}
        self.routes_seen = grades.route_total
        self.resets = getattr(rework, "resets", 0)
        self.seen: dict[str, deque[int]] = {l["name"]: deque(maxlen=16) for l in self.lanes}
        self.last_seen: dict[str, int] = {}
        self.skipped: OrderedDict[int, str] = OrderedDict()
        self.non_packout: OrderedDict[int, str] = OrderedDict()
        self.events: deque[dict] = deque(maxlen=512)   # for the collector
        self.sorted = self.ng = self.packed = self.missing = self.lost = self.by_vision = self.wrong_lane = 0

    def devices(self) -> set[Device]:
        return {l["placed"] for l in self.lanes} | {l["vision"] for l in self.lanes if l["vision"]}

    def step(self, engine) -> None:
        snap = engine.snapshot
        if snap.link is not Link.ONLINE:
            return
        if self.rework is not None and self.rework.resets != self.resets:
            self.resets = self.rework.resets
            for q in list(self.queues.values()) + list(self.seen.values()):
                q.clear()
            self.last_seen.clear()
            self.skipped.clear()
            self.non_packout.clear()
        for n, original, grade, known, at in list(self.grades.routes):
            if n <= self.routes_seen:
                continue
            self.routes_seen = n
            lane = self.by_grade.get(grade)
            self.non_packout.pop(original, None)
            if known and lane is None and grade in (self.ng_grade, 5):
                self.non_packout[original] = "NG" if grade == self.ng_grade else "REWORK"
                if len(self.non_packout) > self.ROUTE_HISTORY_LIMIT:
                    self.non_packout.popitem(last=False)
            if lane is not None:
                self.queues[lane["name"]].append(original)
                self.sorted += 1
                self.events.append({"event": "cell.sorted", "station": lane["station"], "original": original,
                                    "payload": {"lane": lane["name"], "grade": grade}, "at": at})
            elif grade == self.ng_grade and known:
                self.ng += 1
                self.events.append({"event": "cell.sorted", "station": self.ng_station, "original": original,
                                    "payload": {"grade": grade}, "at": at})
        raw = snap.raw
        for lane in self.lanes:
            name = lane["name"]
            v = lane["vision"]
            if v is not None and raw.get(v):
                phys = int(raw[v])
                if self.last_seen.get(name) != phys:
                    self.last_seen[name] = phys
                    original = getattr(self.rework, "identities", {}).get(phys, phys)
                    self.seen[name].append(original)
            d = lane["placed"]
            if d not in raw:
                continue
            now = int(bool(raw[d]))
            if self.prev.get(d) == 0 and now:
                q = self.queues[name]
                original = None
                expected = None
                recovered = False
                if self.seen[name]:
                    original = self.seen[name].popleft()
                    self.by_vision += 1
                    expected = self.skipped.pop(original, None)
                    recovered = expected is not None
                    if recovered:
                        self.lost -= 1
                    if original in q:
                        while q[0] != original:
                            gone = q.popleft()
                            self.skipped[gone] = name
                            if len(self.skipped) > self.ROUTE_HISTORY_LIMIT:
                                self.skipped.popitem(last=False)
                            self.lost += 1
                            log.warning("lane %s: cell %s was skipped by the pick vision", name, gone)
                            self.events.append({"event": "cell.pick_missed", "station": lane["station"],
                                                "original": gone, "payload": {"lane": name}, "at": snap.at})
                        q.popleft()
                    elif expected is None:
                        for other, waiting in self.queues.items():
                            if original in waiting:
                                waiting.remove(original)
                                expected = other
                                break
                        expected = expected or self.non_packout.pop(original, None)
                elif q:
                    original = q.popleft()
                if original is None:
                    self.missing += 1
                    log.warning("lane %s placed a cell with no cell ID queued", name)
                else:
                    k = self.placed[lane["name"]]
                    self.placed[lane["name"]] = k + 1
                    self.packed += 1
                    payload = {"lane": name, "pallet": f"{name}-{k // self.slots + 1}",
                               "slot": k % self.slots + 1}
                    if recovered:
                        payload["recovered_pick_miss"] = True
                    if expected is not None and expected != name:
                        self.wrong_lane += 1
                        payload["expected_lane"] = expected
                        log.warning("cell %s packed in lane %s after routing to %s", original, name, expected)
                    self.events.append({"event": "cell.packed", "station": "2A-BOX", "original": original,
                                        "payload": payload, "at": snap.at})
            self.prev[d] = now

    def status(self) -> dict:
        return {"lanes": True, "sorted": self.sorted, "ng": self.ng, "packed": self.packed,
                "missing": self.missing, "lost": self.lost, "by_vision": self.by_vision, "wrong_lane": self.wrong_lane,
                "queued": {k: len(q) for k, q in self.queues.items()},
                "placed": dict(self.placed)}
