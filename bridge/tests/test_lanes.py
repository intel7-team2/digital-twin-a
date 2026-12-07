"""Lane entry / pallet placing by cell ID: no sockets, no PLC, no operational API/DB."""
import unittest
from collections import deque
from types import SimpleNamespace

from bridge.core import Link
from bridge.devices import Device
from bridge.lanes import LaneTracker

LANES = {"enabled": True, "lanes": [
    {"name": "A", "grade": 1, "station": "2A-LA", "placed": "M2828"},
    {"name": "B", "grade": 2, "station": "2A-LB", "placed": "M3036"},
    {"name": "C", "grade": 3, "station": "2A-LC", "placed": "M3056"},
]}


class LaneTest(unittest.TestCase):
    def setUp(self):
        self.engine = SimpleNamespace(snapshot=SimpleNamespace(link=Link.ONLINE, at=1.0, raw={
            Device.parse(d): 0 for d in ("M2828", "M3036", "M3056")}))
        self.grades = SimpleNamespace(route_total=0, routes=deque())
        self.rework = SimpleNamespace(resets=0)
        self.t = LaneTracker(LANES, self.grades, self.rework)
        self.t.step(self.engine)

    def route(self, original, grade, known=True):
        self.grades.route_total += 1
        self.grades.routes.append((self.grades.route_total, original, grade, known, 1.0))
        self.t.step(self.engine)

    def place(self, device):
        raw = self.engine.snapshot.raw
        raw[Device.parse(device)] = 1
        self.t.step(self.engine)
        self.t.step(self.engine)            # held: one cell only
        raw[Device.parse(device)] = 0
        self.t.step(self.engine)

    def packed(self):
        return [(e["original"], e["payload"]["pallet"], e["payload"]["slot"])
                for e in self.t.events if e["event"] == "cell.packed"]

    def test_cells_are_sorted_then_packed_in_lane_order(self):
        self.route(101, 1)
        self.route(102, 2)
        self.route(103, 1)
        self.assertEqual([(e["station"], e["original"]) for e in self.t.events],
                         [("2A-LA", 101), ("2A-LB", 102), ("2A-LA", 103)])
        self.place("M2828")
        self.place("M3036")
        self.place("M2828")
        self.assertEqual(self.packed(), [(101, "A-1", 1), (102, "B-1", 1), (103, "A-1", 2)])

    def test_fifth_cell_starts_the_next_pallet(self):
        for c in range(1, 6):
            self.route(c, 3)
            self.place("M3056")
        self.assertEqual([p[1:] for p in self.packed()],
                         [("C-1", 1), ("C-1", 2), ("C-1", 3), ("C-1", 4), ("C-2", 1)])

    def test_ng_rework_and_unknown(self):
        self.route(201, 9)                  # known NG -> final NG exit
        self.route(202, 5)                  # re-measure: MC5, not a lane
        self.route(203, 9, known=False)     # no DB cell for it: nothing sent
        self.assertEqual([(e["station"], e["original"]) for e in self.t.events], [("2A-RJ2", 201)])

    def test_release_with_empty_queue_is_counted_not_guessed(self):
        self.place("M2828")
        self.assertEqual((self.t.missing, self.packed()), (1, []))

    def test_rework_reset_clears_queues(self):
        self.route(301, 1)
        self.rework.resets = 1
        self.place("M2828")
        self.assertEqual(self.t.missing, 1)

    def test_offline_does_nothing(self):
        self.engine.snapshot.link = Link.OFFLINE
        self.route(1, 1)
        self.assertEqual(list(self.t.events), [])


if __name__ == "__main__":
    unittest.main()
