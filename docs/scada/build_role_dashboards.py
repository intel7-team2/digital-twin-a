"""Build the read-only role dashboards from the verified presentation panels."""

from copy import deepcopy
import json
from pathlib import Path

from plant_floor_canvas import STEP_FIELDS, STEP_PLUGIN, plant_floor


ROOT = Path(__file__).resolve().parent / "dashboards"
PG = {"type": "grafana-postgresql-datasource", "uid": "battery-db"}
SHARED = {"type": "dashboard", "uid": "-- Dashboard --"}
ROLES = (
    ("main", "01 메인 · 회차 총괄", ("run_id",), "10s"),
    ("line-layout", "전체 공정도", ("run_id", "cell_id", "trace_step"), "10s"),
    ("process", "02 공정 관제", ("run_id", "cell_id", "trace_step"), "10s"),
    ("production-flow", "03 생산·인계", ("run_id",), "10s"),
    ("quality-equipment", "04 품질·설비 분석", ("run_id", "cell_id"), ""),
    ("trace", "05 DB 이력·추적", ("run_id", "cell_id", "kit_id", "lot_code"), ""),
)

RUN = """
WITH selected_run AS (
  SELECT run_id, ended_at FROM sim_run WHERE line = '2A'
    AND (NULLIF(btrim(${run_id:sqlstring}), '') IS NULL OR run_id::text = btrim(${run_id:sqlstring}))
  ORDER BY started_at DESC, run_id DESC LIMIT 1
)
"""

COMPLETE = RUN.rstrip() + """, complete AS (
  SELECT b.box_id, b.packed_at
  FROM selected_run r JOIN cell_box b USING (run_id) JOIN cell c USING (box_id)
  WHERE b.status IN ('full','handed_over','consumed') AND b.packed_at IS NOT NULL
  GROUP BY b.box_id, b.packed_at
  HAVING count(*) = 4 AND count(DISTINCT c.box_slot) = 4
    AND bool_and(c.grade IS NOT DISTINCT FROM b.grade AND c.run_id IS NOT DISTINCT FROM b.run_id)
)
"""

PRODUCTION = COMPLETE.rstrip() + """, production_events AS (
  SELECT c.created_at AS stamp, 1 AS cells, NULL::int AS kits FROM selected_run r JOIN cell c USING (run_id)
  WHERE c.created_at >= $__timeFrom() AND c.created_at < $__timeTo()
  UNION ALL
  SELECT packed_at, NULL::int, 1 FROM complete WHERE packed_at >= $__timeFrom() AND packed_at < $__timeTo()
)
SELECT date_trunc('minute', stamp) AS time, sum(cells) AS "DB 등록 셀", sum(kits) AS "완료 Kit"
FROM production_events GROUP BY 1 ORDER BY 1
"""

DISPATCH = COMPLETE.rstrip() + """, handoff AS (
  SELECT b.box_id, b.packed_at, count(h.request_id) AS requests, min(h.requested_at) AS requested_at,
         min(h.released_at) AS released_at, min(h.confirmed_at) AS confirmed_at
  FROM complete b LEFT JOIN supply_handoff h USING (box_id)
  GROUP BY b.box_id, b.packed_at
)
SELECT box_id AS "Kit ID",
       CASE WHEN confirmed_at IS NOT NULL THEN '수신 확인'
            WHEN released_at IS NOT NULL THEN '출구 통과 · 확인 기록 없음'
            WHEN requested_at IS NOT NULL THEN '요청 접수 · 출구 기록 없음'
            ELSE '요청 기록 없음' END AS "인계 상태",
       packed_at AS "포장", requested_at AS "요청", released_at AS "출구", confirmed_at AS "수신 확인",
       requests AS "요청 기록 수"
FROM handoff ORDER BY confirmed_at NULLS FIRST, released_at NULLS LAST, packed_at DESC, box_id LIMIT 200
"""

