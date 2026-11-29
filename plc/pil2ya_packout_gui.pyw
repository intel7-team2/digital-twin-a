"""Window for starting and stopping the local Factory I/O bridge."""
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
import tkinter as tk
from tkinter import ttk


class BridgeWindow:
    def __init__(self, root):
        self.root = root
        self.process = None
        self.events = Queue()
        self.closing = False
        root.title("Factory I/O 브리지")
        root.geometry("580x330")
        root.minsize(430, 260)
        root.protocol("WM_DELETE_WINDOW", self.close)

        panel = ttk.Frame(root, padding=16)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="Factory I/O 브리지", font=("Malgun Gothic", 16, "bold")).pack(anchor="w")
        ttk.Label(panel, text="GX Simulator2 · 논리국 1 · 127.0.0.1:502").pack(anchor="w", pady=(4, 12))

        controls = ttk.Frame(panel)
        controls.pack(fill="x")
        self.on = ttk.Button(controls, text="ON · 시작", command=self.start)
        self.on.pack(side="left")
        self.off = ttk.Button(controls, text="OFF · 종료", command=self.stop, state="disabled")
        self.off.pack(side="left", padx=8)
        self.status = tk.StringVar(value="꺼짐")
        ttk.Label(controls, textvariable=self.status).pack(side="right")

        log_frame = ttk.Frame(panel)
        log_frame.pack(fill="both", expand=True, pady=(12, 0))
        self.log = tk.Text(log_frame, wrap="word", height=8, state="disabled", font=("Malgun Gothic", 9))
        scrollbar = ttk.Scrollbar(log_frame, command=self.log.yview)
        self.log.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)
        root.after(100, self.poll)

    def append(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line)
        if int(self.log.index("end-1c").split(".")[0]) > 500:
            self.log.delete("1.0", "101.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def start(self):
        folder = Path(__file__).resolve().parent
        python = Path(sys.executable).with_name("python.exe")
        try:
            self.process = subprocess.Popen(
                [str(python), "-X", "utf8", "-u", str(folder / "pil2ya_packout_bridge.py"),
                 "--station", "1", "--trace", "--stop-on-stdin"],
                cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError as error:
            self.status.set("시작 실패")
            self.append(f"{error}\n")
            return
        self.status.set("시작 중")
        self.on.configure(state="disabled")
        self.off.configure(state="normal")
        Thread(target=self.read_output, args=(self.process,), daemon=True).start()

    def read_output(self, process):
        with process.stdout:
            for line in process.stdout:
                self.events.put(("output", line))
        self.events.put(("exit", process.wait()))

    def stop(self):
        if self.process is None:
            return
        self.status.set("종료 중")
        self.off.configure(state="disabled")
        self.process.stdin.close()

    def close(self):
        self.closing = True
        if self.process is None:
            self.root.destroy()
        else:
            self.stop()

    def poll(self):
        for _ in range(100):
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            if kind == "output":
                self.append(value)
                if self.status.get() != "종료 중":
                    if "Listening on" in value or "Factory I/O disconnected." in value:
                        self.status.set("켬 · Factory I/O 대기")
                    elif "Factory I/O connected." in value:
                        self.status.set("Factory I/O 연결됨")
            else:
                self.process.stdin.close()
                self.process = None
                if self.closing:
                    self.root.destroy()
                    return
                self.status.set("꺼짐" if value == 0 else "실행 오류 · 로그 확인")
                self.on.configure(state="normal")
                self.off.configure(state="disabled")
        self.root.after(100, self.poll)


if __name__ == "__main__":
    root = tk.Tk()
    BridgeWindow(root)
    root.mainloop()
