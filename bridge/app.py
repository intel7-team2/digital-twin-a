"""Wire the parts together from one config dict. Used by __main__ and the end-to-end tests."""
from __future__ import annotations

import logging

from . import __version__
from .alarms import AlarmMonitor
from .collect import Collector
from .core import Engine
from .drivers import make_driver
from .fio import FioServer
from .heartbeat import Heartbeat
from .hmi import CommandDesk, HmiGateway, watch_devices
from .live import LiveApi
from .mc_proto import McServer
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
        hmi = cfg.get("hmi", {})
        extra = watch_devices(hmi) if hmi.get("enabled") else set()
        fio = cfg.get("fio", {})
        if fio.get("enabled"):  # actuators must be in the snapshot even without a tag name
            from .fio import _devices
            extra |= set(_devices(fio["actuators"]))
            if fio.get("analog_out"):
                extra |= set(_devices(fio["analog_out"]))
            from .motion import motion_devices
            extra |= motion_devices(fio.get("motion", {}))
        from .links import LinkRunner
        self.links = (LinkRunner(None, cfg.get("link", []), cfg.get("rework"), cfg.get("grade_id"), cfg.get("lanes"))
                      if cfg.get("link") or cfg.get("rework", {}).get("enabled")
                      or cfg.get("grade_id", {}).get("enabled") else None)  # [lanes] needs [grade_id]
        if self.links:
            extra |= self.links.devices()
        self.engine = Engine(driver_factory or (lambda: make_driver(plc)), self.tags, int(plc.get("scan_ms", 50)),
                             extra_devices=extra, max_gap=int(plc.get("max_gap", 16)))
        if self.links:
            self.links.engine = self.engine
        hb = cfg.get("heartbeat")
        self.heartbeat = Heartbeat(self.engine, hb) if hb else None
        self.fio = FioServer(self.engine, fio) if fio.get("enabled") else None
        al = cfg.get("alarms", {})
        self.alarms = AlarmMonitor(self.engine, al, self.fio, self.heartbeat,
                                   hmi.get("interlock", {}).get("running_tag", "line_running")) if al.get("enabled") else None
        self.desk = CommandDesk(self.engine, hmi, self.line)
        self.desk.alarms = self.alarms
        self.mc = None
        if hmi.get("enabled"):
            gateway = HmiGateway(self.engine, self.desk, hmi, self.fio, self.heartbeat, self.alarms)
            self.mc = McServer(hmi.get("host", "127.0.0.1"), int(hmi.get("port", 5010)), gateway)
        col = cfg.get("collector", {})
        self.collector = (Collector(self.engine, col, self.line, self.alarms, self.desk,
                                    rework=self.links.rework if self.links else None,
                                    remeasure=(self.links.grade_id if self.links and self.links.grade_id
                                               and self.links.grade_id.rm else None),
                                    lanes=self.links.lanes if self.links else None)
                          if col.get("enabled") else None)
        live = cfg.get("live")
        self.live = LiveApi(self.engine, live, self.line, self.fio, self.heartbeat, cfg.get("compat"),
                            desk=self.desk, mc=self.mc, alarms=self.alarms,
                            collector=self.collector, links=self.links) if live else None

    def start(self) -> None:
        log.info("bridge %s for line %s: %d tags", __version__, self.line, len(self.tags.tags))
        if self.sim:
            self.sim.start()
        self.engine.start()
        if self.heartbeat:
            self.heartbeat.start()
        if self.fio:
            self.fio.start()
        if self.alarms:
            self.alarms.start()
        if self.links:
            self.links.start()
        if self.collector:
            self.collector.start()
        if self.mc:
            self.mc.start()
            log.info("HMI MC 3E server on %s:%d", *self.mc.server_address)
        if self.live:
            self.live.start()

    def stop(self) -> None:
        for part in (self.live, self.mc, self.collector, self.links, self.alarms, self.fio, self.heartbeat):
            if part:
                part.stop()
        self.engine.stop()
        if self.sim:
            self.sim.stop()
