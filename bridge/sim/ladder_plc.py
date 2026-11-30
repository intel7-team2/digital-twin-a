"""line_v0 ladder as a Modbus PLC, so the bridge can sit between Factory I/O and "the PLC".

Runs the same instruction list and interpreter as plc/softplc.py (imported, not copied), but exposes
PLC memory instead of Factory I/O registers:

    coil n             = M n   (read/write)
    holding register n = D n   (read/write)

softplc.py mixes the Factory I/O side and the PLC side in one process. Its Factory I/O behaviour is
split like this:

    softplc.py                              here
    Factory I/O link alive (1 s)            bridge heartbeat M2252 toggling (3 s, interface.md)
    Factory I/O Running / Paused / Reset    bridge-written M2253 / M2254 / M2255
    outputs off when not running/M2300 off  same, applied to the output image M2100~M2119
    NG remover / supply remover forced ON   same (scene glue)
    Start pressed on the first scan         same

HMI command bits (docs/bridge-plan.md §4, proposed) are wired to the line_v0 panel inputs, the way the
PLC team would OR them into the panel logic:

    M2260 START  -> as if panel Start (M2015) were pressed
    M2261 STOP   -> as if panel Stop (M2016, NC) were pressed
    M2262 RESET  -> as if panel Reset (M2017) were pressed

Alarms, flash bits and tower lamps follow docs/hmi/alarm-contract.md (see sim/alarms.py).

The simulated PLC also toggles M2203 every second as the PLC heartbeat (interface.md); the line_v0
ladder itself has none.
"""
from __future__ import annotations

import argparse
import logging
import sys
import threading
import time
from pathlib import Path

from ..modbus_proto import ModbusServer
from .alarms import AlarmLogic, line_v0_rules

PLC_DIR = Path(__file__).resolve().parents[2] / "plc"
if str(PLC_DIR) not in sys.path:
    sys.path.insert(0, str(PLC_DIR))
from softplc import Ladder  # noqa: E402  (plc/softplc.py, unchanged)

log = logging.getLogger("bridge.sim")

OUT_BASE, OUT_COUNT = 2100, 20
FORCED_ON = (8, 16)          # NG remover, supply remover (always on in the scene)
GATED = 17                   # outputs 0..16 drop when M2300 (run latch) is off
HEARTBEAT_IN, HEARTBEAT_TIMEOUT_S = "M2252", 3.0
RUN, PAUSE, RESET = "M2253", "M2254", "M2255"
HMI_TO_PANEL = (("M2260", "M2015", 1), ("M2261", "M2016", 0), ("M2262", "M2017", 1))
PLC_HEARTBEAT = "M2203"


