"""Grade hand-in by cell ID: no sockets, no PLC, no operational API/DB."""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bridge.core import Link
from bridge.devices import Device
from bridge.grade_id import GradeRouter

EXITS = [{"discharge": f"M24{n}3", "id": f"D24{n}0", "grade": f"D24{n}5"} for n in range(4)]


class FakeEngine:
    def __init__(self):
        self.snapshot = SimpleNamespace(link=Link.ONLINE, raw={}, at=0.0)
        self.grades = []          # (D2561 value at the moment M2544 rises)

    def write(self, device, values, priority, source):
        d = Device.parse(device)
        if str(d) == "M2544" and values[0] == 1:
            self.grades.append(self.snapshot.raw.get(Device.parse("D2561")))
        self.snapshot.raw[d] = values[0]
        return SimpleNamespace(done=SimpleNamespace(wait=lambda t: True))


class SyncThread:
    def __init__(self, target, args=(), daemon=None):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


@patch("bridge.grade_id.threading.Thread", SyncThread)
class GradeIdTest(unittest.TestCase):
    def setUp(self):
        self.e = FakeEngine()
        self.rework = SimpleNamespace(identities={})
        self.r = GradeRouter({"exits": EXITS, "pulse_ms": 0}, self.rework)
        self.e.snapshot.raw.update({Device.parse(f"M24{n}3"): 0 for n in range(4)})
        self.e.snapshot.raw[Device.parse("D2030")] = 0
        self.r.step(self.e)

    def discharge(self, tester, cell, grade):
        raw = self.e.snapshot.raw
        raw[Device.parse(f"D24{tester}0")] = cell
        raw[Device.parse(f"D24{tester}5")] = grade
        raw[Device.parse(f"M24{tester}3")] = 1
        self.r.step(self.e)
        raw[Device.parse(f"M24{tester}3")] = 0
        self.r.step(self.e)

    def vision(self, cell):
        self.e.snapshot.raw[Device.parse("D2030")] = cell
        self.r.step(self.e)

    def test_overtaking_cells_keep_their_own_grade(self):
        self.discharge(0, 101, 1)
        self.discharge(1, 102, 2)
        self.discharge(2, 103, 3)
        for cell in (101, 103, 102):        # 103 overtakes 102 before the vision
            self.vision(cell)
        self.assertEqual(self.e.grades, [1, 3, 2])
        self.assertEqual((self.r.routed, self.r.unknown, len(self.r.grades)), (3, 0, 0))

    def test_same_id_seen_twice_is_routed_once(self):
        self.discharge(0, 7, 2)
        self.vision(7)
        self.vision(7)
        self.assertEqual(self.e.grades, [2])

    def test_rework_return_maps_back_to_original_id(self):
        self.discharge(3, 500, 5)           # sent to rework
        self.vision(500)
        self.rework.identities[812] = 500   # MC5 exit gave it a new physical id
        self.r.grades[500] = 2              # its re-measured grade, once that contract exists
        self.vision(812)
        self.assertEqual(self.e.grades, [5, 2])

    def test_unknown_cell_gets_ng_and_is_counted(self):
        self.vision(999)
        self.assertEqual(self.e.grades, [9])
        self.assertEqual(self.r.unknown, 1)

    def test_discharge_without_id_is_not_guessed(self):
        self.discharge(1, 0, 3)
        self.assertEqual((self.r.registered, self.r.no_id), (0, 1))

    def test_vision_reading_zero_at_discharge_uses_the_cell_it_saw(self):
        raw = self.e.snapshot.raw
        raw[Device.parse("D2400")] = 422      # cell waits at the T1 exit, vision sees it
        self.r.step(self.e)
        raw[Device.parse("D2400")] = 0        # vision drops to 0 just as the tester discharges
        self.discharge(0, 0, 5)
        self.vision(422)
        self.assertEqual(self.e.grades, [5])
        self.assertEqual((self.r.id_held, self.r.no_id), (1, 0))

    def test_held_id_is_used_once(self):
        self.discharge(0, 422, 2)             # normal discharge consumes 422
        self.discharge(0, 0, 3)               # next discharge with no new ID: not 422 again
        self.assertEqual((self.r.registered, self.r.no_id, self.r.id_held), (1, 1, 0))

    def test_level_held_high_registers_once_and_capacity_evicts_oldest(self):
        r = GradeRouter({"exits": EXITS, "pulse_ms": 0, "capacity": 2})
        raw = self.e.snapshot.raw
        r.step(self.e)
        for cell in (1, 2, 3):
            raw[Device.parse("D2400")], raw[Device.parse("D2405")] = cell, 1
            raw[Device.parse("M2403")] = 1
            r.step(self.e)
            r.step(self.e)                  # still high: no second registration
            raw[Device.parse("M2403")] = 0
            r.step(self.e)
        self.assertEqual((r.registered, r.evicted, list(r.grades)), (3, 1, [2, 3]))

    def test_offline_link_does_nothing(self):
        self.e.snapshot.link = Link.OFFLINE
        self.vision(5)
        self.assertEqual(self.e.grades, [])


