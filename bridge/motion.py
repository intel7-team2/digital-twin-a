"""Packout XYZ hold/READY/ARM and post-Grab Z-lift guard.

The PLC owns sequencing. This carries the transport contract from
pil2ya_packout_bridge.py without opening another PLC writer.
"""
from __future__ import annotations

import threading
import time

from .core import Priority
from .devices import Device


def motion_lanes(cfg: dict) -> list[dict]:
    """One config per robot. `lanes = [{ready, arm, grab, feedback, targets, speed}, ...]` gives several
    robots on one Modbus link (the three-lane packout); keys outside `lanes` (run, grab_settle_ms) are shared."""
    if not cfg or not cfg.get("enabled"):
        return []
    lanes = cfg.get("lanes")
    if not lanes:
        return [cfg]
    base = {k: v for k, v in cfg.items() if k != "lanes"}
    return [{**base, **lane} for lane in lanes]


def motion_devices(cfg: dict) -> set[Device]:
    return {Device.parse(lane.get(k, d)) for lane in motion_lanes(cfg) for k, d in
            (("ready", "M2721"), ("arm", "M2781"), ("grab", "M2760"), ("run", "M2801"))}


class MotionGuard:
    def __init__(self, engine, cfg: dict, registers, outputs, actuators, clock=time.monotonic):
        self.engine, self.clock = engine, clock
        self.ready_device = Device.parse(cfg.get("ready", "M2721"))
        self.arm_device = Device.parse(cfg.get("arm", "M2781"))
        self.grab_device = Device.parse(cfg.get("grab", "M2760"))
        self.run_device = Device.parse(cfg.get("run", "M2801"))
        self.feedback_indexes = [registers.index(Device.parse(d)) for d in cfg.get(
            "feedback", ["D2060", "D2061", "D2062"])]
        self.target_indexes = [outputs.index(Device.parse(d)) for d in cfg.get(
            "targets", ["D2063", "D2064", "D2065"])]
        if len(self.feedback_indexes) != 3 or len(self.target_indexes) != 3:
            raise ValueError("motion needs exactly three feedback and target registers")
        self.grab_index = actuators.index(self.grab_device)
        self.speed_index = outputs.index(Device.parse(cfg.get("speed", "D2066")))
        self.settle_s = float(cfg.get("grab_settle_ms", 50)) / 1000
        if self.settle_s < 0.05:
            raise ValueError("Grab settle delay must be at least 50 ms")
        self.lock = threading.RLock()
        self.feedback = [0, 0, 0]
        self.seen: set[int] = set()
        self.hold = [0, 0, 0]
        self.ready = self.armed = False
        self.sent_grab = self.sent_z = None
        self.grab_sent_at = 0.0

    def feedback_received(self, address: int, values: list[int]) -> None:
        with self.lock:
            for axis, index in enumerate(self.feedback_indexes):
                if address <= index < address+len(values):
                    value = values[index-address]
                    if not 0 <= value <= 1000:
                        continue
                    self.feedback[axis] = value
                    self.seen.add(axis)
            if len(self.seen) == 3:
                if not self.ready:
                    self.hold = self.feedback[:]
                    self.ready = True
                if self.engine.snapshot.raw.get(self.ready_device) != 1:
                    self.engine.write(str(self.ready_device), [1], Priority.SENSOR, "fio.motion.ready")

    def targets(self, values: list[int], raw: dict, active: bool) -> list[int]:
        with self.lock:
            running = active and bool(raw.get(self.run_device))
            enabled = running and self.ready and raw.get(self.arm_device)
            requested = [values[i] for i in self.target_indexes]
            if enabled and all(0 <= v <= 1000 for v in requested):
                grab = int(bool(raw.get(self.grab_device)))
                if self.sent_z is not None and requested[2] < self.sent_z and (
                        self.sent_grab != grab or self.clock()-self.grab_sent_at < self.settle_s):
                    requested[2] = self.sent_z
                self.hold = requested
                self.armed = True
            elif self.ready:
                self.hold = self.feedback[:]
                self.armed = False
            result = values[:]
            if not running:
                result[self.speed_index] = 0
            for index, value in zip(self.target_indexes, self.hold):
                result[index] = value
            return result

    def grab_sent(self, value: int) -> None:
        with self.lock:
            if value != self.sent_grab:
                self.sent_grab = value
                self.grab_sent_at = self.clock()

    def z_sent(self, value: int) -> None:
        with self.lock:
            self.sent_z = value

    def disconnect(self) -> None:
        with self.lock:
            self.seen.clear()
            self.ready = self.armed = False
            self.sent_grab = self.sent_z = None
            self.engine.write(str(self.ready_device), [0], Priority.SAFETY, "fio.motion.disconnect")

    def status(self) -> dict:
        with self.lock:
            return {"ready": self.ready, "armed": self.armed, "feedback_axes": len(self.seen)}
