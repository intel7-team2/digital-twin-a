# 인계: 2A 브리지 · 전체 라인 병합 · DB/SCADA (2026-12-01 11:00 기준)

> **Codex 후속 작업 있음. 아래 0~5절은 인수 당시 기록이며 현재 상태가 아니다. 최신 상태·실행 사본·미검증 항목은 끝의 6~8절을 먼저 확인한다. 후속 작업은 사용자 요청으로 2026-12-01 원격 업데이트 대상에 포함했다.**

> **추가 구조 점검:** `2026-12-01-line-integrity-audit.md` 참조. 현재 수집기는 측정 완료마다 새 셀 entity를 만들고 재측정 매핑과 연결하지 않는다. 이벤트 전송 성공을 동일 셀 이력의 연속성 검증으로 해석하지 않는다. 이송 연결부·가이드 및 remover/emitter 교환 계약도 미검증이다.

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

## 6. Codex 후속 작업 (2026-12-01)

### ① 합류 패치: 603스텝 적용·센서 해제 대기 보완

- `END=1` 스텝 크기를 보완하고, 스캔 모델에서 추가 결함을 발견했다. T250 완료 스캔에 다음 측정기가 M2450을 다시 SET하면 완료된 타이머가 유지되어 간격이 0.1초로 무너졌다. `RST M2450` 뒤에 `RST T250`을 추가했다 (RST T는 4스텝).
- 초기 587스텝의 실제 운전에서 출구 센서가 계속 ON인 동안 같은 등급이 3초마다 다시 인계되는 추가 결함을 발견했다. 0.7초 타이머만으로 배출 비트를 해제하던 것을 **최소 0.7초 + 출구 센서 OFF** 조건으로 바꾸고, 네 배출 비트를 모두 확인해 동시에 한 곳만 배출하도록 보완했다. 초기 이벤트 카운터 증가는 물리 배출 완료 증거로 사용할 수 없다.
- 최종 385명령, END 602, 총 603스텝. GX A에 CSV 가져오기 → F4 변환 → Online Write to PLC에서 MAIN 쓰기 완료 → 실행 상태를 확인했다. 시뮬레이션에 다시 접속만 해서는 기존 MAIN이 교체되지 않으므로 실제 PLC 쓰기를 해야 한다.
- 오프라인 모델은 서로 다른 센서 해제 시간에서 0/3/9/12초에 네 배출, 최소 간격 3.0초, 중첩 없음. 센서가 24초 계속 ON이면 인계는 한 번뿐이다.
- 실제 GX A의 제어 입력 시험도 통과했다. Factory I/O 미연결·수집기 비활성 상태에서 네 출구 센서를 ON으로 주입하고 첫 센서를 24초 유지한 뒤 순차 해제했다. 배출 비트 상승은 0/25.956/29.332/32.524초, 최소 간격 3.192초, 중첩·재트리거 없음. 등급 0으로 downstream 인계는 건너뛰었으므로 이 결과는 실제 셀 이송·등급 전달의 검증이 아니다. 입력을 모두 0으로 복원하고 STOP/RESET했다. 로컬 시험 스크립트·결과는 `D:\se4nchoi\bridge-handoff-work\verify_live_merge.py`, `603-live-merge-result.json`에 있다.
- 담당자 검토용 사본·스크립트·검증 모델: `plc/role1/patches/2026-12-01-merge/`. 저장소 원본 `plc/role1/pivot_arm_sorter.gxw`는 보존했다. PC 실행 작업 파일 `D:\programs\_work\pivot_arm_sorter.gxw`와 검토용 GX 사본은 603스텝으로 저장했다.
- 전체 후보 운전 중 일부 셀이 컨베이어 아래로 떨어지는 모습을 관찰했다. 정확한 위치·형상 원인은 아직 확인하지 못했으며 물리 이송 경로와 전체 라인 연속 운전은 미완료다. 이번 래더 수정만으로 씬의 이송 문제까지 해결했다고 보지 않는다.
- 패치 전 백업: `D:\se4nchoi\bridge-handoff-work\role1_main.original.csv`, `pivot_arm_sorter.original.gxw`.

### ② 재측정: ID 추적 복원·실제 2건 확인

