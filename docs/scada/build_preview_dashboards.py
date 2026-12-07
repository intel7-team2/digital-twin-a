"""Provision a local Grafana instance with the offline 2A dashboards."""

import argparse
import csv
import io
import json
from pathlib import Path
from shutil import copytree
from time import time

from plant_floor_canvas import STEP_FIELDS, STEP_PLUGIN

scada_dir = Path(__file__).resolve().parent
run = scada_dir / ".local" / "preview"
source = scada_dir / "dashboards"
datasource = {"type": "grafana-testdata-datasource", "uid": "local-preview"}
roles = {
    "main": "01 메인 관제",
    "line-layout": "전체 공정도",
    "process": "02 공정 관제",
    "production-flow": "03 생산·인계",
    "quality-equipment": "04 품질·설비",
    "trace": "05 DB 이력·추적",
}
now = int(time() * 1000)
run_column = "회차 필터"
demo_runs = {
    "QA-001": {"name": "T3 검사 지연", "cells": 36, "pass": 30, "ng": 4, "retest": 2, "kits": 7,
               "requested": 1, "out": 6, "received": 5, "alarms": 2, "recovered": 60, "station": "2A-T3",
               "attempt": "시간 초과 · 재검 대상", "voltage": 3.674, "ir": 38, "minutes": 0},
    "QA-002": {"name": "정상 생산", "cells": 48, "pass": 46, "ng": 2, "retest": 0, "kits": 11,
               "requested": 0, "out": 11, "received": 11, "alarms": 0, "recovered": 80, "station": "2A-T2",
               "attempt": "계측값 경계 · 재검으로 판정 확인", "voltage": 3.701, "ir": 34, "minutes": 7},
    "QA-003": {"name": "수집 통신 장애", "cells": 24, "pass": 19, "ng": 3, "retest": 2, "kits": 4,
               "requested": 1, "out": 3, "received": 2, "alarms": 1, "recovered": 50, "station": "2A-T4",
               "attempt": "IR 경계 · 재검 대상", "voltage": 3.658, "ir": 41, "minutes": 15},
}


def csv_data(headers, rows):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return output.getvalue()


