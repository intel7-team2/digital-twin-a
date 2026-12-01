# 2A 브리지

PLC에 쓰는 유일한 Python 프로그램. 설계와 단계는 [docs/bridge-plan.md](../docs/bridge-plan.md).
현재 **B1~B4 + B6**: 뼈대(태그·드라이버·스캔·쓰기 큐), Factory I/O 경유, 라이브 API, HMI용 MC 서버·명령·알람, MX Component 드라이버.

표준 라이브러리만 쓴다 (Python 3.11 이상, 설치할 것 없음). MX 경로는 MX Component(체험판 가능)가 필요하다.

| 설정 | PLC | Factory I/O 씬 |
|---|---|---|
| `config/line_v0.toml` | 시뮬레이션 PLC (`plc/line_v0.txt` 래더, 브리지 안에서 실행) | `line_v0.factoryio` |
| `config/role1_mx.toml` | **GX Simulator2** (`plc/role1/pivot_arm_sorter.gxw`) ← MX Component | `role1_pivot_arm_sorter.bridge.factoryio` (MX OPC 씬의 Modbus 사본) |
| `config/line_2a_full.toml` | GX Simulator2 **A = ①, B = ②** (래더마다 GX Works2 창 하나), ③은 메모리 | `line_2a_full.factoryio` (`factoryio/tools/merge_line.py`) |
| `config/line_2a_packout_candidate.toml` | **A = ① 합류 패치, B = ②, C = ③ Q03UDE 사본**. 운영 DB 수집 꺼짐 | `line_2a_packout_candidate.factoryio` |

## 12/1 통합 후보

① 사본은 `plc/role1/patches/2026-12-01-merge/`, ③ 사본은 `plc/role3/patches/2026-12-01-q03ude/`에 있다. 각 README의 담당자 검토 범위를 확인한다. 후보 설정과 후보 씬은 함께 사용하고, 기존 C#·포장 단독 브리지는 동시에 실행하지 않는다.

```powershell
python -m bridge --config bridge/config/line_2a_packout_candidate.toml
```

`multi` 경로의 `address_map`은 전역 주소 범위를 해당 PLC의 로컬 시작 주소로 옮긴다. 예: `address_map = { "M2800-M2899" = "M2500", "D2067" = "D2030" }`. 읽기·쓰기·일괄 접근에 같은 변환을 적용한다. ② 주소와 겹치는 포장 주소를 분리하기 위한 기능이다.

재측정 `[rework] state_path = "bridge/logs/rework-state.json"`을 지정하면 ID 매핑·회차·대기 큐를 로컬 체크포인트에 저장한다. 임시 파일에 쓰고 flush/fsync 후 교체하며, 저장 실패 시 새 승계값을 PLC에 보내지 않는다. 재시작 때 복원한 정보는 확인용으로 보존하되 `RESTART_RECONCILIATION_REQUIRED`로 자동 승계를 차단한다. 씬 리셋 후 물리 ID가 재사용될 수 있으므로 무조건 이어가지 않는다. 현재 복구 절차는 빈 씬 확인 후 명시적 RESET이며 저장 매핑도 초기화한다. 무중단 재개 기능이나 DB의 논리 셀 ID 연계는 아직 없다. 파일 손상·주소 계약 불일치는 `STATE_INVALID_RESET_REQUIRED`, 쓰기 실패는 `STATE_WRITE_FAILED_RESET_REQUIRED`로 표시한다. 체크포인트는 Git에서 제외된 `bridge/logs/`에 둔다.

`[rework] enabled = true`는 MC5 입구 `D2031`의 원래 ID를 FIFO에 보관하고, 출구 `D2032`의 새 물리 ID와 연결한다. `D2579` 입구 원래 ID, `D2580` 출구 원래 ID, `D2581` 새 물리 ID, `D2582` 누적 재측정 횟수, `D2583` 대기 수. 재시작 시 빈 씬에서 RESET한다. 출구 ID만 수신하거나 연결이 끊기면 ID를 추측하지 않고 추적을 중지하며 `/health.links`에 원인을 표시한다. 새 측정값·등급을 생성하거나 복귀 셀의 등급을 분류기에 주입하지는 않는다.

