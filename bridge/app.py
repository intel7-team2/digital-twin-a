"""Wire the parts together from one config dict. Used by __main__ and the end-to-end tests."""
from __future__ import annotations

import logging

from . import __version__
from .core import Engine
from .drivers import make_driver
from .fio import FioServer
from .heartbeat import Heartbeat
from .live import LiveApi
from .tags import TagTable

log = logging.getLogger("bridge")


class Bridge:
    def __init__(self, cfg: dict, driver_factory=None):
        self.cfg = cfg
        self.line = cfg.get("line", "2A")
        self.tags = TagTable.from_config(cfg["tag"])
        plc = cfg.get("plc", {})
        self.sim = None
        sim_cfg = cfg.get("sim", {})
        if sim_cfg.get("enabled"):
            from .sim.ladder_plc import SimRunner
            self.sim = SimRunner(sim_cfg.get("host", "127.0.0.1"), int(sim_cfg.get("port", 5020)))
        self.engine = Engine(driver_factory or (lambda: make_driver(plc)), self.tags, int(plc.get("scan_ms", 50)))
        hb = cfg.get("heartbeat")
        self.heartbeat = Heartbeat(self.engine, hb) if hb else None
        fio = cfg.get("fio", {})
        self.fio = FioServer(self.engine, fio) if fio.get("enabled") else None
        live = cfg.get("live")
        self.live = LiveApi(self.engine, live, self.line, self.fio, self.heartbeat, cfg.get("compat")) if live else None

    def start(self) -> None:
        log.info("bridge %s for line %s: %d tags", __version__, self.line, len(self.tags.tags))
        if self.sim:
            self.sim.start()
        self.engine.start()
        if self.heartbeat:
            self.heartbeat.start()
        if self.fio:
            self.fio.start()
        if self.live:
            self.live.start()

    def stop(self) -> None:
        for part in (self.live, self.fio, self.heartbeat):
            if part:
                part.stop()
        self.engine.stop()
        if self.sim:
            self.sim.stop()