@patch("bridge.grade_id.threading.Thread", SyncThread)
class MeasureLatchTest(unittest.TestCase):
    """Grade taken at measurement end, not at discharge (next measurement overwrites D24n5)."""

    def setUp(self):
        self.e = FakeEngine()
        exits = [dict(EXITS[0], measured="!X1042")]
        self.r = GradeRouter({"exits": exits, "pulse_ms": 0})
        raw = self.e.snapshot.raw
        raw.update({Device.parse(d): 0 for d in ("M2403", "D2400", "D2405", "D2030")})
        raw[Device.parse("X1042")] = 0
        self.r.step(self.e)

    def set(self, **kv):
        for k, v in kv.items():
            self.e.snapshot.raw[Device.parse(k)] = v
        self.r.step(self.e)

    def test_next_measurement_does_not_change_the_waiting_cells_grade(self):
        self.set(X1042=1, D2405=2)          # cell 662 measured: B
        self.set(X1042=0)                   # measurement end -> latch 2
        self.set(D2400=662)                 # waits at the exit
        self.set(X1042=1, D2405=3)          # next cell's measurement starts, D2405 = 3
        self.set(M2403=1)                   # 662 discharged now
        self.set(M2403=0)
        self.set(D2030=662)
        self.assertEqual(self.e.grades, [2])

    def test_discharge_without_a_measurement_end_is_not_guessed(self):
        self.set(D2400=700, D2405=1, M2403=1)
        self.assertEqual((self.r.latch_missing, self.r.no_id, self.r.registered), (1, 1, 0))

@patch("bridge.grade_id.threading.Thread", SyncThread)
class RemeasureTest(unittest.TestCase):
    """role2 ladder measures at MC5 entry (D2588 seq), the bridge pairs it with the MC5 exit."""

    def setUp(self):
        from bridge.rework import ReworkTracker
        self.e = FakeEngine()
        self.e.snapshot.at = 0.0
        self.rw = ReworkTracker({})
        self.r = GradeRouter({"exits": EXITS, "pulse_ms": 0, "remeasure": {
            "seq": "D2588", "voltage": "D2590", "ir": "D2591", "grade": "D2592"}}, self.rw)
        raw = self.e.snapshot.raw
        raw.update({Device.parse(f"M24{n}3"): 0 for n in range(4)})
        raw.update({Device.parse(d): 0 for d in ("D2030", "D2031", "D2032", "X10E2", "D2588")})
        self.tick()

    def tick(self):
        self.rw.step(self.e)
        self.r.step(self.e)

    def set(self, **kv):
        for k, v in kv.items():
            self.e.snapshot.raw[Device.parse(k)] = v
        self.tick()

    def measure(self, v, ir, grade):
        raw = self.e.snapshot.raw
        self.set(D2590=v, D2591=ir, D2592=grade, D2588=raw[Device.parse("D2588")] + 1)

    def test_rework_return_gets_its_remeasured_grade(self):
        self.set(D2400=500, D2405=5, M2403=1)
        self.set(M2403=0)
        self.set(D2030=500)                 # first pass: 5 -> MC5 loop
        self.set(D2031=500)                 # MC5 entry vision
        self.measure(365, 20, 1)            # role2 ladder re-measures: A
        self.set(D2032=812)                 # MC5 exit, new part ID
        self.assertEqual(self.r.status()["remeasure"]["oldest_returns"],
                         [{"original": 500, "physical": 812, "exit_at": 0.0}])
        self.set(D2030=812)                 # back at role2 vision
        self.assertEqual(self.e.grades, [5, 1])
        self.assertEqual(list(self.r.events), [{"original": 500, "physical": 812, "attempt": 2,
                                                "voltage": 365, "ir": 20, "grade": 1, "at": 0.0}])
        self.assertEqual(self.r.status()["remeasure"]["paired"], 1)
        self.assertEqual(self.r.status()["remeasure"]["return_pending"], 0)

    def test_exit_without_measurement_stays_unknown(self):
        self.set(D2031=600)
        self.set(D2032=900)                 # ladder never measured (contract not in the ladder yet)
        self.set(D2030=900)
        self.assertEqual(self.e.grades, [9])
        self.assertEqual((self.r.rm_missing, len(self.r.events)), (1, 0))

    def test_two_cells_in_the_loop_keep_their_order(self):
        self.set(D2031=1)
        self.measure(360, 20, 2)
        self.set(D2031=2)
        self.measure(370, 50, 3)
        self.set(D2032=11)
        self.set(D2032=12)
        self.set(D2030=12)
        self.set(D2030=11)
        self.assertEqual(self.e.grades, [3, 2])

    def test_seq_cleared_to_zero_is_not_a_measurement(self):
        self.measure(360, 20, 2)
        self.set(D2588=0)
        self.assertEqual(self.r.rm_measured, 1)

    def test_no_contract_keeps_old_behaviour(self):
        r = GradeRouter({"exits": EXITS, "pulse_ms": 0}, self.rw)
        self.assertIsNone(r.rm)
        self.assertNotIn("remeasure", r.status())


if __name__ == "__main__":
    unittest.main()


class FreezeSensorsTest(unittest.TestCase):
    def make(self, freeze):
        from bridge.fio import FioModel
        eng = SimpleNamespace(writes=[], snapshot=SimpleNamespace(raw={}))
        eng.write = lambda d, v, p, s: eng.writes.append((d, v[0]))
        m = FioModel(eng, {"devices": ["M2723"]}, {"first_coil": 1, "running": "M2253", "paused": "M2254",
                                                    "reset": "M2255"}, {"devices": ["Y1000"]}, None,
                     freeze_sensors_when_stopped=freeze)
        return m, eng

    def test_stop_does_not_send_all_zero_sensor_edge(self):
        m, eng = self.make(True)
        m.write_coils(0, [1, 1, 0, 0])      # running, beam clear (active LOW)
        m.write_coils(0, [0, 0, 0, 0])      # scene stopped: Factory I/O sends zeros
        self.assertEqual([v for d, v in eng.writes if d == "M2723"], [1])

    def test_default_keeps_previous_behaviour(self):
        m, eng = self.make(False)
        m.write_coils(0, [1, 1, 0, 0])
        m.write_coils(0, [0, 0, 0, 0])
        self.assertEqual([v for d, v in eng.writes if d == "M2723"], [1, 0])
