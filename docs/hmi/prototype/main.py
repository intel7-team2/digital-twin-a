"""Open the offline Cellect 2A main operation prototype."""

import tkinter as tk
from tkinter import ttk

from model import (
    CONTROL_ACTIONS, CONTROL_REASON, METRICS, PRACTICE_SCENARIOS, SCENARIOS, STATIONS,
    KST, OperationPractice, Quality, State, sample,
)


BG = "#E0E3E5"
PANEL = "#F4F5F6"
MAP_BG = "#E8EBED"
BORDER = "#899399"
TEXT = "#18242B"
MUTED = "#48565E"
AMBER = "#805200"
RED = "#A1222D"
SELECTION = "#294E63"
ALARM_BACKGROUNDS = {RED: "#F8E4E5", AMBER: "#F6EBD5"}
STATE_COLORS = {
    State.IDLE: MUTED, State.BUSY: TEXT, State.BLOCKED: AMBER,
    State.STARVED: AMBER, State.STOPPED: MUTED, State.FAULT: RED,
}
QUALITY_COLORS = {Quality.GOOD: TEXT, Quality.MISSING: MUTED, Quality.STALE: AMBER, Quality.OFFLINE: RED}

NODES = {
    "IN": (57, 128), "VIS1": (176, 128), "VIS2": (294, 128), "RJ1": (294, 257),
    "T1": (420, 49), "T2": (420, 100), "T3": (420, 151), "T4": (420, 202),
    "IDC": (544, 128), "RT": (664, 257), "RJ2": (421, 257), "SORT": (664, 128),
    "LA": (785, 62), "LB": (785, 128), "LC": (785, 194), "BOX": (900, 128), "OUT": (1012, 128),
}
EDGES = ((105, 128, 128, 128), (224, 128, 246, 128), (592, 128, 616, 128), (948, 128, 964, 128))
TESTERS = ("T1", "T2", "T3", "T4")
INSPECTION_STATIONS = (*TESTERS, "RT")
VIEW_SCENARIOS = {**SCENARIOS, **PRACTICE_SCENARIOS}
LANES = ("LA", "LB", "LC")


def label(parent, text="", size=10, color=TEXT, bold=False, **options):
    font = ("Malgun Gothic", size, "bold" if bold else "normal")
    return tk.Label(parent, text=text, fg=color, font=font, bg=parent.cget("bg"),
                    anchor="w", justify="left", **options)


def card(parent):
    return tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)


