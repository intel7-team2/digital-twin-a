"""HMI side of the bridge (B4): what GP-Pro EX / WinGP reads and writes over MC protocol.

Reads come from the engine snapshot (never from the PLC directly), so the HMI adds no load to the PLC
link. If the PLC link is down or the snapshot is too old, reads of PLC data fail with a bridge-specific
end code, and the HMI shows its own communication error instead of frozen numbers.

Writes are allow-listed (docs/bridge-plan.md §4):

    command bits   M2260 START, M2261 STOP, M2262 RESET, M2263 alarm ACK, M2264 buzzer silence
                   a 0 -> 1 write starts a command; the bridge pulses the same bit to the PLC
    criteria words D2200~ (configured), only at security level >= criteria_level, range and order
                   checked, written, then read back
    HMI words      D2295 security level (written by the HMI's own security feature)

Everything else is refused with MC end code C05B. The bridge also serves a few local status words the
PLC never sees (D2290~D2299) so the HMI can show command results and link state even when the PLC
data is stale.

    D2290 command status   0 idle, 1 accepted, 2 sent, 3 done, 4 rejected, 5 unconfirmed
    D2291 reason code      see REASONS
    D2292 command sequence (wraps at 65535)
    D2293 last action      1 START 2 STOP 3 RESET 4 ACK 5 SILENCE 6 CRITERIA
    D2294 link bits        b0 PLC online, b1 data good, b2 PLC heartbeat OK, b3 Factory I/O online
    D2295 security level   written by the HMI
    D2296 snapshot age     ms, saturates at 65535
    D2297 bridge flash     1 Hz 0/1 (fallback until the PLC flash bit exists)
    D2298 bridge alarms    b0 PLC link lost, b1 Factory I/O lost, b2 PLC heartbeat lost, b3 DB backlog

Every command is appended to a JSONL audit log.
"""
from __future__ import annotations

import itertools
import json
import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .core import Engine, Link, Priority, Quality
from .devices import Device
from .mc_proto import ERR_DEVICE, ERR_STALE, ERR_WRITE_REFUSED, McError

log = logging.getLogger("bridge.hmi")

IDLE, ACCEPTED, SENT, DONE, REJECTED, UNCONFIRMED = range(6)
STATUS_NAMES = ["IDLE", "ACCEPTED", "SENT", "DONE", "REJECTED", "UNCONFIRMED"]
REASONS = {
    0: "OK", 1: "PLC_LINK", 2: "ESTOP", 3: "FAULT", 4: "ALREADY", 5: "RUNNING", 6: "PERMISSION",
    7: "BUSY", 8: "NO_CONFIRM", 9: "RANGE", 10: "ORDER", 11: "READBACK", 12: "LINK_LOST", 13: "NOT_ALLOWED",
}
REASON_CODES = {v: k for k, v in REASONS.items()}
ACTIONS = {"START": 1, "STOP": 2, "RESET": 3, "ACK": 4, "SILENCE": 5, "CRITERIA": 6}

DEFAULT_COMMANDS = {"START": "M2260", "STOP": "M2261", "RESET": "M2262", "ACK": "M2263", "SILENCE": "M2264"}
LOCAL_BASE = 2290
LOCAL_COUNT = 10
SECURITY = Device("D", 2295)


@dataclass
class Command:
    id: str
    seq: int
    action: str
    source: str
    requested_at: float
    status: int = ACCEPTED
    reason: int = 0
    detail: dict = field(default_factory=dict)
    finished_at: float | None = None

    def view(self) -> dict:
        d = asdict(self)
        d["status"] = STATUS_NAMES[self.status]
        d["reason"] = REASONS[self.reason]
        return d


