"""Several PLCs behind one bridge (drivers/multi.py) and the links between them (links.py)."""
import time
import unittest

from bridge.core import Engine
from bridge.devices import Device
from bridge.drivers.mem import MemoryDriver
from bridge.drivers.multi import MultiDriver
from bridge.links import LinkRunner
from bridge.tags import TagTable
from bridge.tests.test_e2e import wait_until


def two_plcs():
    plcs = []

    def make(cfg):
        plcs.append(MemoryDriver())
        return plcs[-1]

    multi = MultiDriver([
        {"name": "role1", "backend": "mem", "devices": ["X1000-X10FF", "M2000-M2499", "D2400-D2499"]},
        {"name": "role2", "backend": "mem", "devices": ["X1100-X11FF", "M2500-M2699", "D2500-D2599"]},
    ], broadcast=["M2252-M2255"], make=make)
    return multi, plcs


class MultiDriverTest(unittest.TestCase):
    def test_routes_split_and_broadcast(self):
        multi, (p1, p2) = two_plcs()
        multi.write("M", 2498, [1, 1, 1, 1])        # M2498, M2499 -> role1; M2500, M2501 -> role2
        self.assertEqual((p1.mem[Device("M", 2499)], p2.mem[Device("M", 2500)]), (1, 1))
        self.assertNotIn(Device("M", 2500), p1.mem)
        multi.write("M", 2252, [1, 0, 1, 0])        # heartbeat + Running: both PLCs
        self.assertEqual((p1.mem[Device("M", 2254)], p2.mem[Device("M", 2254)]), (1, 1))
        p1.poke("X1021", 1)
        p2.poke("X1100", 1)
        self.assertEqual(multi.read("X", 0x1020, 2), [0, 1])
        self.assertEqual(multi.read("X", 0x1100, 1), [1])
        self.assertEqual(multi.read("M", 2499, 2), [1, 1], "a block across two PLCs reads from both")
        p2.fail = True
        with self.assertRaises(Exception) as e:
            multi.read("M", 2499, 2)
        self.assertIn("role2", str(e.exception))


class LinkTest(unittest.TestCase):
    def test_grade_handoff_and_mirror(self):
        multi, (p1, p2) = two_plcs()
        tags = TagTable.from_config([{"name": "running", "device": "M2000"}])
        links = LinkRunner(None, [
            {"mirror": {"to": "M2699", "from": "M2000"}},
            {"when": "M2403", "set": {"D2561": "D2405"}, "pulse": "M2544", "pulse_ms": 100, "skip_zero": True},
        ])
        engine = Engine(lambda: multi, tags, scan_ms=10, extra_devices=links.devices())
        links.engine = engine
        engine.start()
        links.start()
        try:
            p1.poke("M2000", 1)
            self.assertTrue(wait_until(lambda: p2.mem.get(Device("M", 2699)) == 1), "role2 runs with role1")
            time.sleep(0.1)
            p1.poke("M2403", 1)          # a cell never measured (grade 0) leaves: not handed on
            self.assertTrue(wait_until(lambda: links.status()[1]["skipped"] == 1))
            p1.poke("M2403", 0)
            time.sleep(0.1)
            p1.poke("D2405", 3)          # tester 1 grade C
            p1.poke("M2403", 1)          # tester 1 sends the cell to the merge belt
            self.assertTrue(wait_until(lambda: p2.mem.get(Device("D", 2561)) == 3))
            self.assertTrue(wait_until(lambda: any(w[0] == "M" and w[1] == 2544 and w[2] == [1] for w in p2.writes)))
            self.assertTrue(wait_until(lambda: p2.mem.get(Device("M", 2544)) == 0), "pulse ends")
            self.assertEqual(links.status()[1]["fired"], 1)
            self.assertNotIn(Device("D", 2561), p1.mem, "role2's device never written to role1")
        finally:
            links.stop()
            engine.stop()


if __name__ == "__main__":
    unittest.main()