class LadderPlc:
    def __init__(self, ladder_path: Path | None = None):
        self.ladder_path = ladder_path
        self.lock = threading.RLock()
        self.ladder = self._new()
        self.inputs: dict[str, int] = {}     # every device a Modbus master wrote; re-applied each scan
        self.outputs = [0] * OUT_COUNT
        self.running = False
        self.last_hb_value: int | None = None
        self.last_hb_change = 0.0
        self.plc_hb = 0
        self.last_plc_hb = time.monotonic()
        self.requests = 0
        self.alarms = AlarmLogic(line_v0_rules())
        self.hb_seen = False
        self.fault_cause = 0
        self.prev_fault = 0

    def _new(self) -> Ladder:
        return Ladder(self.ladder_path) if self.ladder_path else Ladder()

    # ---- PLC scan -------------------------------------------------------------
    def tick(self, dt: float) -> None:
        with self.lock:
            now = time.monotonic()
            if now - self.last_plc_hb >= 1.0:
                self.plc_hb ^= 1
                self.last_plc_hb = now
            hb = self.inputs.get(HEARTBEAT_IN)
            if hb != self.last_hb_value:
                self.last_hb_value, self.last_hb_change = hb, now
            linked = hb is not None and now - self.last_hb_change < HEARTBEAT_TIMEOUT_S
            self.hb_seen = self.hb_seen or linked
            try:
                self._run_ladder(dt, now, linked)
            finally:
                self._alarms(now, linked)

    def _alarms(self, now: float, linked: bool) -> None:
        mem = self.ladder.mem
        fault = mem.get("M2390", 0)
        if fault and not self.prev_fault:  # which watchdog tripped: T31 = discharge timeout, else sort zone
            self.fault_cause = 17 if mem.get("T31", 0) else 3
        self.prev_fault = fault
        signals = {**self.inputs, **{k: v for k, v in mem.items() if k[0] in "MDT"},
                   "bridge_link_lost": self.hb_seen and not linked, "fault_cause": self.fault_cause}
        self.alarms.step(signals, self.inputs, now, running=bool(mem.get("M2300", 0)) and self.running)

    def _run_ladder(self, dt: float, now: float, linked: bool) -> None:
        run = linked and self.inputs.get(RUN, 0)
        if not run or self.inputs.get(RESET, 0):
            if self.running:
                log.info("ladder reset (linked=%s run=%s)", linked, self.inputs.get(RUN, 0))
                self.ladder = self._new()
            self.running = False
            self.outputs = [0] * OUT_COUNT
            return
        if self.inputs.get(PAUSE, 0):
            return
        start = not self.running
        if start:
            self.ladder = self._new()
            log.info("ladder start")
        self.running = True
        for dev, v in self.inputs.items():
            self.ladder.mem[dev] = v
        if start:
            self.ladder.mem["M2015"] = 1
        for hmi_bit, panel, value in HMI_TO_PANEL:
            if self.inputs.get(hmi_bit):
                self.ladder.mem[panel] = value
        self.ladder.scan(dt)
        out = [int(bool(self.ladder.mem[f"M{OUT_BASE + i}"])) for i in range(OUT_COUNT)]
        if not self.ladder.mem["M2300"]:
            out[:GATED] = [0] * GATED
        for i in FORCED_ON:
            out[i] = 1
        self.outputs = out

    # ---- memory as seen over Modbus ------------------------------------------
    def get(self, dev: str) -> int:
        bank, idx = dev[0], int(dev[1:])
        if bank == "M" and OUT_BASE <= idx < OUT_BASE + OUT_COUNT:
            return self.outputs[idx - OUT_BASE]
        if dev == PLC_HEARTBEAT:
            return self.plc_hb
        if dev in self.alarms.out:
            return self.alarms.out[dev]
        if dev in self.inputs and not self.running:
            return self.inputs[dev]
        v = self.ladder.mem.get(dev, self.inputs.get(dev, 0))
        return int(bool(v)) if bank == "M" else int(v) & 0xFFFF

    # DataModel (bridge.modbus_proto)
    def read_coils(self, address, count):
        with self.lock:
            return [self.get(f"M{address + i}") for i in range(count)]

    read_discrete_inputs = read_coils

    def read_holding_registers(self, address, count):
        with self.lock:
            return [self.get(f"D{address + i}") for i in range(count)]

    read_input_registers = read_holding_registers

    def write_coils(self, address, values):
        with self.lock:
            for i, v in enumerate(values):
                self.inputs[f"M{address + i}"] = int(bool(v))

    def write_registers(self, address, values):
        with self.lock:
            for i, v in enumerate(values):
                self.inputs[f"D{address + i}"] = int(v)

    def on_request(self):
        self.requests += 1


class SimRunner:
    """Ladder scan thread + Modbus server."""

    def __init__(self, host: str = "127.0.0.1", port: int = 5020, scan_ms: int = 10):
        self.plc = LadderPlc()
        self.server = ModbusServer(host, port, self.plc)
        self.scan_s = scan_ms / 1000
        self._stop = threading.Event()

    def start(self) -> None:
        self.server.start()
        threading.Thread(target=self._loop, name="sim-plc", daemon=True).start()
        log.info("simulated line_v0 PLC on %s:%d (coil n = M n, holding n = D n)", *self.server.server_address)

    def _loop(self) -> None:
        last = time.monotonic()
        while not self._stop.is_set():
            now = time.monotonic()
            self.plc.tick(min(now - last, 0.1))
            last = now
            time.sleep(self.scan_s)

    def stop(self) -> None:
        self._stop.set()
        self.server.stop()


def main() -> None:
    p = argparse.ArgumentParser(description="line_v0 ladder exposed as a Modbus PLC (M = coils, D = holding)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5020)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    runner = SimRunner(args.host, args.port)
    runner.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        runner.stop()


if __name__ == "__main__":
    main()