`[fio.motion]`은 원본 포장 브리지의 READY/ARM·Grab 전송 후 50 ms 대기 계약을 제공한다. 3축 피드백 수신 전에는 동작시키지 않고, 정지·일시정지·리셋·오래된 PLC 스냅샷에서는 피드백 위치를 유지한다. 후보 씬의 `ScaleFactor=100`이 필요하다 (0..10 V ↔ PLC 0..1000).

병합 도구는 표시 이름 대신 원본 Modbus 포트 번호를 사용하므로, 빈 포트나 이름이 바뀐 센서 때문에 주소가 밀리지 않는다. 후보를 재생성하려면:

```powershell
python factoryio/tools/merge_line.py --source-ref b1e4f4b --clear-merge-seam --guide-merge-entry --output factoryio/scenes/line_2a_packout_candidate.factoryio --config bridge/config/line_2a_packout_candidate.toml
```

후보의 collector는 꺼져 있다. 실제 씬 운전 확인과 운영 DB 회차 기록을 구분한다. 최신 운전 관찰과 남은 항목은 `docs/handoff/2026-12-01-bridge-line-handoff.md`의 후속 기록을 따른다.

`--clear-merge-seam`은 c6→c16 접속부의 세로 FreeRoller (213,8,228) 하나를 제외한다. `--guide-merge-entry`는 수신 벨트의 반대쪽에 Aligner3 (201,8,226)를 추가한다. 롤러 제외만으로는 반복 진단에서 6개 중 5개만 비전을 통과했고 낙하가 관찰되어, 후보는 두 옵션을 함께 사용한다. 가이드 보완 사본의 신규 투입 경로에서는 4초 간격 6개 모두 본선 비전 통과를 확인했다. 이는 강제 벨트를 사용한 해당 연결부 진단이며 전체 PLC 운전 검증이 아니다. 원본 역할별 씬과 I/O 배치는 바꾸지 않으며, 기본 병합에는 두 옵션이 적용되지 않는다.

동일 셀의 전체 이력은 아직 보장하지 않는다. 재측정 ID 매핑은 메모리 상태이며 현재 collector는 측정 완료마다 새 셀 번호를 만든다. 이송 연결부·remover/emitter·기록 연속성의 확인 근거와 남은 수정 순서는 `docs/handoff/2026-12-01-line-integrity-audit.md`에 있다.

## 실행 (line_v0 시연을 브리지 경유로)

```powershell
python -m bridge --config bridge/config/line_v0.toml
```

그다음 평소처럼 `START_LINE.cmd` (또는 Factory I/O에서 line_v0 열고 Play).
`plc/launch.py`는 `8765`가 응답하면 소프트 PLC를 새로 띄우지 않으므로, 브리지가 먼저 떠 있으면 Factory I/O만 연다.
**`plc/softplc.py`와 동시에 켜지 않는다** (둘 다 502·8765 포트).

```text
Factory I/O ──Modbus :502──▶ 브리지 ──Modbus :5020──▶ 시뮬레이션 PLC (line_v0 래더)
                              │
                              └── 라이브 API :8765 (/health /snapshot /events /tags /)
```

시뮬레이션 PLC는 `plc/softplc.py`의 래더 해석기와 `plc/line_v0.txt`를 그대로 불러 쓴다 (복사하지 않음).
따로 띄우려면 `python -m bridge.sim.ladder_plc --port 5020`, 브리지는 `--no-sim`.

## 역할① 라인을 GX Simulator2로 (MX Component)

