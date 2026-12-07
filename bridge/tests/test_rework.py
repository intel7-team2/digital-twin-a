"""Identity continuity tests, no sockets and no operational API/DB."""
import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from bridge.core import Link
from bridge.devices import Device
from bridge.links import LinkRunner
from bridge.rework import ReworkTracker


class FakeEngine:
    def __init__(self):
        self.snapshot = SimpleNamespace(link=Link.ONLINE, raw={})
        self.writes = []

    def write(self, device, values, priority, source):
        self.writes.append((device, values, source))
        self.snapshot.raw[Device.parse(device)] = values[0]


class ReworkTest(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.tracker = ReworkTracker({})
        self.scan()

    def scan(self, entry=0, exit_id=0, reset=0):
        self.engine.snapshot.raw.update({Device.parse("D2031"): entry,
                                        Device.parse("D2032"): exit_id,
                                        Device.parse("X10E2"): reset})
        self.tracker.step(self.engine)

    def result(self):
        return [self.engine.snapshot.raw.get(Device("D", 2579+i), 0) for i in range(5)]

    def test_multiple_cells_keep_fifo_and_no_level_duplicates(self):
        self.scan(entry=101)
        self.scan(entry=101)
        self.scan(entry=102)
        self.scan(exit_id=901)
        self.assertEqual(self.result(), [102, 101, 901, 1, 1])
        self.scan(exit_id=902)
        self.assertEqual(self.result(), [102, 102, 902, 1, 0])
        self.assertEqual((self.tracker.entries, self.tracker.exits), (2, 2))

    def test_second_pass_inherits_original_id_and_increments_attempt(self):
        self.scan(entry=101)
        self.scan(exit_id=901)
        self.scan(entry=901)
        self.scan(exit_id=999)
        self.assertEqual(self.result(), [101, 101, 999, 2, 0])

    def test_simultaneous_entry_and_exit(self):
        self.scan(entry=10, exit_id=20)
        self.assertEqual(self.result(), [10, 10, 20, 1, 0])

    def test_unmatched_exit_never_fabricates_identity(self):
        self.scan(exit_id=500)              # e.g. a part the scene start put at the MC5 exit
        self.assertIsNone(self.tracker.blocked)
        self.assertEqual((self.tracker.unmatched, self.tracker.identities), (1, {}))
        self.assertEqual(self.engine.writes, [])
        self.scan(entry=10)                 # tracking goes on for the next cell
        self.scan(exit_id=600)
        self.assertEqual(self.tracker.identities, {600: 10})

    def test_link_loss_requires_explicit_reset(self):
        self.scan(entry=12)
        self.engine.snapshot.link = Link.OFFLINE
        self.tracker.step(self.engine)
        self.engine.snapshot.link = Link.ONLINE
        self.scan(exit_id=15)
        self.assertEqual(self.tracker.exits, 0)
        self.assertEqual(self.tracker.blocked, "LINK_LOST_RESET_REQUIRED")

    def test_queue_overflow_blocks_without_silent_eviction(self):
        self.tracker.capacity = 1
        self.scan(entry=10)
        self.scan(entry=11)
        self.assertEqual(list(self.tracker.queue), [10])
        self.assertEqual(self.tracker.blocked, "QUEUE_FULL_RESET_REQUIRED")

    def test_startup_seeds_values_without_claiming_existing_cell(self):
        self.tracker = ReworkTracker({})
        self.scan(entry=44, exit_id=55)
        self.assertEqual((self.tracker.entries, self.tracker.exits), (0, 0))

    def test_link_runner_polls_required_devices_and_publishes_status(self):
        links = LinkRunner(self.engine, [], {"enabled": True})
        self.assertTrue(self.tracker.devices() <= links.devices())
        links.step()
        self.scan(entry=88)
        links.step()
        self.assertEqual(links.status()[0]["queued"], 1)
        self.assertTrue(all(2579 <= Device.parse(d).index <= 2583 and d.startswith("D")
                            for d, _, _ in self.engine.writes))

    def test_checkpoint_preserves_mapping_queue_and_blocks_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"state.json"
            self.tracker = ReworkTracker({"state_path": str(path)})
            self.scan()
            self.scan(entry=101)
            self.scan(exit_id=901)
            self.scan(entry=102)
            self.tracker = ReworkTracker({"state_path": str(path)})
            self.assertEqual(self.tracker.identities, {901: 101})
            self.assertEqual(self.tracker.attempts, {101: 1})
            self.assertEqual(list(self.tracker.queue), [102])
            self.engine.writes.clear()
            self.scan(exit_id=902)
            self.assertEqual(self.engine.writes, [])
            self.assertEqual(self.tracker.blocked, "RESTART_RECONCILIATION_REQUIRED")
            self.scan(reset=1)
            self.assertIsNone(self.tracker.blocked)
            self.assertEqual(json.loads(path.read_text())["identities"], {})

    def test_corrupt_checkpoint_is_preserved_until_explicit_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"state.json"
            path.write_text("broken")
            self.tracker = ReworkTracker({"state_path": str(path)})
            self.scan(entry=42, exit_id=99)
            self.assertEqual(path.read_text(), "broken")
            self.assertEqual(self.engine.writes, [])
            self.assertEqual(self.tracker.blocked, "STATE_INVALID_RESET_REQUIRED")
            self.scan(reset=1)
            self.assertEqual(json.loads(path.read_text())["queue"], [])

    def test_checkpoint_failure_blocks_plc_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            self.tracker = ReworkTracker({"state_path": str(Path(directory)/"state.json")})
            self.scan()
            self.engine.writes.clear()
            with patch("bridge.rework.os.replace", side_effect=OSError("disk unavailable")):
                self.scan(entry=88)
            self.assertEqual(self.engine.writes, [])
            self.assertEqual(self.tracker.blocked, "STATE_WRITE_FAILED_RESET_REQUIRED")
            self.scan(reset=1)
            self.assertIsNone(self.tracker.blocked)

    def test_checkpoint_from_different_device_contract_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"state.json"
            self.tracker = ReworkTracker({"state_path": str(path)})
            self.scan()
            other = ReworkTracker({"state_path": str(path), "entry": "D2034"})
            self.assertEqual(other.blocked, "STATE_INVALID_RESET_REQUIRED")

    def test_stale_reset_level_cannot_erase_restored_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = {"state_path": str(Path(directory)/"state.json")}
            self.tracker = ReworkTracker(cfg)
            self.scan()
            self.scan(entry=101)
            self.tracker = ReworkTracker(cfg)
            self.scan(reset=1)
            self.scan(reset=1)
            self.assertEqual(list(self.tracker.queue), [101])
            self.assertEqual(self.tracker.blocked, "RESTART_RECONCILIATION_REQUIRED")
            self.scan(reset=0)
            self.scan(reset=1)
            self.assertFalse(self.tracker.queue)
            self.assertIsNone(self.tracker.blocked)


if __name__ == "__main__":
    unittest.main()
