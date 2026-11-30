"""End to end without Factory I/O: a fake Factory I/O client -> bridge -> simulated line_v0 PLC.

Checks that the line behaves as it does under plc/softplc.py (same ladder, same scene glue), plus the
fail-safe paths: Factory I/O going silent, the PLC link dropping, and the live API on top.
"""
import json
import socket
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from bridge import settings
from bridge.app import Bridge
from bridge.modbus_proto import ModbusClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "plc"))
import softplc  # noqa: E402

# Factory I/O coil layout (plc/tagmap.md): 16 Stop and 18 E-stop are NC (1 = not pressed), 19 Running
NC_STOP, NC_ESTOP, RUNNING = 16, 18, 19


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_until(pred, timeout=3.0, step=0.02):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(step)
    return False


class FakeFactoryIO:
    """Polls like Factory I/O: writes all sensor coils + register 0, reads actuators, every 20 ms."""

    def __init__(self, port: int):
        self.client = ModbusClient("127.0.0.1", port, timeout_s=1.0)
        self.coils = [0] * 22
        self.vision = 0
        self.actuators = [0] * 20
        self.polling = threading.Event()
        self.polling.set()
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            if self.polling.is_set():
                try:
                    self.client.write_coils(0, self.coils)
                    self.client.write_registers(0, [self.vision])
                    self.actuators = self.client.read_bits(2, 0, 20)
                except OSError:
                    self.client.close()
            time.sleep(0.02)

    def start(self):
        self.thread.start()

    def stop(self):
        self._stop.set()
        self.thread.join(1)
        self.client.close()


def reference_outputs(coils: list[int], seconds: float) -> list[bool]:
    """Run plc/softplc.py's Runtime with the same Factory I/O inputs for `seconds` of simulated time."""
    rt = softplc.Runtime()
    for i, v in enumerate(coils):
        rt.coils[i] = bool(v)
    t = 0.0
    while t < seconds:
        rt.last_rx = time.monotonic()
        rt.tick(0.01)
        t += 0.01
    return rt.outputs[:20]


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        cfg = settings.load(ROOT / "bridge" / "config" / "line_v0.toml")
        sim_port = free_port()
        cfg["sim"]["port"] = sim_port
        cfg["plc"]["modbus"]["port"] = sim_port
        cfg["fio"]["port"] = self.fio_port = free_port()
        cfg["live"]["port"] = self.live_port = free_port()
        cfg["live"]["sse_min_interval_ms"] = 50
        cfg["hmi"]["port"] = free_port()
        cfg["hmi"]["audit_path"] = None
        self.bridge = Bridge(cfg)
        self.bridge.start()
        self.fio = FakeFactoryIO(self.fio_port)
        self.fio.coils[NC_STOP] = self.fio.coils[NC_ESTOP] = 1

    def tearDown(self):
        self.fio.stop()
        self.bridge.stop()

    def get(self, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.live_port}{path}", timeout=2) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def test_line_runs_like_softplc_and_fails_safe(self):
        engine = self.bridge.engine
        self.fio.start()
        self.fio.coils[RUNNING] = 1  # press Play in Factory I/O

        self.assertTrue(wait_until(lambda: engine.value("line_running") is True), "ladder latched M2300")
        self.assertTrue(wait_until(lambda: engine.value("ocv_min") == 3500), "first-scan criteria written by ladder")
        time.sleep(1.0)
        ours = [bool(v) for v in self.fio.actuators]
        ref = reference_outputs(self.fio.coils, 1.5)
        # emit_cell (0) is a 0.1 s pulse; compare the steady outputs
        self.assertEqual(ours[1:], ref[1:], "actuators match plc/softplc.py for the same inputs")
        self.assertTrue(ours[8] and ours[16], "scene glue: removers forced ON")

        # E-stop pressed (NC opens): run latch drops, gated outputs go off within a few scans
        self.fio.coils[NC_ESTOP] = 0
        self.assertTrue(wait_until(lambda: engine.value("line_running") is False))
        self.assertTrue(wait_until(lambda: not any(self.fio.actuators[:8])))
        self.fio.coils[NC_ESTOP] = 1

        # Factory I/O goes silent -> Running cleared -> simulated PLC resets, outputs off
        self.fio.polling.clear()
        self.assertTrue(wait_until(lambda: engine.value("sim_running") is False, timeout=3))
        self.assertTrue(wait_until(lambda: not any(self.bridge.fio.model.actuators())))
        status, health = self.get("/health")
        self.assertEqual((status, health["status"], health["fio"]["link"]), (200, "degraded", "OFFLINE"))
        self.fio.polling.set()
        self.assertTrue(wait_until(lambda: engine.value("line_running") is True, timeout=3), "restarts on Play")

        # PLC link drops -> Factory I/O reads all OFF, health 503, snapshot STALE
        self.bridge.sim.stop()
        self.assertTrue(wait_until(lambda: engine.snapshot.link.value == "OFFLINE"))
        self.assertEqual(self.bridge.fio.model.actuators(), [0] * 20)
        status, health = self.get("/health")
        self.assertEqual((status, health["status"]), (503, "down"))
        status, snap = self.get("/snapshot")
        self.assertEqual((snap["link"], snap["quality"]), ("OFFLINE", "STALE"))

    def test_live_api(self):
        self.fio.start()
        self.fio.coils[RUNNING] = 1
        self.assertTrue(wait_until(lambda: self.bridge.engine.value("line_running") is True))
        # blocks are read one after another, so the first-scan criteria (D block) can show up one scan
        # after M2300 (M block): a snapshot is consistent per block, not across blocks
        self.assertTrue(wait_until(lambda: self.bridge.engine.value("ocv_max") == 3800))

        status, snap = self.get("/snapshot")
        self.assertEqual(status, 200)
        self.assertEqual((snap["line"], snap["link"], snap["quality"]), ("2A", "ONLINE", "GOOD"))
        self.assertIs(snap["tags"]["line_running"], True)
        self.assertEqual(snap["tags"]["ocv_max"], 3800)

        status, tags = self.get("/tags")
        self.assertIn({"name": "ocv_min", "device": "D2200", "kind": "word", "writer": "plc", "unit": "mV",
                       "scale": 1.0, "label": "전압 하한"}, tags["tags"])

        self.assertTrue(wait_until(lambda: self.bridge.heartbeat.plc_state() == "OK", timeout=4))
        status, health = self.get("/health")
        self.assertEqual((status, health["status"], health["heartbeat"]["plc"]), (200, "ok", "OK"))

        status, compat = self.get("/")  # plc/observe.py and plc/launch.py read these keys
        for key in ("connected", "simulation_running", "sensors", "outputs", "memory", "events"):
            self.assertIn(key, compat)
        self.assertTrue(compat["simulation_running"])
        self.assertTrue(compat["sensors"][NC_STOP])
        self.assertIn("D2400", compat["memory"])

        with urllib.request.urlopen(f"http://127.0.0.1:{self.live_port}/events", timeout=3) as r:
            self.assertEqual(r.headers["Content-Type"], "text/event-stream; charset=utf-8")
            lines = []
            while not any(line.startswith(b"data: ") for line in lines):
                lines.append(r.readline())
        data = json.loads(next(line for line in lines if line.startswith(b"data: "))[6:])
        self.assertIn("tags", data)

        status, body = self.get("/nope")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
