import unittest

from bridge.core import Engine, Link, Priority, Quality, WriteQueue, WriteRequest
from bridge.devices import Device
from bridge.drivers.mem import MemoryDriver
from bridge.tags import TagTable

TAGS = TagTable.from_config([
    {"name": "run", "device": "M2300"},
    {"name": "stop_cmd", "device": "M2261", "writer": "bridge"},
    {"name": "sensor", "device": "M2000", "writer": "fio"},
    {"name": "count", "device": "D2400", "kind": "word"},
    {"name": "cell", "device": "D2100", "kind": "dword", "writer": "bridge"},
])


class WriteQueueTest(unittest.TestCase):
    def test_priority_and_coalescing(self):
        q = WriteQueue()
        a = q.put(WriteRequest("M", 2000, [1], Priority.SENSOR, "s"))
        q.put(WriteRequest("D", 2100, [5, 0], Priority.MEASUREMENT, "m"))
        b = q.put(WriteRequest("M", 2000, [0], Priority.SENSOR, "s"))
        q.put(WriteRequest("M", 2261, [1], Priority.STOP, "stop"))
        self.assertEqual(a.error, "superseded")
        reqs = q.drain()
        self.assertEqual([r.source for r in reqs], ["stop", "s", "m"])
        self.assertIs(reqs[1], b)
        self.assertEqual(len(q), 0)
        self.assertTrue(q.wakeup.is_set(), "STOP must wake the engine")

    def test_superseding_keeps_higher_priority(self):
        q = WriteQueue()
        q.put(WriteRequest("M", 1, [1], Priority.STOP, "x"))
        q.put(WriteRequest("M", 1, [0], Priority.OTHER, "x"))
        self.assertEqual(q.drain()[0].priority, Priority.STOP)


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.drv = MemoryDriver()
        self.engine = Engine(lambda: self.drv, TAGS, scan_ms=10)

    def test_scan_and_values(self):
        self.drv.poke("M2300", 1)
        self.drv.poke("D2400", 42)
        self.engine.scan_once()
        snap = self.engine.snapshot
        self.assertEqual(snap.link, Link.ONLINE)
        self.assertEqual(snap.quality, Quality.GOOD)
        self.assertEqual(snap.revision, 1)
        self.assertIs(self.engine.value("run"), True)
        self.assertEqual(self.engine.value("count"), 42)

    def test_writes_before_reads_in_priority_order(self):
        self.engine.write_tag("cell", 70001, Priority.MEASUREMENT)
        stop = self.engine.write_tag("stop_cmd", True, Priority.STOP)
        self.engine.scan_once()
        self.assertTrue(stop.done.is_set())
        self.assertIsNone(stop.error)
        self.assertEqual(self.drv.writes[0], ("M", 2261, [1]))
        self.assertEqual(self.drv.writes[1], ("D", 2100, [70001 & 0xFFFF, 1]))
        self.assertEqual(self.engine.value("cell"), 70001)

    def test_link_loss_and_recovery(self):
        self.drv.poke("D2400", 7)
        self.engine.scan_once()
        self.drv.fail = True
        req = self.engine.write_tag("sensor", True, Priority.SENSOR)
        self.engine.scan_once()
        snap = self.engine.snapshot
        self.assertEqual(snap.link, Link.OFFLINE)
        self.assertEqual(snap.quality, Quality.STALE)
        self.assertEqual(self.engine.value("count"), 7, "stale value kept, marked STALE")
        self.assertEqual(req.error, "link down")
        self.drv.fail = False
        self.engine.scan_once()
        self.assertEqual(self.engine.snapshot.link, Link.ONLINE)

    def test_never_connected_is_missing(self):
        self.drv.fail = True
        self.engine.scan_once()
        self.assertEqual(self.engine.snapshot.quality, Quality.MISSING)
        self.assertIsNone(self.engine.value("count"))

    def test_threaded_loop(self):
        self.engine.start()
        try:
            self.drv.poke("D2400", 3)
            snap = self.engine.wait_for(2, timeout=2)
            self.assertGreaterEqual(snap.revision, 3)
            self.assertEqual(snap.raw[Device("D", 2400)], 3)
        finally:
            self.engine.stop()


if __name__ == "__main__":
    unittest.main()