FAULTS = RUN.rstrip() + """, observed AS (
  SELECT e.station_code, e.state, e.ended_at,
         GREATEST(e.started_at, $__timeFrom()) AS started_in_range,
         LEAST(COALESCE(e.ended_at, r.ended_at, CURRENT_TIMESTAMP), $__timeTo(), CURRENT_TIMESTAMP) AS ended_in_range
  FROM selected_run r JOIN equipment_state e USING (run_id)
  WHERE e.started_at < $__timeTo() AND COALESCE(e.ended_at, r.ended_at, CURRENT_TIMESTAMP) > $__timeFrom()
)
SELECT s.station_code AS "설비",
       NULLIF(count(o.station_code), 0) AS "상태 관측 구간",
       CASE WHEN count(o.station_code) > 0 THEN count(*) FILTER (WHERE o.state = 'fault') END AS "장애 구간",
       CASE WHEN count(o.station_code) > 0 THEN
         round(COALESCE(sum(extract(epoch FROM o.ended_in_range - o.started_in_range))
               FILTER (WHERE o.state = 'fault'), 0) / 60, 1) END AS "장애 지속시간 (분)",
       CASE WHEN count(o.station_code) > 0 THEN
         count(*) FILTER (WHERE o.state = 'fault' AND o.ended_at IS NULL) END AS "장애 종료 기록 없음"
FROM station s LEFT JOIN observed o ON o.station_code = s.station_code AND o.ended_in_range > o.started_in_range
WHERE s.station_code IN ('2A-T1','2A-T2','2A-T3','2A-T4','2A-RT')
GROUP BY s.station_code, s.sort_order ORDER BY s.sort_order
"""

LOT_SEARCH = RUN + """
SELECT c.lot_code AS "LOT", c.cell_id AS "Cell ID", c.status AS "셀 상태",
       c.grade AS "특성군", c.box_id AS "Kit ID", c.box_slot AS "슬롯", c.created_at AS "등록 시각"
FROM selected_run r JOIN cell c USING (run_id)
WHERE c.lot_code = NULLIF(btrim(${lot_code:sqlstring}), '')
ORDER BY c.created_at DESC, c.cell_id LIMIT 200
"""

RATE_ROWS = """
  UNION ALL
  SELECT 'role_rate', metrics.label, metrics.rate, '%', NULL, NULL, NULL, NULL, NULL, NULL
  FROM (
    SELECT count(*) FILTER (WHERE result_code = 9) AS ng,
           count(*) FILTER (WHERE result_code IN (0,9)) AS decided
    FROM (
      SELECT DISTINCT ON (c.cell_id) ci.result_code
      FROM selected_run r JOIN cell c USING (run_id) JOIN cell_inspection ci USING (cell_id)
      WHERE ci.kind = 'appearance'
      ORDER BY c.cell_id, ci.measured_at DESC, ci.id DESC
    ) latest
  ) appearance
  CROSS JOIN (
    SELECT count(*) FILTER (WHERE c.status <> 'retest' AND latest.result_code IN (1,2,3)) AS recovered,
           count(*) AS retested
    FROM selected_run r JOIN cell c USING (run_id)
    LEFT JOIN v_cell_electrical_latest latest USING (cell_id)
    WHERE EXISTS (SELECT 1 FROM cell_inspection i WHERE i.cell_id = c.cell_id
                  AND i.kind = 'electrical' AND i.attempt > 1)
  ) retest
  CROSS JOIN (
    SELECT max("수량") FILTER (WHERE "항목" = '최종 전기 PASS') AS pass,
           max("수량") FILTER (WHERE "항목" = '최종 전기 NG') AS fail
    FROM core WHERE "영역" = 'production'
  ) electrical
  CROSS JOIN LATERAL (VALUES
    ('외관 NG율', 100.0 * appearance.ng / NULLIF(appearance.decided, 0)),
    ('최종 전기 합격률', 100.0 * electrical.pass / NULLIF(electrical.pass + electrical.fail, 0)),
    ('최종 전기 NG율', 100.0 * electrical.fail / NULLIF(electrical.pass + electrical.fail, 0)),
    ('재검 회복률', 100.0 * retest.recovered / NULLIF(retest.retested, 0))
  ) metrics(label, rate)
"""

ALARM_PRIORITY = """CASE WHEN a.code IN ('ESTOP', 'E_STOP', '1') THEN 0
       WHEN a.severity = 3 THEN 1 WHEN a.severity = 2 THEN 2 ELSE 3 END"""

ALARM_EMPTY_STATUS = """CASE WHEN r.run_id IS NULL THEN '미수집 · 회차 없음'
              WHEN e.received_at IS NULL THEN '미수집 · 이벤트 없음'
              ELSE '열린 경보 기록 없음' END"""