fixtures = {
    1: csv_data(
        ["영역", "항목", "상태", "시각", "종료·확인 시각", "값", "상세"],
        [
            ("freshness", "회차 QA-001", "이벤트 유입 지연 · 연결 미확인", now-43000, "", 43, ""),
            ("overview", "선택 실행", "", "", "", "", "demo"),
            ("alarm_banner", "경보 배너", "상 · 2A-T3 · TEST_TIMEOUT (미확인) | 미확인 1/2건", now-205000, "", 3, ""),
            ("alarm", "2A-T3 · TEST_TIMEOUT", "미확인", now-205000, "", 1, "검사 시간 초과"),
            ("alarm", "2A-RT · RETEST_WAIT", "확인됨", now-120000, now-60000, 2, "재검사 대기"),
            ("events", "2A-T3", "alarm.raised", now-205000, now-203000, 2, "QA-C033 / E-1033"),
            ("state_history", "2A-T3", "fault", now-45000, "", 45, "S-010"),
            ("lot", "LOT-QA-07", "보류", now-30000, "", 4, "검사 이상 확인 필요"),
        ],
    ),
}
cursor_fields = [
    "2A-IN", "2A-VIS1", "2A-VIS2", "2A-T1", "2A-T2", "2A-T3", "2A-T4", "2A-RT", "2A-IDC",
    "2A-BOX", "2A-OUT", "그룹 A", "그룹 B", "그룹 C", "2A-SORT", "2A-RJ1", "2A-RJ2",
    "slot 1", "slot 2", "slot 3", "slot 4",
]
BLANK_CANVAS_MARKER = "\u200b"
packing_markers = [f"이력 {group} slot {slot}" for group in "ABC" for slot in range(1, 5)]
demo_cell = "QA-C033"
demo_kit = "KIT-QA-007"
trace_journey = [
    ("셀 투입", "2A-IN", "2A-IN", "투입 감지 · 셀 등록", 240),
    ("ID 판독", "2A-VIS1", "2A-VIS1", f"판독 완료 · {demo_cell}", 230),
    ("외관검사", "2A-VIS2", "2A-VIS2", "PASS · 외관 이상 없음", 220),
    ("1차 전기검사", "2A-T3", "2A-T3", "시간 초과 · 재검 대상", 205),
    ("재검", "2A-RT", "2A-RT", "PASS · 3.674 V / 38 mΩ", 176),
    ("ID 재확인", "2A-IDC", "2A-IDC", f"원래 셀 ID 유지 · {demo_cell}", 165),
    ("특성군 판정", "2A-SORT", "2A-SORT", "특성군 A 확정", 155),
    ("A 레인 진입", "2A-LA", "그룹 A", "A 레인 패킹 대기", 142),
    ("Kit 포장", "2A-BOX", "slot 2", f"{demo_kit} · A 특성군 4셀 · 슬롯 2", 111),
    ("인계 요청", "2A-OUT", "2A-OUT", f"{demo_kit} · 요청 접수", 90),
    ("출구 통과", "2A-OUT", "2A-OUT", f"{demo_kit} · 출구 센서 통과", 65),
    ("수신 확인", "2A-OUT", "2A-OUT", f"{demo_kit} · 팩 라인 수신 완료", 45),
]
summary_rows = [
    ("kpi", label, value) for label, value in (
        ("DB 등록 셀", 36), ("최종 전기 PASS", 30), ("최종 전기 NG", 4), ("외관 PASS", 36),
        ("외관 NG", 0), ("재검 대기", 2), ("열린 알람", 2), ("완료 Kit", 7),
        ("1차 전기 PASS", 27),
    )
] + [
    ("handoff", "인계 대기 · 요청 접수", 1), ("handoff", "출구 통과 Kit", 6),
    ("handoff", "팩 라인 수신 확인 Kit", 5),
    ("role_rate", "최종 전기 합격률", 88.2), ("role_rate", "외관 NG율", 0),
    ("role_rate", "최종 전기 NG율", 11.8), ("role_rate", "재검 회복률", 60),
    ("paired_spread", "투입 순서 평균 편차", 10, "mV"),
    ("paired_spread", "실제 Kit 평균 편차", 6, "mV"),
    ("paired_spread", "평균 편차 감소율", 40, "%"),
    ("paired_spread", "비교 대상 세트", 7, "Kit"),
    ("retest", "재검 결과 확정", 5, "셀"),
    ("groups_v2", "A", 14, "셀", "", "", "", "", 3, 0.006),
    ("groups_v2", "B", 8, "셀", "", "", "", "", 2, 0.005),
    ("groups_v2", "C", 8, "셀", "", "", "", "", 2, 0.007),
    ("testers_v2", "2A-T1", 9, "", "", "정지", 0, 4.1),
    ("testers_v2", "2A-T2", 9, "", "", "정지", 11.1, 4.3),
    ("testers_v2", "2A-T3", 9, "", "", "설비 이상", 22.2, 4.8),
    ("testers_v2", "2A-T4", 9, "", "", "정지", 11.1, 4.4),
    ("testers_v2", "2A-RT", 5, "", "", "대기", 40, 4.5),
]
summary_columns = [
    "영역", "항목", "수량", "단위", "상세", "상태", "NG율 (%)", "평균 검사 (초)",
    "Kit 수", "평균 Kit 편차 (V)", "기록 시각", *(f"이력 {field}" for field in cursor_fields),
    "Cell 필터", "단계 필터", *packing_markers, *STEP_FIELDS,
]
for step, (label, station, marker, detail, seconds_ago) in enumerate(trace_journey, 1):
    filter_fields = (demo_cell, f"S{step}")
    summary_rows.append((
        "trace", label, step, "", detail, station, "", "", "", "", now - seconds_ago * 1000,
        *("" for _ in cursor_fields), *filter_fields,
    ))
    summary_rows.append((
        "cursor", "현재 이력", "", "", f"{demo_cell} · {step}/{len(trace_journey)} · {label} · {detail}",
        station, "", "", "", "", "",
        *("●" if field == marker else BLANK_CANVAS_MARKER for field in cursor_fields), *filter_fields,
    ))
