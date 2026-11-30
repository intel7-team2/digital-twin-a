"""Factory I/O side: the bridge is the Modbus TCP server Factory I/O connects to (127.0.0.1:502).

Same register layout as plc/softplc.py, so the line_v0 scene needs no change:

    Factory I/O writes coils 0..18      -> sensors  -> PLC M2000..M2018   (bridge writes)
    Factory I/O writes coils 19/20/21   -> Running / Paused / Reset -> M2253 / M2254 / M2255
    Factory I/O writes holding reg 0    -> LOT vision -> PLC D2000
    Factory I/O reads discrete inputs   <- actuators <- PLC M2100..M2119 (from the latest snapshot)

Fail-safe: if the PLC link is down or the snapshot is older than `max_age_s`, Factory I/O reads all
actuators OFF. If Factory I/O stops talking for `link_timeout_s`, the Running bit is cleared.
"""
from __future__ import annotations

import logging
import threading
import time

from .core import Engine, Link, Priority
from .devices import Device
from .modbus_proto import ModbusServer

log = logging.getLogger("bridge.fio")

SIZE = 128


class FioModel:
    def __init__(self, engine: Engine, sensors: dict, control: dict, actuators: dict, registers: dict,
                 max_age_s: float = 0.5):
        self.engine = engine
        self.sensor_dev = Device.parse(sensors["device"])
        self.sensor_count = int(sensors["count"])
        self.ctrl_first = int(control.get("first_coil", self.sensor_count))
        self.ctrl_devs = [Device.parse(control[k]) for k in ("running", "paused", "reset")]
        self.act_dev = Device.parse(actuators["device"])
        self.act_count = int(actuators["count"])
        self.reg_dev = Device.parse(registers["device"])
        self.reg_count = int(registers["count"])
        self.max_age_s = max_age_s
        self.lock = threading.Lock()
        self.coils = [0] * SIZE
        self.registers = [0] * SIZE
        self.last_rx = 0.0
        self.requests = 0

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
        self.engine.write(str(self.sensor_dev), sensors, Priority.SENSOR, "fio.sensors")
        for dev, v in zip(self.ctrl_devs, ctrl):
            self.engine.write(str(dev), [v], Priority.SENSOR, "fio.control")

    def write_registers(self, address, values):
        self._check(address, len(values))
        with self.lock:
            self.registers[address:address + len(values)] = list(values)
            regs = self.registers[:self.reg_count]
        self.engine.write(str(self.reg_dev), regs, Priority.SENSOR, "fio.registers")

    # ---- PLC -> Factory I/O -----------------------------------------------------
    def actuators(self) -> list[int]:
        snap = self.engine.snapshot
        if snap.link is not Link.ONLINE or snap.age_s() > self.max_age_s:
            return [0] * self.act_count
        return [snap.raw.get(self.act_dev.offset(i), 0) for i in range(self.act_count)]

    def read_discrete_inputs(self, address, count):
        self._check(address, count)
        out = self.actuators() + [0] * (SIZE - self.act_count)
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
        return [0] * count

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
            }


class FioServer:
    def __init__(self, engine: Engine, cfg: dict):
        self.cfg = cfg
        self.timeout_s = float(cfg.get("link_timeout_s", 1.0))
        self.model = FioModel(engine, cfg["sensors"], cfg["control"], cfg["actuators"], cfg["registers"],
                              float(cfg.get("max_age_s", 0.5)))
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
                engine.write(str(m.ctrl_devs[0]), [0], Priority.SAFETY, "fio.watchdog")
            self._was_linked = linked

    def stop(self) -> None:
        self._stop.set()
        self.server.stop()
