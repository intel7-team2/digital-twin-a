-- 계획서 v0.18 확인 기준 5개를 한 run에서 뽑는다. 공용 테이블에 쓰지 않는다 (세션 임시 뷰 + SELECT).
--
--   psql -h localhost -p 5433 -U battery -d battery -X -v run=7 -f docs/final/acceptance.sql
--
-- 이벤트 (event_log, 같은 run):
--   cell.test_end  2A-T1~T4   측정기 배출. payload.result_code 1 A, 2 B, 3 C, 5 재측정, 9 NG, payload.ocv_mv
--   cell.sorted    2A-LA/LB/LC/RJ2   브리지가 분류 PLC에 전달한 레인 (A/B/C/NG)
--   cell.packed    2A-BOX     팔레트 적재. payload.lane, payload.pallet, payload.slot
--   alarm.raised / alarm.cleared / hmi.command   비정상 시험 확인용
-- entity_id는 브리지의 논리 셀 ID (R<run>-<원래 Factory I/O 번호>), 재측정 뒤에도 같다.

\pset footer off
\echo '== run' :run
SELECT run_id, purpose, started_at::timestamp(0) AS started, ended_at::timestamp(0) AS ended,
       round(extract(epoch FROM coalesce(ended_at, now()) - started_at) / 60, 1) AS minutes, note
FROM sim_run WHERE run_id = :run;

-- 셀마다 마지막 측정 결과 (재측정이면 재측정 값)
CREATE OR REPLACE TEMP VIEW t_final AS
SELECT DISTINCT ON (entity_id)
       entity_id AS cell_id, station_code AS tester,
       (payload->>'result_code')::int AS rc,
       CASE (payload->>'result_code')::int WHEN 1 THEN 'A' WHEN 2 THEN 'B' WHEN 3 THEN 'C' WHEN 9 THEN 'NG' WHEN 5 THEN 'RETEST' END AS judged,
       -- 가야 할 레인. 마지막 결과가 재측정(5)인 채로 분류됐으면 재측정 한도 초과 → NG 출구
       CASE (payload->>'result_code')::int WHEN 1 THEN 'A' WHEN 2 THEN 'B' WHEN 3 THEN 'C' WHEN 9 THEN 'NG' WHEN 5 THEN 'NG' END AS expected,
       nullif(payload->>'ocv_mv', '')::int AS ocv_mv,
       coalesce(nullif(payload->>'attempt', '')::int, 1) AS attempt,
       occurred_at
FROM event_log
WHERE run_id = :run AND event_type = 'cell.test_end' AND entity_id IS NOT NULL
ORDER BY entity_id, occurred_at DESC;

CREATE OR REPLACE TEMP VIEW t_sorted AS
SELECT entity_id AS cell_id, occurred_at,
       CASE station_code WHEN '2A-LA' THEN 'A' WHEN '2A-LB' THEN 'B' WHEN '2A-LC' THEN 'C' WHEN '2A-RJ2' THEN 'NG' END AS lane
FROM event_log WHERE run_id = :run AND event_type = 'cell.sorted';

-- 분류 요청마다 그 시점의 마지막 측정 결과. 1차 NG → 재검 합격 셀은 분류 요청이 두 번 나오는데
-- (NG 출구 → 재검 뒤 등급 레인), 각 요청을 최종 결과가 아니라 요청 당시 결과와 비교해야 한다
CREATE OR REPLACE TEMP VIEW t_sorted_judged AS
SELECT s.cell_id, s.lane, s.occurred_at, j.cell_id IS NOT NULL AS has_test, j.judged, j.expected, j.tester
FROM t_sorted s
LEFT JOIN LATERAL (
    SELECT entity_id AS cell_id, station_code AS tester,
           CASE (payload->>'result_code')::int WHEN 1 THEN 'A' WHEN 2 THEN 'B' WHEN 3 THEN 'C' WHEN 9 THEN 'NG' WHEN 5 THEN 'RETEST' END AS judged,
           CASE (payload->>'result_code')::int WHEN 1 THEN 'A' WHEN 2 THEN 'B' WHEN 3 THEN 'C' WHEN 9 THEN 'NG' WHEN 5 THEN 'NG' END AS expected
    FROM event_log
    WHERE run_id = :run AND event_type = 'cell.test_end' AND entity_id = s.cell_id AND occurred_at <= s.occurred_at
    ORDER BY occurred_at DESC LIMIT 1
) j ON true;

CREATE OR REPLACE TEMP VIEW t_packed AS
SELECT entity_id AS cell_id, payload->>'lane' AS lane, payload->>'pallet' AS pallet,
       nullif(payload->>'slot', '')::int AS slot, occurred_at
FROM event_log WHERE run_id = :run AND event_type = 'cell.packed';

