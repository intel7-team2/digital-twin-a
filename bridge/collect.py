"""B5: events from the bridge into the team DB through the battery-db API (POST /events).

There is no PLC event mailbox yet (D2700~ is still being agreed), so the bridge makes events from what it
already sees in every scan:

    [[collector.rule]]   a tag rising 0 -> 1 (e.g. "tester1_done") -> one event with values from other tags
    alarms               alarm.raised / alarm.acked / alarm.cleared from the alarm monitor
    HMI commands         hmi.command when a command finishes (who, what, result)

Events go to a local outbox (SQLite) first and a sender thread posts them in batches. If the API or the
internet is down they wait in the outbox; nothing is lost while the bridge keeps running and the outbox
file survives restarts. The event id is the API's rule uuid5(run, seq) (battery-db api/app/routes_write.py,
collector/src/battery_collector/events.py), so a resend is counted as a duplicate, not inserted twice.

The API key comes from the environment only (BATTERY_API_KEY, scope write:2a), never from a file.
Standard library only.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from .core import Engine, Link

log = logging.getLogger("bridge.collect")

EVENT_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://github.com/intel7-team2/battery-db/event")


def event_uuid(run_id: int, seq: int) -> str:
    return str(uuid.uuid5(EVENT_NAMESPACE, f"run:{run_id}/seq:{seq}"))


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds")


class Outbox:
    """seq -> event body. `sent` 0 pending, 1 sent, -1 dead (API refused it; kept for inspection)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS event (
            seq INTEGER PRIMARY KEY, body TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL, sent_at REAL, error TEXT)""")
        self.db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        self.lock = threading.Lock()

    def meta(self, key: str, default=None):
        with self.lock:
            row = self.db.execute("SELECT v FROM meta WHERE k = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_meta(self, key: str, value) -> None:
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps(value)))

    def add(self, body: dict) -> int:
        with self.lock:
            seq = (self.db.execute("SELECT coalesce(max(seq), 0) FROM event").fetchone()[0]) + 1
            self.db.execute("INSERT INTO event (seq, body, created_at) VALUES (?, ?, ?)",
                            (seq, json.dumps(body, ensure_ascii=False), time.time()))
            return seq

    def pending(self, limit: int) -> list[tuple[int, dict]]:
        with self.lock:
            rows = self.db.execute("SELECT seq, body FROM event WHERE sent = 0 ORDER BY seq LIMIT ?",
                                   (limit,)).fetchall()
        return [(s, json.loads(b)) for s, b in rows]

    def mark(self, seqs: list[int], sent: int, error: str | None = None) -> None:
        with self.lock:
            self.db.executemany("UPDATE event SET sent = ?, sent_at = ?, error = ? WHERE seq = ?",
                                [(sent, time.time(), error, s) for s in seqs])

    def counts(self) -> dict:
        with self.lock:
            rows = dict(self.db.execute("SELECT sent, count(*) FROM event GROUP BY sent").fetchall())
        return {"pending": rows.get(0, 0), "sent": rows.get(1, 0), "dead": rows.get(-1, 0)}

    def reset(self) -> None:
        """New run: seq starts again at 1 (event ids are per run)."""
        with self.lock:
            left = self.db.execute("SELECT count(*) FROM event WHERE sent = 0").fetchone()[0]
            if left:
                raise RuntimeError(f"{left} events of the previous run are not sent yet")
            self.db.execute("DELETE FROM event")


class ApiClient:
    def __init__(self, base_url: str, key: str, timeout_s: float = 10.0):
        self.base_url, self.key, self.timeout_s = base_url.rstrip("/"), key, timeout_s

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method, headers={
            "Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
            "User-Agent": "cellect-2a-bridge"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}


class Rule:
    """`when` rising -> event. values: {"ocv_mv": "tester1_voltage*1000", "grade": "tester1_grade"}."""

    def __init__(self, cfg: dict):
        # "tag" fires on 0 -> 1, "!tag" on 1 -> 0 (e.g. a machine's Is Busy dropping = measurement end)
        self.falling = cfg["when"].startswith("!")
        self.when = cfg["when"].lstrip("!")
        self.event_type = cfg["event"]
        self.station = cfg["station"]
        self.entity = cfg.get("entity", "cell")  # cell -> new R<run>-<n> per event, none -> no entity
        # cell_id = "<tag>": the register holding the cell's Factory I/O part ID at this edge (D24n0).
        # The entity is then R<run>-<original ID>, the same for the first measurement and every rework
        # return, instead of a new bridge number per event.
        self.cell_id = cfg.get("cell_id")
        # latch = "<edge>": take the values at this edge (e.g. "!machining_center_0_is_busy", measurement
        # end) and send them at `when` (e.g. discharge), first in first out. The tester overwrites its
        # value registers when the next measurement starts, which can happen while the cell still waits
        # at the exit for the merge flag.
        latch = cfg.get("latch")
        self.latch = latch.lstrip("!") if latch else None
        self.latch_falling = bool(latch and latch.startswith("!"))
        self.latch_prev: bool | None = None
        self.latched: deque[dict] = deque()
        self.latch_max = int(cfg.get("latch_max", 4))
        self.values: dict[str, tuple[str, float]] = {}
        for name, expr in cfg.get("values", {}).items():
            tag, _, factor = str(expr).partition("*")
            self.values[name] = (tag.strip(), float(factor) if factor else 1.0)
        self.extra = dict(cfg.get("payload", {}))
        self.prev: bool | None = None
        self.held: tuple[int, bool] = (0, True)   # last non-zero cell_id not yet used (see grade_id)


class Collector:
    def __init__(self, engine: Engine, cfg: dict, line: str = "2A", alarms=None, desk=None, rework=None,
                 remeasure=None, lanes=None):
        self.engine, self.cfg, self.line, self.alarms, self.desk = engine, cfg, line, alarms, desk
        self.rework = rework  # ReworkTracker: new physical ID after MC5 -> original ID and attempt count
        self.remeasure = remeasure  # GradeRouter with a remeasure contract: role2 MC5 measurements
        self.lanes = lanes  # LaneTracker: cell.sorted / cell.packed by original cell ID
        self.remeasure_station = cfg.get("remeasure_station", "2A-RT")  # battery-db 재검 스테이션
        self.rules = [Rule(r) for r in cfg.get("rule", [])]
        for r in self.rules:
            for name in ([r.when] + [t for t, _ in r.values.values()] + ([r.cell_id] if r.cell_id else [])
                         + ([r.latch] if r.latch else [])):
                if name not in engine.tags:
                    raise ValueError(f"[[collector.rule]] uses unknown tag {name!r}")
        cell_rules = {bool(r.cell_id) for r in self.rules if r.entity == "cell"}
        if len(cell_rules) > 1:  # bridge numbers and part IDs would share R<run>-<n> and collide
            raise ValueError("[[collector.rule]]: give every cell rule a cell_id, or none of them")
        self.outbox = Outbox(cfg.get("outbox_path", "bridge/logs/outbox.sqlite3"))
        self.url = os.environ.get("BATTERY_API_URL") or cfg.get("api_url", "")
        key = os.environ.get("BATTERY_API_KEY", "")
        self.api = ApiClient(self.url, key, float(cfg.get("timeout_s", 10))) if self.url and key else None
        self.purpose = cfg.get("purpose", "demo")
        self.event_station = cfg.get("event_station", "2A-IN")  # alarms / HMI commands (no station of their own)
        self.flush_s = float(cfg.get("flush_ms", 1000)) / 1000
        self.batch_max = int(cfg.get("batch_max", 500))
        self.run_id: int | None = self.outbox.meta("run_id")
        self.cell_no = int(self.outbox.meta("cell_no", 0))
        # One run uses one numbering: bridge counter (#n) or part ID (@n). Both become R<run>-<n>.
        mode = "fio_part_id" if True in cell_rules else "bridge"
        if self.run_id is not None and self.outbox.meta("id_mode", mode) != mode:
            raise ValueError(f"outbox run {self.run_id} uses {self.outbox.meta('id_mode')} cell numbers; "
                             "end that run before switching to " + mode)
        self.outbox.set_meta("id_mode", mode)
        # Part IDs start again after a rework reset / scene reload: each reset in a run is a new epoch,
        # the first digit of the 6-digit number (part IDs are words, at most 65535).
        self.id_epoch = int(self.outbox.meta("id_epoch", 0))
        self.resets_seen = self.outbox.meta("rework_resets", None)
        if self.resets_seen is None and rework is not None:
            self.resets_seen = rework.resets
            self.outbox.set_meta("rework_resets", self.resets_seen)
        # Pallet numbers must not repeat inside a run (battery-db boxes are R<run>-P<pallet>). A bridge
        # restart that keeps the open run continues each lane's count instead of starting at <lane>-1.
        if lanes is not None and self.run_id is not None:
            for name, n in (self.outbox.meta("lane_placed", {}) or {}).items():
                if name in lanes.placed:
                    lanes.placed[name] = max(lanes.placed[name], int(n))
        self.latch_overflow = 0
        self.last_error: str | None = None
        self.blocked: str | None = None   # 401/403: stop sending until the key is fixed
        self.stats = {"events": 0, "posted": 0, "inserted": 0, "duplicates": 0}
        self._alarm_seen = 0
        self._cmd_seen = 0
        self._stop = threading.Event()
        self.started_at = time.time()
        self.scans = 0
        self.last_scan_at: float | None = None
        self.health_s = float(cfg.get("health_s", 30))
        self.health_supported = True

    # ---- run ------------------------------------------------------------------------
    def _ensure_run(self) -> bool:
        if self.run_id is not None:
            return True
        if self.api is None:
            return False
        try:
            status, body = self.api.call("POST", "/runs", {"line": self.line, "purpose": self.purpose,
                                                          "note": "2A bridge (bridge/collect.py)"})
        except (OSError, ValueError) as e:
            self.last_error = f"POST /runs: {e}"
            return False
        if status != 201:
            self.last_error = f"POST /runs -> {status} {body}"
            if status in (401, 403):
                self.blocked = self.last_error
            return False
        self.run_id = int(body["run_id"])
        self.outbox.set_meta("run_id", self.run_id)
        log.info("DB run %d started (%s)", self.run_id, self.purpose)
        return True

    def end_run(self) -> None:
        if self.run_id is None or self.api is None:
            return
        self._send()
        if self.outbox.counts()["pending"]:
            log.warning("run %d not ended: events still pending in the outbox", self.run_id)
            return
        try:
            status, _ = self.api.call("POST", f"/runs/{self.run_id}/end", {"note": "bridge stopped"})
        except (OSError, ValueError) as e:
            log.warning("run %d end failed: %s", self.run_id, e)
            return
        log.info("DB run %d end -> %s", self.run_id, status)
        if status in (200, 409):
            self.outbox.reset()
            self.outbox.set_meta("run_id", None)
            self.outbox.set_meta("cell_no", 0)
            self.outbox.set_meta("id_epoch", 0)
            self.outbox.set_meta("lane_placed", {})
            self.outbox.set_meta("rework_resets", self.rework.resets if self.rework is not None else None)
            self.id_epoch = 0
            self.resets_seen = self.rework.resets if self.rework is not None else None
            self.run_id, self.cell_no = None, 0

    # ---- making events --------------------------------------------------------------
    def _add(self, event_type: str, station: str, entity: str | None, payload: dict, at: float) -> None:
        self.outbox.add({"event_type": event_type, "station_code": station, "entity": entity,
                         "payload": payload, "occurred_at": iso(at)})
        self.stats["events"] += 1

    def observe(self) -> None:
        """Called after each scan."""
        snap = self.engine.snapshot
        if snap.link is not Link.ONLINE:
            return
        for r in self.rules:
            if r.cell_id:
                seen = snap.value(self.engine.tags[r.cell_id])
                if seen and r.held[0] != int(seen):
                    r.held = (int(seen), False)
            if r.latch:
                held = bool(snap.value(self.engine.tags[r.latch])) != r.latch_falling
                if r.latch_prev is False and held:
                    if len(r.latched) >= r.latch_max:
                        r.latched.popleft()
                        self.latch_overflow += 1
                    r.latched.append(self._values(r, snap))
                r.latch_prev = held
            now = bool(snap.value(self.engine.tags[r.when])) != r.falling
            if r.prev is False and now:
                payload = dict(r.extra)
                if not r.latch:
                    payload |= self._values(r, snap)
                elif r.latched:
                    payload |= r.latched.popleft()
                else:  # no measurement seen for this discharge (e.g. bridge started mid-cycle)
                    payload |= {name: None for name in r.values} | {"values_missing": True}
                entity = None
                if r.entity == "cell" and r.cell_id:
                    entity = self._cell_identity(r, snap, payload)
                elif r.entity == "cell":
                    self.cell_no += 1
                    self.outbox.set_meta("cell_no", self.cell_no)
                    entity = f"#{self.cell_no}"  # becomes R<run>-<no> when the run is known
                    payload["cell_no_source"] = "bridge"  # no PLC cell number yet (interface.md D2100)
                self._add(r.event_type, r.station, entity, payload, snap.at)
            r.prev = now
        if self.remeasure is not None:
            events = self.remeasure.events
            while events:
                m = events.popleft()
                payload = {"ocv_mv": m["voltage"] * 10, "ir_mohm": m["ir"], "vxr": m["voltage"] * m["ir"],
                           "result_code": m["grade"], "source_ladder": "role2", "cell_no_source": "fio_part_id",
                           "physical_id": m["physical"], "attempt": m["attempt"]}
                entity = self._logical(m["original"], payload)
                self._add("cell.test_end", self.remeasure_station, entity, payload, m["at"])
        if self.lanes is not None:
            events = self.lanes.events
            while events:
                ev = events.popleft()
                payload = dict(ev["payload"]) | {"cell_no_source": "fio_part_id", "source": "bridge_lane_queue"}
                entity = self._logical(ev["original"], payload)
                self._add(ev["event"], ev["station"], entity, payload, ev["at"])
                if ev["event"] == "cell.packed":
                    self.outbox.set_meta("lane_placed", dict(self.lanes.placed))
        if self.alarms is not None:
            evs = list(self.alarms.events)
            for e in evs:
                if e["seq"] > self._alarm_seen:
                    self._add(e["type"], self.event_station, None,
                              {k: e[k] for k in ("code", "priority", "station", "what") if k in e}
                              | {k: e[k] for k in ("repeat",) if k in e}, e["at"])
                    self._alarm_seen = e["seq"]
        if self.desk is not None:
            for c in list(self.desk.recent):
                if c.finished_at and c.seq > self._cmd_seen:
                    v = c.view()
                    self._add("hmi.command", self.event_station, None,
                              {"command_id": v["id"], "action": v["action"], "status": v["status"],
                               "reason": v["reason"], "source": v["source"]}, c.finished_at)
                    self._cmd_seen = c.seq

    def _values(self, r: Rule, snap) -> dict:
        out = {}
        for name, (tag, factor) in r.values.items():
            v = snap.value(self.engine.tags[tag])
            out[name] = None if v is None else (round(v * factor) if factor != 1.0 else v)
        return out

    def _cell_identity(self, r: Rule, snap, payload: dict) -> str | None:
        """Logical cell ID for one event: the original part ID, mapped back through MC5 rework."""
        raw = snap.value(self.engine.tags[r.cell_id])
        physical = int(raw) if raw else 0
        payload["cell_no_source"] = "fio_part_id"
        held, used = r.held
        if not physical and held and not used:
            physical = held
            payload["cell_id_held"] = True   # vision read 0 at the edge; the cell it saw last
        if physical and physical == held:
            r.held = (held, True)
        if not physical:
            payload["cell_id_missing"] = True  # never fall back to order or a counter
            return None
        payload["physical_id"] = physical
        original, attempt = physical, 1
        if self.rework is not None:
            if self.rework.blocked:  # map may be stale or missing exits: no identity rather than a wrong one
                payload["identity_blocked"] = self.rework.blocked
                return None
            # single dict reads; the MC5 exit and this discharge cannot be the same cell at once
            original = self.rework.identities.get(physical, physical)
            attempt = self.rework.attempts.get(original, 0) + 1
        payload["attempt"] = attempt
        return self._logical(original, payload)

    def _logical(self, original: int, payload: dict) -> str | None:
        if self.rework is not None and self.rework.resets != self.resets_seen:
            self.id_epoch += 1
            self.resets_seen = self.rework.resets
            self.outbox.set_meta("id_epoch", self.id_epoch)
            self.outbox.set_meta("rework_resets", self.resets_seen)
        if self.id_epoch > 9 or original > 99999:
            payload["id_epoch_overflow"] = self.id_epoch
            return None
        payload["id_epoch"] = self.id_epoch
        return f"@{self.id_epoch * 100000 + original}"  # R<run>-<epoch><5-digit part ID> once the run is known

    # ---- sending ----------------------------------------------------------------------
    def _event(self, seq: int, b: dict) -> dict:
        ent = b.get("entity")
        if ent and ent[0] in "#@":
            ent = f"R{self.run_id:04d}-{int(ent[1:]):06d}"
        return {"event_id": event_uuid(self.run_id, seq), "run_id": self.run_id, "seq": seq,
                "source": self.line, "station_code": b["station_code"], "event_type": b["event_type"],
                "entity_id": ent, "payload": b["payload"], "occurred_at": b["occurred_at"]}

    def _post(self, batch: list[tuple[int, dict]]) -> int:
        """POST one batch. Returns the HTTP status (0 = network error)."""
        try:
            status, body = self.api.call("POST", "/events", {"events": [self._event(s, b) for s, b in batch]})
        except (OSError, ValueError) as e:
            self.last_error = f"POST /events: {e}"
            return 0
        seqs = [s for s, _ in batch]
        if status == 200:
            self.outbox.mark(seqs, 1)
            self.stats["posted"] += len(seqs)
            self.stats["inserted"] += body.get("inserted", 0)
            self.stats["duplicates"] += body.get("duplicates", 0)
            self.last_error = None
        elif status in (401, 403):
            self.blocked = self.last_error = f"POST /events -> {status}: check BATTERY_API_KEY (write:2a)"
            log.error(self.last_error)
        elif status == 422 and len(batch) == 1:
            self.outbox.mark(seqs, -1, json.dumps(body, ensure_ascii=False)[:500])
            log.warning("event %s refused by API: %s", seqs, body)
        elif status != 422:
            self.last_error = f"POST /events -> {status} {body}"
        return status

    def _send(self) -> None:
        if self.api is None or self.blocked or not self._ensure_run():
            return
        while True:
            batch = self.outbox.pending(self.batch_max)
            if not batch:
                return
            status = self._post(batch)
            if status == 422:  # one bad event refuses the whole batch: send one by one, keep the good ones
                for item in batch:
                    if self._post([item]) not in (200, 422):
                        return
            elif status != 200:
                return

    def report_health(self) -> None:
        """POST /collector/health (battery-db API 0.3, schema/06_collector.sql -> v_collector_status)."""
        if self.api is None or self.blocked or not self.health_supported or self.run_id is None:
            return
        c = self.outbox.counts()
        snap = self.engine.snapshot
        body = {"line": self.line, "run_id": self.run_id, "started_at": iso(self.started_at),
                "last_poll_at": iso(self.last_scan_at) if self.last_scan_at else None,
                "polls": self.scans, "events": self.stats["events"],
                "outbox_pending": c["pending"], "outbox_dead": c["dead"],
                "detail": {"source": "2A bridge", "plc_link": snap.link.value, "quality": snap.quality.value,
                           "inserted": self.stats["inserted"], "duplicates": self.stats["duplicates"],
                           "last_error": self.last_error}}
        try:
            status, _ = self.api.call("POST", "/collector/health", body)
        except (OSError, ValueError) as e:
            self.last_error = f"POST /collector/health: {e}"
            return
        if status == 404:  # older API without the endpoint: stop trying
            self.health_supported = False
            log.info("API has no /collector/health; health reports off")

    def _loop(self) -> None:
        rev = 0
        last_send = 0.0
        last_health = 0.0
        while not self._stop.is_set():
            snap = self.engine.wait_for(rev, timeout=0.5)
            if snap.revision != rev and snap.link is Link.ONLINE:
                self.scans += 1
                self.last_scan_at = snap.at
            rev = snap.revision
            try:
                self.observe()
                if time.monotonic() - last_send >= self.flush_s:
                    last_send = time.monotonic()
                    self._send()
                if time.monotonic() - last_health >= self.health_s:
                    last_health = time.monotonic()
                    self.report_health()
            except Exception:  # the collector must never take the bridge down
                log.exception("collector step failed")

    def status(self) -> dict:
        return {"api_configured": bool(self.url), "key_set": bool(self.api), "run_id": self.run_id, "purpose": self.purpose,
                "id_epoch": self.id_epoch, "latch_overflow": self.latch_overflow,
                "outbox": self.outbox.counts(), **self.stats,
                "blocked": self.blocked, "last_error": self.last_error}

    def start(self) -> None:
        if self.api is None:
            log.warning("collector: BATTERY_API_URL / BATTERY_API_KEY not set, events stay in the outbox")
        threading.Thread(target=self._loop, name="collector", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self.report_health()
        except Exception:
            log.exception("collector: last health report failed")
        try:
            if self.cfg.get("end_run_on_stop", True):
                self.end_run()
        except Exception:
            log.exception("collector: ending the run failed")
