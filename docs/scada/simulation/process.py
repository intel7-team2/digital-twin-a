import random
import sqlite3
import uuid
from collections import deque
from contextlib import contextmanager


# Rehearsal defaults from docs/interface.md (D2200–D2204).
OCV_MIN_MV = 3500
OCV_MAX_MV = 3800
IR_MAX_MOHM = 60
GROUP_A_MIN_MV = 3750
GROUP_B_MIN_MV = 3650
CENTERS = {"A": (3.77, 25.0), "B": (3.70, 32.0), "C": (3.60, 38.0)}


@contextmanager
def connect(path):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


class Simulation:
    def __init__(self, path, seed):
        self.path = path
        self.random = random.Random(seed)
        self.run_id = f"SIM-{uuid.uuid4().hex}"
        self.step = 0
        self.last_stamp = 0
        self.vision = None
        self.test = None
        self.sort = None
        self.kit_count = 0
        self.buffers = {group: deque() for group in CENTERS}
        with connect(path) as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS events (
                    event_id INTEGER PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    stamp INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    cell_id TEXT,
                    result TEXT,
                    ocv_v REAL,
                    ir_mohm REAL,
                    group_code TEXT,
                    kit_id TEXT,
                    slot INTEGER
                );
                CREATE INDEX IF NOT EXISTS events_by_run_time ON events(run_id, stamp, event_id);
                CREATE INDEX IF NOT EXISTS events_by_cell ON events(cell_id, event_id);
                CREATE INDEX IF NOT EXISTS events_by_kit ON events(kit_id, event_id);
            """)

    def tick(self, stamp):
        # The producer exits on write failure. HTTP reads observe committed ticks only.
        stamp = max(stamp, self.last_stamp + 1)
        self.last_stamp = stamp
        self.step += 1
        pending = []

        def record(kind, cell=None, result=None, ocv=None, ir=None, group=None, kit=None, slot=None):
            pending.append((self.run_id, stamp, kind, cell, result, ocv, ir, group, kit, slot))

        # Pack cells already buffered at the start of this tick, FIFO within each group.
        for group, buffer in self.buffers.items():
            if len(buffer) >= 4:
                self.kit_count += 1
                kit = f"{self.run_id}-K{self.kit_count:06d}"
                for slot in range(1, 5):
                    record("PACKED", cell=buffer.popleft(), group=group, kit=kit, slot=slot)
                record("KIT_CREATED", group=group, kit=kit)

        if self.sort:
            cell, ocv_mv = self.sort
            group = self.sort_group(ocv_mv)
            self.buffers[group].append(cell)
            record("SORTED", cell=cell, group=group)

        self.sort = None
        if self.test:
            cell, number = self.test
            ocv, ir = self.measure(number)
            ocv_mv = round(ocv * 1000)
            passed = self.accepts(ocv_mv, ir)
            record("ELECTRICAL", cell=cell, result="PASS" if passed else "FAIL", ocv=ocv, ir=ir)
            if passed:
                self.sort = cell, ocv_mv

        self.test = None
        if self.vision:
            cell, number = self.vision
            passed = number % 11 != 5
            record("VISION", cell=cell, result="PASS" if passed else "FAIL")
            if passed:
                self.test = self.vision

        cell = f"{self.run_id}-C{self.step:06d}"
        record("ID_ASSIGNED", cell=cell)
        self.vision = cell, self.step

        with connect(self.path) as db:
            db.executemany("""
                INSERT INTO events(run_id, stamp, kind, cell_id, result, ocv_v, ir_mohm, group_code, kit_id, slot)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, pending)

    @staticmethod
    def accepts(ocv_mv, ir_mohm):
        return OCV_MIN_MV <= ocv_mv <= OCV_MAX_MV and ir_mohm <= IR_MAX_MOHM

    @staticmethod
    def sort_group(ocv_mv):
        if ocv_mv >= GROUP_A_MIN_MV:
            return "A"
        if ocv_mv >= GROUP_B_MIN_MV:
            return "B"
        return "C"

    def measure(self, number):
        if number % 51 == 8:
            return 3.45, 38.0
        if number % 51 == 25:
            return 3.85, 38.0
        if number % 51 == 42:
            return 3.70, 72.0
        center_v, center_ir = CENTERS["ABC"[(number - 1) % 3]]
        return (
            round(center_v + self.random.uniform(-0.012, 0.012), 3),
            round(center_ir + self.random.uniform(-1.2, 1.2), 2),
        )