\echo '== 0. 흐름 (셀 수)'
SELECT (SELECT count(DISTINCT entity_id) FROM event_log WHERE run_id = :run AND event_type = 'cell.test_end') AS tested,
       (SELECT count(*) FROM t_final WHERE rc IN (1, 2, 3)) AS passed,
       (SELECT count(*) FROM t_final WHERE rc = 9) AS ng,
       (SELECT count(*) FROM t_final WHERE rc = 5) AS retest_open,
       (SELECT count(*) FROM t_final WHERE attempt > 1) AS reworked,
       (SELECT count(*) FROM event_log WHERE run_id = :run AND event_type = 'cell.test_end' AND entity_id IS NULL) AS no_id_events,
       (SELECT count(*) FROM t_sorted) AS sorted,
       (SELECT count(*) FROM t_packed) AS packed,
       (SELECT count(DISTINCT pallet) FROM t_packed) AS pallets;

\echo '== 1. 편차 감소: 같은 셀을 측정 순서대로 4개씩 vs 실제 팔레트 4개씩 (목표 50% 이상 감소)'
WITH full_pallets AS (
    SELECT pallet FROM t_packed GROUP BY pallet HAVING count(*) = 4
), cells AS (   -- 다 찬 팔레트의 셀만. 두 방식이 같은 셀을 쓴다
    SELECT p.pallet, f.cell_id, f.ocv_mv, f.occurred_at
    FROM t_packed p JOIN full_pallets USING (pallet) JOIN t_final f USING (cell_id)
    WHERE f.ocv_mv IS NOT NULL
), by_pallet AS (
    SELECT pallet, max(ocv_mv) - min(ocv_mv) AS spread FROM cells GROUP BY pallet HAVING count(ocv_mv) = 4
), by_order AS (
    SELECT g, max(ocv_mv) - min(ocv_mv) AS spread
    FROM (SELECT ocv_mv, (row_number() OVER (ORDER BY occurred_at) - 1) / 4 AS g FROM cells) s
    GROUP BY g HAVING count(*) = 4
)
SELECT (SELECT count(*) FROM by_pallet) AS sets,
       (SELECT round(avg(spread), 1) FROM by_order) AS in_order_avg_mv,
       (SELECT round(avg(spread), 1) FROM by_pallet) AS by_grade_avg_mv,
       round(100 * (1 - (SELECT avg(spread) FROM by_pallet) / nullif((SELECT avg(spread) FROM by_order), 0)), 1) AS reduction_pct,
       CASE WHEN (SELECT count(*) FROM by_pallet) = 0 THEN 'NO DATA (cell.packed 없음)'
            WHEN 100 * (1 - (SELECT avg(spread) FROM by_pallet) / nullif((SELECT avg(spread) FROM by_order), 0)) >= 50 THEN 'PASS'
            ELSE 'FAIL' END AS verdict;

\echo '== 2. 분류 요청: 요청 당시 판정 등급과 요청 레인 일치 (목표 100셀 중 오류 0). 재측정 한도 초과 셀은 NG 레인이 정답'
SELECT count(*) AS sorted,
       count(*) FILTER (WHERE expected = lane) AS match,
       count(*) FILTER (WHERE NOT has_test) AS no_test_record,
       count(*) FILTER (WHERE expected IS DISTINCT FROM lane AND has_test) AS wrong_lane,
       CASE WHEN count(*) = 0 THEN 'NO DATA (cell.sorted 없음)'
            WHEN count(*) FILTER (WHERE expected IS DISTINCT FROM lane) > 0 THEN 'FAIL'
            WHEN count(*) < 100 THEN 'SHORT (' || count(*) || '셀, 오류 0)'
            ELSE 'PASS' END AS verdict
FROM t_sorted_judged;
-- 틀린 요청
SELECT cell_id, judged, lane, tester, occurred_at::time(0)
FROM t_sorted_judged
WHERE expected IS DISTINCT FROM lane ORDER BY occurred_at LIMIT 20;

\echo '== 2b. 분류 뒤에 측정 기록이 붙은 셀 (목표 0). 이미 레인으로 간 셀에 재검 결과가 오면 ID가 다른 셀 것일 수 있다'
SELECT t.entity_id AS cell_id, t.station_code AS tester, t.payload->>'result_code' AS rc,
       s.lane AS sorted_lane, s.occurred_at::time(0) AS sorted_at, t.occurred_at::time(0) AS tested_at
FROM event_log t
JOIN LATERAL (SELECT lane, occurred_at FROM t_sorted WHERE cell_id = t.entity_id AND occurred_at < t.occurred_at
              ORDER BY occurred_at DESC LIMIT 1) s ON s.lane IN ('A', 'B', 'C')
WHERE t.run_id = :run AND t.event_type = 'cell.test_end'
ORDER BY t.occurred_at LIMIT 20;

\echo '== 2a. 분류 요청·적재 레인 대조: 같은 셀의 적재 직전 분류 요청과 다른 기록'
SELECT p.cell_id, s.lane AS requested_lane, p.lane AS packed_lane, p.pallet, p.slot,
       s.occurred_at::time(0) AS requested_at, p.occurred_at::time(0) AS packed_at
