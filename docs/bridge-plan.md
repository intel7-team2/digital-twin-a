# 2A 브리지 설계안 (Python, Modbus / MC 프로토콜)

> **상태: 설계안 (11/30, 미확정).** 작성 se4nchoi. PLC 팀이 래더·태그맵을 하나로 정리하는 동안 브리지를 먼저 만든다.
> 지키는 규칙: [interface.md](interface.md)의 **"PLC에 쓰는 Python 프로그램은 브리지 하나"**, 디바이스 배정표, 하트비트.
> 화면 쪽 요구는 [HMI 검토](hmi/ux-review.md), [SCADA 검토](scada/ux-review.md), 명령 계약은 [hmi/interfaces.md](hmi/interfaces.md).

## 1. 왜 하나로 모으나

지금 PLC와 말하는 Python이 4가지 방식으로 흩어져 있다.

| 지금 | 방식 | 위치 |
|---|---|---|
| `line_v0` 시연 | 소프트 PLC가 Modbus 서버 + 래더 실행 + `8765` JSON | [`plc/softplc.py`](../plc/softplc.py) |
| 포장 (pil2ya) | Factory I/O Modbus ↔ MX Component(32비트 PowerShell 워커) ↔ GX Simulator2 | [`plc/pil2ya_packout_transport.py`](../plc/pil2ya_packout_transport.py) |
| 역할① (huks13) | Factory I/O ↔ MX OPC Server ↔ GX Simulator2 (Python 없음) | [`plc/role1/`](../plc/role1/) |
| 수집기 | 메일박스 → 로컬 outbox → `POST /events`. 백엔드 fake / modbus / mx | battery-db `feat/collector` (PR #1) |
| (참고) 2B | WinGP ↔ Python MC 중계 ↔ MX OPC | digital-twin-b |

PLC 방식이 하나로 정해지기 전에도, **PLC 접속부만 갈아 끼우면 되는 브리지**를 만들어 두면 어느 쪽으로 정해지든 그대로 쓴다.

## 2. 구조

```text
                    ┌──────────────────────── 2A 브리지 (프로세스 1개) ────────────────────────┐
 Factory I/O ─Modbus─▶│ fio: Modbus TCP 서버 :502                                               │
 (Modbus 클라이언트)   │                                                                         │
                     │            ┌──────── 태그 테이블 (tags.toml, 단일 원본) ────────┐         │
 GP-Pro EX / WinGP ─MC─▶│ hmi: MC 3E 서버 :5010 │  스냅샷: 값 + 품질 + 시각 + revision    │◀─ scan ─┤── plc 드라이버 ──▶ PLC
 (PLC로 보임)          │                      └──────────────────────────────────────┘         │     · softplc (Modbus 클라이언트)
                     │ cmd: 명령 처리 (command_id, 인터록, STOP 우선, 감사 기록)                │     · mx  (MX Component, GX Simulator2)
 HMI 시제품·Grafana ─HTTP▶│ live: /snapshot, /events(SSE), /commands  :8765                    │     · mc  (pymcprotocol, 실물 Q Ethernet)
                     │ gen: 측정값 생성기 (D2100~, M2250 핸드셰이크)                            │     · mem (메모리, 시험용)
                     │ hb: 하트비트 M2252 1초 토글, PLC M2203 감시                              │
                     │ col: 수집기 (battery_collector, 이 연결을 PlcPort로 넘김) ─HTTPS─▶ API   │
                     └─────────────────────────────────────────────────────────────────────────┘
```

- **PLC 연결은 1개.** 모든 기능은 스냅샷을 읽고, 쓰기는 한 줄(쓰기 큐)로만 나간다. 순서: STOP > 하트비트 > Factory I/O 센서 > 측정값 > 메일박스 ACK > 기타 명령.
- **스캔:** 태그 테이블에서 연속 구간을 묶어 한 번에 읽는다 (M 블록, D 블록). 목표 주기 50~100 ms. 스캔마다 `revision` +1, 시각, 실패 시 품질 `STALE`.
- **태그 테이블 하나:** `tags.toml`에서 HMI `io-map.csv`, 수집기 메일박스 설정, SCADA 라이브 필드 이름을 만든다. 주소가 바뀌면 이 파일만 고친다.

## 3. 프로토콜별 판단

| 상대 | 프로토콜 | 라이브러리 | 메모 |
|---|---|---|---|
| Factory I/O | Modbus TCP (브리지 = 서버) | 직접 구현 (`softplc.py`·`pil2ya` 코드 재사용) 또는 pymodbus 서버 | Factory I/O 설정은 지금 시연과 같음 (`127.0.0.1:502`) |
| 소프트 PLC (`line_v0`) | Modbus TCP (브리지 = 클라이언트) | pymodbus | 시연·시험용. 소프트 PLC가 Factory I/O 대신 브리지를 상대하도록 포트만 분리 |
| GX Simulator2 | MX Component (COM, 32비트) | `pil2ya`의 PowerShell 32비트 워커 방식 재사용 | GX Simulator2는 외부 네트워크가 없어서 MC 프로토콜로 직접 못 붙음 (interface.md). 읽기는 `ReadDeviceBlock2`로 블록 단위로 바꿔 속도 확보 |
| 실물 Q PLC (Q03UDE 등) | MC 프로토콜 3E 바이너리 (브리지 = 클라이언트) | **pymcprotocol** (`Type3E`) | 내장 Ethernet 포트에서 MC 프로토콜 허용 설정 필요 (GX Works2 파라미터 → 내장 Ethernet → 오픈 설정). 실물 시험 시점은 PLC 팀 일정 |
| GP-Pro EX / WinGP | MC 프로토콜 3E (브리지 = **서버**) | 직접 구현 (배치 읽기/쓰기 워드·비트만) | WinGP가 브리지를 Q PLC로 인식. 2B가 같은 방식(MC 중계)으로 WinGP 실접속을 이미 확인. pymcprotocol 클라이언트로 서버를 시험할 수 있음 |
| HMI 시제품·Grafana 라이브 | HTTP JSON + SSE | 표준 라이브러리 | `8765` JSON을 대체. 읽기 전용 + `/commands` |
| 공용 DB | HTTPS `POST /events` | battery_collector | 수집기를 같은 프로세스에서 돌림 |

## 4. HMI 쓰기 처리 (GP-Pro EX)

GP-Pro EX의 버튼은 결국 **비트·워드 쓰기**다. 브리지가 MC 서버이므로 HMI가 쓰는 모든 주소를 브리지가 먼저 받는다.

| HMI가 쓰는 곳 | 브리지 처리 |
|---|---|
| **명령 비트** (제안: M2260 START, M2261 STOP, M2262 RESET, M2263 알람 확인, M2264 부저 정지) | 명령으로 변환 → `command_id` 발급 → 인터록 확인 → 통과하면 PLC에 펄스 → 결과를 HMI 상태 워드(제안: D2290 명령 상태, D2291 거절 사유)에 표시 |
| 판정 기준 (D2200~) | 감독자 권한(HMI 보안 레벨 워드) 확인, 범위·순서 검사, 쓴 뒤 다시 읽어 일치 확인, 이력 이벤트 기록 |
| 그 외 주소 | **거절** (MC 오류 응답). HMI가 PLC 내부 릴레이를 직접 건드리지 못하게 |

- STOP은 인터록·권한·DB 상태와 상관없이 바로 PLC로 (쓰기 큐 맨 앞).
- 모든 명령은 로컬 감사 로그(JSONL)와 이벤트(`hmi.command`)로 남긴다.
- 주소(M2260~, D2290~)는 **브리지 쓰기 대역 M2250~M2299 / D2200~D2299 안에서 고른 제안**이다. PLC 팀 확인 필요.

## 5. 알람·탑 라이트

- 알람 판단과 탑 라이트 출력은 **PLC가 한다.** 브리지는 PLC 알람 워드를 읽어서 HMI·SCADA·DB에 같은 내용으로 퍼뜨린다.
- PLC에 요청할 것 (제안): 알람 비트 블록 1개(코드 = 비트 번호), 최초 알람 코드 워드, 점멸 비트 1개(1 Hz, 화면과 탑 라이트 공용), 알람별 미확인 비트.
- 브리지가 하는 것: 알람 상승/하강 → 이벤트 `alarm.raised` / `alarm.cleared` / `alarm.acked`, 알람 정의표(`docs/hmi/alarms.csv`)로 우선순위·문구 붙이기, 같은 알람 10초 내 반복 묶기.

## 6. 만드는 순서

PLC 없이 끝까지 시험할 수 있도록 **메모리 PLC + 소프트 PLC**로 먼저 만든다.

| 단계 | 내용 | 시험 | PLC 팀 필요? |
|---|---|---|---|
| **B1 뼈대** | 태그 테이블 로더, PLC 드라이버 인터페이스(비트·워드 블록 읽기/쓰기), `mem` 드라이버, 스캔 루프·스냅샷·품질, 쓰기 큐 | 단위 시험 | 아니오 |
| **B2 Factory I/O + 소프트 PLC** | Modbus 서버(Factory I/O) ↔ 스캔 ↔ Modbus 클라이언트(`softplc.py`). 하트비트 | `line_v0` 씬이 브리지를 거쳐 지금과 똑같이 동작 | 아니오 |
| **B3 라이브 API** | `/snapshot`, SSE, `/health` — HMI 시제품·Grafana가 붙을 수 있게 | HTTP 시험, 시제품 연결 | 아니오 |
| **B4 MC 서버 (HMI)** | 3E 바이너리 배치 읽기/쓰기, 쓰기 허용 목록, 명령 처리·인터록·감사 로그 | **pymcprotocol 클라이언트로 서버 시험**, 이후 WinGP 실접속 | 주소 확인만 |
| **B5 수집기 연결** | battery_collector를 같은 프로세스에, PlcPort = 브리지 연결 | fake 메일박스 → 시험 DB(`battery_test`) | 메일박스 주소 합의 후 실사용 |
| **B6 MX 드라이버** | `pil2ya` 32비트 워커 재사용, 블록 읽기 | GX Simulator2 + 포장 래더 | GX Works2 래더 필요 |
| **B7 MC 클라이언트** | pymcprotocol `Type3E` 드라이버 | 실물 Q PLC (가능할 때) | 실물 PLC 필요 |
| **B8 비정상 시험** | 통신 단절, PLC 하트비트 끊김, 브리지 재시작, 명령 결과 미확정 | [abnormal-cases.md](abnormal-cases.md) 8번 등 | 일부 |

12/2 중간점검 전 목표: **B1~B3** (`line_v0`가 브리지 경유로 돌고, 라이브 JSON이 나옴). → **11/30 구현·시험 완료** ([`bridge/`](../bridge/README.md)). B2는 pymodbus 대신 표준 라이브러리 Modbus로 구현 (설치 없이 실행). Factory I/O 실물 씬으로는 아직 확인 전.
12/5~6 통합 시험 전: B4~B6. → **11/30 B4(MC 서버·명령·알람)와 B6(MX 드라이버) 구현.** 역할① 래더(`pivot_arm_sorter.gxw`)를 GX Simulator2에 올리고 브리지 MX 경로로 Factory I/O 씬을 운전, 측정기 4대 값·등급 확인 (스캔 약 220~300 ms, 오류 0). WinGP 실접속은 이 PC에 WinGP가 없어 미확인. 포장(pil2ya)은 Q03UDV 프로젝트라 이 PC의 GX Works2 1.77로 열리지 않음.

### 12/1 리허설과 남은 통합

- B5: 역할① (11/30 수정 래더, 씬 센서 20개) → 브리지 → API 0.3 → `event_log` → 08 트리거 → `cell`·`cell_inspection` → 07 뷰까지 시험 DB에서 확인. 12셀, 합격률 81.8 %, 수집기 상태 보고 정상.
- 역할① 래더 11/30 수정 확인: T2 등급이 V×R 규칙대로, T4 저항 정상.
- **세 역할이 각자 브리지를 쓴다** (같은 502 포트, 동시에 못 켬):

| 역할 | 지금 | 공통 브리지로 옮길 때 |
|---|---|---|
| ① 투입·측정 (huks13) | MX OPC 또는 이 브리지 (`role1_mx.toml`) | 완료 |
| ② 합류·분류·재측정 (kdh00-dot) | `plc/role2/Zone2BridgeV2.cs` (C#, MX 논리국 1) | I/O 중계는 설정만으로 가능. **C# 안의 공정 로직**(등급 주입, ID FIFO D2579~D2587, 재측정 큐, CSV)은 ①과 붙으면 등급 주입은 필요 없고, ID 추적은 PLC 래더로 옮기는 게 원칙 ("PLC에 쓰는 프로그램은 하나", 로직은 PLC). 담당자와 협의 |
| ③ 포장 (pil2ya) | `plc/pil2ya_packout_bridge.py` (MX 논리국 1) | Q03UDV 프로젝트라 이 PC의 GX Works2 1.77에서 안 열림. pil2ya PC에서 돌리거나 Q03UDE로 변환 |

- 한 라인으로 합치려면: 씬 1개(①②③ 이어 붙인 것) + 래더 1개(또는 시뮬레이터 1대에 프로그램 여러 개) + 브리지 1개. 씬·래더 통합은 PLC 팀 일정.
- **12/1 씬 병합:** `factoryio/scenes/line_2a_full.factoryio` (`python factoryio/tools/merge_line.py`, 원본 씬 3개는 그대로).
  세 씬이 같은 바닥 좌표로 그려져 있어 위치는 옮기지 않고, 이웃 공정 대역만 뺐다:
  ②의 입구 Emitter 0 (① 셀 대신), ③의 Pusher 3개(② Pivot Arm 대신)와 셀 Emitter 3개(② 출구 셀 대신),
  ③이 복사해 둔 ②의 레인 벨트·센서·ID 비전(같은 자리 중복). ① 마지막 6 m 벨트는 2 m로 바꿔 ②의 c6 위에서 끝나게 했다
  (②의 X 186 세로 벨트 c26 → c2 → c6은 재측정 복귀 루프라 그대로).
  드라이버는 Modbus TCP Client 하나 (비트 입력 36, 비트 출력 87, 아날로그 입력 6, 출력 4).
  번호별 원래 역할·이름·PLC 디바이스: `factoryio/scenes/line_2a_full.io.csv`.
- **12/1 병합 씬 운전 (① + ②):** `bridge/config/line_2a_full.toml`. ① 래더는 GX Simulator2 A, ② 래더는 B (GX Works2 창 2개),
  브리지 하나가 두 PLC를 디바이스 범위로 나눠 본다 (`drivers/multi.py`, 스캔 약 130~190 ms: PLC마다 MX 호출 1번으로 읽고 1번으로 씀).
  ①→② 넘김은 `[[link]]` 규칙 (`links.py`): ① M2000 → ② M2699 운전 허가, ① 측정기 배출 M24n3 ↑ → ② D2561 등급 + M2544 펄스
  (Zone2BridgeV2.cs가 하던 등급 주입). 확인: ① 셀이 ② ID 비전(D2030)에 읽히고 ② 대기열 D2500 → D2520 → D2540이 움직임, 등급 C·C·A 전달.
  같이 고친 것: 병합 씬 I/O 번호(Address)가 씬마다 0부터라 겹쳐 ③ 센서가 ① Start로 읽힘 → 종류별로 새로 매김.
  STOP 펄스를 Factory I/O 센서 재전송이 덮어쓰던 쓰기 큐 문제 → 낮은 우선순위 쓰기는 대기 중인 높은 쓰기를 못 덮게.
  남은 것 (PLC 팀): ① 측정기 2~4 합류 내보내기(M2413/M2423/M2433), ② ID 추적(D2584~)은 C# 브리지 안에만 있음 → 래더로.
- 병합 씬을 ③까지 돌리려면 남은 것: ①②③ 래더를 한 시뮬레이터에 (또는 Simulator A/B/C에 각각 올리고 브리지가 여러 PLC를 보게),
  ③의 아날로그 출력(로봇 XYZ 지령, 벨트 속도)을 Factory I/O로 내보내는 브리지 기능, ②·③이 같은 센서를 쓰는 곳(②의 DS_A 등 = ③의 M2510 등)
  한 코일을 두 디바이스로 쓰는 설정, ①→② 넘김(2 m 벨트 → c6)이 실제로 셀을 넘기는지 운전 확인.

## 7. 위치·실행

- 코드: `digital-twin-a/bridge/` (2A 라인 전용). 수집기는 battery-db의 `battery_collector`를 의존성으로 설치.
- Python 3.11 이상. B1~B3은 표준 라이브러리만. 이후 pymcprotocol (B7), battery_collector (B5). MX는 시스템 PowerShell 32비트를 부르므로 Python은 64비트 그대로.
- 실행: `python -m bridge --config bridge/config/line_v0.toml` (PLC 종류·포트·기능 on/off는 설정 파일).
- 시험: `python -m unittest discover -s bridge/tests -t .` — PLC·Factory I/O·인터넷 없이 전부 통과해야 한다.

## 8. PLC 팀에 확인할 것

| 항목 | 왜 |
|---|---|
| 최종 PLC 방식 (MX 경유 시뮬레이터 / 실물 Q + MC) | 드라이버 우선순위 |
| HMI 명령 비트·상태 워드 주소 (제안 M2260~, D2290~) | §4 |
| 알람 비트 블록·최초 알람·점멸 비트·탑 라이트 출력 | §5 |
| 메일박스 주소 (D2700~는 D2400~D2799 "셀 추적 대기열, PLC" 범위와 겹침) | 수집기 |
| Factory I/O가 통신 끊김 시 마지막 출력을 유지하는지 | 비정상 8번 |