fixtures[3] = fixtures[40] = csv_data(
    summary_columns, [(*row, *("" for _ in range(len(summary_columns) - len(row)))) for row in summary_rows],
)
inspection = csv_data(
    ["time", "검사 ID", "Cell ID", "검사기", "시도", "OCV (V)", "IR (mΩ)", "시도 결과", "사유 코드", "전기 특성군"],
    [(now - (8-i)*60000, f"INSP-{i+1}", f"QA-C{i+1:03d}", "2A-T1", 1, voltage, resistance, "PASS", "", "A")
     for i, (voltage, resistance) in enumerate([(3.665, 38), (3.673, 39), (3.668, 37), (3.680, 40), (3.674, 38), (3.677, 41), (3.670, 38), (3.675, 39)])],
)
role_fixtures = {
    "production-flow": {
        63: csv_data(["time", "DB 등록 셀", "완료 Kit"],
                     [(now-(8-i)*180000, count, kits) for i, (count, kits) in enumerate(
                         [(3, 0), (5, 1), (4, 1), (6, 1), (4, 1), (5, 1), (4, 1), (5, 1)])]),
        64: csv_data(["Kit ID", "인계 상태", "포장", "요청", "출구", "수신 확인", "요청 기록 수"], [
            ("KIT-QA-005", "요청 접수 · 출구 기록 없음", "09:27:01", "09:27:20", "", "", 1),
            ("KIT-QA-006", "출구 통과 · 확인 기록 없음", "09:25:10", "09:25:20", "09:25:34", "", 1),
            ("KIT-QA-001", "수신 확인", "09:20:05", "09:20:10", "09:20:18", "09:20:20", 1),
            (demo_kit, "수신 확인", "09:27:01", "09:27:22", "09:27:47", "09:28:07", 1),
        ]),
    },
    "quality-equipment": {
        7: inspection,
        23: inspection,
        66: csv_data(["설비", "상태 관측 구간", "장애 구간", "장애 지속시간 (분)", "장애 종료 기록 없음"], [
            ("2A-T1", 3, 0, 0, 0), ("2A-T2", 3, 0, 0, 0), ("2A-T3", 4, 1, 1.5, 1),
        ]),
    },
    "trace": {
        12: csv_data(["발생 시각", "이벤트", "원본 ID", "Cell ID", "Kit ID", "스테이션", "상세"], [
            *(("09:21:00", "포장 완료", f"E-100{i}", f"QA-C{i:03d}", "KIT-QA-001", "2A-BOX", f"A 특성군 · 슬롯 {i}")
              for i in range(1, 5)),
            *(("09:19:20", "전기검사", f"INSP-{i}", f"QA-C{i:03d}", "", "2A-T1", "PASS") for i in range(1, 9)),
        ]),
        67: csv_data(["LOT", "Cell ID", "셀 상태", "특성군", "Kit ID", "슬롯", "등록 시각"], [
            ("LOT-QA-01", f"QA-C{i:03d}", "포장 완료", "A", "KIT-QA-001", i, "09:18:00") for i in range(1, 5)
        ]),
        9: csv_data(["Kit ID", "특성군", "DB 상태", "완료 시각", "구성 셀", "슬롯 1", "슬롯 2", "슬롯 3", "슬롯 4",
                     "구성 확인", "OCV 편차 (V)", "최신 인계 상태"], [
            ("KIT-QA-001", "A", "완료", "09:21:00", 4, "QA-C001", "QA-C002", "QA-C003", "QA-C004",
             "동일 특성군 4셀", 0.006, "수신 확인"),
        ]),
        22: inspection,
        29: fixtures[1],
    },
}