ALARM_BANNER_ROW = """
  SELECT 'alarm', 0, {empty_status},
         NULL, NULL, NULL, NULL, NULL
  FROM (VALUES (1)) AS anchor(n)
  LEFT JOIN selected_run r ON true
  LEFT JOIN latest_event e ON true
  WHERE NOT EXISTS (SELECT 1 FROM visible_alarms)
  UNION ALL
  SELECT 'alarm_banner', 0, '경보 배너',
         CASE WHEN a.id IS NOT NULL THEN
                format('%s · %s · %s (%s) | 미확인 %s/%s건',
                       (ARRAY['비상','상','중','하'])[a.priority + 1],
                       COALESCE(a.station_code, '회차 공통'), a.code,
                       CASE WHEN a.acked_at IS NULL THEN '미확인' ELSE '확인됨' END,
                       a.unacked_count, a.open_count)
              ELSE {empty_status} END,
         a.raised_at, a.acked_at, a.severity, NULL
  FROM (VALUES (1)) AS anchor(n)
  LEFT JOIN selected_run r ON true
  LEFT JOIN latest_event e ON true
  LEFT JOIN LATERAL (
    SELECT id, count(*) OVER () AS open_count,
           count(*) FILTER (WHERE acked_at IS NULL) OVER () AS unacked_count,
           severity, acked_at, station_code, code, raised_at, priority
    FROM (SELECT a.*, {priority} AS priority FROM visible_alarms a) ranked
    ORDER BY priority, (acked_at IS NULL) DESC, raised_at DESC NULLS LAST, id DESC
    LIMIT 1
  ) a ON true
  UNION ALL
""".format(priority=ALARM_PRIORITY, empty_status=ALARM_EMPTY_STATUS)


def grid(panel, x, y, width, height):
    panel["gridPos"] = dict(zip(("x", "y", "w", "h"), (x, y, width, height)))
    return panel


def postgres(panel, sql, output="table"):
    panel["datasource"] = PG
    panel["targets"] = [{
        "refId": "A", "datasource": PG, "editorMode": "code",
        "format": output, "rawQuery": True, "rawSql": sql.strip(),
    }]
    return panel


def use_peer(panel, source_id):
    panel["datasource"] = SHARED
    panel["targets"] = [{"refId": "A", "datasource": SHARED, "panelId": source_id, "withTransforms": False}]


def subset(*filters, fields):
    return [
        {"id": "filterByValue", "options": {"type": "include", "match": "all", "filters": [
            {"fieldName": field, "config": {"id": "equal", "options": {"value": value}}}
            for field, value in filters
        ]}},
        {"id": "filterFieldsByName", "options": {"include": {"names": fields}}},
    ]


def metric(source, pid, title, description):
    panel = deepcopy(source)
    panel.update(id=pid, title=title, description=description)
    panel["transformations"] = subset(("영역", "role_rate"), ("항목", title), fields=["수량"])
    panel["fieldConfig"]["defaults"].update(unit="percent", decimals=1)
    return panel


def adopt_source(panels, source, substitute):
    target = panels[substitute]
    target["datasource"] = deepcopy(source["datasource"])
    target["targets"] = deepcopy(source["targets"])
    for panel in panels.values():
        if panel["id"] != substitute and any(t.get("panelId") == source["id"] for t in panel.get("targets", [])):
            use_peer(panel, substitute)


def layout(base, placements):
    return {pid: grid(deepcopy(base[pid]), *rect) for pid, rect in placements.items()}


def table(pid, title, description, sql):
    return postgres({"id": pid, "title": title, "description": description, "type": "table",
                     "fieldConfig": {"defaults": {"noValue": "미수집"}, "overrides": []},
                     "options": {"showHeader": True, "cellHeight": "sm"}}, sql)


