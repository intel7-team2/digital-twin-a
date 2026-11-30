"""Alarm monitor: PLC alarm words + bridge's own alarms -> one active list and raised/cleared/acked events.

Definitions come from docs/hmi/alarms.csv (code, priority, wording, action). The PLC side of the contract
is docs/hmi/alarm-contract.md. The bridge does not decide PLC alarms; it reads them, names them and
spreads them (live API /alarms, events for the collector). Its own alarms (codes from source=bridge:
PLC link, Factory I/O link, PLC heartbeat, DB backlog) live in local word D2298 for the HMI.
"""
from __future__ import annotations

import collections
import csv
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .core import Engine, Link
from .devices import Device

log = logging.getLogger("bridge.alarms")

PRIORITY_NAMES = {0: "EMERGENCY", 1: "HIGH", 2: "MEDIUM", 3: "LOW"}
ACTIVE_BASE, UNACK_BASE, WORDS = 2910, 2918, 8
FIRST_OUT = 2926
REPEAT_WINDOW_S = 10.0


@dataclass
class Definition:
    code: int
    priority: int
    source: str          # plc | bridge
    device: str          # "D2910.3"
    station: str
    what: str
    consequence: str
    action: str
    suppress_when: str   # "" | line_stopped
    latch: bool

    @property
    def bit(self) -> tuple[int, int]:
        word, _, bit = self.device.partition(".")
        return Device.parse(word).index, int(bit)


def load_definitions(path: str | Path) -> dict[int, Definition]:
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            d = Definition(int(r["code"]), int(r["priority"]), r["source"], r["device"], r["station"], r["what"],
                           r["consequence"], r["action"], r["suppress_when"], r["latch"] == "yes")
            if d.code in out or d.priority not in PRIORITY_NAMES or d.source not in ("plc", "bridge"):
                raise ValueError(f"{path}: bad alarm row {r}")
            out[d.code] = d
    return out


@dataclass
class Active:
    code: int
    raised_at: float
    acked: bool = False
    acked_at: float | None = None
    count: int = 1
    first_out: bool = False


class AlarmMonitor:
    def __init__(self, engine: Engine, cfg: dict, fio=None, heartbeat=None, running_tag: str = "line_running"):
        self.engine, self.fio, self.heartbeat = engine, fio, heartbeat
        path = Path(cfg.get("definitions", "docs/hmi/alarms.csv"))
        self.defs = load_definitions(path if path.is_absolute() else Path(__file__).resolve().parents[1] / path)
        self.running_tag = running_tag
        self.active: dict[int, Active] = {}
        self.events: collections.deque = collections.deque(maxlen=500)
        self.last_cleared: dict[int, tuple[float, int]] = {}
        self.bridge_bits = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._seq = 0
        self.plc_words_seen = False

    # ---- inputs -----------------------------------------------------------------------
    def _bridge_codes(self) -> set[int]:
        snap = self.engine.snapshot
        flags = {
            0: snap.link is Link.OFFLINE,
            1: bool(self.fio) and self.fio.model.status(self.fio.timeout_s)["link"] == "OFFLINE",
            2: bool(self.heartbeat) and self.heartbeat.plc_state() == "LOST",
            3: False,  # DB backlog: set by the collector (B5)
        }
        self.bridge_bits = sum(1 << b for b, on in flags.items() if on)
        codes = set()
        for d in self.defs.values():
            if d.source == "bridge":
                word, bit = d.bit
                if word == 2298 and flags.get(bit):
                    codes.add(d.code)
        return codes

    def _plc_state(self) -> tuple[set[int], set[int], int] | None:
        snap = self.engine.snapshot
        if snap.link is not Link.ONLINE:
            return None
        raw = snap.raw
        if Device("D", ACTIVE_BASE) not in raw:
            return None
        self.plc_words_seen = True
        active, unack = set(), set()
        for d in self.defs.values():
            if d.source != "plc":
                continue
            word, bit = d.bit
            if raw.get(Device("D", word), 0) >> bit & 1:
                active.add(d.code)
            if raw.get(Device("D", word - ACTIVE_BASE + UNACK_BASE), 0) >> bit & 1:
                unack.add(d.code)
        return active, unack, raw.get(Device("D", FIRST_OUT), 0)

    # ---- update -----------------------------------------------------------------------
    def _event(self, kind: str, code: int, now: float, **extra) -> None:
        d = self.defs[code]
        self._seq += 1
        self.events.append({"seq": self._seq, "type": f"alarm.{kind}", "code": code, "at": now,
                            "priority": PRIORITY_NAMES[d.priority], "station": d.station, "what": d.what, **extra})
        log.info("alarm %s %d %s %s", kind, code, d.station, d.what)

    def update(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        bridge = self._bridge_codes()
        plc = self._plc_state()
        running = bool(self.engine.value(self.running_tag)) if self.running_tag in self.engine.tags else True
        with self._lock:
            if plc is None:       # PLC words unknown: keep PLC alarms as they were, update bridge alarms only
                plc_active = {c for c in self.active if self.defs[c].source == "plc"}
                plc_unack = {c for c in plc_active if not self.active[c].acked}
                first_out = next((c for c, a in self.active.items() if a.first_out), 0)
            else:
                plc_active, plc_unack, first_out = plc
            now_active = plc_active | bridge
            for code in sorted(now_active - self.active.keys()):
                d = self.defs[code]
                if d.suppress_when == "line_stopped" and not running:
                    continue
                cleared_at, count = self.last_cleared.get(code, (-1e9, 0))
                if now - cleared_at < REPEAT_WINDOW_S:  # same alarm back within 10 s: one incident, count it
                    self.active[code] = Active(code, now, count=count + 1)
                    self._event("raised", code, now, repeat=count + 1)
                else:
                    self.active[code] = Active(code, now)
                    self._event("raised", code, now)
            for code in sorted(self.active.keys() - now_active):
                self.last_cleared[code] = (now, self.active.pop(code).count)
                self._event("cleared", code, now)
            for code, a in self.active.items():
                a.first_out = code == first_out
                src_unack = code in plc_unack if self.defs[code].source == "plc" else not a.acked
                if not a.acked and not src_unack:
                    a.acked, a.acked_at = True, now
                    self._event("acked", code, now)

    def ack_bridge_alarms(self) -> None:
        """HMI ACK also acknowledges bridge alarms (the PLC never sees those)."""
        with self._lock:
            for a in self.active.values():
                if self.defs[a.code].source == "bridge" and not a.acked:
                    a.acked = True

    # ---- views ------------------------------------------------------------------------
    def view(self) -> dict:
        with self._lock:
            rows = []
            for a in sorted(self.active.values(), key=lambda a: (self.defs[a.code].priority, a.raised_at)):
                d = self.defs[a.code]
                rows.append({"code": a.code, "priority": PRIORITY_NAMES[d.priority], "station": d.station,
                             "what": d.what, "consequence": d.consequence, "action": d.action,
                             "raised_at": a.raised_at, "acked": a.acked, "count": a.count,
                             "first_out": a.first_out, "source": d.source})
            return {"active": rows, "plc_alarm_words": self.plc_words_seen, "events": list(self.events)[-50:]}

    def start(self) -> None:
        def loop():
            rev = 0
            while not self._stop.is_set():
                snap = self.engine.wait_for(rev, timeout=0.5)
                rev = snap.revision
                try:
                    self.update()
                except Exception:  # never let a bad row kill the monitor
                    log.exception("alarm update failed")
                time.sleep(0.1)

        threading.Thread(target=loop, name="alarms", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