def fixture_for_runs(fixture):
    reader = csv.DictReader(io.StringIO(fixture))
    headers = reader.fieldnames
    original = list(reader)
    result = []
    for run_id, state in demo_runs.items():
        offset = state["minutes"] * 60000
        grade = {"QA-001": "A", "QA-002": "B", "QA-003": "C"}[run_id]
        spread = {"QA-001": 6.0, "QA-002": 5.0, "QA-003": 7.5}[run_id]
        kits_by_interval = {
            "QA-001": (0, 1, 1, 1, 1, 1, 1, 1),
            "QA-002": (0, 1, 1, 2, 1, 2, 2, 2),
            "QA-003": (0, 0, 1, 0, 1, 1, 0, 1),
        }[run_id]
        metrics = {
            "DB 등록 셀": state["cells"], "외관 PASS": state["cells"],
            "최종 전기 PASS": state["pass"], "최종 전기 NG": state["ng"], "재검 대기": state["retest"],
            "열린 알람": state["alarms"], "완료 Kit": state["kits"],
            "인계 대기 · 요청 접수": state["requested"], "출구 통과 Kit": state["out"],
            "팩 라인 수신 확인 Kit": state["received"], "1차 전기 PASS": state["pass"] - 3,
            "최종 전기 합격률": round(100 * state["pass"] / (state["pass"] + state["ng"]), 1),
            "최종 전기 NG율": round(100 * state["ng"] / (state["pass"] + state["ng"]), 1),
            "재검 회복률": state["recovered"],
        }
        for raw in original:
            row = raw.copy()
            section = row.get("영역")
            label = row.get("항목")
            if section == "alarm" and run_id != "QA-001":
                if label != "2A-T3 · TEST_TIMEOUT":
                    continue
                if state["alarms"] == 0:
                    row.update({"항목": "열린 경보 기록 없음", "값": "", "상태": "", "시각": "",
                                "종료·확인 시각": "", "상세": ""})
                else:
                    row.update(항목="회차 공통 · COMM_LOST", 값="1", 상세="수집 통신 단절 · 마지막 기록 기준")
            if section == "freshness":
                row["항목"] = f"회차 {run_id}"
                if run_id == "QA-002":
                    row.update(상태="회차 종료", 값="")
                if run_id == "QA-003":
                    row.update(상태="수집 통신 장애 · 열린 알람", 값="")
            if section == "alarm_banner" and run_id != "QA-001":
                row["상태"] = (
                    "열린 경보 기록 없음" if state["alarms"] == 0
                    else "상 · 회차 공통 · COMM_LOST (미확인) | 미확인 1/1건"
                )
            if section in ("kpi", "handoff", "role_rate") and label in metrics:
                row["수량"] = metrics[label]
            if section == "paired_spread":
                comparisons = {"실제 Kit 평균 편차": spread, "평균 편차 감소율": 100 - spread * 10,
                               "비교 대상 세트": state["kits"]}
                if label in comparisons:
                    row["수량"] = comparisons[label]
            if section == "testers_v2" and label != "2A-RT":
                row["수량"] = state["cells"] // 4
                if run_id == "QA-002":
                    row["상태"] = "회차 종료"
                    row["NG율 (%)"] = 4.2 if label in ("2A-T2", "2A-T4") else 0
                if run_id == "QA-003":
                    row["상태"] = "마지막 관측 · 정지"
                    row["NG율 (%)"] = 16.7 if label in ("2A-T1", "2A-T3", "2A-T4") else 0
            if section == "groups_v2":
                group = "ABC".index(label)
                cell_counts = {"QA-001": (14, 8, 8), "QA-002": (20, 13, 13), "QA-003": (9, 5, 5)}
                kit_counts = {"QA-001": (3, 2, 2), "QA-002": (5, 3, 3), "QA-003": (2, 1, 1)}
                row["수량"], row["Kit 수"] = cell_counts[run_id][group], kit_counts[run_id][group]
            if section in ("trace", "cursor") and row.get("단계 필터") in ("S4", "S5"):
                step = row["단계 필터"]
                title = "1차 전기검사" if step == "S4" else "재검"
                detail = state["attempt"] if step == "S4" else f'PASS · {state["voltage"]:.3f} V / {state["ir"]} mΩ'
                if section == "trace":
                    row["상세"] = detail
                else:
                    row["상세"] = f"{demo_cell} · {step[1:]}/{len(trace_journey)} · {title} · {detail}"
                if step == "S4":
                    row["상태"] = state["station"]
                    if section == "cursor":
                        row["이력 2A-T3"] = BLANK_CANVAS_MARKER
                        row[f'이력 {state["station"]}'] = "●"
            if section in ("trace", "cursor") and row.get("단계 필터") in ("S7", "S8", "S9"):
                row["상세"] = row["상세"].replace("특성군 A", f"특성군 {grade}").replace("A 레인", f"{grade} 레인")
                row["상세"] = row["상세"].replace(f"{demo_kit} · A 특성군", f"{demo_kit} · {grade} 특성군")
                if row["단계 필터"] == "S8":
                    row["상태"] = f"2A-L{grade}"
                    if section == "trace":
                        row["항목"] = f"{grade} 레인 진입"
                    else:
                        row["이력 그룹 A"] = BLANK_CANVAS_MARKER
                        row[f"이력 그룹 {grade}"] = "●"
            if section == "cursor":
                for field in packing_markers:
                    row[field] = "●" if field == f"이력 {grade} slot 2" and row["단계 필터"] == "S9" else BLANK_CANVAS_MARKER
                row[STEP_FIELDS[0]] = int(row["단계 필터"][1:])
                row[STEP_FIELDS[1]] = len(trace_journey)
            if section in ("events", "state_history", "lot") and run_id != "QA-001":
                if run_id == "QA-002" and section == "lot":
                    continue
                if section == "events":
                    row.update(항목="2A-OUT" if run_id == "QA-002" else "2A 수집기",
                               상태="handoff.confirmed" if run_id == "QA-002" else "collector.disconnected")
                if section == "state_history":
                    row.update(상태="정지" if run_id == "QA-002" else "마지막 관측 · 정지")
            if "설비" in row and run_id != "QA-001":
                row["장애 구간"] = row["장애 지속시간 (분)"] = row["장애 종료 기록 없음"] = 0
            if "time" in row and "OCV (V)" in row:
                row["OCV (V)"] = f'{float(row["OCV (V)"]) + state["voltage"] - 3.674:.3f}'
                row["IR (mΩ)"] = int(row["IR (mΩ)"]) + state["ir"] - 38
                row["검사기"] = state["station"]
            if "time" in row and "DB 등록 셀" in row:
                row["DB 등록 셀"] = max(1, round(int(row["DB 등록 셀"]) * state["cells"] / 36))
                interval = 8 - (now - int(row["time"])) // 180000
                row["완료 Kit"] = kits_by_interval[interval]
            for timestamp in ("time", "시각", "종료·확인 시각", "기록 시각"):
                value = row.get(timestamp, "")
                if value.isdigit() and len(value) == 13:
                    row[timestamp] = int(value) - offset
            row[run_column] = run_id
            result.append(row)
    return csv_data([*headers, run_column], [tuple(row[h] for h in [*headers, run_column]) for row in result])


