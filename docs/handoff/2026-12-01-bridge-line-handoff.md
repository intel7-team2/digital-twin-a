# 인계: 2A 브리지 · 전체 라인 병합 · DB/SCADA (2026-12-01 11:00 기준)

> **Codex 후속 작업 있음. 아래 0~5절은 인수 당시 기록이며 현재 상태가 아니다. 최신 상태·실행 사본·미검증 항목은 끝의 6절을 먼저 확인한다. 커밋·푸시하지 않았다.**

다음 AI(또는 사람)가 이어받기 위한 정리. 작성 Claude (se4nchoi 세션). 오늘이 중간점검(12/1), 통합 시험 12/5~6, 발표 12/8.

## 0. 지금 켜져 있는 것 (이 PC)

- GX Works2 창 2개 + GX Simulator2 **A = ① `D:\programs\_work\pivot_arm_sorter.gxw`**, **B = ② `D:\programs\_work\zone2_sorter.gxw`** (저장소 `plc/role1`, `plc/role2` 사본)
- 브리지: `python -m bridge --config bridge/config/line_2a_full.toml` (로그 `bridge/logs/line-run.log`), 운영 API로 이벤트 전송 중 (DB run 6)
- Factory I/O: `factoryio/scenes/line_2a_full.factoryio` 운전 중
- Grafana 13.3.1: `D:\programs\grafana\grafana-13.3.1`, 터미널 탭에서 `docs/scada/Start-Grafana.ps1`로 실행, http://127.0.0.1:3300 (로컬 admin/admin)
- DB 터널 localhost:5433 (ssh `bdb`)
- 끄는 순서: 라인 STOP (`POST http://127.0.0.1:8765/commands {"action":"STOP"}`) → `/health`의 collector outbox pending 0 확인 → 브리지 종료 → `POST /runs/6/end` (API 키는 사용자 환경변수 `BATTERY_API_URL`/`BATTERY_API_KEY`, User 범위. 키 값을 출력·커밋하지 말 것)

## 1. 하다가 멈춘 일 (바로 이어서)

**① 측정기 2~4 합류 내보내기 + M2450 깃발 수정** (전체 라인이 막히는 1번 원인)
- 사용자가 GX Works2 Edit → Write to CSV File로 `D:\programs\_work\role1_main.csv` 저장함 (UTF-16, 탭 구분).
- 패치 스크립트 `docs/handoff/role1-merge-patch/patch_role1_merge.py` (입력 CSV → `role1_main_merge.csv`):
  - 공용 깃발을 문서(`docs/role1/역할1_IO표.txt` §7)대로: `LD M2450 / OUT T250 K30 / LD T250 / RST M2450`
    (지금 래더는 T250을 `X1041·/M2403`로 돌려서 측정기 1에 셀이 없으면 M2450이 영원히 1 → 막힘)
  - 측정기 n=1~4: `LD X10n1 / ANI M2450 / ANI M24n3 / SET M24n3`, `LD M24n3 / OUT T2n1 K7 / SET M2450`, `LD T2n1 / RST M24n3`
  - 출구 벨트 Y101A~C: `MRD / LDI X10n1 / OR M24n3 / ANB / OUT Y10..` (Y1019와 같은 형태)
  - **남은 버그**: 스텝 번호 재계산 표에 `END`가 없어 중단됨 → `sizes`에 `('END', ()): 1` 추가 (또는 마지막 줄 특례). 그 뒤 실행.
- 다음: GX Works2(①) 시뮬레이션 정지 → Edit → Read from CSV File로 `role1_main_merge.csv` 읽기 → Compile(F4) → 시뮬레이션 다시 시작 → 브리지 STOP/RESET/START.
  파일 대화상자는 자동화가 경로를 못 넣으니 사용자가 직접 선택해야 했음.
- 확인: 브리지 `/health`의 `links`에서 M2413/M2423/M2433 `fired` 증가, Factory I/O에서 측정기 2~4 출구에 셀이 안 쌓임.
- 래더 수정은 ① 담당(huks13) 파일이므로 저장소에 올릴 땐 `plc/role1/` 사본 + 설명으로, 담당자 확인.

## 2. 남은 막힘 (원인 확인됨)