def production_trend(template):
    trend = deepcopy(template)
    trend.update(
        id=63, title="분당 생산 추이",
        description="선택 기간과 회차의 셀 등록·Kit 포장 완료를 분 단위로 집계합니다.",
    )
    trend.pop("transformations", None)
    trend["fieldConfig"] = {
        "defaults": {"min": 0, "decimals": 0, "unit": "short",
                     "custom": {"drawStyle": "bars", "spanNulls": False, "fillOpacity": 75}},
        "overrides": [
            {"matcher": {"id": "byName", "options": "DB 등록 셀"},
             "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": "#167B60"}}]},
            {"matcher": {"id": "byName", "options": "완료 Kit"}, "properties": [
                {"id": "color", "value": {"mode": "fixed", "fixedColor": "#4A6882"}},
                {"id": "custom.drawStyle", "value": "line"}, {"id": "custom.lineWidth", "value": 2},
                {"id": "custom.fillOpacity", "value": 0},
            ]},
        ],
    }
    trend["options"]["legend"] = {"showLegend": True, "displayMode": "list", "placement": "bottom"}
    return postgres(trend, PRODUCTION, "time_series")


def process_map_colors(panel):
    colors = {
        "#0B1421": "#F1F4F5", "#EFF5FF": "#233844", "#A6B7CE": "#4C6371",
        "#66D8EE": "#126A59", "#F7C875": "#875700", "#FF8C97": "#A12833",
        "#86505A": "#B16B73", "#492C37": "#F6E3E5", "#321F2B": "#F6E3E5",
        "#806643": "#A18860", "#3D362A": "#EEE5D3", "#3A2E22": "#EEE5D3",
        "#21384D": "#C4D1D8", "#14293D": "#D5DFE5", "#17334A": "#D2E0E6",
        "#20354A": "#C3D1D7", "#223C51": "#D3E0E4", "#20384F": "#CAD8DE", "#15283A": "#E0E7EA",
        "#47647C": "#7E929E", "#496981": "#8095A1", "#507C9D": "#7F96A4",
        "#57748D": "#8095A1", "#547891": "#8095A1", "#50728E": "#8095A1",
    }
    # Canvas stores fixed colors at different levels for the scene, shapes and labels.
    def recolor(value):
        if isinstance(value, dict):
            return {key: recolor(child) for key, child in value.items()}
        if isinstance(value, list):
            return [recolor(child) for child in value]
        return colors.get(value, value)

    panel["options"]["root"] = recolor(panel["options"]["root"])


def stepper_panel(source_id, x, y, width, height):
    panel = grid({"id": 72, "type": STEP_PLUGIN, "transparent": True}, x, y, width, height)
    use_peer(panel, source_id)
    panel["transformations"] = subset(("영역", "cursor"), fields=STEP_FIELDS)
    return panel


def floor_panel(process):
    panel = plant_floor()
    sql = process[3]["targets"][0]["rawSql"]
    columns = []
    for group in "ABC":
        lane = f"state = '2A-L{group}'"
        box_group = f"state = '2A-BOX' AND label = '{group}'"
        original = f"(({box_group}) OR {lane})"
        assert sql.count(original) == 1, "Check the process cursor group columns"
        sql = sql.replace(original, f"({lane} OR ({box_group} AND "
                          "(kit_count IS NULL OR kit_count NOT BETWEEN 1 AND 4)))")
        for slot in range(1, 5):
            field = f"이력 {group} slot {slot}"
            columns.append(f"       CASE WHEN area = 'cursor' AND {box_group} AND kit_count = {slot} "
                           f"THEN '●' ELSE ' ' END AS \"{field}\",")
    start = "\n       CASE WHEN area = 'cursor' AND state = '2A-BOX' AND kit_count = 1"
    index = sql.index(start)
    sql = sql[:index] + "\n" + "\n".join(columns) + sql[index:]
    fields = list(dict.fromkeys(
        layer["config"]["text"]["field"] for layer in panel["options"]["root"]["elements"]
        if "field" in layer["config"]["text"]
    ))
    panel["transformations"] = subset(("영역", "cursor"), fields=fields)
    return postgres(panel, sql)


def trace_link(panel, field, variable):
    url = ("/d/cellect-2a-trace?${run_id:queryparam}&from=${__from}&to=${__to}"
           f"&var-{variable}=" + "${__value.raw}")
    panel["fieldConfig"]["overrides"].append({
        "matcher": {"id": "byName", "options": field},
        "properties": [{"id": "links", "value": [
            {"title": "DB 이력 조회", "url": url, "oneClick": True},
        ]}],
    })


def variables(source, visible):
    result = deepcopy(source)
    result.append({"name": "lot_code", "label": "LOT", "type": "textbox", "query": "",
                   "current": {"text": "", "value": ""}, "options": [], "skipUrlSync": False})
    for variable in result:
        variable["hide"] = 0 if variable["name"] in visible else 2
    return result