def choices(variable, values, selection=None):
    options = [
        {"text": label, "value": value, "selected": value == selection}
        for label, value in values
    ]
    default = next((option for option in options if option["selected"]), options[0])
    default["selected"] = True
    return {
        "name": variable["name"], "label": variable["label"], "type": "custom", "hide": 0,
        "query": ",".join(f"{label} : {value}" for label, value in values),
        "options": options, "current": default.copy(), "multi": False, "includeAll": False,
    }


def variables(role, definitions):
    all_rows = [("전체", ".*")]
    cells = [(f"QA-C{i:03d}", f"QA-C{i:03d}") for i in range(1, 9)]
    examples = {
        "run_id": [(f"{run_id} · {state['name']}", run_id) for run_id, state in demo_runs.items()],
        "cell_id": [(demo_cell, demo_cell)] if role in ("process", "line-layout") else all_rows + cells,
        "trace_step": [(f"{i} · {'특성군 레인 진입' if i == 8 else step[0]}", str(i))
                       for i, step in enumerate(trace_journey, 1)],
        "kit_id": all_rows + [("KIT-QA-001", "KIT-QA-001")],
        "lot_code": all_rows + [("LOT-QA-01", "LOT-QA-01")],
    }
    return [choices(variable, examples[variable["name"]], "4" if variable["name"] == "trace_step" else None)
            for variable in definitions if variable.get("hide", 0) == 0]


def filter_panel(panel, fields):
    specs = [
        {"fieldName": field, "config": {"id": "regex", "options": {"value": pattern}}}
        for field, pattern in fields.items()
    ]
    panel.setdefault("transformations", []).insert(0, {
        "id": "filterByValue", "options": {"type": "include", "match": "all", "filters": specs},
    })


