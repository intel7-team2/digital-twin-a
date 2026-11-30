"""Bridge heartbeat (M2252 toggles every second) and PLC heartbeat watch (M2203).

interface.md: the PLC treats the bridge as gone when M2252 has not changed for 3 s.
"""
from __future__ import annotations

import logging
import threading
import time

from .core import Engine, Link, Priority

log = logging.getLogger("bridge.heartbeat")


class Heartbeat:
    def __init__(self, engine: Engine, cfg: dict):
        self.engine = engine
        self.device = cfg.get("device", "M2252")
        self.period_s = float(cfg.get("period_s", 1.0))
        self.plc_tag = cfg.get("plc_tag")  # tag name of the PLC heartbeat bit, optional
        self.plc_timeout_s = float(cfg.get("plc_timeout_s", 3.0))
        self.value = 0
        self._plc_last: bool | None = None
        self._plc_changed = 0.0
        self._plc_ever_changed = False
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="heartbeat", daemon=True).start()

    def _run(self) -> None:
        next_toggle = time.monotonic()
        while not self._stop.wait(0.1):
            now = time.monotonic()
            if now >= next_toggle:
                self.value ^= 1
                self.engine.write(self.device, [self.value], Priority.HEARTBEAT, "heartbeat")
                next_toggle = now + self.period_s
            if self.plc_tag and self.engine.snapshot.link is Link.ONLINE:
                v = self.engine.value(self.plc_tag)
                if self._plc_last is not None and v != self._plc_last:
                    self._plc_changed = now
                    self._plc_ever_changed = True
                self._plc_last = v

    def plc_state(self) -> str:
        if not self.plc_tag:
            return "NOT_CONFIGURED"
        if not self._plc_ever_changed:
            return "NOT_SEEN"
        if time.monotonic() - self._plc_changed > self.plc_timeout_s:
            return "LOST"
        return "OK"

    def status(self) -> dict:
        return {"bridge_device": self.device, "bridge_value": self.value, "plc": self.plc_state()}

    def stop(self) -> None:
        self._stop.set()