def make_roles(base):
    default = base[40]
    rate_scope = "최종 전기 판정이 확정된 고유 셀 기준입니다. 재검 대기는 분모에서 제외합니다."
    enriched = deepcopy(base[3])
    sql = enriched["targets"][0]["rawSql"]
    marker = '\n)\nSELECT area AS "영역"'
    assert sql.count(marker) == 1, "Check the shared query before generating role dashboards"
    enriched["targets"][0]["rawSql"] = sql.replace(marker, RATE_ROWS.rstrip() + marker, 1)

    overview = layout(base, {
        1: (0, 0, 4, 3), 48: (9, 0, 8, 3), 49: (17, 0, 7, 3),
        40: (0, 3, 6, 4), 46: (12, 3, 6, 4), 57: (18, 3, 6, 4),
        52: (0, 7, 8, 4), 53: (8, 7, 6, 4), 47: (14, 7, 5, 4), 45: (19, 7, 5, 4),
        28: (0, 11, 24, 5),
    })
    overview[61] = grid(metric(default, 61, "최종 전기 합격률", rate_scope), 6, 3, 6, 4)
    identity = deepcopy(base[48])
    identity.update(id=60, title="데이터 종류", description="공용 DB의 회차 목적을 표시합니다.")
    identity["transformations"] = subset(("영역", "overview"), ("항목", "선택 실행"), fields=["상세"])
    identity["fieldConfig"]["overrides"] = []
    identity["fieldConfig"]["defaults"]["mappings"] = [{"type": "value", "options": {
        value: {"text": label, "color": "#7E5319"}
        for value, label in (("fake", "시연 데이터"), ("demo", "시연용 회차"),
                             ("test", "시험 회차"), ("fault-test", "장애 시험 회차"))
    }}]
    overview[60] = grid(identity, 4, 0, 5, 3)
    adopt_source(overview, enriched, 40)

    process = layout(base, {
        1: (0, 0, 5, 3), 48: (5, 0, 10, 3), 49: (15, 0, 9, 3),
        20: (0, 3, 24, 9), 3: (0, 12, 14, 7), 28: (14, 12, 10, 7),
        58: (0, 19, 24, 8),
    })
    process[20]["title"] = "2A 공정 평면도 · 기록 기반"
    process_map_colors(process[20])
    process_query = process[3]["targets"][0]
    cursor_columns = "\n       CASE WHEN area = 'cursor' AND state = '2A-BOX' AND kit_count = 1"
    step_columns = (
        f"\n       CASE WHEN area = 'cursor' THEN (SELECT step_no FROM trace_cursor) END AS \"{STEP_FIELDS[0]}\","
        f"\n       CASE WHEN area = 'cursor' THEN (SELECT count(*) FROM trace_steps) END AS \"{STEP_FIELDS[1]}\","
    )
    assert process_query["rawSql"].count(cursor_columns) == 1, "Check the process cursor query"
    process_query["rawSql"] = process_query["rawSql"].replace(cursor_columns, step_columns + cursor_columns, 1)
    for override in process[58]["fieldConfig"]["overrides"]:
        for prop in override["properties"]:
            if prop["id"] == "links":
                for link in prop["value"]:
                    link["url"] = link["url"].replace("cellect-2a-scada-presentation", "cellect-2a-process")

    for role, panels in (("main", overview), ("process", process)):
        sql = panels[1]["targets"][0]["rawSql"]
        before = "  SELECT 'freshness',"
        assert sql.count(before) == 1, "Check the shared overview query before adding its alarm banner"
        alarm_order = "SELECT 'alarm', -a.severity,"
        alarm_value = "a.raised_at, a.acked_at, a.severity,"
        assert sql.count(alarm_order) == sql.count(alarm_value) == 1, "Check the shared alarm table query"
        sql = sql.replace(alarm_order, (
            f"SELECT 'alarm', ({ALARM_PRIORITY}) * 2 + (a.acked_at IS NOT NULL)::int,"
        )).replace(alarm_value, f"a.raised_at, a.acked_at, {ALARM_PRIORITY},")
        panels[1]["targets"][0]["rawSql"] = sql.replace(before, ALARM_BANNER_ROW.lstrip("\n") + before, 1)
        banner = deepcopy(base[48])
        banner.update(id=67, title="현재 경보", description=(
            "선택 회차와 2A 공통의 열린 경보입니다. 우선순위, 미확인 여부, 최근 발생 순으로 대표 경보를 표시합니다. "
            "경보가 확인되어도 해제 기록이 들어올 때까지 열린 상태로 표시됩니다. 수신 상태는 별도 패널에서 확인하세요."
        ))
        alarm_list = panels[28]
        alarm_list["title"] = "열린 경보 · 발생과 확인"
        alarm_list["fieldConfig"]["defaults"]["noValue"] = "—"
        severity_column = next(item for item in alarm_list["fieldConfig"]["overrides"]
                               if item["matcher"]["options"] == "심각도")
        severity_column["matcher"]["options"] = "우선순위"
        colored_text = {"id": "custom.cellOptions", "value": {"type": "color-text"}}
        severity_column["properties"].extend([
            colored_text,
            {"id": "mappings", "value": [{"type": "value", "options": {
                str(i): {"text": label, "color": color} for i, (label, color) in enumerate((
                    ("비상", "#A32939"), ("상", "#A32939"), ("중", "#875700"), ("하", "#536A78"),
                ))
            }}]},
        ])
        status_column = next(item for item in alarm_list["fieldConfig"]["overrides"]
                             if item["matcher"]["options"] == "상태")
        status_column["properties"].extend([
            colored_text,
            {"id": "mappings", "value": [{"type": "value", "options": {
                "미확인": {"text": "미확인", "color": "#875700"},
                "확인됨": {"text": "확인됨", "color": "#536A78"},
            }}]},
        ])
        alarm_list["transformations"][-1]["options"]["renameByName"]["값"] = "우선순위"
        for timestamp in ("발생", "확인"):
            alarm_list["fieldConfig"]["overrides"].append({
                "matcher": {"id": "byName", "options": timestamp},
                "properties": [{"id": "unit", "value": "time:YYYY-MM-DD HH:mm:ss"}],
            })
        retained_filters = "${run_id:queryparam}"
        if role == "process":
            retained_filters += "&${cell_id:queryparam}&${trace_step:queryparam}"
        banner["links"] = [{
            "title": "열린 경보 상세 보기", "targetBlank": False,
            "url": f"/d/cellect-2a-{role}?viewPanel=panel-{alarm_list['id']}&"
                   "from=${__from}&to=${__to}&" + retained_filters,
        }]
        banner["transformations"] = subset(("영역", "alarm_banner"), fields=["상태"])
        banner["options"].update(colorMode="background_solid", justifyMode="left", text={"valueSize": 20})
        banner["fieldConfig"]["overrides"] = []
        banner["fieldConfig"]["defaults"].update(
            color={"mode": "fixed", "fixedColor": "#30363D"},
            mappings=[
                {"type": "regex", "options": {"pattern": pattern, "result": {"color": color, "index": index}}}
                for index, (pattern, color) in enumerate((
                    ("^비상 ·.*$", "#A32939"), ("^상 ·.*$", "#832E38"),
                    ("^중 ·.*$", "#845416"), ("^하 ·.*$", "#66551C"), ("^미수집.*$", "#414951"),
                ))
            ],
        )
        freshness = panels[48]
        freshness["options"].update(colorMode="background_solid", text={"valueSize": 17})
        status_colors = freshness["fieldConfig"]["overrides"][0]["properties"][0]["value"][0]["options"]
        for status, color in (
            ("최근 수신 있음", "#30363D"),
            ("수집 통신 장애 · 열린 알람", "#A32939"),
            ("이벤트 유입 지연 · 연결 미확인", "#845416"),
            ("시계 확인 필요", "#845416"),
            ("회차 종료", "#414951"),
            ("미수집 · 회차 없음", "#414951"),
            ("미수집 · 이벤트 없음", "#414951"),
        ):
            status_colors[status]["color"] = color
        for panel in panels.values():
            panel["gridPos"]["y"] += 3
        panels[67] = grid(banner, 0, 0, 16, 3)
        grid(freshness, 16, 0, 8, 3)
        identity_width = 9 if role == "main" else 5
        grid(panels[49], identity_width, 3, 24 - identity_width, 3)

    # Keep the overview readable on a wall display while retaining the role-specific detail screens.
    overview[24] = deepcopy(base[24])
    use_peer(overview[24], 40)
    overview[24]["fieldConfig"]["overrides"].extend([
        {"matcher": {"id": "byName", "options": field},
         "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": color}}]}
        for field, color in (("셀 수", "#287860"), ("Kit 수", "#66849A"))
    ])
    overview[63] = production_trend(base[7])
    overview[71] = {
        "id": 71, "type": "text", "transparent": True,
        "options": {"mode": "markdown", "content": "## 2A 생산 관제"},
    }
    for pid, title in (
        (40, "등록 셀"), (46, "완료 Kit"), (57, "인계 확인"), (47, "열린 경보"),
        (24, "특성군별 셀·Kit"), (28, "열린 경보 목록"), (52, "OCV 편차 감소율"),
    ):
        overview[pid]["title"] = title
    for pid in (40, 46, 57):
        overview[pid]["fieldConfig"]["defaults"]["color"] = {"mode": "fixed", "fixedColor": "#087456"}
        overview[pid]["options"]["text"] = {"valueSize": 31}
    for pid in (1, 49, 52, 53):
        overview[pid]["options"]["colorMode"] = "none"
    for pid, alert_color in ((45, "#875700"), (47, "#9A2733")):
        defaults = overview[pid]["fieldConfig"]["defaults"]
        defaults["color"]["fixedColor"] = alert_color
        for mapping in defaults["mappings"]:
            result = mapping["options"].get("result") or mapping["options"].get("0")
            if result:
                result["color"] = "#526572"
    gauge = overview[61]
    gauge["type"] = "gauge"
    gauge["fieldConfig"]["defaults"].update(
        min=0, max=100, color={"mode": "fixed", "fixedColor": "#087456"},
    )
    gauge["options"] = {
        "reduceOptions": deepcopy(gauge["options"]["reduceOptions"]),
        "showThresholdLabels": False, "showThresholdMarkers": False, "text": {"valueSize": 38},
    }
    for pid, rect in {
        71: (0, 0, 24, 2),
        40: (0, 2, 6, 3), 46: (6, 2, 6, 3), 57: (12, 2, 6, 3), 47: (18, 2, 6, 3),
        63: (0, 5, 13, 8), 61: (13, 5, 5, 8),
        48: (18, 5, 6, 3), 67: (18, 8, 6, 5),
        24: (0, 13, 8, 7), 28: (8, 13, 16, 7),
        1: (0, 20, 4, 3), 60: (4, 20, 4, 3), 49: (8, 20, 7, 3),
        45: (15, 20, 3, 3), 52: (18, 20, 3, 3), 53: (21, 20, 3, 3),
    }.items():
        grid(overview[pid], *rect)
    overview[67]["options"]["text"]["valueSize"] = 15
    overview[48]["options"]["text"]["valueSize"] = 15
    for override in overview[28]["fieldConfig"]["overrides"]:
        field = override["matcher"]["options"]
        widths = {"스테이션 / 코드": 188, "우선순위": 60, "상태": 72, "발생": 80}
        for prop in override["properties"]:
            if prop["id"] == "custom.width":
                prop["value"] = widths[field]
            if prop["id"] == "unit":
                prop["value"] = "time:HH:mm:ss"

    production = layout(base, {
        40: (0, 0, 4, 4), 46: (4, 0, 5, 4), 55: (9, 0, 5, 4),
        56: (14, 0, 5, 4), 57: (19, 0, 5, 4), 24: (16, 4, 8, 10),
    })
    for panel in production.values():
        if panel["type"] == "stat":
            panel["title"] = "회차 · " + panel["title"]
    trend = production_trend(base[7])
    trend.update(title="선택 기간 · 분당 DB 등록 셀과 완료 Kit",
                 description="셀 등록 기준 시각과 Kit 포장 완료 시각을 분 단위로 집계합니다. 현재 수집 경로에서 셀 등록 기준 시각은 전기검사 종료 시각입니다. 관측이 없는 분은 빈 구간입니다.")
    production[66] = grid({
        "id": 66, "title": "", "type": "text", "transparent": True,
        "options": {"mode": "markdown", "content":
                    "**상단은 회차 누계 · 아래 차트는 선택 기간**\n\n"
                    "차트에 데이터가 없으면 선택 회차와 오른쪽 위 조회 기간을 확인하세요."},
    }, 0, 4, 16, 2)
    production[63] = grid(trend, 0, 6, 16, 8)
    production[64] = grid(table(64, "완료 Kit · 인계 현황",
        "회차 전체의 완료 Kit 기준입니다. 요청 없음과 출구 통과 후 확인 기록 없음을 구분합니다. 최대 200개.",
        DISPATCH), 0, 14, 24, 10)
    trace_link(production[64], "Kit ID", "kit_id")
    adopt_source(production, base[3], 40)

    quality = layout(base, {
        52: (18, 0, 6, 4), 7: (0, 4, 8, 8), 23: (8, 4, 8, 8), 25: (16, 4, 8, 8),
        3: (0, 12, 13, 7), 26: (13, 12, 11, 7), 21: (0, 19, 12, 7),
        27: (12, 19, 12, 7),
    })
    for pid, title, x, explanation in (
        (61, "외관 NG율", 0, "최신 외관 판정이 확정된 고유 셀 중 NG 비율입니다."),
        (62, "최종 전기 NG율", 6, rate_scope),
        (65, "재검 회복률", 12, "재검 기록이 있는 고유 셀 중 현재 최종 전기 합격을 확인한 비율입니다."),
    ):
        quality[pid] = grid(metric(default, pid, title, explanation), x, 0, 6, 4)
    quality[3]["targets"] = deepcopy(enriched["targets"])
    quality[66] = grid(table(66, "선택 기간 · 설비 장애 지속시간",
        "선택 기간에 관측된 상태만 집계합니다. 0은 관측된 구간에 fault 기록이 없는 경우입니다. MTTR은 미연동입니다.",
        FAULTS), 0, 26, 24, 7)

    trace = layout(base, {
        12: (0, 0, 24, 10), 9: (0, 16, 24, 9), 22: (0, 25, 24, 9),
        29: (0, 34, 12, 10), 30: (12, 34, 12, 10), 11: (0, 44, 24, 7),
    })
    trace[67] = grid(table(67, "LOT 검색 · 구성 셀",
        "LOT 코드를 입력하면 선택 회차에 속한 Cell ID와 Kit ID를 보여줍니다. 최대 200개.",
        LOT_SEARCH), 0, 10, 24, 6)
    trace_link(trace[67], "Cell ID", "cell_id")
    trace_link(trace[67], "Kit ID", "kit_id")
    adopt_source(trace, base[1], 29)
    adopt_source(trace, base[7], 22)

    floor = grid(floor_panel(process), 0, 2, 24, 23)
    process[49]["gridPos"]["w"] -= 1
    process_stepper = stepper_panel(3, 23, 3, 1, 3)
    process[process_stepper["id"]] = process_stepper
    floor_stepper = stepper_panel(floor["id"], 17, 0, 7, 2)
    return overview, {floor["id"]: floor, floor_stepper["id"]: floor_stepper}, process, production, quality, trace


