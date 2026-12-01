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
    def test_address_mapping_preserves_ownership_and_batch_order(self):
        plcs = []
        def make(cfg):
            self.assertNotIn("address_map", cfg)
            plcs.append(MemoryDriver())
            return plcs[-1]
        multi = MultiDriver([
            {"devices": ["M2500-M2699"]},
            {"devices": ["M2700-M2899", "D2060-D2067"],
             "address_map": {"M2800-M2899": "M2500", "D2067": "D2030"}},
        ], make=make)
        multi.write_many([("M", 2799, [7, 8, 9]), ("D", 2066, [350, 42])])
        self.assertEqual(plcs[1].read("M", 2799, 1), [7])
        self.assertEqual(plcs[1].read("M", 2500, 2), [8, 9])
        self.assertEqual(plcs[1].read("D", 2030, 1), [42])
        self.assertEqual(multi.read_blocks([("M", 2799, 3), ("D", 2066, 2)]), [[7, 8, 9], [350, 42]])
        multi.write("M", 2501, [1])
        self.assertEqual(plcs[0].read("M", 2501, 1), [1])
        self.assertEqual(plcs[1].read("M", 2501, 1), [9])

    def test_partial_broadcast_does_not_spill_into_neighbours(self):
        multi, (p1, p2) = two_plcs()
        multi.write("M", 2251, [9, 1, 1, 1, 1, 8])
        self.assertEqual(p1.read("M", 2251, 6), [9, 1, 1, 1, 1, 8])
        self.assertEqual(p2.read("M", 2251, 6), [0, 1, 1, 1, 1, 0])

    def test_invalid_address_maps_are_rejected(self):
        for mapping in ({"M2800": "D2500"}, {"M2800-M2810": "M2500", "M2805": "M2505"}):
            with self.assertRaises(ValueError):
                MultiDriver([{"backend": "mem", "address_map": mapping}])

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
