"""Engine: the one PLC connection, the scan loop and the write queue.

Each cycle: execute queued writes (highest priority first), then read every tag block, then publish
one immutable snapshot. Readers never touch the driver; they read the latest snapshot.
"""
from __future__ import annotations

import enum
import itertools
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .devices import Device
from .drivers import DriverError, PlcDriver
from .tags import Tag, TagTable, plan_blocks

log = logging.getLogger("bridge.engine")


class Priority(enum.IntEnum):
    """Lower runs first. STOP must never wait behind anything else."""
    STOP = 0
    SAFETY = 1
    HEARTBEAT = 2
    SENSOR = 3
    MEASUREMENT = 4
    ACK = 5
    COMMAND = 6
    OTHER = 9


class Link(str, enum.Enum):
    CONNECTING = "CONNECTING"
    ONLINE = "ONLINE"
    OFFLINE = "OFFLINE"


class Quality(str, enum.Enum):
    GOOD = "GOOD"
    STALE = "STALE"      # last good value, link lost since
    MISSING = "MISSING"  # never read


@dataclass(frozen=True)
class Snapshot:
    revision: int
    at: float            # wall clock (time.time) of the read
    mono: float          # monotonic time of the read
    link: Link
    quality: Quality
    raw: dict[Device, int]
    scan_ms: float
    last_good_at: float | None
    error: str | None = None

    def value(self, tag: Tag):
        if self.quality is Quality.MISSING:
            return None
        return tag.decode(self.raw)

    def age_s(self) -> float:
        return time.monotonic() - self.mono


@dataclass
class WriteRequest:
    bank: str
    start: int
    values: list[int]
    priority: int
    source: str
    seq: int = 0
    done: threading.Event = field(default_factory=threading.Event)
    error: str | None = None

    @property
    def key(self) -> tuple[str, int, int]:
        return (self.bank, self.start, len(self.values))

    def finish(self, error: str | None = None) -> None:
        self.error = error
        self.done.set()


