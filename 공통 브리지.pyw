"""Desktop controls for the team bridge that connects GX Simulator2 A and Factory I/O."""
import logging
from logging.handlers import QueueHandler
import os
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import messagebox, ttk

from team_final import ROOT, SCENE, SINGLE_CONFIG, SINGLE_PROJECT, Bridge, check_setup, settings

LINK_NAMES = {
    "ONLINE": "연결됨",
    "OFFLINE": "연결 끊김",
    "NOT_CONNECTED": "연결 대기",
    "MISSING": "연결 대기",
}


class BridgeWindow:
    def __init__(self, root):
        self.root = root
        self.events = Queue()
        self.logs = Queue()
        self.stop_requested = Event()
        self.worker = None
        self.closing = False

        root.title("Cellect 2A · 공통 브리지")
        root.geometry("700x455")
        root.minsize(590, 400)
        root.protocol("WM_DELETE_WINDOW", self.close)
        panel = ttk.Frame(root, padding=18)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="공통 브리지", font=("Malgun Gothic", 17, "bold")).pack(anchor="w")
        ttk.Label(panel, text="GX Simulator2 A   ·   Factory I/O 127.0.0.1:502   ·   DB 기록 꺼짐").pack(anchor="w", pady=(2, 12))

        toolbar = ttk.Frame(panel)
        toolbar.pack(fill="x")
        self.on = ttk.Button(toolbar, text="ON", command=self.start)
        self.on.pack(side="left")
        self.off = ttk.Button(toolbar, text="OFF", state="disabled", command=self.stop)
        self.off.pack(side="left", padx=(6, 18))
        ttk.Button(toolbar, text="GX 프로젝트 열기", command=lambda: self.open_file(SINGLE_PROJECT)).pack(side="left")
        ttk.Button(toolbar, text="통합 씬 열기", command=lambda: self.open_file(SCENE)).pack(side="left", padx=6)

        status_grid = ttk.Frame(panel, padding=(0, 12))
        status_grid.pack(fill="x")
        self.status = {}
        for row, label in enumerate(("공통 브리지", "GX Simulator2 A", "Factory I/O", "포장 로봇 READY")):
            text = tk.StringVar(value="꺼짐" if row == 0 else "—")
            self.status[label] = text
            ttk.Label(status_grid, text=label, width=19).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Label(status_grid, textvariable=text).grid(row=row, column=1, sticky="w")
        ttk.Label(panel, text="GX Simulator2를 RUN으로 올리고 ON을 누른 뒤 Factory I/O에서 Connect 하세요.").pack(anchor="w", pady=(0, 8))

        log_frame = ttk.Frame(panel)
        log_frame.pack(fill="both", expand=True)
        self.log = tk.Text(log_frame, height=7, wrap="word", state="disabled", font=("Malgun Gothic", 9))
        scroll = ttk.Scrollbar(log_frame, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.formatter = logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S")
        root.after(100, self.poll)

    def open_file(self, path):
        try:
            os.startfile(path)
        except OSError as error:
            messagebox.showerror("파일 열기", str(error), parent=self.root)

    def start(self):
        if self.worker is not None:
            return
        self.stop_requested.clear()
        self.on.configure(state="disabled")
        self.off.configure(state="normal")
        self.status["공통 브리지"].set("시작 중")
        self.worker = Thread(target=self.run_bridge, name="team-bridge")
        self.worker.start()

    def run_bridge(self):
        started = False
        try:
            config = settings.load(SINGLE_CONFIG)
            check_setup(config, (("A", SINGLE_PROJECT),), False)
            config["collector"]["enabled"] = False
            if not self.stop_requested.is_set():
                bridge = Bridge(config)
                bridge.start()
                started = True
                while not self.stop_requested.is_set():
                    self.events.put(("health", bridge.live.health()))
                    self.stop_requested.wait(0.4)
        except Exception as error:
            self.events.put(("error", str(error)))
        finally:
            try:
                if started:
                    bridge.stop()
            except Exception as error:
                self.events.put(("error", str(error)))
            finally:
                self.events.put(("stopped", None))

    def stop(self):
        if self.worker is not None:
            self.status["공통 브리지"].set("종료 중")
            self.off.configure(state="disabled")
            self.stop_requested.set()

    def close(self):
        self.closing = True
        if self.worker is None:
            self.root.destroy()
        else:
            self.stop()

    def show_health(self, health):
        self.status["공통 브리지"].set("켜짐")
        plc, fio = health["plc"], health["fio"]
        self.status["GX Simulator2 A"].set(LINK_NAMES.get(plc["link"], plc["link"]))
        self.status["Factory I/O"].set(LINK_NAMES.get(fio["link"], fio["link"]))
        states = [f"L{lane} {'준비' if motion['ready'] else '대기'}"
                  for lane, motion in enumerate(fio.get("motion", []), 1)]
        self.status["포장 로봇 READY"].set("   ·   ".join(states) or "—")

    def append_log(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 350:
            self.log.delete("1.0", "51.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def poll(self):
        try:
            while True:
                event, data = self.events.get_nowait()
                if event == "health" and not self.stop_requested.is_set():
                    self.show_health(data)
                elif event == "error":
                    self.append_log(data)
                elif event == "stopped":
                    self.worker = None
                    if self.closing:
                        self.root.destroy()
                        return
                    self.on.configure(state="normal")
                    self.off.configure(state="disabled")
                    for label, state in self.status.items():
                        state.set("꺼짐" if label == "공통 브리지" else "—")
        except Empty:
            pass
        try:
            while True:
                self.append_log(self.formatter.format(self.logs.get_nowait()))
        except Empty:
            pass
        self.root.after(100, self.poll)


def main():
    os.chdir(ROOT)
    root = tk.Tk()
    window = BridgeWindow(root)
    logging.basicConfig(level=logging.INFO, handlers=[QueueHandler(window.logs)])
    root.mainloop()


if __name__ == "__main__":
    main()
