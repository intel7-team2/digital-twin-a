"""Window for starting and stopping the local Factory I/O bridge."""
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
import tkinter as tk
from tkinter import messagebox, ttk

from packout_ladder_analog_bridge import DEFAULT_PORTS, INPUTS, OUTPUTS
from packout_io_mapping import (BRIDGE_RESERVED, GROUPS, SCENE, ladder_addresses, load_assignments,
                                mapped_ports, save_assignments, scene_layout, team_area)
from packout_parallel_bridge import MANIFEST as PARALLEL_MANIFEST, SCENE as PARALLEL_SCENE, parallel_ports


DEFAULT_NAMES = {
    "coil": tuple(INPUTS),
    "input": tuple(OUTPUTS),
    "holding": ("cell vision 1", "로봇 실제 X", "로봇 실제 Y", "로봇 실제 Z"),
    "register": ("로봇 목표 X", "로봇 목표 Y", "로봇 목표 Z", "cell conv 1 속도"),
}


def mapping_table(parent, columns):
    frame = ttk.Frame(parent)
    frame.pack(fill="both", expand=True)
    tree = ttk.Treeview(frame, columns=[column[0] for column in columns], show="headings", selectmode="browse")
    for key, label, width in columns:
        tree.heading(key, text=label)
        tree.column(key, width=width, minwidth=60, stretch=key in ("tag", "note"))
    scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True)
    return tree


