"""B5 collector: rules -> outbox -> POST /events, against a fake battery-db API."""
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from bridge.collect import Collector, event_uuid
from bridge.core import Engine
from bridge.drivers.mem import MemoryDriver
from bridge.tags import TagTable
from bridge.tests.test_e2e import wait_until

KEY = "test-key-not-secret"
STATIONS = {"2A-IN", "2A-T1", "2A-T2", "2A-RT", "2A-LA", "2A-RJ2", "2A-BOX"}


class FakeApi:
    """Just enough of battery-db api/app/routes_write.py: runs, events with event_id dedupe."""

    def __init__(self):
        self.events: dict[str, dict] = {}
        self.runs: dict[int, dict] = {}
        self.health: list[dict] = []
        self.down = False
        api = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if api.down:
                    return self.reply(503, {"detail": "down"})
                if self.headers.get("Authorization") != f"Bearer {KEY}":
                    return self.reply(401, {"detail": "bad key"})
                if self.path == "/runs":
                    rid = len(api.runs) + 1
                    api.runs[rid] = body | {"ended": False}
                    return self.reply(201, {"run_id": rid, "line": body["line"], "purpose": body["purpose"]})
                if self.path.startswith("/runs/") and self.path.endswith("/end"):
                    api.runs[int(self.path.split("/")[2])]["ended"] = True
                    return self.reply(200, {})
                if self.path == "/collector/health":
                    api.health.append(body)
                    return self.reply(201, {"id": len(api.health)})
                if self.path == "/events":
                    evs = body["events"]
                    bad = sorted({e["station_code"] for e in evs} - STATIONS)
                    if bad:
                        return self.reply(422, {"detail": {"unknown_stations": bad}})
                    new = [e for e in evs if e["event_id"] not in api.events]
                    for e in new:
                        assert e["event_id"] == event_uuid(e["run_id"], e["seq"])
                        api.events[e["event_id"]] = e
                    return self.reply(200, {"received": len(evs), "inserted": len(new),
                                            "duplicates": len(evs) - len(new)})
                self.reply(404, {})

            def reply(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


TAGS = TagTable.from_config([
    {"name": "t1_done", "device": "M2402"},
    {"name": "t1_voltage", "device": "D2402", "kind": "word", "scale": 0.01},
    {"name": "t1_ir", "device": "D2403", "kind": "word"},
    {"name": "t1_grade", "device": "D2405", "kind": "word"},
    {"name": "t1_cell", "device": "D2400", "kind": "word"},
    {"name": "t1_busy", "device": "M2400"},
    {"name": "t1_out", "device": "M2403"},
])
RULES = [{"when": "t1_done", "event": "cell.test_end", "station": "2A-T1",
          "values": {"ocv_mv": "t1_voltage*1000", "ir_mohm": "t1_ir", "result_code": "t1_grade"},
          "payload": {"attempt": 1}}]


class CollectorTest(unittest.TestCase):
    def setUp(self):
        self.api = FakeApi()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # sqlite WAL files on Windows
        self.plc = MemoryDriver()
        self.engine = Engine(lambda: self.plc, TAGS, scan_ms=10)
        self.engine.start()

    def tearDown(self):
        self.engine.stop()
        self.api.stop()
        self.tmp.cleanup()

    def make(self, key=KEY, rules=RULES, station="2A-IN", rework=None, outbox="o.sqlite3", remeasure=None, lanes=None):
        cfg = {"enabled": True, "rule": rules, "outbox_path": str(Path(self.tmp.name) / outbox),
               "flush_ms": 50, "event_station": station, "end_run_on_stop": True}
        with mock.patch.dict("os.environ", {"BATTERY_API_URL": self.api.url, "BATTERY_API_KEY": key}):
            return Collector(self.engine, cfg, rework=rework, remeasure=remeasure, lanes=lanes)

    def pulse(self, device, level=1):
        self.plc.poke(device, level)
        time.sleep(0.15)
        self.plc.poke(device, 1 - level)
        time.sleep(0.15)

    def sent(self, n):
        self.assertTrue(wait_until(lambda: len(self.api.events) == n))
        return sorted(self.api.events.values(), key=lambda e: e["seq"])

    def measure(self, v, ir, grade):
        self.plc.poke("D2402", v)
        self.plc.poke("D2403", ir)
        self.plc.poke("D2405", grade)
        self.plc.poke("M2402", 1)
        time.sleep(0.15)
        self.plc.poke("M2402", 0)
        time.sleep(0.15)

    def test_rule_events_reach_api_once(self):
        col = self.make()
        col.start()
        time.sleep(0.1)
        self.measure(372, 16, 1)
        self.measure(381, 0, 9)
        self.assertTrue(wait_until(lambda: len(self.api.events) == 2))
        evs = sorted(self.api.events.values(), key=lambda e: e["seq"])
        self.assertEqual([e["entity_id"] for e in evs], ["R0001-000001", "R0001-000002"])
        self.assertEqual(evs[0]["payload"] | {}, {"attempt": 1, "ocv_mv": 3720, "ir_mohm": 16, "result_code": 1,
                                                  "cell_no_source": "bridge"})
        self.assertEqual((evs[0]["station_code"], evs[0]["event_type"], evs[0]["source"]),
                         ("2A-T1", "cell.test_end", "2A"))

        # resending the same rows (e.g. outbox restored) is harmless: same ids, counted as duplicates
        col.outbox.db.execute("UPDATE event SET sent = 0")
        self.assertTrue(wait_until(lambda: col.stats["duplicates"] == 2))
        self.assertEqual(len(self.api.events), 2)

        col.stop()
        self.assertTrue(self.api.runs[1]["ended"], "run ended on stop")
        last = self.api.health[-1]
        self.assertEqual((last["line"], last["run_id"], last["events"], last["outbox_pending"]), ("2A", 1, 2, 0))
        self.assertGreater(last["polls"], 0)
        self.assertIsNone(col.outbox.meta("run_id"))

    def test_api_down_then_back(self):
        self.api.down = True
        col = self.make()
        col.start()
        time.sleep(0.1)
        self.measure(370, 20, 1)
        self.measure(360, 40, 2)
        time.sleep(0.3)
        self.assertEqual(col.outbox.counts()["pending"], 2, "kept locally while the API is down")
        self.assertIn("503", col.last_error or "")
        self.api.down = False
        self.assertTrue(wait_until(lambda: col.outbox.counts() == {"pending": 0, "sent": 2, "dead": 0}, timeout=4))
        self.assertEqual(len(self.api.events), 2)
        col.stop()

    def test_bad_key_blocks_and_bad_event_is_set_aside(self):
        col = self.make(key="wrong")
        col.start()
        self.measure(370, 20, 1)
        self.assertTrue(wait_until(lambda: col.blocked is not None))
        self.assertEqual(self.api.events, {})
        self.assertEqual(col.outbox.counts()["pending"], 1, "nothing lost, waits for a good key")
        col._stop.set()

        rules = RULES + [{"when": "t1_done", "event": "cell.weird", "station": "2A-NOPE"}]
        col2 = Collector(self.engine, {"rule": rules, "outbox_path": str(Path(self.tmp.name) / "o2.sqlite3"),
                                       "flush_ms": 50})
        col2.api = col.api.__class__(self.api.url, KEY)
        col2.start()
        self.measure(371, 21, 1)
        self.assertTrue(wait_until(lambda: col2.outbox.counts()["dead"] == 1))
        self.assertEqual(col2.outbox.counts()["sent"], 1, "the good event of the batch still goes")
        col2._stop.set()

    def test_rework_return_keeps_the_original_cell_id(self):
        class Rework:  # what ReworkTracker exposes after MC5 swapped part 101 for 205
            identities, attempts, blocked, resets = {}, {}, None, 0

        rules = [dict(RULES[0], cell_id="t1_cell")]
        col = self.make(rules=rules, rework=Rework())
        col.start()
        time.sleep(0.1)
        self.plc.poke("D2400", 101)
        self.measure(372, 16, 5)                       # first pass: remeasure
        Rework.identities, Rework.attempts = {205: 101}, {101: 1}
        self.plc.poke("D2400", 205)
        self.measure(371, 17, 1)                       # rework return under a new part ID
        self.plc.poke("D2400", 0)
        self.measure(370, 18, 1)                       # no ID read: no guessed identity
        self.assertTrue(wait_until(lambda: len(self.api.events) == 3))
        evs = sorted(self.api.events.values(), key=lambda e: e["seq"])
        self.assertEqual([e["entity_id"] for e in evs], ["R0001-000101", "R0001-000101", None])
        self.assertEqual([(e["payload"].get("physical_id"), e["payload"].get("attempt")) for e in evs],
                         [(101, 1), (205, 2), (None, 1)])
        self.assertTrue(evs[2]["payload"]["cell_id_missing"])
        self.assertEqual(col.cell_no, 0, "no bridge numbers when the part ID is the identity")
        col.stop()

    def test_role2_remeasure_is_a_second_test_of_the_same_cell(self):
        from collections import deque
        from types import SimpleNamespace

        class Rework:
            identities, attempts, blocked, resets = {812: 500}, {500: 1}, None, 0

        rm = SimpleNamespace(events=deque())
        col = self.make(rules=[dict(RULES[0], cell_id="t1_cell")], rework=Rework(), remeasure=rm)
        col.start()
        time.sleep(0.1)
        rm.events.append({"original": 500, "physical": 812, "attempt": 2, "voltage": 365, "ir": 20,
                          "grade": 1, "at": time.time()})
        ev = self.sent(1)[0]
        self.assertEqual((ev["event_type"], ev["station_code"], ev["entity_id"]),
                         ("cell.test_end", "2A-RT", "R0001-000500"))
        self.assertEqual({k: ev["payload"][k] for k in ("ocv_mv", "ir_mohm", "vxr", "result_code", "attempt",
                                                         "physical_id", "source_ladder")},
                         {"ocv_mv": 3650, "ir_mohm": 20, "vxr": 7300, "result_code": 1, "attempt": 2,
                          "physical_id": 812, "source_ladder": "role2"})
        col.stop()

    def test_lane_events_use_the_same_cell_id(self):
        from collections import deque
        from types import SimpleNamespace

        class Rework:
            identities, attempts, blocked, resets = {}, {}, None, 0

        lanes = SimpleNamespace(events=deque(), placed={"A": 0})
        col = self.make(rules=[dict(RULES[0], cell_id="t1_cell")], rework=Rework(), lanes=lanes)
        col.start()
        time.sleep(0.1)
        now = time.time()
        lanes.events.extend([
            {"event": "cell.sorted", "station": "2A-LA", "original": 101, "payload": {"lane": "A", "grade": 1}, "at": now},
            {"event": "cell.pick_missed", "station": "2A-LA", "original": 101, "payload": {"lane": "A"}, "at": now},
            {"event": "cell.packed", "station": "2A-BOX", "original": 101,
             "payload": {"lane": "A", "pallet": "A-1", "slot": 1, "recovered_pick_miss": True}, "at": now},
            {"event": "cell.sorted", "station": "2A-RJ2", "original": 102, "payload": {"grade": 9}, "at": now}])
        evs = self.sent(4)
        self.assertEqual([(e["event_type"], e["station_code"], e["entity_id"]) for e in evs],
                         [("cell.sorted", "2A-LA", "R0001-000101"), ("cell.pick_missed", "2A-LA", "R0001-000101"),
                          ("cell.packed", "2A-BOX", "R0001-000101"),
                          ("cell.sorted", "2A-RJ2", "R0001-000102")])
        self.assertEqual((evs[2]["payload"]["pallet"], evs[2]["payload"]["slot"]), ("A-1", 1))
        self.assertTrue(evs[2]["payload"]["recovered_pick_miss"])
        col.stop()

    def test_cell_id_read_as_zero_at_the_edge_uses_the_last_unused_id(self):
        col = self.make(rules=[dict(RULES[0], cell_id="t1_cell")])
        col.start()
        time.sleep(0.1)
        self.plc.poke("D2400", 422)
        time.sleep(0.15)
        self.plc.poke("D2400", 0)             # vision lost the cell before the edge
        self.measure(372, 16, 2)
        self.measure(371, 17, 1)              # no new ID: 422 is not reused
        evs = self.sent(2)
        self.assertEqual([e["entity_id"] for e in evs], ["R0001-000422", None])
        self.assertTrue(evs[0]["payload"]["cell_id_held"])
        self.assertTrue(evs[1]["payload"]["cell_id_missing"])
        col.stop()

    def test_pallet_numbers_continue_after_a_bridge_restart_in_the_same_run(self):
        from collections import deque
        from types import SimpleNamespace
        lanes = SimpleNamespace(events=deque(), placed={"A": 0})
        col = self.make(lanes=lanes)
        col.start()
        time.sleep(0.1)
        self.measure(372, 16, 1)            # opens the run
        self.sent(1)
        lanes.placed["A"] = 3
        lanes.events.append({"event": "cell.packed", "station": "2A-BOX", "original": 5,
                             "payload": {"lane": "A", "pallet": "A-1", "slot": 3}, "at": time.time()})
        self.sent(2)
        lanes2 = SimpleNamespace(events=deque(), placed={"A": 0})   # restarted bridge, run still open
        col2 = self.make(lanes=lanes2)
        self.assertEqual(lanes2.placed, {"A": 3})   # next pallet is A-1 slot 4, then A-2, never A-1 again
        col2.outbox.db.close()
        col.stop()

    def test_values_latched_at_measure_end_go_with_the_discharged_cell(self):
        # cell 101 waits at the exit for the merge flag while 102 is measured; the tester has overwritten
        # its registers by the time 101 is discharged
        rules = [dict(RULES[0], when="t1_out", latch="!t1_busy", cell_id="t1_cell")]
        self.plc.poke("M2400", 1)
        time.sleep(0.1)
        col = self.make(rules=rules)
        col.start()
        time.sleep(0.15)
        for v in (372, 381):
            self.plc.poke("D2402", v)
            self.plc.poke("M2400", 0)                  # measurement end -> latch
            time.sleep(0.15)
            self.plc.poke("M2400", 1)                  # next measurement starts
            time.sleep(0.15)
        self.plc.poke("D2402", 999)                    # third cell still being measured
        for cell in (101, 102, 103):
            self.plc.poke("D2400", cell)
            self.pulse("M2403")
        evs = self.sent(3)
        self.assertEqual([(e["entity_id"], e["payload"]["ocv_mv"]) for e in evs],
                         [("R0001-000101", 3720), ("R0001-000102", 3810), ("R0001-000103", None)])
        self.assertTrue(evs[2]["payload"]["values_missing"], "no measurement seen: no guessed values")
        col.stop()

    def test_blocked_tracker_and_reset_never_reuse_an_identity(self):
        class Rework:
            identities, attempts, blocked, resets = {205: 101}, {101: 1}, None, 0

        rules = [dict(RULES[0], cell_id="t1_cell")]
        rework = Rework()
        col = self.make(rules=rules, rework=rework)
        col.start()
        time.sleep(0.1)
        self.plc.poke("D2400", 205)
        rework.blocked = "RESTART_RECONCILIATION_REQUIRED"
        self.measure(371, 17, 1)                       # map may be stale: no entity
        rework.blocked, rework.identities, rework.attempts, rework.resets = None, {}, {}, 1
        self.plc.poke("D2400", 101)
        self.measure(372, 16, 1)                       # part IDs restarted: new epoch, not the old 101
        evs = self.sent(2)
        self.assertEqual([e["entity_id"] for e in evs], [None, "R0001-100101"])
        self.assertEqual(evs[0]["payload"]["identity_blocked"], "RESTART_RECONCILIATION_REQUIRED")
        self.assertEqual(evs[0]["payload"]["physical_id"], 205)
        col.stop()
        self.assertEqual(col.id_epoch, 0, "a new run starts at epoch 0")

    def test_open_run_keeps_its_numbering(self):
        col = self.make()                              # bridge numbers
        col.outbox.set_meta("run_id", 7)
        col.outbox.db.close()
        with self.assertRaises(ValueError):
            self.make(rules=[dict(RULES[0], cell_id="t1_cell")])

    def test_cell_rules_cannot_mix_part_ids_and_bridge_numbers(self):
        rules = [dict(RULES[0], cell_id="t1_cell"), RULES[0]]
        with self.assertRaises(ValueError):
            self.make(rules=rules)

    def test_falling_edge_rule(self):
        rules = [dict(RULES[0], when="!t1_done")]
        self.plc.poke("M2402", 1)
        time.sleep(0.1)
        col = self.make(rules=rules)
        col.start()
        time.sleep(0.15)
        self.assertEqual(col.stats["events"], 0, "no event for the state at start")
        self.plc.poke("M2402", 0)
        self.assertTrue(wait_until(lambda: len(self.api.events) == 1))
        col.stop()

    def test_alarm_and_command_events(self):
        class Alarms:
            events = [{"seq": 1, "type": "alarm.raised", "code": 1, "at": time.time(),
                       "priority": "EMERGENCY", "station": "조작반", "what": "비상정지 눌림"}]

        col = self.make()
        col.alarms = Alarms()
        col.start()
        self.assertTrue(wait_until(lambda: len(self.api.events) == 1))
        e = next(iter(self.api.events.values()))
        self.assertEqual((e["event_type"], e["station_code"], e["payload"]["code"]), ("alarm.raised", "2A-IN", 1))
        col.stop()


if __name__ == "__main__":
    unittest.main()


class ConfigLoadTest(unittest.TestCase):
    def build_offline(self, cfg):
        from bridge.app import Bridge
        for section in ("fio", "hmi", "live"):
            cfg[section]["port"] = 0
        with mock.patch.dict("os.environ", {"BATTERY_API_URL": "", "BATTERY_API_KEY": ""}):
            bridge = Bridge(cfg, driver_factory=MemoryDriver)
        for server in (bridge.fio.server, bridge.mc, bridge.live.server):
            self.addCleanup(server.server_close)
        return bridge

    def test_packout3_wires_remeasure_and_lanes_into_the_collector(self):
        import tomllib
        root = Path(__file__).resolve().parents[2]
        cfg = tomllib.loads((root / "bridge/config/line_2a_packout3.toml").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cfg["collector"] |= {"enabled": True, "outbox_path": str(Path(tmp) / "o.sqlite3")}
            cfg["rework"]["state_path"] = str(Path(tmp) / "rework.json")
            cfg.pop("sim", None)
            bridge = self.build_offline(cfg)
            col = bridge.collector
            self.assertIs(col.remeasure, bridge.links.grade_id)
            self.assertIs(col.lanes, bridge.links.lanes)
            self.assertIs(bridge.links.lanes.grades, bridge.links.grade_id)
            col.outbox.db.close()

    def test_fixed_candidate_collector_builds(self):
        import tomllib
        root = Path(__file__).resolve().parents[2]
        cfg = tomllib.loads((root / "bridge/config/line_2a_fixed_candidate.toml").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cfg["collector"] |= {"enabled": True, "outbox_path": str(Path(tmp) / "o.sqlite3")}
            cfg["rework"]["state_path"] = str(Path(tmp) / "rework.json")
            cfg.pop("sim", None)
            bridge = self.build_offline(cfg)
            col = bridge.collector
            self.assertIs(col.rework, bridge.links.rework)
            self.assertEqual([(r.when, r.latch, r.cell_id) for r in col.rules],
                             [(f"tester{n}_discharge", f"machining_center_{n - 1}_is_busy", f"tester{n}_cell_id")
                              for n in range(1, 5)])
            col.outbox.db.close()
