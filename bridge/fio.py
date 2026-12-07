"""Factory I/O side: the bridge is the Modbus TCP server Factory I/O connects to (127.0.0.1:502).

Same register layout as plc/softplc.py, so the line_v0 scene needs no change:

    Factory I/O writes coils 0..18      -> sensors  -> PLC M2000..M2018   (bridge writes)
    Factory I/O writes coils 19/20/21   -> Running / Paused / Reset -> M2253 / M2254 / M2255
    Factory I/O writes holding reg 0    -> LOT vision -> PLC D2000
    Factory I/O reads discrete inputs   <- actuators <- PLC M2100..M2119 (from the latest snapshot)

Scenes wired to scattered PLC addresses (role1: X1021, X1024, ... / Y1000, Y1003, ...) give device
lists instead of a start + count:

    sensors    = { devices = ["X1021", "X1024", ...] }    coil n             -> devices[n]
    actuators  = { devices = ["Y1000", "Y1003", ...] }    discrete input n   <- devices[n]
    registers  = { devices = ["D2031", "D2030", ...] }    holding register n -> devices[n] (Factory I/O analog/int in)
    analog_out = { devices = ["D2066", "D2064", ...] }    input register n   <- devices[n] (set points, speeds)

With a device list only sensors that changed are written (each MX write is a separate call), plus a
full refresh every `refresh_s` so the PLC catches up after a reconnect.

Fail-safe: if the PLC link is down or the snapshot is older than `max_age_s`, Factory I/O reads all
actuators OFF. If Factory I/O stops talking for `link_timeout_s`, the Running bit is cleared.
"""
from __future__ import annotations

import logging
import struct
import threading
import time

from .core import Engine, Link, Priority
from .devices import Device
from .modbus_proto import ModbusServer

log = logging.getLogger("bridge.fio")

SIZE = 128


def _devices(spec: dict) -> list[Device]:
    if "devices" in spec:
        return [Device.parse(d) for d in spec["devices"]]
    first = Device.parse(spec["device"])
    return [first.offset(i) for i in range(int(spec["count"]))]