class MappingWindow:
    def __init__(self, parent, parallel=False):
        self.parallel = parallel
        self.scene = PARALLEL_SCENE if parallel else SCENE
        self.project_csv = Path(__file__).resolve().parent / "MAIN.csv" if parallel else None
        self.defaults, extra_lanes = parallel_ports(DEFAULT_PORTS) if parallel else (DEFAULT_PORTS, ())
        self.reserved = BRIDGE_RESERVED | {lane.ready: f"L{number} XYZ 수신 완료" for number, lane in enumerate(extra_lanes, 2)}
        self.reserved.update({lane.arm: f"L{number} XYZ 전송 허용" for number, lane in enumerate(extra_lanes, 2)})
        self.saved = load_assignments()
        self.used = ladder_addresses(self.project_csv)
        self.tags, self.scene_counts = scene_layout(self.scene)
        self.window = tk.Toplevel(parent)
        self.window.title(f"Factory I/O · {'3라인' if parallel else '1라인'} 입출력 매핑")
        self.window.geometry("850x580")
        self.window.minsize(710, 460)
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill="both", expand=True)
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Button(toolbar, text="새로고침 (F5)", command=self.reload_scene).pack(side="left")
        self.refresh_status = tk.StringVar(value="Factory I/O에서 씬을 저장한 뒤 새로고침하세요.")
        ttk.Label(toolbar, textvariable=self.refresh_status).pack(side="left", padx=8)
        self.window.bind("<F5>", self.reload_scene)
        tabs = ttk.Notebook(frame)
        tabs.pack(fill="both", expand=True)
        ports = ttk.Frame(tabs, padding=10)
        inventory = ttk.Frame(tabs, padding=10)
        tabs.add(ports, text="F4 포트 매핑")
        tabs.add(inventory, text="M·D 주소 사용 현황")

        labels = {f"{label}  ·  {direction}": key for key, (label, direction, *_) in GROUPS.items()}
        picker = ttk.Combobox(ports, values=list(labels), state="readonly", width=34)
        picker.current(0)
        picker.pack(anchor="w", pady=(0, 6))
        self.group = "coil"
        picker.bind("<<ComboboxSelected>>", lambda _: self.change_group(labels[picker.get()]))
        self.ports = mapping_table(ports, (
            ("port", "F4 포트", 105), ("tag", "Factory I/O 태그 · 메모", 285),
            ("device", "PLC 주소", 90), ("area", "팀 구역", 100), ("state", "상태", 110),
        ))
        self.ports.bind("<<TreeviewSelect>>", self.select_port)

        editor = ttk.Frame(ports)
        editor.pack(fill="x", pady=(10, 5))
        self.index = tk.StringVar(value="0")
        self.device = tk.StringVar()
        self.tag = tk.StringVar()
        for label, variable, width in (("포트 번호", self.index, 6), ("PLC 주소", self.device, 9), ("이름", self.tag, 23)):
            ttk.Label(editor, text=label).pack(side="left", padx=(0, 4))
            ttk.Entry(editor, textvariable=variable, width=width).pack(side="left", padx=(0, 9))
        ttk.Button(editor, text="저장", command=self.save).pack(side="left", padx=(0, 5))
        ttk.Button(editor, text="추가 매핑 해제", command=lambda: self.save(remove=True)).pack(side="left")
        ttk.Label(ports, text="F4에서 같은 포트를 연결하세요. 포트를 늘리면 Configuration 개수도 조정하세요. 저장 후 브리지 OFF → ON.").pack(anchor="w")
        self.count_hint = tk.StringVar()
        ttk.Label(ports, textvariable=self.count_hint).pack(anchor="w", pady=(3, 0))
        ttk.Label(inventory, text="②  M2500~2699 · D2030~2059 / D2500~2599     |     ③  M2700~2899 · D2060~2099 / D2600~2699").pack(anchor="w")
        ttk.Label(inventory, text="저장된 래더 CSV, 글로벌 코멘트, 브리지 설정 기준입니다.").pack(anchor="w", pady=(3, 7))
        self.inventory = mapping_table(inventory, (
            ("device", "주소", 85), ("area", "팀 구역", 115),
            ("state", "사용 구분", 165), ("note", "포트 · 용도", 365),
        ))
        self.refresh()

    def reload_scene(self, _event=None):
        try:
            tags, counts = scene_layout(self.scene)
            if not counts:
                raise ValueError("저장된 씬에서 Modbus 포트 설정을 읽을 수 없습니다.")
            used = ladder_addresses(self.project_csv)
        except (OSError, ValueError) as error:
            messagebox.showerror("I/O 매핑 새로고침", str(error), parent=self.window)
            return
        selection = self.ports.selection()
        self.tags, self.scene_counts, self.used = tags, counts, used
        self.refresh(select=int(selection[0]) if selection else None)
        self.refresh_status.set("저장된 씬과 M·D 주소 목록을 갱신했어요.")

    def change_group(self, group):
        self.group = group
        self.refresh()

    def select_port(self, _event):
        selection = self.ports.selection()
        if selection:
            index = int(selection[0])
            key = f"{self.group}:{index}"
            entry = self.saved.get(key, {})
            self.index.set(str(index))
            devices = self.active[self.group]
            self.device.set((devices[index] or "") if index < len(devices) else "")
            self.tag.set(entry.get("label") or self.tags.get(key, ""))

    def refresh(self, select=None):
        self.active = mapped_ports(self.defaults, self.saved, self.scene_counts)
        for table in (self.ports, self.inventory):
            table.delete(*table.get_children())
        notes = {device: ("래더 / 코멘트", label) for device, label in self.used.items()}
        notes.update({device: ("브리지 내부", label) for device, label in self.reserved.items()})
        for group, devices in self.active.items():
            port = GROUPS[group][0]
            for index, device in enumerate(devices):
                if device:
                    notes[device] = (GROUPS[group][1], f"{port} {index} · {self.port_name(group, index, device)}")
        for device in sorted(notes, key=lambda value: (value[0], int(value[1:]))):
            state, note = notes[device]
            self.inventory.insert("", "end", values=(device, team_area(device), state, note))

        devices = self.active[self.group]
        port, _, _, limit, _ = GROUPS[self.group]
        scene_indices = [int(key.split(":")[1]) for key in self.tags if key.startswith(self.group + ":")]
        visible = min(limit, max(len(devices), max(scene_indices, default=-1) + 1) + 1)
        for index in range(visible):
            key = f"{self.group}:{index}"
            device = devices[index] if index < len(devices) else None
            state = "추가 매핑" if key in self.saved else "기본 연결" if device else "주소 미지정" if key in self.tags else "빈 포트"
            self.ports.insert("", "end", iid=str(index), values=(
                f"{port} {index}", self.port_name(self.group, index, device), device or "—",
                team_area(device) if device else "", state,
            ))
        self.count_hint.set(f"{port} · 현재 브리지 범위 0~{len(devices) - 1} (개수 {len(devices)})")
        if select is None or not self.ports.exists(str(select)):
            select = next((i for i, value in enumerate(devices) if value is None), min(len(devices), visible - 1))
        self.ports.selection_set(str(select))
        self.ports.see(str(select))

    def port_name(self, group, index, device):
        key = f"{group}:{index}"
        if key in self.saved:
            return self.saved[key].get("label") or self.tags.get(key, "")
        if key in self.tags:
            return self.tags[key]
        return DEFAULT_NAMES[group][index] if device and index < len(DEFAULT_NAMES[group]) else ""

    def save(self, remove=False):
        try:
            index = int(self.index.get())
            key = f"{self.group}:{index}"
            draft = self.saved.copy()
            if remove:
                if key not in draft:
                    raise ValueError("추가 매핑만 해제할 수 있습니다.")
                del draft[key]
            else:
                device = self.device.get().strip().upper()
                self.used = ladder_addresses(self.project_csv)
                taken = self.used | self.reserved
                if draft.get(key, {}).get("device") != device and device in taken:
                    raise ValueError(f"{device}는 이미 사용 중입니다. · {taken[device]}")
                draft[key] = {"device": device, "label": self.tag.get().strip()}
            mapped_ports(self.defaults, draft)
            save_assignments(draft)
        except (OSError, ValueError) as error:
            messagebox.showerror("I/O 설정", str(error), parent=self.window)
            return
        self.saved = draft
        self.refresh(select=index)


class BridgeWindow:
    def __init__(self, root):
        self.root = root
        self.process = None
        self.events = Queue()
        self.closing = False
        self.mapping = None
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
        ttk.Button(controls, text="I/O 매핑", command=self.open_mapping).pack(side="left")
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

    def open_mapping(self):
        parallel = self.has_parallel_scene()
        if self.mapping is not None and self.mapping.window.winfo_exists():
            if self.mapping.parallel == parallel:
                self.mapping.window.lift()
                return
            self.mapping.window.destroy()
        try:
            self.mapping = MappingWindow(self.root, parallel)
        except (OSError, ValueError) as error:
            messagebox.showerror("I/O 설정", str(error), parent=self.root)

    def has_parallel_scene(self):
        return PARALLEL_SCENE.is_file() and PARALLEL_MANIFEST.is_file()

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
        args = [str(python), "-X", "utf8", "-u", str(folder / "packout_ladder_analog_bridge.py"),
                "--station", "1", "--trace", "--stop-on-stdin"]
        if self.has_parallel_scene():
            args.append("--parallel")
        try:
            self.process = subprocess.Popen(
                args,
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