- `bridge/rework.py`가 MC5 입구 D2031의 원래 ID를 FIFO에 넣고 출구 D2032의 새 물리 ID와 연결한다. D2579~D2583에 입구 원래 ID, 출구 원래 ID, 새 물리 ID, 누적 회차, 대기 수를 쓴다. 모든 쓰기는 기존 Engine을 통한다.
- 실제 후보 운전에서 입구 2건/출구 2건/불일치 0/대기 0을 관찰했다. 예: 원래 ID 1645 → 새 물리 ID 1832, 재측정 1회. 다음 건은 1823 → 1852, 1회. 이후 진단용 재시작으로 카운터는 초기화했다.
- 이 로직은 ID 승계다. 새 전압·저항·등급을 생성하지 않으며, C#의 임의 등급 생성과 복귀 셀 등급 주입을 복사하지 않았다. 복귀 셀을 실제로 재판정할 측정값·등급 인수 계약은 남아 있다.
- 출구만 수신·큐 초과·연결 상실 때 임의 ID를 만들지 않고 추적을 막는다. `/health.links`의 rework 상태를 확인하고, 빈 씬에서 RESET하여 재시작한다.

### ③ 포장: 호환 사본·매핑·전송 구현, 실제 1셀 적재 확인

- 원본 `plc/pil2ya_packout.csv`를 새 Q03UDE 프로젝트로 가져와 F4 변환, GX 360 Step으로 Simulator C에서 실행했다. 담당자 검토용 사본은 `plc/role3/patches/2026-12-01-q03ude/`이다. 원본 Q03UDV와 CSV는 보존했다.
- `MultiDriver.address_map`: 전역 M2800~M2899 → C의 M2500~M2599, 전역 D2067 → C의 D2030. ② 주소와 충돌하지 않는다. 중복 삭제된 DS_A/비전은 X1100→M2810, D2030→D2067 mirror로 공유한다.
- 병합 도구의 두 실제 오류를 수정했다. ② 희소 Modbus 출력 번호를 압축해 Y 주소가 밀리던 문제, ③ 표시 이름 변경으로 센서·벨트 매핑이 빠지던 문제다. 이제 원본 Modbus 포트 번호를 기준으로 매핑한다.
- 통합 씬의 아날로그 배율도 원본 포장 씬과 같은 100으로 수정했다. 배율 1에서는 XYZ 피드백이 0~10에 갇혀 목표 0~1000과 맞지 않았다.
- `bridge/motion.py`: 실제 3축 수신 후 READY M2721, ARM M2781, Grab M2760 응답을 소켓에 보낸 뒤 최소 50ms 후 Z 상승 허용. 정지·일시정지·리셋·오래된 PLC 데이터에서는 XYZ 피드백 위치를 유지하며 속도는 0. ARM 전에도 운전 중 벨트 속도는 전달한다. CPU 초기화로 지워진 입력 워드도 물리 좌표 변화 없이 재전송한다.
- 포장 단독 진단에서 실제 Box Detected=1, Grab=1, (630,240,880) 배치 이동과 팔레트 위 파란 셀 적재를 확인했다. C 단독 스캔 약 32~79ms. 전체 3대 연결에서는 약 170~250ms를 관찰했다. scan_ms=50 설정은 목표 주기이며 실제 주기를 보장하지 않는다.
- 진단 사본에서만 `cell emitter 1`의 원본 강제 OFF를 풀어 실제 셀 1개를 공급했다. 통합 후보에는 이 공급기를 복원하지 않았다. 전체 라인의 포장 공급은 ②에서 와야 한다.
- **미검증**: 전체 라인 공급으로 4셀 적재 → 팔레트 배출 → 다음 팔레트의 연속 주기. 현재 CSV는 Pick & Place 2 한 곳만 제어하므로 다른 두 레인을 해결했다고 보지 않는다.
- 초기 연결 때 Run을 먼저 올리면 빈 빔의 상승엣지로 빈 집기가 시작되고 D2600이 65535로 감소하는 현상을 단독 진단에서 봤다. 빈 씬/CPU 초기화 후, 라인 STOP 상태에서 센서와 XYZ가 먼저 들어오는 것을 확인하고 START해야 한다. D2600은 완료 수가 아니라 미픽업 수이며 집기 단계 DECP로 감소한다.

### 검증·DB·파일