def main():
    source = json.loads((ROOT / "cellect-2a-scada-presentation.json").read_text(encoding="utf-8-sig"))
    base = {panel["id"]: panel for panel in source["panels"]}
    for (role, title, shown, refresh), panels in zip(ROLES, make_roles(base)):
        dashboard = {key: deepcopy(value) for key, value in source.items()
                     if key not in {"id", "title", "uid", "description", "tags", "templating", "panels", "links"}}
        uid = f"cellect-2a-{role}"
        dashboard.update(id=None, uid=uid, title=f"Cellect 2A · {title}",
                         description=f"{title} · 팀 공용 PostgreSQL 읽기 전용",
                         tags=["cellect", "2a", "scada", "업무별 관제"], refresh=refresh,
                         templating={"list": variables(source["templating"]["list"], shown)},
                         panels=sorted(panels.values(), key=lambda p: (p["gridPos"]["y"], p["gridPos"]["x"])))
        dashboard["links"] = [
            {"type": "link", "title": name, "url": f"/d/cellect-2a-{target}", "keepTime": True,
             "includeVars": True, "targetBlank": False}
            for target, name, _, _ in ROLES if target != role
        ]
        if role != "main":
            for panel in panels.values():
                if panel["type"] == "stat" and panel["id"] not in {45, 47, 48, 67}:
                    panel["options"]["colorMode"] = "none"
        (ROOT / f"{uid}.json").write_text(
            json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n",
        )


if __name__ == "__main__":
    main()