class CommandDesk:
    """Runs commands one at a time (STOP never waits) and keeps the audit log."""

    def __init__(self, engine: Engine, cfg: dict, line: str = "2A"):
        self.engine, self.line = engine, line
        # "!X10E1" = active-low target (an NC panel input): the pulse is 0, then back to 1
        cmds = {**DEFAULT_COMMANDS, **cfg.get("commands", {})}
        self.active_low = {a for a, d in cmds.items() if d.startswith("!")}
        self.devices = {a: Device.parse(d.lstrip("!")) for a, d in cmds.items()}
        il = cfg.get("interlock", {})
        self.running_tag = il.get("running_tag", "line_running")
        self.fault_tag = il.get("fault_tag", "line_fault")
        self.estop_ok_tag = il.get("estop_ok_tag", "panel_estop")   # NC: True = not pressed
        self.pulse_s = float(cfg.get("pulse_ms", 300)) / 1000
        self.confirm_s = float(cfg.get("confirm_s", 3.0))
        self.criteria = {name: tuple(r) for name, r in cfg.get("criteria", {}).items()}  # tag -> (min, max)
        self.criteria_order = list(cfg.get("criteria_order", []))  # tags that must be strictly increasing
        self.criteria_level = int(cfg.get("criteria_level", 2))
        self.security_level = 0
        audit = cfg.get("audit_path", "bridge/logs/hmi-commands.jsonl")
        self.audit_path = Path(audit) if audit else None
        self._seq = itertools.count(1)
        self._busy = threading.Lock()
        self._lock = threading.Lock()
        self.recent: list[Command] = []
        self.last: Command | None = None
        self.alarms = None  # AlarmMonitor, set by the app: HMI ACK also acknowledges bridge alarms

    # ---- helpers ----------------------------------------------------------------------
    def _new(self, action: str, source: str, **detail) -> Command:
        seq = next(self._seq)
        cmd = Command(f"{self.line}-{int(time.time())}-{seq}", seq, action, source, time.time(), detail=detail)
        with self._lock:
            self.recent = (self.recent + [cmd])[-100:]
            self.last = cmd
        return cmd

    def _finish(self, cmd: Command, status: int, reason: str = "OK", **detail) -> Command:
        cmd.status, cmd.reason, cmd.finished_at = status, REASON_CODES[reason], time.time()
        cmd.detail.update(detail)
        log.info("command %s %s -> %s %s", cmd.id, cmd.action, STATUS_NAMES[status], reason)
        if self.audit_path:
            try:
                self.audit_path.parent.mkdir(parents=True, exist_ok=True)
                with self.audit_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(cmd.view(), ensure_ascii=False) + "\n")
            except OSError as e:
                log.warning("audit log write failed: %s", e)
        return cmd

    def _value(self, tag: str):
        if tag not in self.engine.tags:
            return None
        return self.engine.value(tag)

    def _wait_value(self, tag: str, want, timeout: float) -> bool:
        if tag not in self.engine.tags:
            return False
        end = time.monotonic() + timeout
        rev = self.engine.snapshot.revision
        while time.monotonic() < end:
            snap = self.engine.wait_for(rev, timeout=min(0.2, max(0.01, end - time.monotonic())))
            rev = snap.revision
            if snap.link is Link.ONLINE and snap.value(self.engine.tags[tag]) == want:
                return True
        return False

    def _pulse(self, action: str, priority: int) -> bool:
        dev = str(self.devices[action])
        on_v, off_v = (0, 1) if action in self.active_low else (1, 0)
        on = self.engine.write(dev, [on_v], priority, f"hmi:{action}")
        if not on.done.wait(2) or on.error:
            return False
        time.sleep(self.pulse_s)
        off = self.engine.write(dev, [off_v], priority, f"hmi:{action}")
        off.done.wait(2)
        return True

    def _link_ok(self) -> bool:
        snap = self.engine.snapshot
        return snap.link is Link.ONLINE and snap.quality is Quality.GOOD

    # ---- commands ---------------------------------------------------------------------
    def submit(self, action: str, source: str = "hmi", wait: bool = False) -> Command:
        action = action.upper()
        if action not in self.devices:
            raise ValueError(f"unknown action {action}")
        cmd = self._new(action, source)
        t = threading.Thread(target=self._run, args=(cmd,), name=f"cmd-{cmd.seq}", daemon=True)
        t.start()
        if wait:
            t.join()
        return cmd

    def _run(self, cmd: Command) -> None:
        if cmd.action == "STOP":  # never waits for the desk, never blocked by interlocks
            return self._stop(cmd)
        if cmd.action in ("ACK", "SILENCE"):  # no effect on motion: never hold up START/RESET
            return getattr(self, f"_{cmd.action.lower()}")(cmd)
        if not self._busy.acquire(blocking=False):
            self._finish(cmd, REJECTED, "BUSY")
            return
        try:
            getattr(self, f"_{cmd.action.lower()}")(cmd)
        finally:
            self._busy.release()

    def _stop(self, cmd: Command) -> None:
        cmd.status = SENT
        if not self._pulse("STOP", Priority.STOP):
            self._finish(cmd, UNCONFIRMED, "LINK_LOST")
            return
        if self._wait_value(self.running_tag, False, self.confirm_s):
            self._finish(cmd, DONE)
        else:
            self._finish(cmd, UNCONFIRMED, "NO_CONFIRM")

    def _start(self, cmd: Command) -> None:
        if not self._link_ok():
            return self._finish(cmd, REJECTED, "PLC_LINK")
        if self._value(self.estop_ok_tag) is False:
            return self._finish(cmd, REJECTED, "ESTOP")
        if self._value(self.fault_tag):
            return self._finish(cmd, REJECTED, "FAULT")
        if self._value(self.running_tag):
            return self._finish(cmd, DONE, "ALREADY")
        cmd.status = SENT
        if not self._pulse("START", Priority.COMMAND):
            return self._finish(cmd, UNCONFIRMED, "LINK_LOST")
        ok = self._wait_value(self.running_tag, True, self.confirm_s)
        self._finish(cmd, DONE if ok else UNCONFIRMED, "OK" if ok else "NO_CONFIRM")

    def _reset(self, cmd: Command) -> None:
        if not self._link_ok():
            return self._finish(cmd, REJECTED, "PLC_LINK")
        if self._value(self.running_tag):
            return self._finish(cmd, REJECTED, "RUNNING")
        cmd.status = SENT
        if not self._pulse("RESET", Priority.COMMAND):
            return self._finish(cmd, UNCONFIRMED, "LINK_LOST")
        ok = self._wait_value(self.fault_tag, False, self.confirm_s)
        self._finish(cmd, DONE if ok else UNCONFIRMED, "OK" if ok else "NO_CONFIRM")

    def _ack(self, cmd: Command) -> None:
        if self.alarms:
            self.alarms.ack_bridge_alarms()
        self._simple(cmd, "ACK")

    def _silence(self, cmd: Command) -> None:
        self._simple(cmd, "SILENCE")

    def _simple(self, cmd: Command, action: str) -> None:
        """No PLC confirmation bit is agreed yet: sent = best we can say."""
        if not self._link_ok():
            return self._finish(cmd, REJECTED, "PLC_LINK")
        cmd.status = SENT
        ok = self._pulse(action, Priority.ACK)
        self._finish(cmd, UNCONFIRMED, "NO_CONFIRM" if ok else "LINK_LOST")

    # ---- criteria ---------------------------------------------------------------------
    def criteria_tag_at(self, device: Device) -> str | None:
        for name in self.criteria:
            tag = self.engine.tags[name]
            if tag.device.bank == device.bank and tag.device.index <= device.index < tag.device.index + tag.words:
                return name
        return None

    def apply_criteria(self, changes: dict[str, int], source: str = "hmi") -> Command:
        cmd = self._new("CRITERIA", source, changes=dict(changes))
        if self.security_level < self.criteria_level:
            return self._finish(cmd, REJECTED, "PERMISSION", level=self.security_level)
        if not self._link_ok():
            return self._finish(cmd, REJECTED, "PLC_LINK")
        for name, v in changes.items():
            lo, hi = self.criteria[name]
            if not lo <= v <= hi:
                return self._finish(cmd, REJECTED, "RANGE", tag=name, value=v, allowed=[lo, hi])
        merged = {n: self._value(n) for n in self.criteria_order} | changes
        seq = [merged[n] for n in self.criteria_order if merged.get(n) is not None]
        if any(a >= b for a, b in zip(seq, seq[1:])):
            return self._finish(cmd, REJECTED, "ORDER", order=self.criteria_order, values=seq)
        if not self._busy.acquire(timeout=1):
            return self._finish(cmd, REJECTED, "BUSY")
        try:
            cmd.status = SENT
            reqs = [self.engine.write_tag(n, v, Priority.COMMAND, f"hmi:criteria:{n}") for n, v in changes.items()]
            for r in reqs:
                if not r.done.wait(2) or r.error:
                    return self._finish(cmd, UNCONFIRMED, "LINK_LOST")
            ok = all(self._wait_value(n, v, self.confirm_s) for n, v in changes.items())
            return self._finish(cmd, DONE if ok else UNCONFIRMED, "OK" if ok else "READBACK")
        finally:
            self._busy.release()

    # ---- status words -----------------------------------------------------------------
    def status_words(self) -> list[int]:
        c = self.last
        return [c.status if c else IDLE, c.reason if c else 0, (c.seq & 0xFFFF) if c else 0,
                ACTIONS[c.action] if c else 0]