def preview(role, label):
    dashboard = json.loads((source / f"cellect-2a-{role}.json").read_text(encoding="utf-8-sig"))
    dashboard.update(title=f"Cellect 2A · {label} · 모의 데이터", refresh="", links=[])
    dashboard["templating"]["list"] = variables(role, dashboard["templating"]["list"])
    navigation = []
    cell_views = {"process", "line-layout"}
    for target, name in roles.items():
        if target == role:
            navigation.append(f"**{name}**")
            continue
        query = "theme=light&var-run_id=${run_id:raw}"
        if role in cell_views and target in cell_views:
            query += "&${cell_id:queryparam}&${trace_step:queryparam}"
        navigation.append(f"[{name}](/d/cellect-2a-{target}?{query})")
    for panel in dashboard["panels"]:
        if role != "line-layout":
            panel["gridPos"]["y"] += 2
        pid = panel["id"]
        if (role, pid) in (("process", 20), ("line-layout", 70)) or panel["type"] == STEP_PLUGIN:
            filter_panel(panel, {"Cell 필터": r"^${cell_id:raw}$", "단계 필터": r"^S${trace_step:raw}$"})
        if role == "process" and pid == 58:
            filter_panel(panel, {"Cell 필터": r"^${cell_id:raw}$"})
            panel["fieldConfig"]["overrides"].append({
                "matcher": {"id": "byName", "options": "기록 시각"},
                "properties": [{"id": "unit", "value": "time:HH:mm:ss"}],
            })
        if role == "quality-equipment" and pid in (7, 23):
            filter_panel(panel, {"Cell ID": r"^${cell_id:raw}$"})
        if role == "trace":
            filtered = {
                12: {"Cell ID": r"^${cell_id:raw}$", "Kit ID": r"^${kit_id:raw}$"},
                67: {"LOT": r"^${lot_code:raw}$", "Cell ID": r"^${cell_id:raw}$", "Kit ID": r"^${kit_id:raw}$"},
                9: {"Kit ID": r"^${kit_id:raw}$"},
                22: {"Cell ID": r"^${cell_id:raw}$"},
            }
            if pid in filtered:
                filter_panel(panel, filtered[pid])
        if panel.get("targets"):
            panel.setdefault("transformations", []).insert(0, {
                "id": "organize", "options": {"excludeByName": {run_column: True}},
            })
            filter_panel(panel, {run_column: r"^${run_id:raw}$"})
        fixture = role_fixtures.get(role, {}).get(panel["id"], fixtures.get(panel["id"]))
        if role == "line-layout" and pid == 70:
            fixture = fixtures[3]
        if role == "main" and pid == 63:
            fixture = role_fixtures["production-flow"][63]
        if panel.get("datasource", {}).get("type") != "grafana-postgresql-datasource" and not (
            role == "quality-equipment" and panel["id"] == 23
        ):
            continue
        if fixture is None:
            raise ValueError(f"Missing fixture for {role}/{panel['id']}")
        panel["datasource"] = datasource
        panel["targets"] = [{
            "datasource": datasource, "refId": "A", "scenarioId": "csv_content", "csvContent": fixture_for_runs(fixture),
        }]
        if panel["type"] == "timeseries":
            panel.setdefault("transformations", []).insert(0, {
                "id": "convertFieldType", "options": {"conversions": [{"targetField": "time", "destinationType": "time"}]},
            })
    dashboard["panels"].insert(0, {
        "id": 1000, "type": "text", "transparent": True,
        "gridPos": {"x": 0, "y": 0, "w": 17 if role == "line-layout" else 24, "h": 2},
        "options": {"mode": "markdown", "content":
                    "[대시보드 목록](/dashboards?theme=light)　｜　" + "　｜　".join(navigation) + "　｜　모의 데이터"},
    })
    return dashboard

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=3398)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("--port must be between 1024 and 65535")
    for relative in ("provisioning/dashboards", "provisioning/datasources", "dashboards", "data", "logs", "plugins"):
        (run / relative).mkdir(parents=True, exist_ok=True)
    copytree(scada_dir / "plugins" / STEP_PLUGIN, run / "plugins" / STEP_PLUGIN, dirs_exist_ok=True)
    for role, label in roles.items():
        (run / f"dashboards/{role}.json").write_text(
            json.dumps(preview(role, label), ensure_ascii=False), encoding="utf-8",
        )
    dashboard_path = json.dumps((run / "dashboards").as_posix(), ensure_ascii=False)
    (run / "provisioning/dashboards/default.yaml").write_text(
        "apiVersion: 1\nproviders:\n  - name: preview\n    type: file\n    options:\n"
        f"      path: {dashboard_path}\n",
        encoding="utf-8",
    )
    (run / "provisioning/datasources/default.yaml").write_text(
        "apiVersion: 1\ndatasources:\n  - name: Preview fixtures\n"
        "    type: grafana-testdata-datasource\n    uid: local-preview\n",
        encoding="utf-8",
    )
    paths = "\n".join(f'{name} = "{(run / name).as_posix()}"'
                      for name in ("data", "logs", "plugins", "provisioning"))
    (run / "preview.ini").write_text(
        f"[paths]\n{paths}\n[server]\nhttp_addr = 127.0.0.1\nhttp_port = {args.port}\n"
        "[users]\ndefault_theme = light\n"
        f"[plugins]\nallow_loading_unsigned_plugins = {STEP_PLUGIN}\n"
        "[auth.anonymous]\nenabled = true\norg_role = Viewer\n"
        "[analytics]\nreporting_enabled = false\ncheck_for_updates = false\ncheck_for_plugin_updates = false\n"
        "[news]\nnews_feed_enabled = false\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
