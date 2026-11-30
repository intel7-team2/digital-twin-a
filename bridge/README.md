# 2A 브리지

PLC에 쓰는 유일한 Python 프로그램. 설계와 단계는 [docs/bridge-plan.md](../docs/bridge-plan.md).
현재 **B1~B3**: 뼈대(태그·드라이버·스캔·쓰기 큐), Factory I/O ↔ 시뮬레이션 PLC 경유, 라이브 API.

표준 라이브러리만 쓴다 (Python 3.11 이상, 설치할 것 없음).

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

## 라이브 API

| 경로 | 내용 |
|---|---|
| `GET /health` | PLC 링크·품질·스캔 시간·대기 쓰기, Factory I/O 링크, 하트비트. PLC 끊기면 HTTP 503 |
| `GET /snapshot` | 태그 이름 → 값, `revision`, `age_ms`, `link`, `quality` (`GOOD` / `STALE` / `MISSING`) |
| `GET /events` | SSE. 값이 바뀔 때마다 스냅샷 (최소 간격 250 ms) |
| `GET /tags` | 태그 표 (이름, 디바이스, 종류, 쓰는 쪽, 단위, 설명) |
| `GET /` | `plc/softplc.py`와 같은 형식 (`plc/observe.py`, `plc/launch.py` 호환) |

기본은 `127.0.0.1`에만 열린다. 쓰기(명령)는 B4에서 MC 서버와 함께 추가.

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
PLC 종류는 `[plc] backend` (`mem` 시험용, `modbus`; `mx`·`mc`는 B6·B7).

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