1. GX Works2에서 `plc/role1/pivot_arm_sorter.gxw`를 열고 Debug → Start/Stop Simulation.
2. `python -m bridge --config bridge/config/role1_mx.toml`
3. Factory I/O에서 `factoryio/scenes/role1_pivot_arm_sorter.bridge.factoryio`를 열고 ▶.
4. 시작: 씬의 Start 버튼, 또는 `POST /commands {"action": "START"}` (HMI START와 같은 경로).

MX OPC Server는 필요 없다. 씬 사본은 `factoryio/tools/opc_to_modbus.py`가 원본 OPC 매핑을 Modbus 번호로 옮겨 만든다 (원본 씬은 그대로).
원본 씬이 바뀌면 (예: 11/30 센서 4개 추가) 사본과 설정을 한 번에 다시 만든다:

```powershell
python factoryio/tools/opc_to_modbus.py factoryio/scenes/role1_pivot_arm_sorter.factoryio factoryio/scenes/role1_pivot_arm_sorter.bridge.factoryio --update-config bridge/config/role1_mx.toml
```
MX 드라이버 메모 (`drivers/mx.py`, `drivers/mx_worker.ps1`):

- 32비트 PowerShell 워커에서 C#으로 `ReadDeviceBlock`을 부른다. PowerShell에서 COM을 그냥 부르면 배열이 한 칸만 넘어가 값이 깨진다.
- 블록 하나에 약 25 ms (GX Simulator2). 한 칸씩 `GetDevice`는 칸마다 약 28 ms라서 쓰지 않는다.
- 비트 블록은 16의 배수 번지부터 읽어야 한다 (드라이버가 맞춰 읽음).
- 체험판은 `Open()` 때 "This is a Trial version." 창을 띄우고 확인을 기다린다. 워커가 자기 프로세스의 그 창만 확인을 누른다.

## HMI (GP-Pro EX / WinGP) — MC 3E 서버 `:5010`

WinGP 장치 설정: Mitsubishi Q/QnA Ethernet(3E, 바이너리), IP `127.0.0.1`, 포트 `5010`. 브리지가 Q CPU처럼 보인다.

| HMI가 쓰는 곳 | 처리 |
|---|---|
| `M2260` START · `M2261` STOP · `M2262` RESET · `M2263` 알람 확인 · `M2264` 부저 정지 | 0→1에서 명령. 인터록 → PLC 펄스 → 결과 확인 → 감사 기록 (`logs/hmi-commands.jsonl`). STOP은 줄 서지 않음 |
| 판정 기준 (`[hmi.criteria]`) | 보안 레벨(`D2295`) ≥ 2, 범위·순서 검사, 쓰고 다시 읽어 확인 |
| 그 외 | 거절 (MC 끝 코드 C05B) |

브리지 로컬 워드 (PLC 메모리 아님, PLC가 끊겨도 읽힘): `D2290` 명령 상태, `D2291` 사유, `D2292` 순번, `D2293` 동작, `D2294` 링크 비트, `D2295` 보안 레벨, `D2296` 데이터 나이 ms, `D2297` 1 Hz, `D2298` 브리지 알람.
PLC가 끊기거나 데이터가 `max_age_s`보다 오래되면 PLC 값 읽기는 끝 코드 `CEE1`로 실패한다 (화면이 멈춘 값 대신 통신 오류를 보이게).
PLC 쪽 명령 주소가 다른 라인은 `[hmi.commands]`로 바꾼다 (`!X10E1` = B접점 입력, 0으로 펄스).

## 알람

정의: [docs/hmi/alarms.csv](../docs/hmi/alarms.csv). PLC와의 계약: [docs/hmi/alarm-contract.md](../docs/hmi/alarm-contract.md) (D2910~ 알람 워드, M2204 점멸, M2210~ 탑 라이트).
시뮬레이션 PLC(`sim/alarms.py`)는 이 계약대로 알람·점멸·램프를 낸다. 브리지는 발생·확인·해제 이벤트를 만들고 `/alarms`로 보인다.