- `python -m unittest discover -s bridge/tests -v`: **59개 통과**. 로컬 메모리 PLC·가짜 API·임시 소켓 시험이며 운영 DB 쓰기 시험은 하지 않았다. 기존 시험의 ResourceWarning은 남아 있다.
- `verify_merge_gap.py` 통과, `git diff --check` 통과.
- 운영 run 6은 STOP → outbox pending 0 확인 후 종료했고 API 종료 응답을 확인했다. 종료 전 outbox 백업은 `D:\se4nchoi\bridge-handoff-work\run6-outbox.before-end.sqlite3`에 있다. 이후 후보 운전은 `collector.enabled=false`, `/health.collector=null`로 진행했다. 새 운영 회차는 만들지 않았다.
- 후보 설정: `bridge/config/line_2a_packout_candidate.toml`. 후보 씬과 I/O 표: `factoryio/scenes/line_2a_packout_candidate.factoryio`, `.io.csv`. 기존 `line_2a_full.factoryio`와 새 설정을 섞지 않는다.
- Factory I/O My Scenes의 `b_line_2a_packout_candidate`는 후보 씬과 같은 내용의 로컬 선택용 사본이다. `a_packout_transport_diagnostic`은 포장 단독 시험용으로 전체 설정과 호환되지 않는다. 전체 라인에서는 선택하지 않는다.
- `bridge/README.md`와 두 래더 사본 README에 실행·변경 범위를 기록했다. 작업 도중 HEAD가 인계 문서 커밋 `c047840`으로 바뀐 것은 확인했으며 그 이력은 수정하지 않았다. 이후 사용자의 원격 업데이트 요청에 따라 브리지·후보 씬, ① 패치 사본, ③ 호환 사본, 문서를 나누어 커밋한다. 미해결 항목은 해결 완료로 표시하지 않는다.

### 현재 PC 상태와 다음 실행 (12:38 KST 확인)

- 후보 브리지 PID 17624가 숨김 창으로 실행 중이다. PID 기록: `D:\se4nchoi\bridge-handoff-work\candidate-bridge.pid`. 같은 폴더의 `candidate-bridge.stdout.log`, `.stderr.log`에 로그가 있다. 프로세스를 중지할 때는 PID 재사용 여부와 실행 명령을 먼저 확인한다.
- `/health`: PLC ONLINE, 오류 0, 대기 쓰기 0, collector null, 재측정 큐 0. `/snapshot.tags.line_running=false`. Factory I/O는 후보 씬 `b_line_2a_packout_candidate`의 편집/정지 상태이고 드라이버는 NOT_CONNECTED다. 연결 해제 알림은 닫았다.
- Simulator A/B/C의 RUN LED를 확인했다. MAIN은 각각 603/231/360스텝이다. CPU RUN과 라인 START는 별개다. Grafana와 DB 터널은 종료하지 않았다. 운영 run 6은 이미 종료했으므로 다시 종료하지 않는다.
- 재개 순서: 빈 후보 씬 확인 → 필요 시 B/C의 이전 재공 데이터를 CPU STOP/RESET/STOP/RUN으로 초기화 → Factory I/O 드라이버 연결 → 라인 STOP 상태에서 센서·XYZ 3축과 READY 수신 확인 → 씬 Play → RESET 후 상태가 안정된 뒤 START. 다른 독립 브리지와 동시에 실행하지 않는다.
- 정지 순서: API STOP → Factory I/O Stop → 후보 브리지 종료. 원본 ① 씬에서 가져온 강제 ON 벨트 8개가 후보에도 남아 있으므로 API STOP만으로 모든 벨트가 멈춘다고 가정하지 않는다.
- 남은 순서: 셀 낙하 위치와 이송 경로 확인 → 재측정 셀의 측정값·등급 인수 계약 구현 → 전체 공급으로 4셀 포장·팔레트 배출 연속 검증. 다른 두 포장 레인은 현재 CSV의 구현 범위 밖이다.

## 7. 합류부 물리 진단·중간보고 갱신 (13시 후속)