class OperationView:
    def __init__(self, root):
        self.root = root
        self.root.title("Cellect 2A | 메인 운전 시제품")
        self.root.configure(bg=BG)
        self.root.geometry("1440x840")
        self.root.minsize(1040, 800)
        self.snapshot = sample("missing")
        self.practice = None
        self.selected = "T1"
        self.control_buttons = {}
        self.configure_styles()
        self.build_header()
        self.build_status()
        self.build_alarm_lamps()
        self.build_footer()
        self.build_metrics()
        self.build_operation()
        self.build_tester_page()
        self.show_scenario("missing")

    def configure_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Hmi.TCombobox", font=("Malgun Gothic", 10), padding=(8, 5),
                        fieldbackground=MAP_BG, foreground=TEXT, arrowcolor=TEXT, background=PANEL, bordercolor=BORDER)
        style.map("Hmi.TCombobox", foreground=[("readonly", TEXT)], fieldbackground=[("readonly", MAP_BG)],
                  selectbackground=[("readonly", MAP_BG)], selectforeground=[("readonly", TEXT)])
        style.configure("Locked.TButton", font=("Segoe UI", 10, "bold"), padding=(7, 8), borderwidth=1,
                        background="#E3E7E9", foreground=TEXT, bordercolor=BORDER)
        style.map("Locked.TButton", background=[("active", "#CCD4D8"), ("disabled", MAP_BG)],
                  foreground=[("disabled", MUTED)])
        style.configure("Navigation.TButton", font=("Malgun Gothic", 10, "bold"), padding=(9, 7),
                        background="#E3E9ED", foreground=TEXT, borderwidth=1, bordercolor=BORDER)
        style.map("Navigation.TButton",
                  background=[("disabled", MAP_BG), ("selected", SELECTION), ("active", "#CEDCE4")],
                  foreground=[("disabled", MUTED), ("selected", "#FFFFFF")])
        style.configure("Stop.TButton", font=("Segoe UI", 12, "bold"), padding=(16, 17),
                        foreground="#FFFFFF", background="#AA2531", bordercolor="#7D1922", borderwidth=2)
        style.map("Stop.TButton", background=[("disabled", MAP_BG), ("active", "#85202A")],
                  foreground=[("disabled", MUTED)], bordercolor=[("disabled", BORDER)])
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#CCD4D8")
        self.root.option_add("*TCombobox*Listbox.selectForeground", TEXT)

    def build_header(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=22, pady=(17, 11))
        title = tk.Frame(header, bg=BG)
        title.pack(side="left")
        label(title, "CELLECT / 2A", size=10, color=MUTED, bold=True).pack(anchor="w")
        self.page_title = label(title, "메인 운전", size=23, bold=True)
        self.page_title.pack(anchor="w")
        chooser = tk.Frame(header, bg=BG)
        chooser.pack(side="right")
        label(chooser, "테스트 입력 · 외부 연결 없음", color=MUTED, bold=True).pack(anchor="e", pady=(0, 5))
        scenario_row = tk.Frame(chooser, bg=BG)
        scenario_row.pack(anchor="e")
        label(scenario_row, "시나리오", color=MUTED).pack(side="left", padx=(0, 9))
        self.scenario_input = ttk.Combobox(scenario_row, values=tuple(VIEW_SCENARIOS.values()), state="readonly",
                                           width=32, style="Hmi.TCombobox")
        self.scenario_input.pack(side="left")
        self.scenario_input.bind("<<ComboboxSelected>>", self.on_scenario)

    def build_status(self):
        row = tk.Frame(self.root, bg=BG)
        row.pack(fill="x", padx=22, pady=(0, 12))
        self.status_fields = {}
        for i, (key, title) in enumerate((
            ("line", "라인 상태"), ("quality", "브리지 · PLC 관측"),
            ("run", "선택 회차"), ("observed", "마지막 관측 · KST"),
        )):
            block = card(row)
            block.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 5, 0 if i == 3 else 5))
            row.columnconfigure(i, weight=1, uniform="status")
            label(block, title, color=MUTED).pack(fill="x", padx=12, pady=(9, 0))
            value = label(block, size=23 if key == "line" else 16, bold=True)
            value.pack(fill="x", padx=12, pady=(1, 8))
            self.status_fields[key] = value

    def build_alarm_lamps(self):
        self.alarm_banner = card(self.root)
        self.alarm_banner.pack(fill="x", padx=22, pady=(0, 10))
        self.alarm_body = tk.Frame(self.alarm_banner, bg=PANEL)
        self.alarm_body.pack(side="left", fill="x", expand=True, padx=(12, 4), pady=5)
        self.alarm_headline = label(self.alarm_body, size=12, bold=True, wraplength=640)
        self.alarm_headline.grid(row=0, column=0, columnspan=3, sticky="w")
        self.alarm_detail_button = ttk.Button(self.alarm_banner, style="Navigation.TButton",
                                              command=self.show_fault_station)
        self.alarm_detail_button.pack(side="right", padx=(4, 12), pady=7)
        self.alarm_lamps = {}
        for column, (key, title, color) in enumerate((
            ("red", "위험", RED), ("amber", "주의", AMBER), ("green", "운전", "#28614A"),
        )):
            field = label(self.alarm_body, size=9)
            field.grid(row=1, column=column, sticky="w", padx=(0, 18))
            self.alarm_lamps[key] = (field, title, color)

    def show_fault_station(self):
        code = self.snapshot.fault_station
        if self.snapshot.quality is not Quality.GOOD or code not in STATIONS:
            return
        self.select_station(code)
        if code in INSPECTION_STATIONS:
            self.show_tester_page()
        else:
            self.show_operation_page()

    def render_alarm_banner(self):
        view = self.snapshot
        lamps = view.alarm_lamps
        has_station = view.quality is Quality.GOOD and view.fault_station in STATIONS
        if view.quality is not Quality.GOOD:
            headline, color = f"경보 확인 불가 · {view.quality.value}", QUALITY_COLORS[view.quality]
        elif has_station:
            headline = f"설비 이상 · 2A-{view.fault_station} · {view.fault_detail or '상세 원인 미수집'}"
            color = RED
        elif self.practice and self.practice.lot_hold:
            headline, color = "LOT 보류 · 운전 시작 제한", AMBER
        elif lamps is None:
            headline, color = "알람 램프 미수집", MUTED
        elif lamps.red:
            headline, color = "위험 램프 점등 · 발생 위치 미수집", RED
        elif lamps.amber:
            headline, color = "주의 램프 점등 · 발생 위치 미수집", AMBER
        else:
            headline, color = "위험·주의 램프 소등", MUTED
        background = ALARM_BACKGROUNDS.get(color, PANEL)
        self.alarm_headline.configure(text=headline, fg=color, bg=background)
        self.alarm_body.configure(bg=background)
        self.alarm_banner.configure(bg=background, highlightbackground=color)
        self.alarm_detail_button.configure(
            text=f"2A-{view.fault_station} 상세 열기" if has_station else "이상 설비 상세",
            state="normal" if has_station else "disabled",
        )

    def build_operation(self):
        row = tk.Frame(self.root, bg=BG)
        row.pack(fill="both", expand=True, padx=22)
        self.operation_row = row
        row.columnconfigure(0, weight=1)
        row.rowconfigure(0, weight=1)
        process = card(row)
        process.grid(row=0, column=0, sticky="nsew", padx=(0, 11))
        label(process, "2A 공정 지도", size=14, bold=True).pack(fill="x", padx=14, pady=(10, 0))
        label(process, "공정 카드를 선택하면 상태를 자세히 볼 수 있습니다.", color=MUTED).pack(fill="x", padx=14, pady=(0, 6))
        self.map = tk.Canvas(process, bg=MAP_BG, highlightthickness=0, height=300)
        self.map.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.map.bind("<Configure>", lambda _: self.draw_map())

        side = card(row)
        side.grid(row=0, column=1, sticky="nsew")
        label(side, "운전 조작", size=14, bold=True).pack(fill="x", padx=14, pady=(10, 4))
        control_row = tk.Frame(side, bg=PANEL)
        control_row.pack(fill="x", padx=12, pady=(0, 8))
        for action in CONTROL_ACTIONS:
            if action == "STOP":
                continue
            button = ttk.Button(control_row, text=action, width=7, style="Locked.TButton", state="disabled",
                                command=lambda selected=action: self.on_control(selected))
            button.pack(side="left", padx=2)
            self.control_buttons[action] = button
        label(side, "비상정지 관측 · 미수집", color=MUTED).pack(fill="x", padx=14, pady=(3, 8))
        tk.Frame(side, bg=BORDER, height=1).pack(fill="x", padx=14, pady=(0, 8))
        label(side, "선택 공정", size=12, bold=True).pack(fill="x", padx=14)
        self.station_input = ttk.Combobox(side, values=tuple(f"2A-{code}" for code in STATIONS), state="readonly",
                                          width=19, style="Hmi.TCombobox")
        self.station_input.pack(fill="x", padx=14, pady=(3, 6))
        self.station_input.bind("<<ComboboxSelected>>", self.on_station)
        self.station_state = label(side, size=13, bold=True)
        self.station_state.pack(fill="x", padx=14)
        self.station_detail = label(side, size=9, color=MUTED, wraplength=230)
        self.station_detail.pack(fill="x", padx=14, pady=(4, 9))
        self.tester_button = ttk.Button(side, text="검사기 상세 열기", style="Navigation.TButton",
                                       command=self.show_tester_page)
        self.tester_button.pack(fill="x", padx=14, pady=(0, 10))

    def build_metrics(self):
        metrics = card(self.root)
        metrics.pack(side="bottom", fill="x", padx=22, pady=(12, 16))
        self.metric_fields = []
        for i, (title, unit) in enumerate(METRICS):
            block = tk.Frame(metrics, bg=PANEL)
            block.grid(row=0, column=i, sticky="nsew", padx=12, pady=(8, 6))
            metrics.columnconfigure(i, weight=1, uniform="metrics")
            label(block, f"{title} · {unit}", color=MUTED).pack(fill="x")
            value = label(block, size=22, bold=True)
            value.pack(fill="x")
            self.metric_fields.append(value)
        self.handoff_label = label(metrics, color=MUTED, size=9)
        self.handoff_label.grid(row=1, column=0, columnspan=5, sticky="ew", padx=12, pady=(1, 9))

    def build_tester_page(self):
        self.tester_page = card(self.root)
        nav = tk.Frame(self.tester_page, bg=PANEL)
        nav.pack(fill="x", padx=16, pady=8)
        ttk.Button(nav, text="← 메인 운전", style="Navigation.TButton",
                   command=self.show_operation_page).pack(side="left", padx=(0, 10))
        self.tester_tabs = {}
        for code in INSPECTION_STATIONS:
            tab = ttk.Button(nav, text=code, width=9, style="Navigation.TButton",
                             command=lambda selected=code: self.select_station(selected))
            tab.pack(side="left", padx=2)
            self.tester_tabs[code] = tab
        self.tester_title = label(self.tester_page, size=21, bold=True)
        self.tester_title.pack(fill="x", padx=16, pady=(3, 4))
        observation = card(self.tester_page)
        observation.pack(fill="x", padx=16, pady=(0, 4))
        fields = []
        for column, title in enumerate(("설비 상태", "데이터 품질")):
            observation.columnconfigure(column, weight=1, uniform="observation")
            label(observation, title, size=9, color=MUTED).grid(row=0, column=column, sticky="w", padx=10, pady=(5, 0))
            value = label(observation, size=13, bold=True)
            value.grid(row=1, column=column, sticky="w", padx=10, pady=(0, 5))
            fields.append(value)
        self.tester_state, self.tester_quality = fields
        self.tester_note = label(observation, size=9, color=MUTED)
        self.tester_note.grid(row=2, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 5))
        readings = tk.Frame(self.tester_page, bg=PANEL)
        readings.pack(fill="x", padx=16, pady=6)
        for column, (title, value) in enumerate((
            ("Cell ID", "미수집"), ("OCV · V", "미수집"),
            ("IR · mΩ", "미수집"), ("판정", "미수집"),
        )):
            readings.columnconfigure(column, weight=1, uniform="readings")
            tile = card(readings)
            tile.grid(row=0, column=column, sticky="nsew", padx=4)
            label(tile, title, color=MUTED).pack(fill="x", padx=10, pady=(8, 0))
            label(tile, value, size=16, bold=True).pack(fill="x", padx=10, pady=(0, 8))

    def build_footer(self):
        footer = tk.Frame(self.root, bg=BG)
        footer.pack(side="bottom", fill="x", padx=22, pady=(0, 12))
        self.footer_status = label(footer, color=MUTED, wraplength=650)
        self.footer_status.pack(side="left", fill="x", expand=True, padx=(0, 12))
        button = ttk.Button(footer, text="■ STOP", width=11, style="Stop.TButton", state="disabled",
                            command=lambda: self.on_control("STOP"))
        button.pack(side="right")
        self.control_buttons["STOP"] = button

    def show_tester_page(self):
        if self.selected in INSPECTION_STATIONS:
            self.page_title.configure(text="검사기 상세")
            self.operation_row.pack_forget()
            self.tester_page.pack(fill="both", expand=True, padx=22)

    def show_operation_page(self):
        self.page_title.configure(text="메인 운전")
        self.tester_page.pack_forget()
        self.operation_row.pack(fill="both", expand=True, padx=22)

    def on_scenario(self, _event):
        index = self.scenario_input.current()
        if index >= 0:
            self.show_scenario(tuple(VIEW_SCENARIOS)[index])

    def on_station(self, _event):
        self.select_station(self.station_input.get().removeprefix("2A-"))

    def show_scenario(self, key):
        self.practice = OperationPractice(key) if key in PRACTICE_SCENARIOS else None
        self.snapshot = self.practice.snapshot() if self.practice else sample(key)
        self.scenario_input.set(VIEW_SCENARIOS[key])
        self.render(select_fault=True)

    def on_control(self, action):
        if self.practice:
            self.practice.command(action)
            self.snapshot = self.practice.snapshot()
            self.render()

    def render(self, select_fault=False):
        view = self.snapshot
        self.status_fields["line"].configure(text=view.display_state(), fg=self.state_color())
        self.status_fields["quality"].configure(text=view.quality.value, fg=QUALITY_COLORS[view.quality])
        run_text = view.run_id or "미수집"
        if view.run_id and view.quality is not Quality.GOOD:
            run_text += " · 마지막"
        self.status_fields["run"].configure(text=run_text)
        observed = view.observed_at.astimezone(KST).strftime("%H:%M:%S") if view.observed_at else "미수집"
        self.status_fields["observed"].configure(text=observed)
        unavailable = "미수집" if view.quality is Quality.GOOD else view.quality.value
        self.render_alarm_banner()
        for key, (field, title, color) in self.alarm_lamps.items():
            active = getattr(view.alarm_lamps, key, None)
            state = unavailable if active is None else "점등" if active else "소등"
            field.configure(text=f"{'●' if active else '○'} {title} · {state}",
                            fg=color if active else MUTED, bg=self.alarm_body.cget("bg"))
        for i, field in enumerate(self.metric_fields):
            value = view.display_count(i)
            field.configure(text=value if value != "—" else f"— {unavailable}", fg=TEXT if value != "—" else MUTED)
        self.handoff_label.configure(text=f"인계 · {view.handoff or unavailable}    /    이력 DB·API · 미연동")
        for button in self.control_buttons.values():
            button.configure(state="normal" if self.practice else "disabled")
        status = CONTROL_REASON
        if self.practice:
            hold = "LOT 보류" if self.practice.lot_hold else "LOT 보류 없음"
            status = f"로컬 조작 연습 · {hold}"
            result = self.practice.result
            if result:
                outcome = "확인" if result.applied else "거절"
                status += f"\n{result.action} 요청 · {outcome}\n{result.reason}"
        self.footer_status.configure(text=status.replace("\n", " · "))
        self.select_station((view.fault_station if select_fault else None) or self.selected)

    def state_color(self, station=None):
        if self.snapshot.quality is not Quality.GOOD:
            return QUALITY_COLORS[self.snapshot.quality]
        return STATE_COLORS.get(self.snapshot.state_at(station), MUTED)

    def select_station(self, code):
        if code not in STATIONS:
            return
        self.selected = code
        self.station_input.set(f"2A-{code}")
        view = self.snapshot
        self.station_state.configure(text=view.display_state(code), fg=self.state_color(code))
        detail = [f"{STATIONS[code]} · {view.quality.value}"]
        if view.last_state(code):
            detail.append(f"마지막 관측: {view.last_state(code)}")
        if view.fault_station == code and view.fault_detail:
            detail.append(view.fault_detail)
        self.station_detail.configure(text="\n".join(detail))
        is_tester = code in INSPECTION_STATIONS
        self.tester_button.configure(
            text=f"{code} 상세 열기" if is_tester else "검사기 상세",
            state="normal" if is_tester else "disabled",
        )
        for station, tab in self.tester_tabs.items():
            tab_text = f"{station} · 이상" if view.quality is Quality.GOOD and view.fault_station == station else station
            tab.configure(text=tab_text)
            tab.state(["selected" if code == station else "!selected"])
        self.tester_title.configure(text=f"2A-{code} · {STATIONS[code]}")
        self.tester_state.configure(text=view.display_state(code), fg=self.state_color(code))
        self.tester_quality.configure(text=view.quality.value, fg=QUALITY_COLORS[view.quality])
        if len(detail) > 1:
            self.tester_note.configure(text=detail[-1])
            self.tester_note.grid()
        else:
            self.tester_note.grid_remove()
        self.draw_map()

    def on_map_station(self, code):
        self.select_station(code)
        self.show_tester_page()

    def draw_map(self):
        canvas = self.map
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 10 or height < 10:
            return
        canvas.delete("all")
        scale = min(width / 1070, height / 323)
        left, top = (width - 1070 * scale) / 2, (height - 323 * scale) / 2

        def scaled(coords):
            return [value * scale + (left if i % 2 == 0 else top) for i, value in enumerate(coords)]

        def arrow(*coords, branch=False):
            canvas.create_line(*scaled(coords), fill="#657179" if branch else "#516168",
                               width=max(1, 2 * scale), arrow="last", dash=(4, 3) if branch else ())

        for edge in EDGES:
            arrow(*edge)
        for code in TESTERS:
            y = NODES[code][1]
            arrow(342, 128, 358, 128, 358, y, 372, y)
            arrow(468, y, 483, y, 483, 128, 496, 128)
        for code in LANES:
            y = NODES[code][1]
            arrow(712, 128, 724, 128, 724, y, 737, y)
            arrow(833, y, 843, y, 843, 128, 852, 128)
        arrow(294, 153, 294, 232, branch=True)
        arrow(664, 153, 664, 232, branch=True)
        arrow(616, 257, 544, 257, 544, 153, branch=True)
        arrow(664, 282, 664, 297, 421, 297, 421, 282, branch=True)
        for x, y, text in ((249, 218, "외관 NG"), (707, 220, "재검 대상"), (528, 311, "최종 NG")):
            canvas.create_text(*scaled((x, y)), text=text, fill=MUTED,
                               font=("Malgun Gothic", max(7, round(10 * scale))))

        for code, (x, y) in NODES.items():
            tag = f"station-{code}"
            accent = self.state_color(code) if self.snapshot.quality is Quality.GOOD else MUTED
            chosen = code == self.selected
            border = accent if accent in ALARM_BACKGROUNDS else TEXT if chosen else BORDER
            fill = ALARM_BACKGROUNDS.get(accent, "#D9E0E3" if chosen else PANEL)
            canvas.create_rectangle(*scaled((x - 48, y - 24, x + 48, y + 24)), fill=fill, outline=border,
                                    width=max(1, (2 if chosen else 1) * scale), tags=(tag,))
            canvas.create_oval(*scaled((x - 38, y - 13, x - 32, y - 7)), fill=accent, outline=accent, tags=(tag,))
            canvas.create_text(*scaled((x + 3, y - 11)), text=f"2A-{code}", fill=TEXT,
                               font=("Segoe UI", max(8, round(13 * scale)), "bold"), tags=(tag,))
            canvas.create_text(*scaled((x, y + 9)), text=self.snapshot.display_state(code), fill=accent,
                               font=("Malgun Gothic", max(7, round(10 * scale))), tags=(tag,))
            canvas.tag_bind(tag, "<Button-1>", lambda _, station=code: self.on_map_station(station))


def main():
    root = tk.Tk()
    OperationView(root)
    root.mainloop()


if __name__ == "__main__":
    main()