| 위치 | 원인 | 방법 |
|---|---|---|
| ② 재측정 MC5 엉킴 | 재측정 셀 순서(FIFO)·ID 승계를 `plc/role2/Zone2BridgeV2.cs`가 하던 것 (D2579~D2583, 재측정 큐) | C# 로직(약 470~520행)을 ② 래더로 옮기거나 `bridge/links.py` 규칙으로 임시 대체 |
| ② A/B/C 레인 끝 셀 정체 | ③ 포장 래더 미실행 (Q03UDV, GX Works2 1.77에서 안 열림) | `plc/pil2ya_packout.csv`를 Q03UDE 새 프로젝트에 Read from CSV → Simulator C → `line_2a_full.toml`에 route 추가. 주의: ③의 M2501~2503·M2510~2512·M2550~2553이 ② 대역과 겹침 → route에 주소 변환(오프셋) 기능 필요. ③ 브리지(`plc/pil2ya_packout_bridge.py`)의 Grab 50 ms 대기·READY/ARM 핸드셰이크도 확인 |
| ②·③ 같은 센서 | 병합에서 ③ 중복 센서를 뺐음 (② DS_A = ③ M2510 등) | FIO 코일 하나를 두 디바이스로 쓰는 설정 필요 |

## 3. 오늘까지 만든 것 (전부 GitHub intel7-team2/digital-twin-a main, 최신 `1c1578f`)

- `bridge/` (Python 3.11+, 표준 라이브러리만): 엔진·쓰기 큐(STOP 최우선, 낮은 우선순위가 대기 중 높은 쓰기를 못 덮음), Factory I/O Modbus 서버(목록·아날로그 출력), 라이브 API :8765(`/health /snapshot /events /alarms /commands`), HMI MC 3E 서버 :5010, 알람 감시, 수집기(`collect.py`, outbox → POST /events, 30 s 상태 보고), MX 드라이버(`drivers/mx.py` + `mx_worker.ps1`: 32비트 PowerShell, 조기 바인딩, ReadDeviceRandom/WriteDeviceRandom 1회/스캔, 체험판 안내창 자동 확인, `ActTargetSimulator` A/B), 다중 PLC(`drivers/multi.py`), PLC 간 연결(`links.py`). 시험 36개: `python -m unittest discover -s bridge/tests -t .`
- 설정: `bridge/config/line_v0.toml`(시뮬 PLC), `role1_mx.toml`(① 단독), `line_2a_full.toml`(①+②).
- 씬 도구: `factoryio/tools/opc_to_modbus.py`(OPC 씬 → Modbus 사본, `--update-config`), `factoryio/tools/merge_line.py`(①②③ 병합 + `line_2a_full.io.csv` + 설정 [fio] 갱신, I/O Address 재부여).
- 문서: `docs/bridge-plan.md`, `bridge/README.md`(시연 순서), `docs/hmi/alarms.csv`·`alarm-contract.md`, `docs/hmi/ux-review.md`, `docs/scada/ux-review.md`, **중간점검 보고서 `docs/midterm/2026-12-01-midterm-status.md`**.
- battery-db (intel7-team2/battery-db main): `schema/07_scada_views.sql`(뷰 14개, 운영 DB 적용됨), 06 누락 탐지·08 이벤트 → 셀/검사/알람 트리거(운영 적용됨), API 0.3.
- SCADA: 대시보드 데이터 소스 UID `battery-db`로 통일, 알림 규칙 4개(`docs/scada/provisioning/alerting/`), Grafana에서 연결 OK 확인.

## 4. 결과 수치 (보고서에 있음)

- 운영 DB run 5: ① 단독, 셀 18, 합격률 94.4 %. run 6: 전체 라인 ①+②, 10:37 기준 셀 114 / 93.5 %, SCADA 화면 기준 셀 182, PASS 164, NG 9.
- 브리지 스캔 110~190 ms (PLC 2대), PLC 오류 0, DB 누락 0, ①→② 등급 넘김 10건+.

## 5. 지켜야 할 것

- battery-db는 공개 저장소: 서버 IP·API 도메인·비밀번호·API 키를 파일·커밋에 쓰지 않는다 (`<서버 IP>`, `<API 도메인>`).
- 운영 DB(`battery`)에 쓰기 시험 금지 → `battery_test` 만들어 시험 후 삭제. 스키마는 SQL 파일로만.
- 커밋·푸시는 사용자가 요청할 때만, 작성자 Sean Choi. 강제 푸시·이력 재작성 금지.
- 팀원 래더·씬(`plc/role*`, `factoryio/scenes/role*`, `pil2ya_*`)은 각 담당 소유: 고칠 땐 사본·설명·담당자 확인.
- HMI 실접속(WinGP)은 이 PC에 없음. GP-Pro EX 4.08만 있음.