class WriteQueue:
    """Priority queue that keeps only the newest request per address block.

    Sensors and heartbeats are re-sent all the time, so an older pending value for the same block is
    superseded rather than queued behind (the superseded request finishes with error "superseded").
    A lower-priority write never replaces a pending higher-priority one ("deferred" instead).
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._pending: dict[tuple[str, int, int], WriteRequest] = {}
        self._seq = itertools.count()
        self.wakeup = threading.Event()

    def put(self, req: WriteRequest) -> WriteRequest:
        with self._lock:
            req.seq = next(self._seq)
            old = self._pending.get(req.key)
            if old is not None and old.priority < req.priority:
                # A more important write to the same address is still pending (e.g. STOP pulsing the NC
                # Stop input to 0 while Factory I/O re-sends that sensor as 1). It must reach the PLC as
                # it is; the routine write is dropped and will be repeated by its owner.
                req.finish("deferred")
                return req
            if old is not None:
                old.finish("superseded")
            self._pending[req.key] = req
        if req.priority <= Priority.SAFETY:
            self.wakeup.set()
        return req

    def drain(self) -> list[WriteRequest]:
        with self._lock:
            reqs = sorted(self._pending.values(), key=lambda r: (r.priority, r.seq))
            self._pending.clear()
        return reqs

    def __len__(self) -> int:
        with self._lock:
            return len(self._pending)


class Engine:
    def __init__(self, driver_factory: Callable[[], PlcDriver], tags: TagTable, scan_ms: int = 50,
                 max_gap: int = 16, extra_devices: set[Device] | None = None):
        self.driver_factory = driver_factory
        self.tags = tags
        self.period = scan_ms / 1000
        # extra_devices: polled without a tag name (e.g. ranges published to the HMI)
        self.blocks = plan_blocks(tags.devices() | set(extra_devices or ()), max_gap=max_gap)
        self.queue = WriteQueue()
        self._driver: PlcDriver | None = None
        self._cond = threading.Condition()
        self._snapshot = Snapshot(0, time.time(), time.monotonic(), Link.CONNECTING, Quality.MISSING, {}, 0.0, None)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.stats = {"scans": 0, "errors": 0, "writes": 0}

    # ---- public API -------------------------------------------------------
    @property
    def snapshot(self) -> Snapshot:
        return self._snapshot

    def value(self, name: str):
        return self._snapshot.value(self.tags[name])

    def write_tag(self, name: str, value, priority: int = Priority.OTHER, source: str = "") -> WriteRequest:
        tag = self.tags[name]
        return self.write(str(tag.device), tag.encode(value), priority, source or name)

    def write(self, device: str, values: list[int], priority: int = Priority.OTHER, source: str = "") -> WriteRequest:
        d = Device.parse(device)
        return self.queue.put(WriteRequest(d.bank, d.index, list(values), int(priority), source))

    def wait_for(self, after_revision: int, timeout: float) -> Snapshot:
        """Block until a snapshot newer than `after_revision` exists (or timeout)."""
        with self._cond:
            self._cond.wait_for(lambda: self._snapshot.revision > after_revision, timeout)
            return self._snapshot

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="engine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.queue.wakeup.set()
        if self._thread:
            self._thread.join(timeout=3)
        if self._driver is not None:
            self._driver.close()

    # ---- loop ---------------------------------------------------------------
    def _publish(self, **kw) -> None:
        old = self._snapshot
        snap = Snapshot(revision=old.revision + 1, **kw)
        with self._cond:
            self._snapshot = snap
            self._cond.notify_all()

    def scan_once(self) -> None:
        """One cycle. Raises nothing; failures become an OFFLINE snapshot."""
        t0 = time.monotonic()
        reqs = self.queue.drain()
        try:
            if self._driver is None:
                self._driver = self.driver_factory()
            if reqs and hasattr(self._driver, "write_many"):  # one round trip for all writes (MX: one call per PLC)
                try:
                    self._driver.write_many([(r.bank, r.start, r.values) for r in reqs])
                except DriverError:
                    for r in reqs:
                        r.finish("link down")
                    raise
                for r in reqs:
                    r.finish()
                self.stats["writes"] += len(reqs)
            for i, req in enumerate(reqs if not hasattr(self._driver, "write_many") else []):
                try:
                    self._driver.write(req.bank, req.start, req.values)
                except DriverError:
                    for r in reqs[i:]:
                        r.finish("link down")
                    raise
                req.finish()
                self.stats["writes"] += 1
            raw: dict[Device, int] = {}
            if hasattr(self._driver, "read_blocks"):  # one round trip for every block (MX: one call per PLC)
                results = self._driver.read_blocks(self.blocks)
            else:
                results = [self._driver.read(bank, start, count) for bank, start, count in self.blocks]
            for (bank, start, _count), values in zip(self.blocks, results):
                for i, v in enumerate(values):
                    raw[Device(bank, start + i)] = v
        except DriverError as e:
            self.stats["errors"] += 1
            old = self._snapshot
            if old.link is not Link.OFFLINE:
                log.warning("PLC link down: %s", e)
            if self._driver is not None:
                self._driver.close()
                self._driver = None
            for r in reqs:
                if not r.done.is_set():
                    r.finish("link down")
            self._publish(at=old.at, mono=old.mono, link=Link.OFFLINE,
                          quality=Quality.STALE if old.raw else Quality.MISSING, raw=old.raw,
                          scan_ms=(time.monotonic() - t0) * 1000, last_good_at=old.last_good_at, error=str(e))
            return
        if self._snapshot.link is not Link.ONLINE:
            log.info("PLC link up (%d blocks: %s)", len(self.blocks),
                     ", ".join(f"{Device(b, s)}x{c}" for b, s, c in self.blocks))
        self.stats["scans"] += 1
        now = time.time()
        self._publish(at=now, mono=time.monotonic(), link=Link.ONLINE, quality=Quality.GOOD, raw=raw,
                      scan_ms=(time.monotonic() - t0) * 1000, last_good_at=now)

    def _run(self) -> None:
        backoff = self.period
        while not self._stop.is_set():
            t0 = time.monotonic()
            self.scan_once()
            if self._snapshot.link is Link.ONLINE:
                backoff = self.period
                wait = self.period - (time.monotonic() - t0)
            else:
                backoff = min(backoff * 2, 2.0)
                wait = backoff
            if wait > 0:
                self.queue.wakeup.wait(wait)
            self.queue.wakeup.clear()
