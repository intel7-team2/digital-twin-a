# digital-twin-a

<img src="docs/assets/cellect-wordmark.svg" alt="Cellect" height="56">

인텔 과정 B 프로젝트(디지털 트윈) 2A **Cellect**(Cell + Select) 저장소.
배터리 조립·검사 공정과 연계할 **가상 전공정**을 Factory I/O + MELSEC Q로 만들었다.

> **B 프로젝트 종료 (2026-12-08 최종 발표).** 최종 상태는 태그 `b-final`이다.
> 다음 과정 프로젝트(C)는 새 저장소에서 시작한다. 여기서 가져갈 부분은 [C 프로젝트로 가져갈 것](#c-프로젝트로-가져갈-것)에 정리했다.

## 최종 결과 (run 16 · 12/7 · 89.2분 연속 운전)

셀 473 검사 → 467 분류 → 413 적재 → 팔레트 104 출고, 적재 셀 ID ↔ 측정 기록 100% (413/413), DB 이벤트 1,398건.
검증 기준 5개 중 달성 2 · 조정 2 · 미달 1 ([acceptance.sql](docs/final/acceptance.sql), [run-16.txt](docs/final/run-16.txt)).

| 산출물 | 위치 |
|---|---|
| 최종 발표 deck | [docs/final/deck/deck_final.html](docs/final/deck/deck_final.html) (`assemble.py`로 생성, `bundle.py`로 단일 파일) |
| 시연 영상 | [docs/final/video/](docs/final/video/) — `cards.py` → `build.py` → `narrate.py` (영상 원본은 Drive `00_temp/dtwin`) |
| 검증 쿼리 · 결과 | [docs/final/acceptance.sql](docs/final/acceptance.sql), `run-14/16/17/19.txt` |
| 통합 시운전 기록 | [docs/final/packout3-integration.md](docs/final/packout3-integration.md) |
| 중간보고 | [docs/midterm/](docs/midterm/), 초안 [docs/report/](docs/report/) |
| 계획서 | [docs/plan_v0.18.hwp](docs/plan_v0.18.hwp) |

## 팀 최종 통합본 실행

루트의 **[공통 브리지.pyw](공통%20브리지.pyw)**를 연다. **GX 프로젝트 열기**에서 `Team_2A.gxw`를 열고 Simulator A를 RUN으로 올린다. 한 CPU에서 투입·측정(MAIN), 분류(SORTER), 포장(PACKOUT)을 실행한다.

**ON → 통합 씬 열기** 순서로 누른 뒤 Factory I/O에서 F4 → Connect → Play → 조작반의 초록 Start를 누른다. 포장 A/B/C 세 레인의 로봇과 셀 ID 추적을 공통 브리지 하나가 처리한다. 기본 실행은 로컬 시연이며 팀 DB 기록은 꺼져 있다. [실행 설정과 시운전 확인 항목](docs/final/packout3-integration.md)

## 초기 소프트 PLC 시연

1. 루트의 `START_LINE.cmd`를 더블클릭한다. 로컬 소프트 PLC와 Factory I/O가 준비된다.
2. Factory I/O 상단 **▶**를 누른다. 입고 → 검사 → NG/A/B/C 분류를 시연한다. 4셀 공급은 추가 검증이 필요하다.
3. 새로 시작하려면 상단 ▶를 다시 눌러 편집 모드로 돌아간 후 ▶를 누른다.

GX Works2나 실물 Q03UDE가 구동하는 것이 아니다. `plc/softplc.py`가
`plc/line_v0.txt`의 사용 명령을 해석하는 **시연용 소프트 PLC**다.
전압과 내부저항은 임시 표 값이며 실제 계측값이 아니다.

설치된 Modbus & OPC 에디션의 **Modbus TCP/IP Client**를 사용한다.
서버는 이 PC의 `127.0.0.1:502`에만 열며 실제 설비와 연결하지 않는다.
상세 설정과 검증 상태는 [docs/run-line.md](docs/run-line.md)를 참고한다.

## 폴더 구조

```
공통 브리지.pyw       팀 최종 통합본 실행기 (GX 프로젝트 열기 · 씬 열기 · 브리지 ON)
team_final.py         같은 실행을 명령행으로
bridge/               PLC ↔ Factory I/O ↔ 공용 DB 브리지 (표준 라이브러리만, README 참고)
  drivers/            Modbus · MX Component · 메모리 드라이버
  config/             라인·씬별 설정 (toml)
plc/
  team_single_cpu/    최종 단일 CPU 프로젝트 Team_2A.gxw (MAIN · SORTER · PACKOUT)
  role1~3/            역할별 래더와 통합 전 패치
factoryio/
  scenes/             Factory I/O 씬 (최종: line_2a_packout3.factoryio)
  tools/              씬 생성·수정 스크립트
docs/
  final/              최종 발표 · 영상 · 검증 쿼리 · run 결과
  scada/              Grafana 대시보드 생성기 · 프로비저닝 · DB 연동
  hmi/                GP-Pro EX 작화 (4.08 프로젝트 · 화면 png)
  midterm/ report/    중간보고 (발표 · 보고서)
  analysis/           PLC 없이 돌리는 분석 (세트 편차 시뮬 등)
  tools/hwp/          계획서 · 보고서 hwp 생성 도구
  archive/            지나간 버전
```

## C 프로젝트로 가져갈 것

| 가져갈 것 | 위치 | 메모 |
|---|---|---|
| 브리지 골격 | `bridge/` (`core` · `drivers` · `tags` · `collect`) | 스캔·쓰기 큐·드라이버 분리 구조는 그대로 쓸 수 있다. 2A 전용인 `lanes` · `rework` · `grade_id`는 빼고 시작 |
| 공용 DB 기록 | `bridge/collect.py` + 별도 `battery-db` 저장소 | 로컬 outbox → HTTPS `POST /events`. 이벤트 이름 규칙(`cell.*`, `alarm.*`, `hmi.command`)과 `R<run>-<번호>` ID 규칙 재사용. VM 주소·키는 저장소에 넣지 않는다 |
| 검증 쿼리 방식 | `docs/final/acceptance.sql` | 계획서 기준마다 쿼리 1개, run 번호만 바꿔 같은 쿼리로 재판정 |
| Grafana | `docs/scada/` | 대시보드를 스크립트로 생성 · 읽기 전용 계정 · SSH 터널 |
| Factory I/O 씬 도구 | `factoryio/tools/` | 씬 XML을 스크립트로 수정 (비전 추가, 레이아웃 병합) |
| 발표 · 영상 도구 | `docs/final/deck/`, `docs/final/video/` | HTML deck 생성, 셀 ID 말풍선 추적, TTS 내레이션 · 자막 · BGM |

배운 것: PLC를 역할별로 따로 만들고 마지막 이틀(12/6~7)에 단일 CPU로 합쳤더니 커밋 139개 중 54개(39%)가 그 통합 시운전에 들었다. C에서는 처음부터 한 프로젝트 · 한 씬에 주소 대역을 나눠 붙이고, 매일 통합 run을 돌린다.

## 규칙

- 문서는 `docs/`에만. 루트에 파일 늘리지 않기.
- 계획서는 `plan_v0.x.hwp`로 번호를 올려 가며 쓰기. 새 번호가 나오면 이전 것은 `docs/archive/`로.
- v0.17 hwp는 `docs/tools/hwp/BuildPlan.java`로 만들었다. 틀로 쓴 1조a 계획서와 hwplib(1.1.11) jar는 저장소에 넣지 않았다. 이후 수정은 한글에서 직접 해도 된다.
- 태그맵은 `plc/` 한 곳에서만 관리하고 나머지는 그걸 참조.
- 씬, 태그맵, 래더는 스크립트가 만든 파일이라 손으로 고치지 말고 `tools/`의 스크립트를 고쳐서 다시 생성.