## DB로 보내기 (B5 수집기, `collect.py`)

PLC 이벤트 메일박스(D2700~)가 합의 전이라, 브리지가 매 스캔 보는 값에서 이벤트를 만든다.

| 이벤트 | 만드는 조건 |
|---|---|
| `[[collector.rule]]` (예: `cell.test_end`) | 태그가 0→1 (예: 역할① `tester1_done` M2402). 값은 다른 태그에서 (`"tester1_voltage*1000"` = mV) |
| `alarm.raised` / `alarm.acked` / `alarm.cleared` | 알람 감시 |
| `hmi.command` | HMI·API 명령이 끝날 때 (누가, 무엇을, 결과) |

- 로컬 outbox(SQLite, `bridge/logs/*-outbox.sqlite3`)에 먼저 쌓고 1초마다 `POST /events`로 묶어 보낸다. API·인터넷이 끊겨도 쌓였다가 이어서 보낸다.
- 이벤트 ID는 API 규칙 `uuid5(run, seq)` 그대로. 다시 보내도 DB에는 한 번만 (`duplicates`로 셈).
- 브리지가 시작할 때 `POST /runs`로 run을 열고, 정상 종료하면 `/runs/{id}/end`.
- 셀 번호: PLC 셀 번호(D2100)가 아직 없어 브리지가 run 안에서 매긴다 (`R<run>-<번호>`, payload `cell_no_source = "bridge"`).
- 키는 환경 변수로만 (파일·저장소에 쓰지 않음):

```powershell
$env:BATTERY_API_URL = 'https://<API 도메인>'
$env:BATTERY_API_KEY = '<write:2a 키>'      # ssh tunnel@<서버 IP> new  또는 관리자에게
python -m bridge --config bridge/config/role1_mx.toml
```

키가 없으면 이벤트는 outbox에만 쌓인다. 상태는 `/health`의 `collector` (보낸 수, 대기, 막힘 사유).
30초마다 `POST /collector/health`로 상태를 보낸다 (DB `v_collector_status`).
DB 트리거(battery-db `schema/08_event_projection.sql`)가 `cell.test_end`를 `cell`·`cell_inspection`으로, 알람 이벤트를 `alarm`으로 옮긴다. 그래서 SCADA 뷰(07)가 실데이터로 찬다.

## 시연 순서 (역할① → DB → Grafana, 12/1 리허설 통과)

1. GX Works2에서 `plc/role1/pivot_arm_sorter.gxw` 열기 → Debug → Start/Stop Simulation (RUN 확인)
2. PowerShell에서 키 설정 후 브리지 실행 (위 "DB로 보내기")
3. Factory I/O에서 `role1_pivot_arm_sorter.bridge.factoryio` 열고 ▶ → 씬 Start 버튼 또는 `POST /commands {"action":"START"}`
4. 확인: `http://127.0.0.1:8765/health` (plc·fio ONLINE, collector `posted` 증가) → Grafana(SCADA 담당 PC) `v_run_kpi`, `v_tester_summary`
5. 끝낼 때: 라인 정지 → `/health`의 outbox `pending` 0 확인 → 브리지 Ctrl+C (run 종료가 DB에 기록됨)

주의: 브리지를 먼저 끄면 Factory I/O에 "Lost connection with server"가 뜨고 씬이 멈춘다 (정상).
다시 켤 때는 Factory I/O 씬을 ■ → ▶로 새로 시작하고, 래더도 STOP → RESET → START (안 그러면 측정기 "사용 중"이 남아 셀이 안 들어감).

## 라이브 API