- c6→c16 접속부의 세로 FreeRoller (213,8,228)에서 걸림을 재현했다. 해당 롤러 제외와 Aligner3 (201,8,226) 추가를 선택 옵션으로 구현해 후보 씬에 반영했다. 기본 병합과 역할별 원본은 보존했다. Modbus I/O 매핑은 바뀌지 않는다.
- 신규 투입 경로 6셀은 본선 비전까지 통과했다. 복귀 경로도 6셀 통과했으나 일시 정체 후 뭉쳐서 나왔으므로 전체 안정화 완료가 아니다. c6 길이 변경·인접 정렬 휠 제거 비교는 개선되지 않아 채택하지 않았다. 상세 조건·ID·시각·재현 명령은 `2026-12-01-merge-transfer-validation.md` 참조.
- `factoryio/tools/diagnose_merge_transfer.py`는 별도 물리 진단 씬 생성용이다. 벨트 강제 ON을 사용하므로 전체 라인 운전에 사용하지 않는다. 실제 비교 사본 c~j는 My Scenes와 로컬 `bridge-handoff-work`에만 두었다.
- 현재 Factory I/O에는 **`b2_line_2a_packout_candidate`**를 열어 Stop 상태로 복원했다. 이 사본이 롤러 제외·가이드 추가가 반영된 후보이며 기존 `b_line_2a_packout_candidate`의 사용자 변경은 보존했다. 재개 시 b2 또는 갱신된 저장소 후보를 사용한다.
- 복원 후 `/health`: PLC ONLINE, 오류 0, 대기 쓰기 0, FIO ONLINE/running=false, collector=null, 재측정 큐 0/blocked=null. 라인 STOP/RESET, `/snapshot.tags.line_running=false` 확인. 운영 DB 회차는 열지 않았다. CPU 프로젝트와 후보 브리지 프로세스는 유지했다.
- `docs/midterm/2026-12-01-midterm-status.md` 맨 앞에 15시 보고용 최신 상태·해결 순서·발표 멘트를 추가했다. 뒤의 오전 수치와 화면은 당시 기록으로 구분했다. 측정 이벤트 집계를 전공정 고유 셀 수·포장 완료 수로 제시하지 않는다.
- 이번 추가 변경은 씬 생성 도구 컴파일과 매핑 회귀 시험 3개, 후보 I/O 불변 비교, `git diff --check`로 확인했다. 앞서 통과한 브리지 전체 59개 시험 이후 브리지 런타임 코드는 바꾸지 않았다.
- 푸시 전 원격에 역할① 단독 원본 갱신 `043b5a2`가 추가되어 fast-forward로 보존했다. 현재 통합 후보의 실제 시험 기준은 그 이전 `b1e4f4b`의 세 원본 씬이다. 생성 명령에 `--source-ref b1e4f4b`를 명시했다. 새 담당자 원본은 끝단 벨트 삭제·센서 추가 등이 있어 별도 통합·재검증이 필요하며, GX A를 그 원본으로 바꾸지는 않았다.

## 8. 재측정 체크포인트 후속

- `bridge/rework.py`에 선택적 `state_path` 저장을 추가했다. 원래 ID 매핑·재측정 횟수·미완료 FIFO·카운터를 로컬 JSON에 저장하고, 저장 성공 후 PLC 승계 레지스터를 갱신한다. 파일 손상·계약 불일치·저장 실패는 추적을 차단한다. 운영 DB는 사용하지 않는다.
- 후보 설정은 `bridge/logs/rework-state.json`을 지정한다. 현재 켜진 브리지는 이 코드 변경 전 프로세스이므로 **다음 브리지 재시작부터 적용**된다. 이번 작업에서는 실행 중인 브리지·PLC·씬을 재시작하지 않았다.
- 재시작 복원 시 `RESTART_RECONCILIATION_REQUIRED`로 차단한다. 원래 큐와 매핑은 확인용으로 보존하지만 물리 ID 재사용 위험 때문에 자동으로 다음 출구에 붙이지 않는다. 무중단 재개·영속 이력 원장·DB 논리 ID 연결을 구현한 것은 아니다. 빈 씬 확인 후 RESET하면 저장 매핑과 큐도 지우고 새로 시작한다.
- 관련 시험은 재시작 복원·차단, 손상 파일 보존, 저장 실패 시 PLC 쓰기 차단, 다른 주소 계약 거절, 재시작 때 남은 RESET=1로 저장 큐가 지워지지 않음을 포함한다. 명시적인 새 RESET 상승엣지가 있어야 초기화한다. 전체 회귀 63개 통과 후 RESET 잔류 방지를 보완했고, 최종 재측정 시험 13개가 통과했다. 모두 임시 로컬 파일·가짜 PLC/API 시험이다.