FROM t_packed p
LEFT JOIN LATERAL (
    SELECT t.lane, t.occurred_at FROM t_sorted t
    WHERE t.cell_id = p.cell_id AND t.occurred_at <= p.occurred_at
    ORDER BY t.occurred_at DESC LIMIT 1
) s ON true
WHERE p.lane IS NOT NULL AND s.lane IS DISTINCT FROM p.lane
ORDER BY p.occurred_at;

\echo '== 2a. 분류 요청·적재 레인 대조: 같은 셀의 적재 직전 분류 요청과 다른 기록'
SELECT p.cell_id, s.lane AS requested_lane, p.lane AS packed_lane, p.pallet, p.slot,
       s.occurred_at::time(0) AS requested_at, p.occurred_at::time(0) AS packed_at
FROM t_packed p
LEFT JOIN LATERAL (
    SELECT t.lane, t.occurred_at FROM t_sorted t
    WHERE t.cell_id = p.cell_id AND t.occurred_at <= p.occurred_at
    ORDER BY t.occurred_at DESC LIMIT 1
) s ON true
WHERE p.lane IS NOT NULL AND s.lane IS DISTINCT FROM p.lane
ORDER BY p.occurred_at;

\echo '== 3. NG 차단: NG·재측정 미완료 셀이 팔레트에 놓인 수 (목표 0). LOT 보류는 2A 가상 라인에 LOT 없음'
SELECT count(*) AS packed,
       count(*) FILTER (WHERE f.rc = 9) AS ng_packed,
       count(*) FILTER (WHERE f.rc = 5) AS retest_packed,
       count(*) FILTER (WHERE f.cell_id IS NULL) AS untested_packed,
       CASE WHEN count(*) = 0 THEN 'NO DATA (cell.packed 없음)'
            WHEN count(*) FILTER (WHERE f.rc IS DISTINCT FROM 1 AND f.rc IS DISTINCT FROM 2 AND f.rc IS DISTINCT FROM 3) = 0 THEN 'PASS'
            ELSE 'FAIL' END AS verdict
FROM t_packed p LEFT JOIN t_final f USING (cell_id);

\echo '== 4. 추적: 팔레트 셀 ID가 DB 측정 기록과 일치 (목표 100%)'
WITH p AS (
    SELECT p.*, f.cell_id IS NOT NULL AS has_test, f.judged,
           count(*) OVER (PARTITION BY p.cell_id) AS times_packed,
           count(*) OVER (PARTITION BY p.pallet) AS pallet_size,
           min(f.judged) OVER (PARTITION BY p.pallet) <> max(f.judged) OVER (PARTITION BY p.pallet) AS mixed
    FROM t_packed p LEFT JOIN t_final f USING (cell_id)
)
SELECT count(*) AS packed_cells,
       count(*) FILTER (WHERE has_test AND times_packed = 1) AS traced,
       round(100.0 * count(*) FILTER (WHERE has_test AND times_packed = 1) / nullif(count(*), 0), 1) AS traced_pct,
       count(*) FILTER (WHERE cell_id IS NULL) AS no_id,
       count(*) FILTER (WHERE times_packed > 1) AS packed_twice,
       count(DISTINCT pallet) FILTER (WHERE mixed) AS mixed_grade_pallets,
       count(DISTINCT pallet) FILTER (WHERE pallet_size <> 4) AS not_4_pallets,   -- 마지막 팔레트 외에 있으면 번호 겹침 의심
       CASE WHEN count(*) = 0 THEN 'NO DATA (cell.packed 없음)'
            WHEN count(*) FILTER (WHERE has_test AND times_packed = 1) = count(*)
             AND count(*) FILTER (WHERE mixed) = 0 THEN 'PASS' ELSE 'FAIL' END AS verdict
FROM p;

\echo '== 5. 비정상: 알람 발생·해제 (시험 기록표의 시각과 맞춰 본다)'
SELECT occurred_at::time(0) AS at, event_type, payload->>'code' AS code, payload->>'priority' AS prio,
       payload->>'station' AS station, left(payload->>'what', 50) AS what
FROM event_log WHERE run_id = :run AND event_type LIKE 'alarm.%' ORDER BY occurred_at;
SELECT occurred_at::time(0) AS at, payload->>'action' AS hmi_action, payload->>'status' AS status, payload->>'source' AS source
FROM event_log WHERE run_id = :run AND event_type = 'hmi.command' ORDER BY occurred_at;

\echo '== 참고: 측정기별 (장비 편향)'
SELECT station_code AS tester, count(*) AS tests,
       round(100.0 * count(*) FILTER (WHERE (payload->>'result_code')::int = 9) / count(*), 1) AS ng_pct,
       round(avg(nullif(payload->>'ocv_mv', '')::int)) AS avg_ocv_mv,
       round(avg(nullif(nullif(payload->>'ir_mohm', '')::int, 0)), 1) AS avg_ir_mohm
FROM event_log WHERE run_id = :run AND event_type = 'cell.test_end' GROUP BY 1 ORDER BY 1;
