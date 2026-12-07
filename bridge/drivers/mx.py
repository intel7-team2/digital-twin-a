"""MX Component driver (B6): GX Simulator2 or a PLC through Mitsubishi's ACT controls.

MX Component's COM controls are 32-bit, the bridge's Python is 64-bit, so the controls live in a
32-bit Windows PowerShell worker (the pil2ya transport's approach) and we talk JSON lines over its
stdin/stdout, one JSON request per block. The worker (mx_worker.ps1) calls the controls early-bound through
a small C# class (ReadDeviceBlock / WriteDeviceBlock): late-bound COM from PowerShell passes
[ref]$array[0] as a copy of one element and the control writes past it. Measured on GX Simulator2:
80 words in ~30 ms (GetDevice one device at a time: ~28 ms each).

The trial edition of MX Component shows "This is a Trial version." from Open() and waits for OK; the
worker presses OK on that notice in its own process, otherwise Open() never returns.
"""
from __future__ import annotations

import base64
import json
import os
import queue
import subprocess
import threading
from pathlib import Path

from ..devices import Device, is_bit_bank
from .base import DriverError

WORKER = Path(__file__).with_name("mx_worker.ps1")

CPU_TYPES = {"Q03UDE": 0x92}  # ActCpuType (checked against GX Simulator2 here); others: pass the number


class MxDriver:
    def __init__(self, target: str = "simulator2", station: int = 1, cpu: str = "Q03UDE", simulator: int = 0,
                 timeout_s: float = 3.0):
        self.cfg = {"target": target, "station": station, "cpu_type": CPU_TYPES.get(cpu, cpu), "simulator": simulator}
        self.timeout_s = timeout_s
        self.proc: subprocess.Popen | None = None
        self.lines: queue.Queue = queue.Queue()

    # ---- worker -----------------------------------------------------------------------
    def _start(self) -> None:
        if os.name != "nt":
            raise DriverError("MX Component needs Windows")
        ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "SysWOW64/WindowsPowerShell/v1.0/powershell.exe"
        script = base64.b64encode(WORKER.read_text(encoding="utf-8").encode("utf-16-le")).decode("ascii")
        self.proc = subprocess.Popen([str(ps), "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.lines = queue.Queue()
        threading.Thread(target=self._pump, args=(self.proc, self.lines), daemon=True).start()
        try:
            self._exchange(self.cfg, timeout=max(self.timeout_s, 15.0))  # first start loads the CLR
        except DriverError:
            self.close()
            raise

    @staticmethod
    def _pump(proc: subprocess.Popen, lines: queue.Queue) -> None:
        for line in proc.stdout:  # type: ignore[union-attr]
            if line.startswith("{"):
                lines.put(line)
        lines.put(None)

    def _exchange(self, req: dict, timeout: float | None = None) -> dict:
        if self.proc is None:
            self._start()
        assert self.proc is not None and self.proc.stdin is not None
        try:
            self.proc.stdin.write(json.dumps(req) + "\n")
            self.proc.stdin.flush()
            line = self.lines.get(timeout=timeout or self.timeout_s)
        except (OSError, queue.Empty) as e:
            self.close()
            raise DriverError(f"MX worker not answering: {e!r}") from e
        if line is None:
            self.close()
            raise DriverError("MX worker exited")
        reply = json.loads(line)
        if not reply.get("ok"):
            raise DriverError(reply.get("error", "MX error"))
        return reply

    # ---- PlcDriver --------------------------------------------------------------------
    def read(self, bank: str, start: int, count: int) -> list[int]:
        if is_bit_bank(bank):
            # word units, 16 bits per word, first device in bit 0. The start must be a multiple of 16
            # (otherwise MX returns 0x01802002), so read from the aligned device and cut.
            base = start - start % 16
            skip = start - base
            raw = self._exchange({"op": "read", "dev": str(Device(bank, base)), "n": (skip + count + 15) // 16})["v"]
            return [(int(raw[i // 16]) >> (i % 16)) & 1 for i in range(skip, skip + count)]
        dev = str(Device(bank, start))
        return [int(v) & 0xFFFF for v in self._exchange({"op": "read", "dev": dev, "n": count})["v"]]

    def read_blocks(self, blocks: list[tuple[str, int, int]]) -> list[list[int]]:
        """All blocks in one MX call (ReadDeviceRandom): words one by one, bits 16 at a time as K4<dev>.
        Each MX call costs ~25-60 ms on GX Simulator2 whatever its size, so one call per scan matters."""
        items: list[str] = []
        plan = []
        for bank, start, count in blocks:
            if is_bit_bank(bank):
                base = start - start % 16
                words = (start - base + count + 15) // 16
                plan.append((bank, start, count, base, len(items), words))
                items += [f"K4{Device(bank, base + 16 * w)}" for w in range(words)]
            else:
                plan.append((bank, start, count, None, len(items), count))
                items += [str(Device(bank, start + i)) for i in range(count)]
        if not items:
            return []
        raw = [int(v) & 0xFFFF for v in self._exchange({"op": "rand", "devs": items})["v"]]
        out = []
        for bank, start, count, base, at, n in plan:
            if base is None:
                out.append(raw[at:at + n])
            else:
                skip = start - base
                out.append([(raw[at + i // 16] >> (i % 16)) & 1 for i in range(skip, skip + count)])
        return out

    def write_many(self, items: list[tuple[str, int, list[int]]]) -> None:
        """All pending writes in one MX call (WriteDeviceRandom), in queue (priority) order."""
        devs, vals = [], []
        for bank, start, values in items:
            for i, v in enumerate(values):
                devs.append(str(Device(bank, start + i)))
                vals.append((1 if v else 0) if is_bit_bank(bank) else int(v))
        if devs:
            self._exchange({"op": "wrand", "devs": devs, "v": vals})

    def write(self, bank: str, start: int, values: list[int]) -> None:
        if is_bit_bank(bank):
            devs = [str(Device(bank, start + i)) for i in range(len(values))]
            self._exchange({"op": "set", "devs": devs, "v": [1 if v else 0 for v in values]})
        else:
            self._exchange({"op": "write", "dev": str(Device(bank, start)), "v": [int(v) for v in values]})

    def set_cpu_status(self, op: int) -> None:
        """Remote operation: 0 RUN, 1 STOP, 2 PAUSE."""
        self._exchange({"op": "cpu", "v": int(op)})

    def close(self) -> None:
        p, self.proc = self.proc, None
        if p is None:
            return
        try:
            if p.stdin:
                p.stdin.close()
            p.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            p.kill()