| 경로 | 내용 |
|---|---|
| `GET /health` | PLC 링크·품질·스캔 시간·대기 쓰기, Factory I/O 링크, 하트비트. PLC 끊기면 HTTP 503 |
| `GET /snapshot` | 태그 이름 → 값, `revision`, `age_ms`, `link`, `quality` (`GOOD` / `STALE` / `MISSING`) |
| `GET /events` | SSE. 값이 바뀔 때마다 스냅샷 (최소 간격 250 ms) |
| `GET /tags` | 태그 표 (이름, 디바이스, 종류, 쓰는 쪽, 단위, 설명) |
| `GET /` | `plc/softplc.py`와 같은 형식 (`plc/observe.py`, `plc/launch.py` 호환) |
| `GET /alarms` | 현재 알람 (우선순위, 문구, 확인 여부, 최초 알람) + 최근 이벤트 |
| `GET /commands` · `POST /commands` | 최근 명령 / `{"action": "START"}` (HMI 버튼과 같은 경로). Origin 헤더가 있는 요청(브라우저)은 403 |

기본은 `127.0.0.1`에만 열린다.

## 지키는 것

| 규칙 | 구현 |
|---|---|
| PLC 연결 하나, 쓰기 한 줄 | `core.Engine`: 매 주기 쓰기(우선순위순) → 블록 읽기 → 스냅샷 1개 |
| STOP이 가장 먼저 | `Priority.STOP`, 큐에 들어오면 엔진을 바로 깨움 |
| 같은 주소 쓰기는 최신값만 | `WriteQueue`가 블록 단위로 덮어씀 (이전 요청은 `superseded`) |
| PLC가 끊기면 출력 끔 | Factory I/O는 링크 끊김·스냅샷 0.5 s 초과 시 액추에이터 전부 OFF로 읽음 |
| Factory I/O가 끊기면 정지 | 1 s 무응답 → Running 비트(M2253) 0 |
| 하트비트 | M2252 1 s 토글, PLC M2203 감시 (`/health`의 `heartbeat.plc`) |
| 값 품질 | 끊기면 마지막 값 유지 + `STALE`, 한 번도 못 읽었으면 `MISSING` |

스냅샷은 **블록마다** 일관되고 블록 사이는 아니다 (블록을 차례로 읽으므로 한 스캔 차이가 날 수 있음).
여러 워드를 한 묶음으로 봐야 하는 값(측정값, 메일박스)은 interface.md의 준비·읽음 비트 핸드셰이크로 맞춘다.

## 주소를 바꿀 때

`bridge/config/*.toml`의 `[[tag]]`만 고친다. 블록 읽기 계획은 태그에서 자동으로 만든다 (`/health`의 `plc.blocks`).
PLC 종류는 `[plc] backend` (`mem` 시험용, `modbus`, `mx`; `mc`/pymcprotocol은 B7).

## 시험

```powershell
python -m unittest discover -s bridge/tests -t . -v
```

PLC·Factory I/O·인터넷 없이 돈다. `test_e2e.py`는 가짜 Factory I/O → 브리지 → 시뮬레이션 PLC로:

- 같은 입력일 때 액추에이터 출력이 `plc/softplc.py`와 같은지
- 비상정지(B접점 열림) → 운전 해제·출력 OFF
- Factory I/O 무응답 → Running 해제 → 래더 리셋, 다시 Play하면 재시작
- PLC 링크 끊김 → Factory I/O 출력 전부 OFF, `/health` 503, 스냅샷 `STALE`
- 라이브 API 경로 전부, SSE 첫 이벤트
- `test_mc.py`: MC 3E 프로토콜, HMI STOP·START·인터록(비상정지), 허용 목록 밖 쓰기 거절, 판정 기준 권한·범위·순서, PLC 끊김 시 `CEE1`, HTTP 명령
- `test_alarms.py`: 탑 라이트·부저·확인·리셋 규칙, 비상정지 알람 발생 → 확인 → 해제 유지 → 리셋, 브리지 자체 알람

MX 드라이버는 GX Simulator2가 있어야 해서 자동 시험에 넣지 않았다 (11/30 역할① 래더로 수동 확인).