class HmiGateway:
    """McModel for the MC server: snapshot reads, allow-listed writes, local status words."""

    def __init__(self, engine: Engine, desk: CommandDesk, cfg: dict, fio=None, heartbeat=None, alarms=None):
        self.engine, self.desk, self.fio, self.heartbeat, self.alarms = engine, desk, fio, heartbeat, alarms
        self.max_age_s = float(cfg.get("max_age_s", 1.0))
        hmi_bits = {a: Device.parse(d) for a, d in {**DEFAULT_COMMANDS, **cfg.get("hmi_bits", {})}.items()}
        self.command_bits = {d: a for a, d in hmi_bits.items()}
        self.hmi_bits: dict[Device, int] = {d: 0 for d in self.command_bits}  # what the HMI last wrote
        self.lock = threading.Lock()

    # ---- local words ------------------------------------------------------------------
    def _local(self, index: int) -> int:
        snap = self.engine.snapshot
        i = index - LOCAL_BASE
        if i < 4:
            return self.desk.status_words()[i]
        if i == 4:
            bits = int(snap.link is Link.ONLINE) | int(snap.quality is Quality.GOOD) << 1
            if self.heartbeat and self.heartbeat.plc_state() == "OK":
                bits |= 4
            if self.fio and self.fio.model.status(self.fio.timeout_s)["link"] == "ONLINE":
                bits |= 8
            return bits
        if i == 5:
            return self.desk.security_level
        if i == 6:
            return min(int(snap.age_s() * 1000), 0xFFFF) if snap.raw else 0xFFFF
        if i == 7:
            return int(time.monotonic() * 2) % 2
        if i == 8:
            return self.alarms.bridge_bits if self.alarms else 0
        return 0

    @staticmethod
    def _is_local(d: Device) -> bool:
        return d.bank == "D" and LOCAL_BASE <= d.index < LOCAL_BASE + LOCAL_COUNT

    # ---- McModel ----------------------------------------------------------------------
    def read(self, device: Device, count: int, bit_units: bool) -> list[int]:
        if device.is_bit and not bit_units:  # word units on a bit device: 16 bits per word
            bits = self._read_points(device, count * 16)
            return [sum(b << j for j, b in enumerate(bits[16 * w:16 * w + 16])) for w in range(count)]
        return self._read_points(device, count)

    def _read_points(self, device: Device, count: int) -> list[int]:
        devs = [device.offset(i) for i in range(count)]
        if all(self._is_local(d) for d in devs):
            return [self._local(d.index) for d in devs]
        snap = self.engine.snapshot
        if snap.link is not Link.ONLINE or snap.quality is not Quality.GOOD or snap.age_s() > self.max_age_s:
            raise McError(ERR_STALE, "PLC data not current")
        out = []
        for d in devs:
            if self._is_local(d):
                out.append(self._local(d.index))
            elif d in snap.raw:
                out.append(snap.raw[d])
            else:
                raise McError(ERR_DEVICE, f"{d} is not published to the HMI (add it to [hmi] watch)")
        return out

    def write(self, device: Device, values: list[int], bit_units: bool) -> None:
        if device.is_bit and not bit_units:
            values = [(w >> j) & 1 for w in values for j in range(16)]
        devs = [device.offset(i) for i in range(len(values))]
        # validate the whole request before acting on any of it
        crit: dict[str, int] = {}
        for d, v in zip(devs, values):
            if d in self.command_bits or d == SECURITY:
                continue
            name = self.desk.criteria_tag_at(d)
            if name is None or self.engine.tags[name].words != 1:
                raise McError(ERR_WRITE_REFUSED, f"HMI may not write {d}")
            crit[name] = v
        for d, v in zip(devs, values):
            if d == SECURITY:
                self.desk.security_level = int(v)
            elif d in self.command_bits:
                with self.lock:
                    rising = v and not self.hmi_bits[d]
                    self.hmi_bits[d] = 1 if v else 0
                if rising:
                    self.desk.submit(self.command_bits[d], source="hmi")
        if crit:
            threading.Thread(target=self.desk.apply_criteria, args=(crit,), daemon=True).start()


def watch_devices(cfg: dict) -> set[Device]:
    """[hmi] watch = ["M2000-M2399", "D2200-D2299"]: extra devices the engine polls for the HMI."""
    out: set[Device] = set()
    for item in cfg.get("watch", []):
        first, _, last = item.partition("-")
        a = Device.parse(first)
        b = Device.parse(last) if last else a
        if a.bank != b.bank or b.index < a.index:
            raise ValueError(f"bad watch range {item!r}")
        out |= {Device(a.bank, i) for i in range(a.index, b.index + 1)
                if not (a.bank == "D" and LOCAL_BASE <= i < LOCAL_BASE + LOCAL_COUNT)}
    return out
