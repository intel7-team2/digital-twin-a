# 인계 2026-12-06 밤: 3라인 포장 통합 + DB 입력 확인

## 목표

12/8 최종 발표. 12/7 안에: DB 입력, ID 라우팅·분류, SCADA·HMI 화면 확인 → 병합 → 시뮬레이션 → 영상 녹화.
PLC 담당은 12/7부터 없음. 실행 절차·확인 결과는 [docs/final/packout3-integration.md](../final/packout3-integration.md)에 정리.

## 상태

- 브랜치 `feat/packout-3line` (원격에 푸시). PR 없음. `main` 병합 안 함.
- 확인한 것 (집 PC, GX Simulator2 3대 + Factory I/O + 브리지, DB run 7 `demo`):
  - 3라인 포장 래더 C를 GX Works2 프로젝트로 저장 (`plc/pil2ya_packout_3line/packout_3line_q03ude.gxw`, 1036스텝). 열고 Start Simulation만 하면 됨.
  - 브리지 → battery API → DB: 보낸 61건 = `event_log` 61건, `cell` 50개, `cell_inspection` 50건, run 종료 기록. psql로 직접 조회해서 확인.
  - ② ID 비전 라우팅: 등록 46, 등급대로 42. 샘플 셀 등급이 DB와 같음.
  - 로봇 3대 ready, 셀이 L1~L3로 들어가 픽업·적재.
- 반쯤: 포장 컨베이어 하나가 멈춤 (어느 것인지 미확인). 끝 화면 [img/2026-12-06-packout3-end.jpg](img/2026-12-06-packout3-end.jpg): 팔레트가 레인에 쌓인 채.
- 안 함: SCADA(Grafana)·HMI 화면 확인, 팔레트 배출·합류, `cell.packed` 규칙.
- 커밋 안 한 변경: 없음.

## 결정

- 12/6 PLC 3대(A ①, B ②, C 포장) 유지, 래더 합치기는 나중 — Sean.
- 12/6 DB 확인은 공용 battery DB에 `purpose=demo` run으로 — Sean. 저장소 설정은 `enabled = false` 그대로, 실행할 때 사본만 켬 — Claude.
- 12/6 이 PC용 API 키는 관리자 키 `home-pc`(write:2a)로 따로 발급 — Sean. 학원 PC 키(`collector-2a-pc`)는 그대로 살아 있음.
- 12/6 GX 시작 자동화 스크립트는 저장소에 안 넣음 — Claude. 손대지 않아도 쓰기 중 GX Works2가 멈춰 Windows가 종료시킴 (Application Hang, 22:04). 손으로 3번 클릭이 확실함.

## 열린 문제

- **재측정 셀이 측정기를 다시 안 거침.** rework 들어감 11·나옴 5인데 `attempt = 2` 측정 0건. 나온 셀이 새 ID로 ② 비전에 바로 도착 (856←833, 870←838, 904←864, 914←869) → 등급 없음 → NG(9).
  후보: `line_2a_fixed_candidate` 씬에 재작업 루프 벨트 c2·c4·c12·c13·c24가 객체째 없음 (Y1111·Y1113·Y111B·Y1127·Y1133이 아무것도 안 돌림). 또는 래더가 재투입 셀을 측정기에 안 넣음. 확인 안 함.
- **T1 출구 ID 놓침.** 운전 중 2번 `discharge M2403 without id/grade (id=0 …)`. 셀 행 안 생기고 ②에서 NG. T2~T4는 없음. D2400(T1 출구 비전) 타이밍 의심.
- **재측정 비율 높음** (56건 중 16건, 모두 IR 0). 씬 값인지 측정 타이밍인지 모름.
- **브리지 시작 시 rework 막힘** `RESTART_RECONCILIATION_REQUIRED` (이전 실행의 `bridge/logs/rework-state.json`). 막힌 동안 측정은 셀 ID 없이 들어감. 라인 시작 전에 STOP → RESET → START 한 번이면 풀림.
- GX Simulator2 번호는 시작 순서. 한 번에 여러 개 열고 C를 먼저 시작하면 C가 1번이 되어 브리지가 엉뚱한 PLC를 읽음. 하나씩 RUN 확인 후 다음.
- `line_2a_fixed_candidate` 씬 자체는 c16/c18/c23/c26 포트가 아직 빠져 있음 (생성기가 `line_2a_packout3`에서만 채움).

## 다음 단계

1. 학원 PC에서 `git pull` 후 [실행 절차](../final/packout3-integration.md#실행)대로 띄우고, 라인 시작 전에 rework 막힘이면 STOP → RESET → START.
2. 재측정 경로: 빠진 재작업 루프 벨트 5개(c2·c4·c12·c13·c24)부터. `line_2a_packout_candidate` 등 옛 씬에 있던 것인지, 일부러 뺀 것인지 확인 → 있어야 하면 씬에 다시 놓고 생성기 재실행.
3. 멈춘 포장 컨베이어 찾기: 레인마다 4셀 적재 → 팔레트 배출 → 공용 컨베이어 합류.
4. SCADA: Grafana에서 run 7 (또는 새 run) 뷰 `v_run_yield`, `v_tester_stats`, `v_collector_status` 확인. HMI: 5010 MC 3E 서버 화면. 375px·데스크톱 둘 다.
5. 병합(`feat/packout-3line` → `main`)은 Sean이 정하면. 그 전에 reviewer.

## 실행

절차 전체는 [docs/final/packout3-integration.md](../final/packout3-integration.md#실행). 요점:

- GX Works2: A `plc/role1/pivot_arm_sorter.gxw` → B `plc/role2/zone2_sorter.gxw` → C `plc/pil2ya_packout_3line/packout_3line_q03ude.gxw`, 하나씩 Start Simulation → RUN.
- 브리지 (DB 씀): 문서의 설정 복사 한 줄(`py -3 -c …`, UTF-8 유지) 후 `py -3 -m bridge --config $env:TEMP\packout3-db.toml`.
  환경 변수 `BATTERY_API_URL`, `BATTERY_API_KEY` (사용자 범위). 값은 저장소에 쓰지 않음. 이 PC에서 새 변수를 넣은 뒤엔 새 터미널을 열어야 읽힘.
- 포트: Factory I/O Modbus 502, HMI MC 3E 5010, 브리지 API 8765 (`/health`, `/commands`).
- DB 직접 조회: SSH 터널 `localhost:5433` → DB `battery` (방법은 battery-db `docs/server.md`).
- 끌 때: STOP → `/health` `collector.outbox.pending` 0 → 브리지 Ctrl+C → Factory I/O → GX Works2 (GX Simulator2 창은 마지막에).
