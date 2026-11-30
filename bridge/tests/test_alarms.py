"""Alarm contract (docs/hmi/alarm-contract.md): simulated PLC side, bridge monitor, HMI view."""
import json
import unittest
import urllib.request

from bridge.alarms import load_definitions
from bridge.sim.alarms import AlarmLogic, Rule
from bridge.tests.test_e2e import NC_ESTOP, ROOT, wait_until
from bridge.tests.test_mc import HmiEndToEndTest


class AlarmLogicTest(unittest.TestCase):
    def setUp(self):
        self.cause = {"e": False, "h": False, "m": False}
        self.logic = AlarmLogic([
            Rule(1, 0, True, lambda s: self.cause["e"], stops_line=True),
            Rule(3, 1, True, lambda s: self.cause["h"], stops_line=True),
            Rule(6, 2, False, lambda s: self.cause["m"]),
        ])

    def step(self, t, **inputs):
        self.logic.step({}, inputs, t, running=True)
        return self.logic.out

    def test_lamps_ack_reset(self):
        o = self.step(0.1)
        self.assertEqual((o["M2210"], o["M2211"], o["M2212"], o["M2214"]), (0, 0, 1, 0), "normal run: green only")

        self.cause["m"] = True
        o = self.step(0.1)
        self.assertEqual((o["M2211"], o["M2214"], o["D2910"], o["D2918"]), (1, 1, 1 << 5, 1 << 5))
        o = self.step(0.7)
        self.assertEqual((o["M2211"], o["M2214"]), (0, 0), "yellow flashes while unacknowledged, buzzer once")

        self.cause["h"] = True
        o = self.step(1.0)
        self.assertEqual((o["M2210"], o["M2212"], o["M2214"], o["D2926"]), (1, 0, 1, 3), "high: red flash, first-out 3")
        o = self.step(1.1, M2264=1)
        self.assertEqual(o["M2214"], 0, "buzzer silenced, lamps unchanged")
        self.assertEqual(o["M2210"], 1)
        o = self.step(1.2, M2263=1)
        self.assertEqual((o["D2918"], o["M2210"], o["M2211"]), (0, 1, 1), "after ACK: steady red and yellow")
        o = self.step(1.7)
        self.assertEqual((o["M2210"], o["M2211"]), (1, 1))

        self.cause["h"] = self.cause["m"] = False
        o = self.step(2.0)
        self.assertEqual(o["D2910"], 1 << 2, "latched high alarm stays, medium clears by itself")
        o = self.step(2.1, M2262=1)
        self.assertEqual((o["D2910"], o["D2926"], o["M2212"]), (0, 0, 1), "RESET clears latch and first-out")

        self.cause["e"] = True
        o = self.step(3.0)
        self.assertEqual((o["M2210"], o["M2214"], o["M2212"], o["D2927"] & 1), (1, 1, 0, 1))
        o = self.step(3.3)
        self.assertEqual(o["M2210"], 0, "emergency: 2 Hz")

    def test_csv(self):
        defs = load_definitions(ROOT / "docs" / "hmi" / "alarms.csv")
        self.assertEqual(defs[1].priority, 0)
        self.assertEqual(defs[17].bit, (2911, 0))
        self.assertEqual({d.source for d in defs.values()}, {"plc", "bridge"})


class AlarmEndToEndTest(HmiEndToEndTest):
    def alarms(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.live_port}/alarms", timeout=2) as r:
            return json.load(r)

    def active(self):
        return {a["code"]: a for a in self.alarms()["active"]}

    def test_reads_stop_start_and_refusals(self):
        pass  # covered in test_mc

    def test_criteria_needs_level_and_order(self):
        pass

    def test_plc_down_and_http_commands(self):
        pass

    def test_estop_alarm_flow(self):
        self.fio.coils[NC_ESTOP] = 0
        self.assertTrue(wait_until(lambda: 1 in self.active(), timeout=3))
        a = self.active()[1]
        self.assertEqual((a["priority"], a["acked"], a["first_out"]), ("EMERGENCY", False, True))
        self.assertEqual(self.mc.read_words("D2910", 1)[0] & 1, 1, "HMI reads the alarm word")
        self.assertTrue(wait_until(lambda: self.mc.read_bits("M2210", 1) == [1]), "red lamp on")
        self.assertTrue(wait_until(lambda: self.mc.read_bits("M2210", 1) == [0]), "and flashing")

        self.mc.write_bits("M2263", [1])  # ACK button
        self.mc.write_bits("M2263", [0])
        self.assertTrue(wait_until(lambda: self.active()[1]["acked"], timeout=3))

        self.fio.coils[NC_ESTOP] = 1      # released: latched until RESET
        self.assertTrue(wait_until(lambda: self.bridge.engine.value("panel_estop") is True))
        self.assertIn(1, self.active())
        self.mc.write_bits("M2262", [1])  # RESET (line is stopped, so allowed)
        self.mc.write_bits("M2262", [0])
        self.assertTrue(wait_until(lambda: 1 not in self.active(), timeout=4))
        kinds = [(e["type"], e["code"]) for e in self.alarms()["events"]]
        for k in (("alarm.raised", 1), ("alarm.acked", 1), ("alarm.cleared", 1)):
            self.assertIn(k, kinds)

        self.bridge.sim.stop()            # bridge's own alarm: PLC link lost
        self.assertTrue(wait_until(lambda: 19 in self.active(), timeout=4))
        self.assertEqual(self.mc.read_words("D2298", 1)[0] & 1, 1)


if __name__ == "__main__":
    unittest.main()