## 9. 브리지 재시작 (14:12)

- 라인 STOP 후 후보 브리지(PID 17624)를 종료하고 같은 설정으로 재시작했다. 새 PID는 `D:\se4nchoi\bridge-handoff-work\candidate-bridge.pid`.
- `/health`: PLC ONLINE, 스캔 약 172 ms, 오류 0, collector null. 재측정 링크 `persistent=true`, `restored=false`, `storage_error=null` → §8 체크포인트 저장이 적용됐다.
- Factory I/O 드라이버는 재시작 후 NOT_CONNECTED. 운전하려면 Factory I/O에서 드라이버를 다시 연결한다 (§6 재개 순서).
- 전체 시험 64개 통과. 중간보고 자료(최신): `docs/midterm/2A_중간보고_1201_v4.pptx`(원본 `docs/midterm/deck/deck.html`), `docs/midterm/2A_중간보고서_1201_v4.docx`·`.hwpx`.

## 10. 오후 후속 (16시 이후, 세션 종료 전 상태)

**씬 (Factory I/O)**
- `factoryio/tools/reroute_return.py`: 재검 복귀선을 ① 합류 벨트 시작점에 일직선 재투입(T자 측면 합류 제거, 저울 c24 제거, 복귀 직선 +1 m). `--inline-c16`: ① 2 m 낙하·c6 측면 이송 제거, c6 연장 + 곡선 1개로 c16 상류 끝에 연결. 결과 `line_2a_inline_candidate.factoryio`. 진단 18셀 순서 유지·간격 4 s ±0.35 (검증 문서 참조).
- 사용자가 길이·코너를 손본 레이아웃 `my_fixed_lines.user.factoryio`(진단 사본 기반, 강제값 포함 원본)를 `adopt_layout.py`로 후보 I/O 계약에 맞춤 → `add_exit_vision.py`로 ① 출구 4곳에 ID 비전 추가(NumericInput6~9, NumericInputCount=10) → **`line_2a_fixed_candidate.factoryio` (현재 기준 씬)**. c16·c23은 원래 장치로 되돌리고 흐름 방향 복원(사용자 배치는 반대 방향이었음).

**브리지**
- `bridge/grade_id.py` + `[grade_id]`: 등급을 순서(FIFO)가 아닌 **셀 ID 기준**으로 전달. 출구 비전 → D24n0, 배출 M24n3 때 {ID: 등급 D24n5} 기억, ② 비전 D2030이 ID를 읽을 때 D2561 + M2544. 재측정 셀은 ReworkTracker 매핑으로 원래 ID, 모르는 ID는 NG(9)·카운트. 기존 순서 기반 [[link]] 4개는 fixed 설정에서 제거.
- `[fio] freeze_sensors_when_stopped`: Factory I/O 정지·재로드 때 전부 0인 센서 값을 보내지 않음(③ D2600 헛카운트 원인).
- `[[link]] when = "M2255" set = { D2600 = 0 }`: Factory I/O Reset 때 ③ 미픽업 수 초기화. **첫 번째 Pick & Place 라인 벨트(cell conv 1, D2066)가 0.80 V로 거의 멈춘 원인 = D2600이 17로 누적**(③ 래더: D2600 ≥ 2이면 감속).
- 설정: `bridge/config/line_2a_fixed_candidate.toml`. 시험 73개 통과.

**실행 상태 / 미검증**
- 브리지 PID는 `bridge-handoff-work/candidate-bridge.pid` (fixed 설정, 수집기 비활성). Factory I/O에 `a5_fixed_candidate` 열림.
- 1차 운전에서 출구 비전 등록 10건 확인, ② 비전까지 도달·등급 전달(routed)은 아직 0 — 셀이 VS11까지 가는지 확인 필요.
- Factory I/O Reset으로 D2600=0 되는지, 첫 라인 벨트 속도 350 복귀 확인 전 세션 종료.
- 재측정 추적은 `RESTART_RECONCILIATION_REQUIRED` 상태: 빈 씬에서 Reset 버튼(X10E2) 필요.
- 재검 복귀 셀의 새 등급 계약, 재검 모드 비트, M2450 다섯 번째 입력 미구현.
