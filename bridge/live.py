"""Live API for the HMI prototype, Grafana and tools.

    GET /health     link states, scan time, heartbeat; HTTP 503 when the PLC link is down
    GET /snapshot   latest values by tag name + revision, quality and age
    GET /events     Server-Sent Events: the snapshot each time it changes (throttled)
    GET /tags       tag table (name, device, kind, writer, unit, label)
    GET /           plc/softplc.py-compatible status, so plc/launch.py and plc/observe.py keep working
    GET /alarms     active alarms (priority, wording, ack, first-out) and recent alarm events
    GET /commands   recent HMI commands (newest last)
    POST /commands  {"action": "START" | "STOP" | "RESET" | "ACK" | "SILENCE"} -> same path as the HMI buttons

POST is refused when the request carries an Origin header (any browser page) or is not JSON, so a web
page cannot press START on the line through the operator's browser.

Binds to 127.0.0.1 by default. Opening it to the LAN is a config change (`[live] host`), not a default.
"""
from __future__ import annotations

import collections
import json
import logging
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__
from .core import Engine, Link, Snapshot
from .devices import Device

log = logging.getLogger("bridge.live")


def iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class LiveApi:
    def __init__(self, engine: Engine, cfg: dict, line: str, fio=None, heartbeat=None, compat: dict | None = None,
                 desk=None, mc=None, alarms=None, collector=None, links=None):
        self.engine, self.cfg, self.line, self.fio, self.heartbeat = engine, cfg, line, fio, heartbeat
        self.desk, self.mc, self.alarms, self.collector, self.links = desk, mc, alarms, collector, links
        self.min_interval = float(cfg.get("sse_min_interval_ms", 250)) / 1000
        self.compat_tags = list((compat or {}).get("event_tags", []))
        self.compat_events: collections.deque = collections.deque(maxlen=100)
        self._stop = threading.Event()
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                path = self.path.split("?", 1)[0].rstrip("/") or "/"
                try:
                    if path == "/events":
                        return api.stream(self)
                    routes = {"/": api.compat, "/health": api.health, "/snapshot": api.snapshot_json,
                              "/tags": api.tags_json, "/commands": api.commands_json,
                              "/alarms": api.alarms_json}
                    if path not in routes:
                        return api.send(self, 404, {"error": "not found", "paths": sorted(routes) + ["/events"]})
                    body = routes[path]()
                    status = 503 if path == "/health" and body["status"] == "down" else 200
                    api.send(self, status, body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_POST(self):
                path = self.path.split("?", 1)[0].rstrip("/")
                try:
                    if path != "/commands" or api.desk is None:
                        return api.send(self, 404, {"error": "not found"})
                    if self.headers.get("Origin") is not None:
                        return api.send(self, 403, {"error": "browser requests are not accepted"})
                    if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                        return api.send(self, 415, {"error": "Content-Type must be application/json"})
                    length = int(self.headers.get("Content-Length") or 0)
                    if not 0 < length <= 4096:
                        return api.send(self, 400, {"error": "body required"})
                    try:
                        req = json.loads(self.rfile.read(length))
                        action = str(req["action"]).upper()
                        cmd = api.desk.submit(action, source=f"api:{req.get('source', 'local')}"[:64],
                                              wait=bool(req.get("wait")))
                    except (ValueError, KeyError, TypeError) as e:
                        return api.send(self, 400, {"error": f"bad request: {e}"})
                    api.send(self, 202 if not req.get("wait") else 200, cmd.view())
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, fmt, *args):
                log.debug("%s %s", self.address_string(), fmt % args)

        self.server = ThreadingHTTPServer((cfg.get("host", "127.0.0.1"), int(cfg.get("port", 8765))), Handler)
        self.server.daemon_threads = True

    # ---- bodies -----------------------------------------------------------------------
    def snapshot_body(self, snap: Snapshot) -> dict:
        return {
            "line": self.line,
            "revision": snap.revision,
            "at": iso(snap.at) if snap.raw else None,
            "age_ms": round(snap.age_s() * 1000) if snap.raw else None,
            "link": snap.link.value,
            "quality": snap.quality.value,
            "scan_ms": round(snap.scan_ms, 1),
            "error": snap.error,
            "tags": {t.name: snap.value(t) for t in self.engine.tags},
        }

    def snapshot_json(self) -> dict:
        return self.snapshot_body(self.engine.snapshot)

    def tags_json(self) -> dict:
        return {"tags": [{"name": t.name, "device": str(t.device), "kind": t.kind, "writer": t.writer,
                          "unit": t.unit, "scale": t.scale, "label": t.label} for t in self.engine.tags]}

    def alarms_json(self) -> dict:
        return self.alarms.view() if self.alarms else {"active": [], "events": [], "plc_alarm_words": False}

    def commands_json(self) -> dict:
        return {"commands": [c.view() for c in self.desk.recent] if self.desk else []}

    def health(self) -> dict:
        snap = self.engine.snapshot
        plc_ok = snap.link is Link.ONLINE
        fio = self.fio.model.status(self.fio.timeout_s) if self.fio else None
        fio_ok = fio is None or fio["link"] == "ONLINE"
        return {
            "status": "down" if not plc_ok else ("ok" if fio_ok else "degraded"),
            "version": __version__,
            "line": self.line,
            "plc": {"link": snap.link.value, "quality": snap.quality.value, "revision": snap.revision,
                    "scan_ms": round(snap.scan_ms, 1), "last_good_at": iso(snap.last_good_at),
                    "error": snap.error, "blocks": [f"{Device(b, s)}x{c}" for b, s, c in self.engine.blocks],
                    "pending_writes": len(self.engine.queue), **self.engine.stats},
            "fio": fio,
            "heartbeat": self.heartbeat.status() if self.heartbeat else None,
            "hmi": {"port": self.mc.server_address[1], "clients": self.mc.clients, "requests": self.mc.requests,
                    "errors": {f"{k:04X}": v for k, v in self.mc.errors.items()}} if self.mc else None,
            "collector": self.collector.status() if self.collector else None,
            "links": self.links.status() if self.links else None,
        }

    def compat(self) -> dict:
        """Same keys as softplc.py's status JSON."""
        snap = self.engine.snapshot
        m = self.fio.model if self.fio else None
        fio_status = m.status(self.fio.timeout_s) if m else {}
        with (m.lock if m else threading.Lock()):
            coils = list(m.coils[:22]) if m else []
            vision = m.registers[0] if m else 0
        return {
            "connected": fio_status.get("link") == "ONLINE",
            "simulation_running": snap.link is Link.ONLINE and bool(fio_status.get("running")),
            "sensors": [bool(c) for c in coils],
            "outputs": [bool(v) for v in (m.actuators() if m else [])],
            "vision": vision,
            "memory": {str(d): v for d, v in sorted(snap.raw.items())},
            "events": list(self.compat_events),
            "bridge": {"link": snap.link.value, "quality": snap.quality.value, "revision": snap.revision},
        }

    # ---- transport ------------------------------------------------------------------
    @staticmethod
    def send(handler: BaseHTTPRequestHandler, status: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode()
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Access-Control-Allow-Origin", "*")
        handler.end_headers()
        handler.wfile.write(data)

    def stream(self, handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Access-Control-Allow-Origin", "*")
        handler.send_header("Connection", "close")
        handler.end_headers()
        handler.close_connection = True
        rev, last_sent, last_body = -1, 0.0, None
        try:
            while not self._stop.is_set():
                snap = self.engine.wait_for(rev, timeout=10)
                if snap.revision == rev:
                    handler.wfile.write(b": keepalive\n\n")
                    handler.wfile.flush()
                    continue
                rev = snap.revision
                body = self.snapshot_body(snap)
                # skip revisions whose values did not change (most scans), but always report link changes
                key = (body["tags"], body["link"], body["quality"])
                if key == last_body:
                    continue
                wait = self.min_interval - (time.monotonic() - last_sent)
                if wait > 0:
                    time.sleep(wait)
                    body = self.snapshot_body(self.engine.snapshot)
                    rev = body["revision"]
                    key = (body["tags"], body["link"], body["quality"])
                handler.wfile.write(f"id: {rev}\nevent: snapshot\ndata: {json.dumps(body, ensure_ascii=False)}\n\n".encode())
                handler.wfile.flush()
                last_sent, last_body = time.monotonic(), key
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def _watch_compat(self) -> None:
        if not self.compat_tags:
            return
        tags = [self.engine.tags[n] for n in self.compat_tags]
        rev, last = 0, None
        while not self._stop.is_set():
            snap = self.engine.wait_for(rev, timeout=1)
            rev = snap.revision
            if snap.link is not Link.ONLINE:
                continue
            state = tuple(int(snap.value(t) or 0) for t in tags)
            if state != last:
                self.compat_events.append({"time": time.strftime("%H:%M:%S"), "state": state})
                last = state

    def start(self) -> None:
        threading.Thread(target=self.server.serve_forever, name="live-http", daemon=True).start()
        threading.Thread(target=self._watch_compat, name="live-compat", daemon=True).start()
        log.info("live API on http://%s:%d", *self.server.server_address)

    def stop(self) -> None:
        self._stop.set()
        self.server.shutdown()
        self.server.server_close()