class FioModel:
    def __init__(self, engine: Engine, sensors: dict, control: dict, actuators: dict, registers: dict | None,
                 max_age_s: float = 0.5, refresh_s: float = 2.0, analog_out: dict | None = None,
                 motion: dict | None = None, freeze_sensors_when_stopped: bool = False):
        self.engine = engine
        # Factory I/O sends all-zero sensors when a scene stops or reloads. Ladders that count edges
        # (e.g. role3 D2600 on an active-LOW beam) then count cells that do not exist. When set, sensor
        # words keep their last running value until Factory I/O runs again.
        self.freeze_sensors = freeze_sensors_when_stopped
        self.sensor_devs = _devices(sensors)
        self.sensor_list = "devices" in sensors   # scattered addresses: write changes only
        self.sensor_count = len(self.sensor_devs)
        self.ctrl_first = int(control.get("first_coil", self.sensor_count))
        self.ctrl_devs = [Device.parse(control[k]) for k in ("running", "paused", "reset")]
        self.act_devs = _devices(actuators)
        self.act_count = len(self.act_devs)
        self.reg_devs = _devices(registers) if registers else []
        self.reg_count = len(self.reg_devs)
        self.reg_list = bool(registers) and "devices" in registers
        # PLC words Factory I/O reads as input registers (analog outputs: robot set points, belt speed)
        self.aout_devs = _devices(analog_out) if analog_out else []
        self.refresh_s = refresh_s
        self.sent: dict[Device, int] = {}
        self.last_refresh = 0.0
        self.max_age_s = max_age_s
        self.lock = threading.Lock()
        self.coils = [0] * SIZE
        self.registers = [0] * SIZE
        self.last_rx = 0.0
        self.requests = 0
        from .motion import MotionGuard, motion_lanes
        self.motions = [MotionGuard(engine, lane, self.reg_devs, self.aout_devs, self.act_devs)
                        for lane in motion_lanes(motion or {})]
        self.motion = self.motions[0] if self.motions else None

    @staticmethod
    def _check(address: int, count: int) -> None:
        if address + count > SIZE:
            raise IndexError(address + count)

    # ---- Factory I/O -> PLC -----------------------------------------------------
    def write_coils(self, address, values):
        self._check(address, len(values))
        with self.lock:
            self.coils[address:address + len(values)] = [int(bool(v)) for v in values]
            sensors = self.coils[:self.sensor_count]
            ctrl = self.coils[self.ctrl_first:self.ctrl_first + 3]
        if not self.sensor_list:
            self.engine.write(str(self.sensor_devs[0]), sensors, Priority.SENSOR, "fio.sensors")
            for dev, v in zip(self.ctrl_devs, ctrl):
                self.engine.write(str(dev), [v], Priority.SENSOR, "fio.control")
            return
        now = time.monotonic()
        full = now - self.last_refresh >= self.refresh_s
        if full:
            self.last_refresh = now
        running, paused = ctrl[0], ctrl[1]
        frozen = self.freeze_sensors and not (running and not paused)
        pairs = list(zip(self.ctrl_devs, ctrl))
        if not frozen:
            pairs = list(zip(self.sensor_devs, sensors)) + pairs
        for dev, v in pairs:
            if full or self.sent.get(dev) != v:
                self.sent[dev] = v
                self.engine.write(str(dev), [v], Priority.SENSOR, "fio.sensors")

    def write_registers(self, address, values):
        self._check(address, len(values))
        with self.lock:
            self.registers[address:address + len(values)] = list(values)
            regs = self.registers[:self.reg_count]
        for guard in self.motions:
            guard.feedback_received(address, values)
        if not self.reg_devs:
            return
        if not self.reg_list:
            self.engine.write(str(self.reg_devs[0]), regs, Priority.SENSOR, "fio.registers")
            return
        raw = self.engine.snapshot.raw
        for dev, v in zip(self.reg_devs, regs):
            # A CPU first scan can clear a word after our previous successful write.
            # Reconcile watched inputs even when the physical feedback has not moved.
            if self.sent.get(dev) != v or (dev in raw and raw[dev] != v):
                self.sent[dev] = v
                self.engine.write(str(dev), [v], Priority.SENSOR, "fio.registers")

    # ---- PLC -> Factory I/O -----------------------------------------------------
    def actuators(self) -> list[int]:
        snap = self.engine.snapshot
        if snap.link is not Link.ONLINE or snap.age_s() > self.max_age_s:
            return [0] * self.act_count
        return [snap.raw.get(d, 0) for d in self.act_devs]

    def read_discrete_inputs(self, address, count):
        capacity = max(SIZE, self.act_count)
        if address + count > capacity:
            raise IndexError(address + count)
        out = self.actuators() + [0] * (capacity - self.act_count)
        return out[address:address + count]

    def read_coils(self, address, count):
        self._check(address, count)
        with self.lock:
            return self.coils[address:address + count]

    def read_holding_registers(self, address, count):
        self._check(address, count)
        with self.lock:
            return self.registers[address:address + count]

    def read_input_registers(self, address, count):
        self._check(address, count)
        snap = self.engine.snapshot
        active = snap.link is Link.ONLINE and snap.age_s() <= self.max_age_s
        if not active:
            vals = [0] * len(self.aout_devs)
        else:
            vals = [snap.raw.get(d, 0) for d in self.aout_devs]
        if self.motions:
            with self.lock:
                running, paused, reset = self.coils[self.ctrl_first:self.ctrl_first + 3]
            for guard in self.motions:  # each guard only touches its own target and speed words
                vals = guard.targets(vals, snap.raw, active and running and not (paused or reset))
        out = vals + [0] * (SIZE - len(vals))
        return out[address:address + count]

    def response_sent(self, request: bytes, response: bytes) -> None:
        """Start the 50 ms guard after the Grab response actually reaches the socket."""
        if not self.motions or not response or response[0] != request[0]:
            return
        address, count = struct.unpack_from(">HH", request, 1)
        for guard in self.motions:
            if request[0] == 2 and address <= guard.grab_index < address+count:
                bit = guard.grab_index-address
                guard.grab_sent((response[2+bit//8] >> (bit % 8)) & 1)
            if request[0] == 4:
                index = guard.target_indexes[2]
                if address <= index < address+count:
                    guard.z_sent(struct.unpack_from(">H", response, 2+2*(index-address))[0])

    def on_disconnect(self) -> None:
        if self.motions:
            for guard in self.motions:
                guard.disconnect()
            with self.lock:
                for device in self.reg_devs:
                    self.sent.pop(device, None)

    def on_request(self):
        self.last_rx = time.monotonic()
        self.requests += 1

    # ---- status -------------------------------------------------------------------
    def linked(self, timeout_s: float) -> bool:
        return self.last_rx > 0 and time.monotonic() - self.last_rx < timeout_s

    def status(self, timeout_s: float) -> dict:
        with self.lock:
            return {
                "link": "ONLINE" if self.linked(timeout_s) else ("OFFLINE" if self.last_rx else "NOT_CONNECTED"),
                "last_rx_age_s": round(time.monotonic() - self.last_rx, 3) if self.last_rx else None,
                "requests": self.requests,
                "running": bool(self.coils[self.ctrl_first]),
                "paused": bool(self.coils[self.ctrl_first + 1]),
                **({"motion": self.motion.status()} if len(self.motions) == 1 else
                   {"motion": [g.status() for g in self.motions]} if self.motions else {}),
            }


class FioServer:
    def __init__(self, engine: Engine, cfg: dict):
        self.cfg = cfg
        self.timeout_s = float(cfg.get("link_timeout_s", 1.0))
        self.model = FioModel(engine, cfg["sensors"], cfg["control"], cfg["actuators"], cfg.get("registers"),
                              float(cfg.get("max_age_s", 0.5)), float(cfg.get("refresh_s", 2.0)),
                              cfg.get("analog_out"), cfg.get("motion"),
                              bool(cfg.get("freeze_sensors_when_stopped", False)))
        self.server = ModbusServer(cfg.get("host", "127.0.0.1"), int(cfg.get("port", 502)), self.model,
                                   idle_timeout_s=3.0)
        self._stop = threading.Event()
        self._was_linked = False

    def start(self) -> None:
        self.server.start()
        threading.Thread(target=self._watchdog, name="fio-watchdog", daemon=True).start()
        log.info("Factory I/O Modbus server on %s:%d", *self.server.server_address)

    def _watchdog(self) -> None:
        engine, m = self.model.engine, self.model
        while not self._stop.wait(0.2):
            linked = m.linked(self.timeout_s)
            if linked and not self._was_linked:
                log.info("Factory I/O connected")
            if not linked and self._was_linked:
                log.warning("Factory I/O silent for %.1f s: clearing Running", self.timeout_s)
                with m.lock:
                    m.coils[m.ctrl_first] = 0
                    m.sent.pop(m.ctrl_devs[0], None)
                engine.write(str(m.ctrl_devs[0]), [0], Priority.SAFETY, "fio.watchdog")
            self._was_linked = linked

    def stop(self) -> None:
        self._stop.set()
        self.server.stop()
